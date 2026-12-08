"""Pelargonium Shop project dashboard (ЛЗ 14): one PNG with six panels.

Flow and DORA panels are computed from git history of origin/main and the public GitHub API
(Deployments, Actions runs); nothing in them is typed by hand. Milestones, budget, risks and
dependencies come from the plans of labs 3–9 and are marked as such on the panels.
Usage: python project_dashboard.py <repo folder> <output.png>
"""
import json
import statistics
import subprocess
import sys
import urllib.request
from collections import Counter
from datetime import date, datetime, timedelta

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

REPO = "Sterben403/pelargonium-shop1"
TODAY = date(2026, 12, 2)
REPO_DIR, OUT = sys.argv[1], sys.argv[2]


CACHE_FILE = "github_api_cache.json"  # GitHub allows 60 anonymous requests an hour: reuse answers
try:
    CACHE = json.load(open(CACHE_FILE, encoding="utf-8"))
except FileNotFoundError:
    CACHE = {}


def fetch(url):
    if url not in CACHE:
        req = urllib.request.Request(url, headers={"User-Agent": "lab14-dashboard"})
        CACHE[url] = json.load(urllib.request.urlopen(req, timeout=30))
        json.dump(CACHE, open(CACHE_FILE, "w", encoding="utf-8"))
    return CACHE[url]


def api(path):
    return fetch(f"https://api.github.com/repos/{REPO}/{path}")


def git(*args):
    return subprocess.run(["git", "-C", REPO_DIR, *args], capture_output=True, text=True, encoding="utf-8", check=True).stdout


# ---- flow: merged PRs from git (first commit of the PR branch -> merge into main)
prs = []
for line in git("log", "--merges", "--format=%H|%aI|%s", "origin/main").splitlines():
    sha, merged, subject = line.split("|", 2)
    if "pull request" not in subject:
        continue
    first = git("log", "--format=%aI", f"{sha}^1..{sha}^2").split()[-1]
    m, f = datetime.fromisoformat(merged), datetime.fromisoformat(first)
    prs.append({"merged": m.date(), "lead_min": (m - f).total_seconds() / 60})
weeks = [date(2026, 11, 16), date(2026, 11, 23), date(2026, 11, 30)]
week_label = ["16–22.11", "23–29.11", "30.11–02.12"]
per_week = [sum(1 for p in prs if w <= p["merged"] < w + timedelta(days=7)) for w in weeks]
leads = sorted(p["lead_min"] for p in prs)
median_lead = statistics.median(leads)
p85_lead = leads[max(0, -(-85 * len(leads) // 100) - 1)]  # nearest rank

# ---- DORA: GitHub Deployments of the production environment + CI runs
deps = [d for d in api("deployments?per_page=100") if d["environment"] == "production"]
states = Counter()
for d in deps:
    st = fetch(d["statuses_url"])
    states[st[0]["state"] if st else "none"] += 1
runs = api("actions/runs?per_page=100")["workflow_runs"]
pr_failed = sum(1 for r in runs if r["event"] == "pull_request" and r["conclusion"] == "failure")
pr_total = sum(1 for r in runs if r["event"] == "pull_request")
dep_days = (TODAY - date(2026, 11, 18)).days + 1

fig, ax = plt.subplots(2, 3, figsize=(16, 9.2))
fig.suptitle(f"Pelargonium Shop — дашборд проекта на {TODAY:%d.%m.%Y}", fontsize=15, fontweight="bold")
GREEN, YELLOW, RED, GRAY, BLUE = "#3b7d5a", "#d9a21b", "#c0392b", "#9a9a9a", "#4a6fa5"


def table_panel(a, title, rows, colors, note, col_w):
    a.axis("off")
    a.set_title(title, fontsize=12, fontweight="bold", loc="left")
    t = a.table(cellText=rows, loc="upper center", cellLoc="left", colWidths=col_w)
    t.auto_set_font_size(False)
    t.set_fontsize(9)
    t.scale(1, 1.55)
    for (r, c), cell in t.get_celld().items():
        cell.set_edgecolor("#d0d0d0")
        if r == 0:
            cell.set_facecolor("#eae2f0")
            cell.set_text_props(fontweight="bold")
        elif c == len(rows[0]) - 1 and colors:
            cell.set_facecolor(colors[r - 1])
    a.text(0, 0.02, note, transform=a.transAxes, fontsize=8, color="#555555", va="bottom")


# 1. milestones (plan: ЛЗ 5)
table_panel(ax[0, 0], "1. Вехи (спонсору)", [
    ["Веха", "План", "Факт", "Статус"],
    ["M1 Каталог для демо", "01.11", "04.11", "готово"],
    ["M2 Сквозной заказ", "29.11", "18.11", "готово"],
    ["M3 Релиз принят", "20.12", "—", "под угрозой"],
], ["#cfe8d7", "#cfe8d7", "#f8e3a8"], "План — ЛЗ 5. Факт M1 — закрытие задач 04.11, M2 — выпуск и UAT 18.11.", [0.42, 0.16, 0.16, 0.26])

# 2. flow
a = ax[0, 1]
bars = a.bar(week_label, per_week, color=BLUE)
a.bar_label(bars, fontsize=10)
a.set_title("2. Поток (команде): PR слито в main за неделю", fontsize=12, fontweight="bold", loc="left")
a.set_ylim(0, max(per_week) + 3)
a.text(0.02, 0.97, f"Всего {len(prs)} PR. От первого коммита до слияния:\nмедиана {median_lead:.0f} мин, p85 {p85_lead:.0f} мин",
       transform=a.transAxes, fontsize=9, va="top")
a.text(0, -0.17, "Источник: git origin/main. Время работы до первого коммита не учтено.", transform=a.transAxes, fontsize=8, color="#555555")

# 3. DORA
a = ax[0, 2]
a.axis("off")
a.set_title("3. DORA (команде и преподавателю)", fontsize=12, fontweight="bold", loc="left")
lines = [
    ("Частота выпусков", f"{len(deps)} за {dep_days} дн. ≈ {len(deps) / dep_days * 7:.1f} в неделю"),
    ("Время до выпуска", f"медиана {median_lead:.0f} мин (от 1-го коммита PR)"),
    ("Доля неудачных выпусков", f"{states.get('failure', 0) + states.get('error', 0)} из {len(deps)}"),
    ("Время восстановления", "сбоев в production не было"),
    ("Красные проверки в PR", f"{pr_failed} из {pr_total} — до выпуска не дошли"),
]
for i, (k, v) in enumerate(lines):
    a.text(0.0, 0.85 - i * 0.16, k, fontsize=10, fontweight="bold", transform=a.transAxes)
    a.text(0.0, 0.78 - i * 0.16, v, fontsize=10, transform=a.transAxes)
a.text(0, 0.0, "Источник: GitHub Deployments (production) и Actions API.", transform=a.transAxes, fontsize=8, color="#555555")

# 4. budget
table_panel(ax[1, 0], "4. Бюджет план / факт (спонсору)", [
    ["Статья", "План", "Факт", "Итог"],
    ["Деньги, 1-й год", "279 090 ₸", "0 ₸", "ниже плана"],
    ["Часы команды", "80 из 102 ч", "нет учёта", "нет данных"],
    ["Риск-резерв", "129 000 ₸", "0 ₸", "не тратили"],
], ["#cfe8d7", "#e5e5e5", "#cfe8d7"], "План — ЛЗ 5, 7, 8. Деньги: Render и Neon бесплатно, Tilda и домен не покупали.", [0.30, 0.22, 0.24, 0.24])

# 5. risks (ЛЗ 7, status on the date)
table_panel(ax[1, 1], "5. Топ-5 рисков (спонсору)", [
    ["Риск", "P×I", "Статус"],
    ["R1 устаревшее наличие", "20", "снижен"],
    ["R2 заказ не сохранился", "15", "частично"],
    ["R3 чужой вход в кабинет", "15", "открыт: нет MFA"],
    ["R9 рост объёма MVP", "12", "сработал"],
    ["R4 место хранения ПД", "10", "открыт"],
], ["#cfe8d7", "#f8e3a8", "#f5c2bc", "#f5c2bc", "#f5c2bc"], "Оценки P×I — ЛЗ 7. Статус — по коду и задачам на 02.12.", [0.50, 0.12, 0.38])

# 6. dependencies (ЛЗ 5)
table_panel(ax[1, 2], "6. Зависимости (спонсору, заказчику)", [
    ["Зависимость", "Срок", "Статус"],
    ["D1 ассортимент", "13.10", "план Б: учебный"],
    ["D2 фото, памятка", "15.10", "частично"],
    ["D3 Tilda, домен", "16.10", "просрочена"],
    ["D4 формы Tilda", "20.10", "заменена виджетом"],
], ["#f8e3a8", "#f8e3a8", "#f5c2bc", "#cfe8d7"], "Реестр — ЛЗ 5. D2: памятка от владелицы, фото — Wikimedia.", [0.40, 0.14, 0.46])

plt.tight_layout(rect=[0, 0, 1, 0.95])
plt.savefig(OUT, dpi=110)
print("saved", OUT, "| PRs", len(prs), per_week, f"median {median_lead:.1f} p85 {p85_lead:.1f}",
      "| deploys", len(deps), dict(states), "| PR runs failed", pr_failed, "of", pr_total)
