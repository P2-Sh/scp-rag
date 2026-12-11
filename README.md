# SCP RAG

Агент, который отвечает на вопросы по базе SCP Foundation от лица терминала Фонда:
скрывает данные выше уровня допуска пользователя, подозревает тех, кто спрашивает не по рангу,
и становится тем откровеннее и циничнее, чем выше допуск.

Учебный проект: каждое решение записано с причиной и альтернативами.

## Состояние
Идёт планирование и разбор данных. Рабочего агента пока нет.

| файл | что в нём |
|---|---|
| [docs/plan.md](docs/plan.md) | план работ: статус каждого пункта и действующие решения |
| [docs/decisions.md](docs/decisions.md) | журнал решений: почему решили так и что отвергли |
| [docs/feasibility.md](docs/feasibility.md) | источники данных и их объём |
| [docs/prior_art.md](docs/prior_art.md) | похожие проекты и датасеты |
| [docs/article_structure.md](docs/article_structure.md) | как устроены статьи вики; опыт со способами разбора |
| [docs/chunking.md](docs/chunking.md) | как статьи разбираются и режутся на фрагменты |

## Данные и лицензия
Тексты берутся из ежедневной выгрузки [scp-data/scp-api](https://github.com/scp-data/scp-api)
английской вики [SCP Foundation](https://scp-wiki.wikidot.com/). Содержимое вики распространяется
по лицензии [CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0/); в репозитории
хранятся только короткие цитаты в документации, с указанием статьи. Сами данные в репозиторий
не входят.

Код проекта передан в общественное достояние ([Unlicense](LICENSE)): его можно брать и
менять как угодно, без условий. На тексты вики это не распространяется.

## Запуск опыта с нарезкой
Нужны выгрузки scp-data в `data/probe/` (см. docs/feasibility.md) и [uv](https://docs.astral.sh/uv/):

```
uv run --with beautifulsoup4 --with langchain-text-splitters python -X utf8 explore/chunking/run.py dev
```
