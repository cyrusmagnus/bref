# Capability Map: Анализ контента конкурентов

| Module id | Responsibility | Depends on |
|---|---|---|
| `serp` | Получить и сохранить SERP для поисковых запросов одной будущей статьи | — |
| `fetch` | Загрузить URL из SERP через SeleniumBase, сохранить HTML и манифест | `serp` |
| `analyze-ingest` | Прочитать Fetch-манифест и HTML, сохранить исходные данные, идентификаторы и provenance | `fetch` |
| `analyze-structure` | Извлечь структуру DOM, разделы, форматы, ссылки, микроразметку и наблюдаемые элементы страницы | `analyze-ingest` |
| `analyze-language` | Выполнить языковую обработку, токенизацию, лемматизацию, текстовые метрики, термины и query matches | `analyze-structure` |
| `analyze-facts` | Извлечь числа, даты, цены, единицы, цитаты и другие факт-кандидаты с контекстом | `analyze-structure`, `analyze-language` |
| `analyze-corpus` | Рассчитать междокументные метрики, релевантность, коллокации, совместную встречаемость, пересечения и сравнения | `analyze-structure`, `analyze-language`, `analyze-facts` |
| `analyze-export` | Валидировать и сохранить агрегированные JSON/JSONL-артефакты и статусы обработки | результаты модулей анализа |
| `analyze` | Оркестрировать полный этап анализа через CLI | `analyze-ingest`, `analyze-structure`, `analyze-language`, `analyze-facts`, `analyze-corpus`, `analyze-export` |

Build order: `serp` → `fetch` → `analyze-ingest` → `analyze-structure` → `analyze-language` → `analyze-facts` → `analyze-corpus` → `analyze-export` → `analyze`.

All Analyze modules belong to one Analyze V1 release; the module split defines implementation boundaries and dependency order, not separate product versions. Shared CLI/configuration, container setup, and Windows wrapper are specified with the modules and implemented in dependency order; they are not independent capability modules.
