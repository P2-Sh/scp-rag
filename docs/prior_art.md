# Кто уже делал похожее (поиск 12.12.2026)

Искали: веб-поиск (англ. и рус.), поиск по репозиториям GitHub по запросам scp+rag, scp+wiki+llm,
scp+foundation+chatbot, scp+mcp+wiki, scp+wiki+embeddings, scp+foundation+langchain.

## Итог
Готового агента вопросов и ответов по SCP с оценкой качества не нашлось. Есть игрушечные RAG,
один MCP-сервер с поиском по ключевым словам и один поиск похожих статей по эмбеддингам.
Про филиалы и многоязычность не нашлось ничего. Тестового набора вопросов по SCP не нашлось.

## Проекты
| проект | что делает | чем полезен нам |
|---|---|---|
| [soltonigiri/scp-mcp](https://github.com/soltonigiri/scp-mcp) (TypeScript, MIT, обновлён 11.2026) | MCP-сервер: поиск по ключевым словам, тегам, серии; текст страницы; связанные страницы через references и хабы; атрибуция (автор, лицензия). Данные из scp-data | Готовый набор инструментов агента и формат атрибуции. Семантического поиска нет |
| [cxcorp/scp-wiki-semantic-similarity-search](https://github.com/cxcorp/scp-wiki-semantic-similarity-search) (GPLv3, 2024, обновлён 07.2026) | Эмбеддинги Sentence-BERT для всех статей, веб-приложение «найди похожие статьи» | Готовая предобработка вики в SQLite, пример расчёта эмбеддингов на всей вики |
| [Udit-Kumar-k/SCP-RAG](https://github.com/Udit-Kumar-k/SCP-RAG) (04.2026) | Учебный RAG: ChromaDB + all-MiniLM-L6-v2 + Gemini; одна статья = один вектор | Пример того, как выглядит наивный вариант (базовая линия для сравнения) |
| [sushistack/scp.rag](https://github.com/sushistack/scp.rag) (02.2026, 3 коммита) | Свой краулер + извлечение фактов через Gemini, цель — раскадровки | Мало |

## Датасеты на Hugging Face (все только английская вики, без вопросов и ответов)
- [recursal/SCP-RECURSAL](https://huggingface.co/datasets/recursal/SCP-RECURSAL): статьи и рассказы 2008–2022, ~36 млн токенов.
- [Leore42/SCP-RAW](https://huggingface.co/datasets/Leore42/SCP-RAW): все статьи на 2022 год.
- [quguanni/scp-foundation-structured](https://huggingface.co/datasets/quguanni/scp-foundation-structured): структурированные поля (из него берёт Udit-Kumar-k).
- [hevia/scp-embeddings](https://huggingface.co/datasets/hevia/scp-embeddings): готовые эмбеддинги серий 1–7.
- [AiAF/SCPWiki-Cleaned-PDF-Archives](https://huggingface.co/datasets/AiAF/SCPWiki-Cleaned-PDF-Archives): содержит сгенерированные пары вопрос–ответ (Alpaca); качество не проверяли.

Все они старше и уже, чем scp-data (обновляется ежедневно, до 2026 года включительно).

## Что из этого следует
Незанятое место: многоязычный агент с оценкой качества на наборе вопросов, на котором видно, что
он лучше наивного RAG. Тестовый набор вопросов по SCP придётся собирать самим.
