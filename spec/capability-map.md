# Capability Map: Анализ контента конкурентов

| Module id | Responsibility | Depends on |
|---|---|---|
| `serp` | Получить и сохранить SERP для поисковых запросов одной будущей статьи | — |
| `fetch` | Загрузить URL из SERP через SeleniumBase, сохранить HTML и манифест | `serp` |
| `analyze` | Проанализировать HTML по манифесту и сохранить аналитические артефакты | `fetch` |

Build order: `serp` → `fetch` → `analyze`.

Shared CLI/configuration, container setup, and Windows wrapper are specified with the modules and implemented in dependency order; they are not independent capability modules.
