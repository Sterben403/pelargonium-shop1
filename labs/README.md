# Скрипты лабораторных работ

Здесь лежат скрипты, которые считали цифры для отчётов. Сами отчёты (docx) в репозиторий не входят.

| Папка | Лабораторная | Что делает |
| --- | --- | --- |
| [lab13-ai-status-report](lab13-ai-status-report/) | ЛЗ 13 «ИИ как инструмент менеджера проекта» | Забирает задачи, PR и коммиты из GitHub, считает метрики, локальная модель Qwen пишет черновик статус-отчёта |
| [lab14-dashboard](lab14-dashboard/) | ЛЗ 14 «Портфель, дашборд и статус» | Рисует дашборд проекта из шести панелей по истории git и GitHub API |

Другие скрипты проекта:

- `scripts/dora_dashboard.py` — DORA-метрики (ЛЗ 10), запускается в GitHub Actions;
- `backend/loadtest/locustfile.py` — нагрузочный тест Locust (ЛЗ 11).

## ЛЗ 13

Цифры считает Python, модель только пишет текст. Подробная инструкция — [ИНСТРУКЦИЯ.txt](lab13-ai-status-report/ИНСТРУКЦИЯ.txt).

- `pm_report.py` — выгрузка из GitHub API и отчёт по неделям;
- `historical_sprints.py` — отчёты по двум сентябрьским спринтам из таблиц ЛЗ 9;
- `test_pm_report.py` — 5 тестов расчётов;
- `results/` — запросы, исходные ответы модели и исправленные отчёты;
- `results/Журнал_проверки.txt` — найденные ошибки модели (4 из 12 пунктов);
- `pm-status.yml` — подготовленный workflow на понедельник. Он не подключён: лежит здесь, а не в `.github/workflows`.

В `data/commits.json` адреса почты авторов коммитов заменены на `hidden@example.invalid`, поэтому его SHA-256 не совпадает с `data/provenance.json`. На расчёты это не влияет. Команда `python pm_report.py --fetch` скачивает выгрузку заново.

Тесты: `python -m unittest discover -s . -p "test_*.py"` из папки `lab13-ai-status-report` — 5 тестов проходят.

## ЛЗ 14

Нужен Python с `matplotlib`. Из этой папки:

```powershell
python project_dashboard.py ..\.. dashboard_new.png
```

Поток и DORA скрипт считает сам из `git log` и GitHub API (Deployments, Actions). Вехи, бюджет, риски и зависимости взяты из планов ЛЗ 5–8. Ответы GitHub сохраняются в `github_api_cache.json` (в git не добавляется), чтобы не упираться в лимит 60 запросов в час.

`dashboard14.png` — картинка, которая вставлена в отчёт ЛЗ 14.
