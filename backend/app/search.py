"""Search-as-you-type suggestions for the catalog.

Texts are compared by character 2–3-grams (TF-IDF + cosine similarity), so a typo
("vancuver") or a name typed in Cyrillic ("ванкувер") still finds "Vancouver Centennial".
Both the query and the candidates go through the same normalisation: lower case,
Cyrillic/Kazakh → Latin transliteration and a light phonetic folding (c→k, z→s, ou→u…).
"""
import json
import math
import re
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from .models import COLORS, FLOWER_TYPES

NGRAM_RANGE = (2, 3)
MIN_QUERY_LEN = 2
MIN_SCORE = 0.22  # below this a suggestion looks random to a person
RELATIVE_CUTOFF = 0.5  # and so does one much weaker than the best match

I18N_FILE = Path(__file__).with_name("static") / "i18n.json"

_TRANSLIT = dict(zip(
    "абвгдеёжзийклмнопрстуфхцчшщъыьэюяәғқңөұүһі",
    ["a", "b", "v", "g", "d", "e", "e", "zh", "z", "i", "y", "k", "l", "m", "n", "o", "p", "r", "s", "t", "u",
     "f", "h", "ts", "ch", "sh", "sch", "", "y", "", "e", "yu", "ya", "a", "g", "k", "n", "o", "u", "u", "h", "i"],
    strict=True,
))
# spelling differences that sound the same: "Rosebud" ~ "розебуд", "Vancouver" ~ "ванкувер"
_FOLD = [("ph", "f"), ("ck", "k"), ("c", "k"), ("q", "k"), ("w", "v"), ("x", "ks"), ("z", "s"), ("ou", "u"), ("y", "i")]

# extra words people use for a type or a colour (only for matching, never shown)
_SYNONYMS = {
    ("type", "zonal"): ["зональные", "zonale", "hortorum"],
    ("type", "rosebud"): ["розебуд", "розочки", "розовидная", "розоцветная"],
    ("type", "ivy"): ["плющевидная", "ампельная", "ampel", "peltatum", "trailing"],
    ("type", "star"): ["звезда", "звездчатые", "стеллар", "stellar", "star"],
    ("type", "regal"): ["английская", "грандифлора", "grandiflorum", "domesticum"],
    ("type", "angel"): ["ангельская", "анютины", "pansy"],
    ("color", "pink"): ["розовые", "малиновая"],
    ("color", "red"): ["красные", "алая", "бордовая", "scarlet", "burgundy"],
    ("color", "white"): ["белые", "белоснежная"],
    ("color", "purple"): ["фиолетовая", "лиловая", "лавандовая", "purple", "violet", "lavender"],
    ("color", "salmon"): ["оранжевая", "коралловая", "персиковая", "orange", "coral"],
}


def normalize(text: str) -> str:
    s = "".join(_TRANSLIT.get(ch, ch) for ch in text.lower())
    s = re.sub(r"[^a-z0-9]+", " ", s)
    for a, b in _FOLD:
        s = s.replace(a, b)
    s = re.sub(r"(.)\1+", r"\1", s)  # "Appleblossom" ~ "аплблосом"
    return " ".join(s.split())


def char_ngrams(text: str, n_range: tuple[int, int] = NGRAM_RANGE) -> Counter:
    """Character n-grams inside word boundaries (like scikit-learn's analyzer="char_wb")."""
    grams: Counter = Counter()
    for word in text.split():
        padded = f" {word} "
        for n in range(n_range[0], n_range[1] + 1):
            grams.update(padded[i:i + n] for i in range(len(padded) - n + 1))
    return grams


@dataclass
class Candidate:
    kind: str  # "variety" | "type" | "color"
    value: str  # variety id as text, or the type / colour code
    labels: dict  # lang -> text shown to the person
    texts: list  # normalised texts it can be found by
    extra: dict


def _cosine(a: dict, b: dict) -> float:
    dot = sum(w * b.get(g, 0.0) for g, w in a.items())
    na = math.sqrt(sum(w * w for w in a.values()))
    nb = math.sqrt(sum(w * w for w in b.values()))
    return dot / (na * nb) if na and nb else 0.0


class SuggestIndex:
    def __init__(self, candidates: list[Candidate]):
        self.candidates = candidates
        docs = [char_ngrams(t) for c in candidates for t in c.texts]
        df: Counter = Counter(g for d in docs for g in d)
        self.idf = {g: math.log((1 + len(docs)) / (1 + f)) + 1 for g, f in df.items()}
        self.vectors = [[self._weigh(char_ngrams(t)) for t in c.texts] for c in candidates]

    def _weigh(self, grams: Counter) -> dict:
        return {g: tf * self.idf.get(g, max(self.idf.values(), default=1.0)) for g, tf in grams.items()}

    def score(self, query: str) -> list[tuple[float, Candidate]]:
        q = normalize(query)
        if len(q.replace(" ", "")) < MIN_QUERY_LEN:
            return []
        qv = self._weigh(char_ngrams(q))
        q_words = q.split()
        out = []
        for cand, vectors in zip(self.candidates, self.vectors, strict=True):
            best = 0.0
            for text, vec in zip(cand.texts, vectors, strict=True):
                s = _cosine(qv, vec)
                words = text.split()
                # "as you type": the last typed word is usually unfinished, so prefixes count a lot
                if all(any(w.startswith(qw) for w in words) for qw in q_words):
                    s = max(s, 0.6 + 0.4 * len(q) / max(len(text), 1))
                best = max(best, s)
            if best >= MIN_SCORE:
                out.append((best, cand))
        out.sort(key=lambda x: (-x[0], x[1].kind != "variety", x[1].labels["en"]))
        return out


@lru_cache(maxsize=1)
def _labels() -> dict:
    data = json.loads(I18N_FILE.read_text(encoding="utf-8"))
    return {lang: {"type": data[lang]["types"], "color": data[lang]["colors"]} for lang in ("ru", "kk", "en")}


def filter_candidates() -> list[Candidate]:
    labels = _labels()
    out = []
    for kind, codes in (("type", FLOWER_TYPES), ("color", COLORS)):
        for code in codes:
            shown = {lang: labels[lang][kind][code] for lang in labels}
            texts = {normalize(x) for x in [*shown.values(), code, *_SYNONYMS.get((kind, code), [])]}
            out.append(Candidate(kind, code, shown, sorted(texts), {}))
    return out


def variety_candidates(varieties) -> list[Candidate]:
    return [Candidate("variety", str(v.id), {"ru": v.name, "kk": v.name, "en": v.name}, [normalize(v.name)],
                      {"type": v.type, "color": v.color, "photo_url": v.photo_url})
            for v in varieties]


def suggest(varieties, query: str, lang: str = "ru", limit: int = 8) -> list[dict]:
    index = SuggestIndex(variety_candidates(varieties) + filter_candidates())
    ranked = index.score(query)
    if ranked:
        ranked = [(s, c) for s, c in ranked if s >= ranked[0][0] * RELATIVE_CUTOFF]
    # a few filters are useful, a screen full of them is not
    picked, filters = [], 0
    for score, c in ranked:
        if c.kind != "variety":
            if filters >= 2:
                continue
            filters += 1
        picked.append((score, c))
        if len(picked) >= limit:
            break
    return [{"kind": c.kind, "value": c.value, "label": c.labels.get(lang, c.labels["ru"]),
             "score": round(s, 3), **c.extra}
            for s, c in picked]


def fuzzy_variety_ids(varieties, query: str, min_score: float = 0.35) -> list[int]:
    """Ids of varieties similar to the query, best first — used when a plain substring search finds nothing."""
    ranked = SuggestIndex(variety_candidates(varieties)).score(query)
    return [int(c.value) for s, c in ranked if s >= min_score]
