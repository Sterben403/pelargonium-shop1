"""AI care assistant: shoppers ask about care and varieties, a local model (Ollama) answers.

The system prompt carries the shop's own care guide, delivery terms and the live catalog
(50 varieties fit easily, no vector search needed), so answers match what the site says
and recommend only varieties that exist. The answer is streamed to the widget as plain text.
"""
import json
import threading
from collections.abc import Iterator
from functools import lru_cache
from pathlib import Path

import httpx

from . import config
from .models import Variety

PROMPT_FILE = Path(__file__).with_name("ai_chat_prompt.txt")
I18N_FILE = Path(__file__).with_name("static") / "i18n.json"
MAX_TURNS = 12  # older messages are dropped: a small model loses track in long chats anyway
MAX_MESSAGE = 1000

# one answer at a time: a laptop or a small server can't run the model in parallel
_lock = threading.BoundedSemaphore(1)


class AIChatError(Exception):
    """The model is off, busy or unreachable: the widget shows a friendly message instead."""


def model_ready() -> bool:
    if not config.AI_CHAT_ENABLED:
        return False
    try:
        tags = httpx.get(f"{config.OLLAMA_URL}/api/tags", timeout=2).json().get("models", [])
    except (httpx.HTTPError, ValueError):
        return False
    return any(m.get("name") == config.AI_MODEL for m in tags)


@lru_cache(maxsize=1)
def _shop_texts() -> tuple[str, str, dict, dict]:
    ru = json.loads(I18N_FILE.read_text(encoding="utf-8"))["ru"]
    care = [ru["careSub"]] + [f"{title}: {text}" for title, text in ru["tips"]]
    care += [f"{ru['types'][k]} ({k}): {ru['typeDesc'][k]} Уход: {ru['typeCare'][k]}" for k in ru["typeCare"]]
    delivery = [f"{ru['pickup']}: {ru['pickupText']}", f"{ru['courier']}: {ru['courierText']}",
                f"{ru['payTitle']}: {ru['payText']}"]
    return "\n".join(care), "\n".join(delivery), ru["types"], ru["colors"]


def _examples(varieties: list[Variety], colors: dict) -> str:
    """Few-shot answers: a small model copies their style. The recommendation example is built
    from the live catalog, so the varieties and prices it shows are real."""
    in_stock = [v for v in varieties if v.stock > 0]
    picks = [v for v in in_stock if v.type == "ivy"][:2] or in_stock[:2]
    offer = ", ".join(f"{v.name} ({v.price} ₸, {colors.get(v.color, v.color).lower()})" for v in picks)
    lines = [
        "Покупатель: Почему желтеют нижние листья?",
        "Консультант: Чаще всего — из-за перелива: корни без воздуха загнивают. Проверьте, что в горшке есть "
        "отверстие и вода не стоит в поддоне, поливайте только после подсыхания верхнего слоя. Реже причина — "
        "мало света зимой или старые листья, которые растение сбрасывает само.",
        "Покупатель: Гүлді қалай суару керек?",
        "Консультант: Топырақтың үстіңгі қабаты кепкенде, бөлме температурасындағы тұндырылған сумен суарыңыз. "
        "Артық су құймаңыз — пеларгония құрғақшылықты шамадан тыс ылғалдан жақсы көтереді.",
        "Покупатель: Какой курс доллара?",
        "Консультант: Я подсказываю только про пеларгонии и заказы в нашем магазине. "
        "Спросите про уход или выбор сорта!",
    ]
    if picks:
        lines[0:0] = [
            "Покупатель: Что посадить в подвесное кашпо на балконе?",
            "Консультант: Для кашпо лучше всего плющелистные — у них длинные свисающие побеги. "
            f"Сейчас в наличии: {offer}. Ставьте на солнце или в полутень, летом поливайте чаще, "
            "но без застоя воды.",
        ]
    return "\n".join(lines)


def system_prompt(varieties: list[Variety]) -> str:
    care, delivery, types, colors = _shop_texts()
    catalog = "\n".join(
        f"{v.name} | {types.get(v.type, v.type)} | {colors.get(v.color, v.color)} | {v.price} | {v.stock}"
        for v in varieties)
    return (PROMPT_FILE.read_text(encoding="utf-8")
            .replace("{examples}", _examples(varieties, colors)).replace("{care}", care)
            .replace("{delivery}", delivery).replace("{catalog}", catalog))


def _stream_model(messages: list[dict]) -> Iterator[str]:
    """Text pieces of the answer as Ollama generates them."""
    with httpx.stream("POST", f"{config.OLLAMA_URL}/api/chat", timeout=config.AI_TIMEOUT_S, json={
            "model": config.AI_MODEL, "stream": True, "keep_alive": "30m", "messages": messages,
            "options": {"temperature": 0.3, "num_predict": 400, "num_ctx": 8192}}) as r:
        r.raise_for_status()
        for line in r.iter_lines():
            if not line:
                continue
            chunk = json.loads(line)
            if chunk.get("error"):
                raise AIChatError(chunk["error"])
            piece = chunk.get("message", {}).get("content", "")
            if piece:
                yield piece
            if chunk.get("done"):
                return


def _close(iterator) -> None:
    close = getattr(iterator, "close", None)
    if close:
        close()  # ends the HTTP stream to the model


def answer(history: list[dict], varieties: list[Variety]) -> Iterator[str]:
    """Streams the reply to `history` (user/assistant turns, the last one from the user).

    Raises AIChatError before the first piece if the model can't answer; a failure later
    ends the stream with a short note, because the status code is already sent by then.
    """
    if not config.AI_CHAT_ENABLED:
        raise AIChatError("disabled")
    if not _lock.acquire(timeout=1):
        raise AIChatError("busy")
    messages = [{"role": "system", "content": system_prompt(varieties)}]
    messages += [{"role": m["role"], "content": m["content"][:MAX_MESSAGE]} for m in history[-MAX_TURNS:]]
    pieces = _stream_model(messages)
    try:
        first = next(pieces, None)
    except (httpx.HTTPError, ValueError, AIChatError) as exc:
        _close(pieces)
        _lock.release()
        raise AIChatError(type(exc).__name__) from exc
    if first is None:
        _lock.release()
        raise AIChatError("empty answer")

    def rest() -> Iterator[str]:
        try:
            yield first
            yield from pieces
        except (httpx.HTTPError, ValueError, AIChatError):
            yield "\n…"
        finally:
            _close(pieces)  # also when the shopper closes the page mid-answer
            _lock.release()

    return rest()
