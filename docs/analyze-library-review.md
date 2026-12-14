# Analyze V1 — библиотечный обзор

Status: completed.
Таблицы ниже фиксируют исследовательский обзор; действующее итоговое решение дано в последнем разделе. По прямой инструкции пользователя Analyze завершён без дополнительных согласований.

## Task 1 — Language detection

Проект требует локальную обработку страниц на разных языках, с явным `undetermined`, когда язык нельзя надёжно установить. На момент обзора `pyproject.toml` задаёт Python `>=3.12`; среди языковых зависимостей пока ничего не установлено.

| Кандидат | Документированные возможности и fit | Ограничения, runtime, лицензия | Рекомендация |
|---|---|---|---|
| **GlotLID v4 / v4 small** (модель; не отдельный Python-пакет) | README заявляет 2,448 labels, включая 2,268 ISO 639-3 codes и варианты скриптов, а также `und`/`zxx`. Python-пример загружает модель через `fasttext.load_model()`; документация рекомендует использовать fastText-turbo и `huggingface_hub` для загрузки из HF. Есть batch `predict(list[str])`. Наиболее широкое покрытие среди проверенных кандидатов. | HF API показывает файлы v4: около 781 MB (`model_v4.bin`) и около 131 MB (`model_v4_small.bin`). Модель нужно получить и хранить локально до офлайн-использования. README сообщает 6–14× ускорение small-модели с теми же labels. Модельная карточка помечает лицензию как `other`; README заявляет Apache-2.0 плюс дополнительные notices о происхождении обучающих данных. Кодовая обвязка и модель/данные — разные лицензионные объекты; условия надо проверить перед включением. Code-switching описан через отдельный MaskLID, не как гарантированная функция базового LID. Таблица v4 отмечает, что её held-out split использует те же источники данных, поэтому опубликованные цифры выше независимой оценки. | **Кандидат для дальнейшей оценки, не выбран.** Лучше всего соответствует широкому языковому охвату, но размер локальной модели и точная правовая пригодность требуют явного review. Сохранять `undetermined` при низкой/неоднозначной уверенности; не считать 2,268 кодов буквально всеми языками мира. |
| **fast-langdetect 1.2.0** | Python API `detect(text, model=..., k=...)` и переиспользуемый `LangDetector`; использует fastText `lid.176`. Документация описывает lite-модель для offline use и full-модель с большей точностью; возвращает ранжированные языковые коды. Совместим с Python 3.12; проект заявляет поддержку Python 3.9–3.14. | Охват ограничен 176 языками. Вызов по умолчанию в quick start использует `model="auto"`; full-модель может скачиваться, тогда как для гарантированного offline-режима нужен явный `lite` и локальная модель. По умолчанию вход ограничен 80 символами; документация предупреждает о снижении точности на слишком коротком/длинном тексте, поэтому для страницы надо осознанно настроить sample/truncation. PyPI-зависимости включают `robust-downloader` и fastText prediction binding. Код — MIT, модели `lid.176.*` — CC BY-SA 3.0; модельная лицензия требует отдельной оценки распространения. | **Отложить как основной detector.** Простая оболочка и более лёгкий offline-вариант, но 176 языков не выполняют цель широкого охвата; ограничение 80 символов особенно важно для полных страниц. Можно пересмотреть, если приоритетом станет малый размер и ограниченная поддержка. |
| **Lingua 2.2.0** | Python API `LanguageDetectorBuilder...build()`, `detect_language_of()`, confidence values, `minimum_relative_distance`, eager/lazy loading; поддерживает смешанные языки через `detect_multiple_languages_of()`. Для неоднозначного короткого текста distance-порог позволяет получить `None`, а не принудительно выбрать язык. Совместим с Python `>=3.12`; модели загружаются лениво или заранее из локального пакета. Репозиторий содержит Apache-2.0 license. | Документация явно ограничивает набор **75 языками** («quality over quantity»), поэтому это не универсальный detector. Mixed-language распознавание отмечено как experimental и хуже на коротких фрагментах. Low-accuracy mode значительно теряет точность ниже 120 символов; high-accuracy mode медленнее. Встроенная оценка использует собственные тестовые корпуса и поддерживаемые языки, не заменяет проверку на нашем корпусе. | **Отложить как основной detector.** Хороший кандидат, если важнее качество для известного набора популярных языков; число поддерживаемых языков не соответствует широкому охвату, который нужен здесь. Возможен как вариант для сравнения на реальных страницах после review. |
| **fastText-turbo 0.1.1** (inference engine, не detector) | Drop-in замена fastText: то же `import fasttext`, API и файлы моделей. README заявляет prebuilt wheels для Windows/macOS/Linux и Python 3.9–3.15; GlotLID README рекомендует его как более быстрый engine для GlotLID с теми же предсказаниями. MIT license. Совместим с существующими fastText-моделями. | Сам по себе не предоставляет языковой модели, списка языков или detection policy: нужен отдельный файл модели. PyPI метаданные включают обязательную зависимость NumPy; опциональная GPU extra тянет PyTorch. Импорт `fasttext` конфликтует по имени модуля с другими fastText distributions, поэтому нельзя устанавливать несколько реализаций рядом. Ускорение из README — заявленный benchmark проекта и должно быть проверено на нашем workload. | **Не рассматривать как самостоятельный detector.** Условный engine-кандидат только если после общей оценки будет выбран fastText-совместимый detector/model; benchmark и конфликт пакетов проверить до установки. |

### Источники Task 1 (официальные/первичные)

- GlotLID README, API, labels, model versions и license notice: https://github.com/cisnlp/GlotLID
- GlotLID v4 labels/benchmark: https://github.com/cisnlp/GlotLID/blob/main/languages-v4.md
- GlotLID HF model files/card metadata: https://huggingface.co/cis-lmu/glotlid
- fastText official language-identification docs (176 languages, model sizes, CC BY-SA 3.0): https://fasttext.cc/docs/en/language-identification.html
- fast-langdetect README/API/configuration/license: https://github.com/LlmKira/fast-langdetect
- fast-langdetect package metadata and Python/dependency versions: https://pypi.org/project/fast-langdetect/
- Lingua README (75 languages, confidence, mixed text, loading modes): https://github.com/pemistahl/lingua-py
- Lingua license: https://github.com/pemistahl/lingua-py/blob/main/LICENSE.txt
- Lingua package metadata: https://pypi.org/project/lingua-language-detector/
- fastText-turbo README/API/platforms: https://github.com/CommonGlot/fastText-turbo
- fastText-turbo package metadata: https://pypi.org/project/fasttext-turbo/

### Вывод Task 1

Все четыре кандидата рассмотрены; dependency decision остаётся **не утверждённым** до общего обзора и human review. Предварительно GlotLID лучше соответствует цели по охвату, но требует отдельной оценки model footprint и условий модели. Ни одна зависимость не установлена.

## Task 2 — Unicode, tokenization, lemmatization, sentence splitting, stopwords

| Кандидат | Документированные возможности и fit | Ограничения, runtime, лицензия | Рекомендация |
|---|---|---|---|
| **ftfy 6.3.1** | `fix_text()` и связанные функции исправляют mojibake, некорректно декодированный UTF-8 и некоторые неуместные HTML entities. Официальная документация подчёркивает цель избегать false positives. Pure-Python package, Python `>=3.9`; MIT? PyPI metadata сообщает Apache-2.0; runtime-зависимость `wcwidth`. | Это repair tool, а не detector/tokenizer/lemmatizer. Любое исправление меняет текст; исходник должен оставаться доступен отдельно, а исправление нельзя считать фактом. Для HTML, уже прочитанного как UTF-8, автоматический repair без свидетельств mojibake может повредить корректный текст. | **Отклонить как обязательную часть** языкового пайплайна; рассматривать отдельно только при подтверждённых mojibake-примерах и с сохранением оригинала. |
| **regex 2026.12.10** | Более функциональная замена `re`: README документирует Unicode 18.0.0, полное case-folding и Unicode `WORD`-границы (UTS #18), Unicode properties и `\X`; предсобранные wheels доступны для распространённых платформ, включая Windows. Python `>=3.11`, значит подходит проектному Python 3.12. | Это низкоуровневый regex engine, не tokenizer или лингвистическая модель. Может дать Unicode-поведение, которого нет в `re`, но нужен только если стандартной библиотеки недостаточно для согласованной segmentation policy. GitHub license-файл указывает Apache-2.0 additions плюс исходную CNRI Python license для производных частей; PyPI не заполняет поле license. | **Отложить.** Сравнить с `re`/`unicodedata` на наших Unicode-тестах; добавить только если проект реально использует Unicode property/word-boundary возможности. |
| **PyICU 2.17** | Python C++ binding к ICU; ICU предоставляет locale-aware boundary analysis (слова/предложения) и Unicode/CLDR locale data. Может быть кандидатом для segmentation без отдельного словаря на каждый язык. PyPI сообщает MIT для PyICU. | На PyPI 2.17 опубликован только source archive, не wheel; сборка требует совместимых C++ toolchain и системных ICU headers/libraries. Это добавляет OS/container dependency и усложняет Windows developer setup. PyICU-specific BreakIterator call shape в данном обзоре отдельно не проверен; проверены wrapper docs и официальная документация ICU boundary analysis. | **Отложить как потенциальный tokenizer.** Проверить binding API и сборку в целевом Podman image, только если стандартная библиотека и более лёгкие варианты не покрывают нужные scripts. |
| **Simplemma 2.0.0** | Pure Python, без обязательных runtime dependencies и без скачивания моделей; заявляет tokenizer, sentence splitter, dictionary-based lemmatizer и небольшой dictionary-based language detector. README показывает `simple_tokenizer`, `lemmatize`, `text_lemmatizer`, chaining language tags и `low_memory` режим. 19 MB package; README указывает примерно 175 MB RAM, около 50 MB при low-memory. MIT license; Python `>=3.10`. | Поддерживает только ограниченный язык-набор: PyPI summary говорит 54 языка, текущий GitHub README — 55; точный список/покрытие надо проверить на фиксированной версии. README указывает accuracy 0.91–0.97 на 39 языках и 0.85–0.90 на морфологически богатых языках; это авторские тесты, не гарантия для наших страниц. Не универсальный lemmatizer; `greedy` режим может приблизиться к stemming. Optional `marisa-trie` extra уменьшает RAM, но добавляет native dependency. | **Кандидат для условной lemmatization, не универсальная основа.** Хороший baseline для языков, покрытых конкретной версией; для остальных сохранить исходные формы и статус unsupported. Перед использованием проверить язык страницы и качество на локальных fixtures. |
| **Sentencex 1.0.38** | Rust-based sentence segmenter; Python API `segment(language_code, text)` и `get_sentence_boundaries(language_code, text)`. Документирует fallback chains примерно для 244 language codes, без silent fallback на English; non-destructive segmentation сохраняет punctuation/whitespace. PyPI предоставляет prebuilt platform wheels; Python `>=3.10`. MIT license. | Это sentence boundary detection, не word tokenizer и не lemmatizer. Fallback использует ближайший реализованный язык; для неподдерживаемой пары нельзя трактовать результат как точную обработку языка страницы без сохранения fallback/method status. README говорит, что при споре библиотека предпочитает не split, чем ошибочно разделить; часть подробных heuristics language-specific. Benchmark на английском GRS — авторский. | **Отложить для sentence metrics.** Может дать дешёвую sentence segmentation, но не закрывает tokenization/lemmatization и требует явно сохранять fallback status. |
| **stopwordsiso 0.7.1** | Локальный JSON-набор stopword lists под ISO 639-1; Python API `langs()`, `has_lang(code)`, `stopwords(code)`. Проверенный upstream JSON содержит 58 языковых списков (~207 KB); нет runtime dependencies. MIT license в upstream data repository; Python `>=3.10`. | Списки — данные, не алгоритм tokenization/lemmatization; применимость зависит от языка, регистра и предварительной нормализации токенов. Для неизвестного кода API возвращает пустой set, поэтому нужно отдельно проверять `has_lang`, иначе неподдерживаемый язык может выглядеть как «нет stopwords». Stopword removal меняет статистику и может удалить значимые тематические слова. | **Отложить, не включать по умолчанию.** Можно рассматривать как явно опциональный corpus filter при наличии supported language; всегда сохранять raw-form статистику и фиксировать, применялся ли список. |

### Источники Task 2 (официальные/первичные)

- ftfy README и документация по repair/encoding heuristics: https://github.com/rspeer/python-ftfy и https://ftfy.readthedocs.io/en/latest/
- regex README (Unicode, `WORD` boundaries, full case-folding): https://github.com/mrabarnett/mrab-regex/blob/hg/README.rst
- regex license: https://github.com/mrabarnett/mrab-regex/blob/hg/LICENSE.txt
- PyICU project/README and install requirements: https://gitlab.pyicu.org/main/pyicu and https://pypi.org/project/PyICU/
- ICU boundary analysis: https://unicode-org.github.io/icu/userguide/boundaryanalysis/
- Simplemma README/API/language table: https://github.com/adbar/simplemma and https://adbar.github.io/simplemma/
- Sentencex README, API, language fallback and benchmark: https://github.com/wikimedia/sentencex
- Sentencex package metadata: https://pypi.org/project/sentencex/
- stopwordsiso Python API: https://github.com/bact/stopwords-iso
- stopword data, language files and license: https://github.com/stopwords-iso/stopwords-iso

### Вывод Task 2

Ни один кандидат из этой группы не даёт одновременно универсальные language detection, tokenization и lemmatization. Simplemma покрывает часть языков как dependency-free baseline; PyICU может дать более общий locale-aware segmentation, но требует native ICU; Sentencex покрывает sentence splitting, а не слова. Stopword lists остаются опциональными данными. Все выводы предварительные; dependency decision не утверждён, ничего не установлено.

## Task 3 — HTML structure and extraction

| Кандидат | Документированные возможности и fit | Ограничения, runtime, лицензия | Рекомендация |
|---|---|---|---|
| **Selectolax 1.0.2** | Быстрый HTML5 parser с CSS selectors на Cython/Lexbor; API `LexborHTMLParser(html)`, `css()`, `css_first()`, `node.text()`, атрибуты. Полезен для извлечения наблюдений и CSS-based fixtures. Python `>=3.9,<3.16`; есть PyPI wheels, а Cython extra документирован как помощь при сборке, если wheel недоступен. MIT license. | Это parser/tree API, не structured-data extractor и не main-content classifier. C-backed parsing может нормализовать/восстанавливать malformed markup; требуется сравнить поведение со стабильным контрактом, который сохраняет сырые атрибуты и observed order. Добавляет бинарную зависимость. | **Отложить.** Хороший кандидат, если стандартный `html.parser` не справится с реальными malformed pages или измерение покажет существенный bottleneck; сейчас текущий модуль работает без него. |
| **Extruct 0.18.0** | `extruct.extract(htmlstring, base_url=...)` извлекает JSON-LD, Microdata, Microformats, Open Graph, экспериментальный RDFa и Dublin Core. Может расширить покрытие структурированных данных без самостоятельной реализации каждого формата. Python `>=3.8`; BSD-3-Clause license. | Runtime-цепочка включает `lxml`, `rdflib`, `pyrdfa3`, `mf2py`, `w3lib`, `html-text`, `jstyleson`; API нормализует результаты в mappings и может не сохранять все исходные атрибуты/порядок, нужные текущей observation-схеме. README examples используют `requests` для получения страницы, но extractor принимает уже готовую HTML-строку; использовать его не означает разрешать сетевые запросы. | **Отложить.** Рассматривать только если fixture/corpus выявит пробелы в текущем JSON-LD/Microdata/RDFa extraction; предварительно проверить сохранение order/raw evidence. |
| **Trafilatura 2.4.0** | Main-text/boilerplate extraction, metadata (title/author/date/site/language), paragraphs, headings, lists, quotes, code, optional links/images/tables; умеет работать с предварительно скачанным HTML/parsed tree, а `extract(html)` не требует `fetch_url()`. Python `>=3.10`; Apache-2.0. | Основная цель — отобрать основной текст и убрать повторяющиеся части страницы, что может исключить header/footer/navigation evidence, нужное для анализа структуры конкурента. Базовые зависимости включают `lxml`, `courlan`, `htmldate` и HTTP-related libraries; extras добавляют больше packages. Crawling/network API есть отдельно и не должен вызываться на Analyze input. | **Отложить как опциональный main-text extractor.** Не использовать как единственный source of truth для полной структуры или текстовых метрик; оценить на fixtures, если будет нужна отдельная модель «основной текст» наряду с полными observations. |
| **tldextract 5.4.0** | Разбирает hostname на subdomain/domain/public suffix по Public Suffix List, включая многосоставные suffixes и optional private domains. Python `>=3.10`; API `tldextract.extract()`/`TLDExtract`; BSD-3-Clause. | По умолчанию способен скачивать PSL при первом вызове и кэшировать его. Официальный README документирует полностью офлайн-режим `TLDExtract(suffix_list_urls=())`, использующий bundled snapshot. Добавляет `requests`, `requests-file`, `filelock`, `idna`; PSL version can become stale. Не разбирает HTML и не извлекает страницу. | **Отклонить для текущего V1 scope.** Доменное группирование не входит в текущие модульные контракты; если понадобится, настроить offline snapshot explicitly и не допускать default network fetch. |

### Источники Task 3 (официальные/первичные)

- Selectolax README/API: https://github.com/rushter/selectolax
- Selectolax Lexbor documentation: https://selectolax.readthedocs.io/en/latest/lexbor.html
- Selectolax license: https://github.com/rushter/selectolax/blob/master/LICENSE
- Extruct README/API and supported formats: https://github.com/scrapinghub/extruct
- Extruct license: https://github.com/scrapinghub/extruct/blob/master/LICENSE
- Trafilatura README, offline input, extraction features and evaluation: https://github.com/adbar/trafilatura
- Trafilatura documentation: https://trafilatura.readthedocs.io/en/latest/
- Trafilatura license: https://github.com/adbar/trafilatura/blob/master/LICENSE
- tldextract README, PSL caching and offline configuration: https://github.com/john-kurkowski/tldextract
- tldextract package metadata: https://pypi.org/project/tldextract/
- tldextract license: https://github.com/john-kurkowski/tldextract/blob/master/LICENSE

### Вывод Task 3

Для текущего approved `analyze-structure` output standard-library parser уже покрывает contract без внешней зависимости. Extruct может быть полезен при подтверждённых structured-data gaps, Trafilatura — только для отдельного main-text view, Selectolax — если parser performance/HTML repair станет измеренной проблемой. `tldextract` не требуется текущему scope. Ни одна зависимость не выбрана или установлена.

## Task 4 — Lexical, keyword, relevance

| Кандидат | Документированные возможности и fit | Ограничения, runtime, лицензия | Рекомендация |
|---|---|---|---|
| **scikit-learn 1.10.0** | `CountVectorizer`/`TfidfVectorizer` превращают документы в sparse count/TF-IDF matrices; настраиваются `ngram_range`, `tokenizer`, `analyzer`, vocabulary и stopwords. Python `>=3.12`; BSD-3-Clause. Подходит для стандартного TF/DF/IDF/TF-IDF и матричных вычислений. | Не включает BM25 и не предоставляет универсальную multilingual tokenizer/lemmatizer. Default word token pattern/lowercasing — общий regex-based baseline, не языковая морфология. Runtime зависимости включают NumPy, SciPy, joblib, narwhals и threadpoolctl; существенно больше стандартных `Counter`/простых corpus loops для небольшого текущего корпуса. | **Отложить.** Оценить для `analyze-corpus`, если измерения или размер корпуса оправдают vectorizer/matrix stack; для небольших корпусов можно начать с прозрачных стандартно-библиотечных счётчиков. |
| **BM25S 0.3.17** | Реализует BM25 retrieval над токенизированным корпусом: `bm25s.tokenize()`, `BM25.index()`, `retrieve()` возвращает document IDs и scores. Baseline использует NumPy; PyStemmer и Numba доступны как extras. MIT license; Python `>=3.8`. | Это retrieval/ranking score внутри нашего corpus, не оценка алгоритма Google и не доказательство причин SERP-позиций. Tokenization/stopwords/stemming требуют отдельной и явной политики; пример использует English stopwords/stemmer и не обещает универсальную multilingual morphology. Sparse scoring хранит corpus token statistics/index; возможно избыточно для нескольких десятков страниц. | **Отложить до `analyze-corpus`.** Если включать, именовать как внутреннюю BM25-метрику, фиксировать tokenizer/stopwords и никогда не выдавать её за Google ranking signal. |
| **YAKE 0.7.3** | Unsupervised, single-document keyphrase extraction; проект заявляет language/domain independence и отсутствие training corpus/dictionaries. API `KeywordExtractor(lan=..., n=..., dedupLim=..., top=...).extract_keywords(text)` возвращает phrase candidates со score; README говорит, что меньший score означает более высокий internal ranking. Python `>=3.10`. | Не является частотным/корпусным измерением и не возвращает подтверждённые SEO-ключи: это heuristic candidates. Runtime включает Click, jellyfish, NetworkX, NumPy, segtok, tabulate; license LGPLv3. Для языка и n-gram policy всё равно нужна явная конфигурация/проверка. | **Отложить как опциональный candidate generator.** Использовать только если product spec хочет эвристический phrase list; сохранять имя метода/score как кандидат, не как оценку качества или подтверждённый интент. |
| **pyahocorasick 2.3.1** | C implementation of Aho–Corasick; собирает множество exact strings в trie/automaton и находит все совпадения за один проход по тексту. Python `>=3.10`, wheels/поддержка Linux, macOS, Windows; BSD-3-Clause плюс отдельно отмеченные public-domain utilities. | Низкоуровневый exact multi-pattern search; не токенизирует, не нормализует языки, не лемматизирует и не оценивает ключевые слова. Нужен C extension. В нашем текущем масштабе прямое casefold+substring matching проще и читаемее; документация показывает преимущества прежде всего для больших reusable dictionaries/потоков. | **Отклонить для текущего V1.** Пересмотреть только при измеренном bottleneck или очень большом pattern set; сейчас стандартный поиск покрывает контракт. |

### Источники Task 4 (официальные/первичные)

- scikit-learn `TfidfVectorizer` API: https://scikit-learn.org/stable/modules/generated/sklearn.feature_extraction.text.TfidfVectorizer.html
- scikit-learn text feature extraction guide: https://scikit-learn.org/stable/modules/feature_extraction.html#text-feature-extraction
- scikit-learn license: https://github.com/scikit-learn/scikit-learn/blob/main/COPYING
- BM25S README/API and installation extras: https://github.com/xhluca/bm25s
- BM25S license: https://github.com/xhluca/bm25s/blob/main/LICENSE
- YAKE README/API and method description: https://github.com/INESCTEC/yake
- YAKE documentation: https://inesctec.github.io/yake/docs/--home
- YAKE package metadata/license: https://pypi.org/project/yake/
- pyahocorasick README/API and license: https://github.com/WojciechMula/pyahocorasick
- pyahocorasick API reference: https://pyahocorasick.readthedocs.io/

### Вывод Task 4

Ни один candidate не нужен для уже работающего exact surface query-match slice. `scikit-learn` и BM25S относятся скорее к future corpus statistics/retrieval, YAKE выдаёт heuristic phrase candidates, а pyahocorasick оптимизирует многошаблонный поиск при заметном масштабе. Любые TF-IDF/BM25/YAKE scores останутся внутренними описательными метриками, не сигналами Google. Ничего не установлено.

## Task 5 — Corpus and statistical analysis

| Кандидат | Документированные возможности и fit | Ограничения, runtime, лицензия | Рекомендация |
|---|---|---|---|
| **NLTK 3.10.4** | Pure-Python toolkit с `FreqDist`, `ngrams`, `BigramCollocationFinder`/`TrigramCollocationFinder`, association measures, concordance (`ConcordanceIndex`/`Text.concordance`) и token-level text APIs. Core dependencies легкие (defusedxml, click, joblib, regex, tqdm); Apache-2.0; Python `>=3.10`. Хорошо подходит как набор исследовательских building blocks, а не как единый pipeline. | Корпуса, trained tokenizers/taggers и stopword data устанавливаются отдельно; некоторые стандартные tokenizer flows требуют скачанных NLTK data packages. Для полностью offline container эти данные надо явно перечислить и заранее локально разместить. Поддержка языков зависит от выбранного corpus/model/tokenizer; NLTK сам по себе не означает универсальную multilingual обработку. | **Отложить.** Полезен для отдельных документированных методов, если стандартного кода недостаточно; не устанавливать corpora/models автоматически и не использовать неподходящие English-only resources для других языков. |
| **NumPy 2.5.5** | N-dimensional arrays и векторные numerical operations; базовая инфраструктура для научных Python-пакетов. Официальный user guide/API; Python `>=3.12`; BSD-3-Clause ecosystem license. | Не предоставляет текстовую tokenization/corpus logic. Компилируемая numerical dependency с platform wheels/BLAS ecosystem; оправдана, если нужны массивы/векторизация или уже обязательна выбранной библиотеке. | **Не добавлять самостоятельно.** Оставить как transitive/base dependency только если выбранный модуль реально требует численные массивы; для текущих небольших корпусов использовать Python counters/records. |
| **SciPy 1.18.1** | Sparse arrays/matrices, scientific statistics and numerical routines; Python `>=3.12`; SciPy BSD license with bundled/native runtime license notices. Подходит для больших sparse document-term matrices и численной статистики. | Зависит от NumPy `>=2.0`; native compiled stack и бинарные/runtime components. Не реализует tokenizer, lemmatizer, corpus provenance или текстовую интерпретацию. Для малого набора страниц sparse/numerical stack добавляет setup/runtime complexity без измеренной нужды. | **Отложить.** Подключать только при объёме или требуемом статистическом алгоритме, который неразумно делать простыми счётчиками; проверять wheel/runtime licenses. |
| **Kitconc 4.1.1** | PyPI release description заявляет wordlists, keywords (log-likelihood, chi-square, TF-IDF), concordance, collocates, n-grams, dispersion plots и Excel output; corpus tokenization/tagging описаны как встроенные dependency-free components. Package license в release metadata — MIT; Python `>=3.10`. | Базовая установка включает NumPy, pandas, matplotlib, XlsxWriter, ttkbootstrap/GUI, Pillow, requests, chardet, pypdf, cryptography и MCP; `full` extra добавляет PyTorch, Transformers, sentence-transformers, sqlite-vec и web server stack, что выходит за ограничения проекта. PyPI docs URL сейчас возвращает 404; metadata release 4.1.1, а embedded description называет Kitconc 4.0.2, то есть документация/версия расходятся. Чёткая language coverage matrix не обнаружена в доступном официальном release description. | **Отклонить для текущего V1.** Функционально широк, но тяжёлый GUI/MCP-oriented package, часть optional stack содержит запрещённые embeddings/vector storage, а multilingual support/versioned API недостаточно подтверждены. |
| **tmtoolkit 0.12.0** | Documented Corpus/BoW APIs include token/term/doc frequencies, IDF/TF-IDF, n-grams, collocations, token co-occurrence, PMI/NPMI/PPMI and KWIC. Apache-2.0. Сильное функциональное покрытие на одном corpus API. | Базовая установка тянет NumPy `<2`, SciPy, pandas, matplotlib, Excel support и прочие dependencies; extras добавляют spaCy, NLTK, PyICU, scikit-learn и topic-modeling stack. Документация говорит, что text-mining foundation built around spaCy; языковая обработка зависит от моделей/данных spaCy. Package metadata допускает Python `>=3.8`, но README сообщает тестирование только до Python 3.11; совместимость текущего Python 3.12 и совместимость со свежими NumPy/SciPy версиями нужно проверить. | **Отложить.** Может послужить функциональным reference для corpus APIs, но слишком широк и тяжёл для текущего малого корпуса; сначала подтвердить Python 3.12 и dependency constraints на целевом Podman image. |

### Источники Task 5 (официальные/первичные)

- NLTK collocation API: https://www.nltk.org/api/nltk.collocations.html
- NLTK text/concordance API: https://www.nltk.org/api/nltk.text.html
- NLTK data downloads and offline installation: https://www.nltk.org/data.html
- NLTK package metadata: https://pypi.org/project/nltk/
- NumPy user guide: https://numpy.org/doc/stable/user/index.html
- NumPy project license: https://github.com/numpy/numpy/blob/main/LICENSE.txt
- SciPy sparse API and user guide: https://docs.scipy.org/doc/scipy/reference/sparse.html
- SciPy project/license/build information: https://github.com/scipy/scipy
- Kitconc package feature/dependency metadata and release description: https://pypi.org/project/kitconc/
- Kitconc documentation URL listed by release: https://ilexis.net.br/kitconc (returned HTTP 404 during this review)
- tmtoolkit API (BoW, corpus, PMI, KWIC and collocations): https://tmtoolkit.readthedocs.io/en/latest/api.html
- tmtoolkit package metadata/dependencies: https://pypi.org/project/tmtoolkit/

### Вывод Task 5

Для текущего числа страниц NLTK APIs либо стандартные счётчики покрывают основные descriptive statistics без большого framework. tmtoolkit покрывает почти все desired corpus methods, но его dependency stack и Python/version constraints требуют отдельного fit check. Kitconc имеет широкий feature list, но не подходит текущим ограничителям по footprint/embeddings и lacks accessible version-matched docs. Ничего не выбрано или установлено.

## Task 6 — Facts, readability, lexical diversity

Версии и метаданные ниже сверены с PyPI JSON на момент этого обзора; они не являются выбором зависимостей. Проект требует Python `>=3.12`.

| Кандидат | Документированные возможности и fit | Ограничения, runtime, лицензия | Рекомендация |
|---|---|---|---|
| **Dateparser 1.5.1** | `dateparser.parse()` разбирает абсолютные и относительные даты, timestamps и даты в более чем 200 language locales; доступны настройки, calendars, timezone offsets и `search_dates()` для поиска дат в тексте. Можно передать известный язык через `languages`, пропуская autodetection. Подходит для извлечения явных дат/временных фрагментов из локальных страниц. PyPI metadata: Python `>=3.10`, включая классификатор 3.12; зависимости `python-dateutil`, `pytz`, `regex`, `tzlocal`; calendar и langdetect extras. | Относительные даты зависят от reference/current time и настроек, значит воспроизводимость требует фиксированного `RELATIVE_BASE` и сохранения контекста. В документации отдельно сказано, что `search_dates` ограничен и нуждается в улучшении; поиск коротких текстов/языков без подсказки может быть медленным и ошибочным. Дополнительные календарные системы требуют optional packages. Установленная wheel metadata для 1.5.1 указывает SPDX `BSD-3-Clause` и включает `LICENSE`; Python `>=3.10`, совместим с 3.12. Парсинг кандидата даты не подтверждает истинность или дату публикации страницы. | **Выбран для `analyze-facts`.** Использовать только для обнаружения raw span-ов с фиксированными language/reference-time settings; datetime result не сериализовать и не считать дату установленным фактом. |
| **Babel 2.19.0** | `babel.dates` форматирует/локализует `date`, `datetime`, `time` и timedeltas; `Locale` и CLDR-данные помогают отображать значения для locale. Полезен для нормализованного locale-aware представления/форматирования, не как самостоятельный извлекатель дат из prose. PyPI metadata: Python `>=3.9` (включает 3.12), runtime без обязательных third-party dependencies; Windows dev extra указывает `tzdata`. | Babel не определяет, что строка страницы является датой, и не устраняет неоднозначность day/month или отсутствующего года; форматирование может скрыть первоначальную строку и потому не заменяет хранение raw evidence. CLDR locale data — данные локализации, не language detector и не утверждение о локали сайта. PyPI license field пустой; upstream repository содержит license, проверить packaged license перед добавлением. | **Отложить.** Добавлять только если контракт экспорта требует locale-aware отображения/разбора; для внутренних ISO/date representations не нужен. Сохранять raw value и выбранную locale. |
| **Pint 0.26.2** | `UnitRegistry` и quantities дают парсинг/арифметику/конверсию физических единиц и размерностей; актуальная PyPI metadata требует Python `>=3.12`. Базовые runtime-зависимости: `flexcache`, `flexparser`, `platformdirs`, `typing-extensions`; NumPy/SciPy и Babel только в соответствующих extras. | Это библиотека размерностей и конверсии, а не распознавания единиц в произвольном тексте. Автоматически конвертировать найденную строку небезопасно без entity/type/context disambiguation; неоднозначные обозначения и локальные форматы требуют явных правил. PyPI license field пустой, upstream license доступен в репозитории. Для текущих SEO-фактов общего назначения не подтверждён workload, оправдывающий unit registry и новые зависимости. | **Отложить.** Пересмотреть только если спецификация явно потребует нормализацию физических величин; хранить исходное значение и единицу рядом с нормализованной величиной. |
| **Textstat 0.7.13** | Предоставляет readability/grade formulas (`flesch_reading_ease`, `flesch_kincaid_grade`, Gunning Fog и др.) и функции подсчёта текстовых характеристик. `set_lang()` влияет на syllable calculation и выбор вариантов формул. PyPI metadata: MIT, Python `>=3.6`; зависимости `pyphen`, `nltk`, `setuptools`. | Upstream README говорит, что по умолчанию формулы рассчитаны на английский; таблица конкретных вариантов ограничена: Flesch Reading Ease — en/de/es/fr/it/nl/ru; Gunning Fog — en/pl; несколько Spanish-specific formulas. Нельзя переносить English formula на неподдержанные языки и называть score сопоставимым. Syllable heuristics и формулы являются приближениями; результат чувствителен к очистке текста, сегментации и языку. Пакетный набор зависимостей больше простой локальной метрики. | **Отклонить как общий multilingual V1 readability metric.** Возможен позднее только как явно маркированный метод на поддержанных языках/formulas и после проверки корпуса; иначе сообщать unsupported, а не фиктивный score. |
| **LexicalRichness 0.5.1** | Предоставляет TTR, root/corrected TTR, MSTTR, MATTR, MTLD и HD-D; принимает собственный tokenizer/preprocessor либо уже токенизированный список, что позволяет отделить метрику от tokenizer policy. Upstream README документирует API и формулы. PyPI: MIT; релиз старый, классификаторы Python указаны лишь до 3.10, `requires_python` отсутствует; PyPI metadata не декларирует runtime dependencies. | TTR и многие меры зависят от длины текста, а MATTR/MSTTR — от выбранного окна; сравнение требует одинакового preprocessing, token definition и параметров. Метрики lexical diversity не доказывают качество, уникальность смысла или SEO-полезность. README описывает минимальную preprocessing/tokenization, но для multilingual корпуса следует передавать токены из принятого language-aware пайплайна. Совместимость с Python 3.12 не подтверждена metadata — проверить тестом до любого выбора. | **Кандидат для `analyze-language`/`analyze-corpus`, не выбран.** Рассматривать после фиксации tokenizer и политики сопоставления длин; документировать формулу и параметры рядом с raw counts. |

### Источники Task 6 (официальные/первичные)

- Dateparser README/API, supported locales, settings, search limitations: https://github.com/scrapinghub/dateparser/blob/master/README.rst и https://dateparser.readthedocs.io/en/latest/supported_locales.html
- Dateparser package metadata/dependencies/license files: https://pypi.org/project/dateparser/ и https://github.com/scrapinghub/dateparser
- Babel date/time API and CLDR formatting: https://babel.pocoo.org/en/latest/dates.html
- Babel package metadata and source/license: https://pypi.org/project/Babel/ и https://github.com/python-babel/babel
- Pint quantities and unit conversion API: https://pint.readthedocs.io/en/stable/ и https://github.com/hgrecco/pint
- Pint package metadata/dependencies: https://pypi.org/project/Pint/
- Textstat language support, formula list and API: https://github.com/textstat/textstat/blob/master/README.md
- Textstat package metadata/dependencies/license: https://pypi.org/project/textstat/
- LexicalRichness measures, formulas, custom tokenizer API and license: https://github.com/LSYS/LexicalRichness/blob/master/README.rst
- LexicalRichness package metadata: https://pypi.org/project/lexicalrichness/

### Вывод Task 6

Dateparser используется для locale-aware поиска raw date spans с фиксированным `RELATIVE_BASE`; разобранные значения отбрасываются. Babel решает локализацию представления, Pint не нужен без unit-normalization scope. Textstat не используется как универсальная multilingual readability метрика. LexicalRichness не требуется при уже доступных токенах/леммах.

## Task 7 — Similarity, sketches, graphs, aggregation, validation, serialization

Версии и метаданные сверены с PyPI JSON на момент обзора. Совместимость оценивается относительно Python `>=3.12`; это fit review, не dependency approval.

| Кандидат | Документированные возможности и fit | Ограничения, runtime, лицензия | Рекомендация |
|---|---|---|---|
| **RapidFuzz 3.14.7** | String similarity/edit distances (Levenshtein, Jaro-Winkler и др.), `fuzz`-scorers и batch-like `process.extract()`/`extractOne()` для сравнения строк/списков кандидатов. Полезен для явного near-duplicate matching заголовков/фактов и fuzzy entity candidate matching; Python `>=3.11`, wheels/native implementation; MIT. | Similarity score — эвристика, не семантическая эквивалентность; token-based scorers меняют предположения о порядке/нормализации. Не нужен для exact matching и небольших списков, где простое Python-сравнение понятнее; необходимо зафиксировать порог и проверить false positives на данных проекта. | **Отложить до `analyze-corpus`/фактов.** Кандидат только для измеренного fuzzy deduplication; хранить score, scorer, нормализацию и threshold, не называть его semantic match. |
| **Datasketch 2.0.0** | MinHash оценивает Jaccard similarity множеств/шинглов; MinHash LSH помогает находить вероятные похожие элементы-кандидаты, Weighted MinHash — weighted Jaccard; также доступны HyperLogLog и другие sketches. Python `>=3.9`; MIT; base dependencies NumPy и SciPy. | Вероятностный sketch даёт приближение/кандидатный отбор, возможны false positives/negatives и параметры влияют на recall; не заменяет точную проверку пар. Версия 2.0 меняет default MinHash permutation scheme: документы предупреждают, что persisted sketches/indexes требуют rebuild или `scheme="legacy"` для совместимости. Для текущего корпуса малого размера добавляет numerical stack и сложность хранения без необходимости. | **Отложить.** Пересмотреть только для больших корпусов/near-duplicate candidate generation после определения точной метрики и бюджета ошибок; embeddings/vector DB не требуются и не предлагаются. |
| **NetworkX 3.7** | Python graph API (`Graph`, `DiGraph`), traversal, paths, components и graph algorithms; базовый пакет без обязательных runtime dependencies. Подходит для прозрачного построения/анализа графа co-occurrence, где узлы/рёбра описаны статистическими связями. Python metadata `>=3.12` (с исключением `3.14.1`); BSD-3-Clause. | Граф — структура представления, сама по себе не доказывает семантическое отношение. Для небольших графов можно использовать словари/множества; NetworkX становится оправдан при реальной потребности в готовых алгоритмах. Не следует трактовать совместное появление слов как семантический граф или причинность. | **Отложить до `analyze-corpus`.** Рассматривать для статистического co-occurrence graph при наличии в спецификации конкретных вопросов/алгоритмов; явно называть ребро и вес наблюдаемой статистикой. |
| **Polars 2.2.0** | Columnar DataFrame API и lazy query API (`DataFrame`, `LazyFrame`) для group-by, joins, aggregations и больших табличных наборов; Python `>=3.11`, native Rust runtime wheels. Экосистема лицензирована MIT; optional extras включают NumPy, PyArrow, pandas и коннекторы. | Табличный engine не заменяет типизированный контракт и provenance model; для небольших текущих manifest/report таблиц Python records, `csv`/`json`/`sqlite3` проще и без нового runtime. API имеет значимый scope/изучение, а дополнительные форматные/database extras резко расширяют dependency footprint. | **Отклонить для текущего V1.** Пересмотреть только при измеренном объёме табличной обработки и подтверждённой выгоде от columnar/lazy execution; сначала benchmark на representative workload. |
| **Pydantic 2.14.4** | `BaseModel`/`model_validate()` валидируют данные на границе и `model_dump()` сериализует модели; JSON Schema поддерживается. Python `>=3.10`, включая 3.12; MIT; обязательные зависимости включают `pydantic-core` Rust extension, `annotated-types`, `typing-extensions`, `typing-inspection`. | Проект уже использует immutable dataclasses и явную стандартно-библиотечную валидацию в ingest/config; Pydantic добавит новый публичный модельный/ошибочный контракт и transitive dependencies. Не следует автоматически считать coercion приемлемым: режим strictness и лишние поля нужно задавать осознанно. | **Отложить.** Подключать только если независимые внешние схемы/JSON Schema дают конкретную ценность; текущие локальные манифесты и typed records могут оставаться на существующих валидаторах. |
| **orjson 3.13.0** | Rust JSON encoder/decoder: `orjson.dumps()` возвращает UTF-8 bytes, `loads()` принимает bytes/str-like; README документирует dataclass/datetime serialization и дополнительные options. Python `>=3.10`, wheels/native Rust extension. Кодовая база включает MPL-2.0, Apache-2.0 и MIT лицензированные части; соблюдать notices по upstream. | Не drop-in эквивалент `json`: `dumps()` отдаёт `bytes`, некоторые значения/options отличаются, сериализация нестандартных объектов требует политики; GIL удерживается на время вызова. Для текущего небольшого объёма стандартный `json` проще, уже встроен и достаточен; ускорение надо замерить на реальном payload. | **Отклонить для текущего V1.** Пересмотреть только при доказанном JSON bottleneck и тестах совместимости output; сначала `time.perf_counter` benchmark, не менять формат артефактов ради заявленного throughput. |

### Источники Task 7 (официальные/первичные)

- RapidFuzz README/API, scorers and process helpers: https://github.com/rapidfuzz/RapidFuzz и https://rapidfuzz.github.io/RapidFuzz/Usage/process.html
- RapidFuzz package metadata/license: https://pypi.org/project/RapidFuzz/ и https://github.com/rapidfuzz/RapidFuzz/blob/main/LICENSE
- Datasketch README, MinHash/LSH and v2 migration note: https://github.com/ekzhu/datasketch и https://ekzhu.github.io/datasketch/
- Datasketch package metadata/dependencies/license: https://pypi.org/project/datasketch/
- NetworkX graph API and algorithms: https://networkx.org/documentation/stable/reference/index.html
- NetworkX license and package metadata: https://github.com/networkx/networkx/blob/main/LICENSE.txt и https://pypi.org/project/networkx/
- Polars Python API and lazy API: https://docs.pola.rs/api/python/stable/reference/ и https://docs.pola.rs/user-guide/lazy/
- Polars package metadata/runtime/extras: https://pypi.org/project/polars/ и https://github.com/pola-rs/polars/blob/main/LICENSE
- Pydantic models/validation/serialization: https://pydantic.dev/docs/validation/latest/concepts/models/
- Pydantic package metadata/license: https://pypi.org/project/pydantic/ и https://github.com/pydantic/pydantic/blob/main/LICENSE
- orjson serialization/deserialization, output types, GIL and license notes: https://github.com/ijl/orjson
- orjson package metadata: https://pypi.org/project/orjson/

### Вывод Task 7

На текущем масштабе стандартные структуры данных, `json` и существующие typed records остаются простейшим вариантом. RapidFuzz может быть полезен для измеренного fuzzy candidate matching; Datasketch — для крупного корпуса и приближённого поиска дубликатов; NetworkX — для явно статистического графа. Polars и orjson требуют workload benchmark до оправдания native runtime, Pydantic дублирует уже действующую локальную валидацию и dataclass-модели. Это рекомендации к рассмотрению, а не утверждение зависимостей; ничего не установлено. Embeddings и vector database не используются.

## Task 8 — Python standard-library support and workload mapping

Проверены официальные Python 3.12 docs для перечисленных API. Текущий Analyze workflow локальный и преимущественно небольшого размера; никаких изменений concurrency/storage policy этим обзором не утверждается.

| API | Подходящая роль в проекте | Fit / ограничения |
|---|---|---|
| `asyncio` | Кооперативное I/O concurrency для операций, построенных на `async` API. | Не ускоряет CPU-bound парсинг; Selenium/browser APIs и обычное чтение файлов блокирующие, поэтому оборачивание их в coroutine само по себе не делает их non-blocking. Не выбирать до конкретной async I/O потребности. |
| `concurrent.futures` | `ThreadPoolExecutor` может помочь при независимом I/O-bound work; `ProcessPoolExecutor` — CPU-bound Python work, когда стоимость запуска и сериализации задач оправдана. | Для небольших страниц overhead может превысить выигрыш. Сначала измерить последовательный baseline и representative batch; сохранять deterministic output order независимо от порядка завершения. |
| `multiprocessing` | Отдельные процессы для CPU-parallel workload с обходом GIL для Python bytecode. | Имеет startup/serialization/IPC overhead и платформенные особенности запуска; не является default для текущего набора страниц. Нужен benchmark на Windows/target runtime, если появится основание. |
| `logging` | Стандартная настраиваемая диагностика для CLI/library; уровни и handlers отделяют diagnostic records от результата анализа. | Не смешивать логи со стабильным JSON report/stdout contract; не логировать целые HTML страницы, секреты или пользовательские данные без необходимости. |
| `time.perf_counter` | Монотонный high-resolution elapsed-time measurement для локального benchmark/profiling. | Измерять одну и ту же реальную нагрузку, повторять и сравнивать end-to-end/операции; не выбирать сложную concurrency систему по теоретическим ожиданиям. |
| `hashlib` | SHA-256 и другие digest functions для stable IDs, integrity checks и input/output immutability verification. | Digest идентифицирует байтовое содержимое, не подтверждает происхождение/безопасность и не заменяет проверку разрешённых путей. Уже используется при стабильных page IDs; не требует новой зависимости. |
| `json` | Стандартная сериализация/десериализация JSON manifest/report и JSON-LD input. | Достаточен для текущего локального объёма; JSON object key ordering/encoding policy следует задавать экспортёру. Стандартный decoder превращает JSON fractional numbers в binary `float` по умолчанию — при сохранении exact decimal values можно передать `parse_float=decimal.Decimal`, но output encoder требует отдельного решения. |
| `decimal` | Exact decimal arithmetic, подходящая для денежных/десятичных величин, где binary floating-point representation нежелательна. | Не нужен для обычных строк/целочисленных счётчиков; не превращает неопределённое упоминание цены в факт. Задавать precision/rounding только при фактической потребности. |
| `sqlite3` | Локальное встроенное реляционное хранилище, SQL queries, transactions и persistence без отдельного DB server. | Может быть полезен, если нужны индексируемые/инкрементальные corpus artifacts или запросы, которые неудобны в JSON. Текущий контракт планирует отчёты под `reports/<query>/analysis/`; БД добавит schema/migration/transaction lifecycle, поэтому без таких требований преждевременна. |

### Источники Task 8 (официальная документация Python 3.12)

- asyncio — concurrency, tasks, blocking-code guidance: https://docs.python.org/3.12/library/asyncio.html
- `concurrent.futures` — thread/process executors: https://docs.python.org/3.12/library/concurrent.futures.html
- multiprocessing — processes, start methods and platform behavior: https://docs.python.org/3.12/library/multiprocessing.html
- logging — logger/handler/level configuration: https://docs.python.org/3.12/library/logging.html
- `time.perf_counter()` — elapsed-time clock: https://docs.python.org/3.12/library/time.html#time.perf_counter
- `hashlib` — digest algorithms: https://docs.python.org/3.12/library/hashlib.html
- `json` — encode/decode hooks and JSON type conversion: https://docs.python.org/3.12/library/json.html
- `decimal` — decimal arithmetic/context/rounding: https://docs.python.org/3.12/library/decimal.html
- `sqlite3` — DB-API interface, connections and transactions: https://docs.python.org/3.12/library/sqlite3.html

### Вывод Task 8

Файловое чтение и уже существующий Fetch/network/browser путь являются I/O-bound; локальный HTML parsing, tokenization, comparisons и corpus statistics преимущественно CPU-bound. Для текущего малого корпуса оставлена последовательная обработка; concurrency, sqlite3 и Decimal не добавлялись.

## Итоговый dependency decision

- **Dateparser 1.5.1** выбран для локального распознавания raw date/time spans по коду языка страницы через `search_dates()`; используется `STRICT_PARSING=True` и фиксированный `RELATIVE_BASE`. Metadata подтверждает `BSD-3-Clause`, Python `>=3.10`; нормализованные datetime results не сохраняются.
- **Lingua 2.2.0** (`lingua-language-detector`) выбран для локального page-language detection. Python API: `LanguageDetectorBuilder.from_all_languages().with_minimum_relative_distance(0.25).build()` и `detect_language_of()`. Пакет/модели поставляются вместе; runtime сети и model download нет. Язык сохраняется как `undetermined`, если detector не даёт результата и HTML не объявляет его.
- **Simplemma 2.0.0** выбран для Unicode-aware tokenization, token normalization/lemmatization, and n-grams там, где пакет содержит словарь языка; используется `simple_tokenizer()` и `lemmatize(..., low_memory=True)`. Список поддержанных лемматизаций берётся из bundled dictionary resources; неподдержанные языки сохраняют detected code, но получают `unsupported_language` operation statuses.
- Статистические corpus formulas (TF/DF/IDF, TF-IDF, BM25, PMI, log-likelihood keyness, Jaccard overlap) остаются на стандартной библиотеке.
- Пользователь прямо поручил продолжать без дополнительных согласований. Docker и container runtime не использовались.

## Iteration 2 — script-specific word segmentation adapters

PyICU был проверен через `uv pip install --dry-run --only-binary=:all: PyICU`: для текущей Windows/Python 3.12 среды wheel отсутствует; прежняя сборка из исходников также провалилась. Вместо него добавлены локальные language-specific adapters:

| Package | Version | Language | API used | License checked in installed distribution | Runtime data/network |
|---|---:|---|---|---|---|
| `jieba` | 0.42.1 | Chinese | `jieba.tokenize(..., HMM=False)` | MIT | bundled dictionary; no runtime network |
| `tinysegmenter` | 0.4 | Japanese | `TinySegmenter().tokenize()` | BSD | rule-based; no model download |
| `kiwipiepy` + `kiwipiepy-model` | 0.25.1 / 0.25.0 | Korean | `Kiwi().tokenize()` | Apache-2.0 plus bundled component notices | packaged model; lazy-loaded, no runtime network |
| `pythainlp` | 5.4.1 | Thai | `word_tokenize(..., engine="newmm")` | Apache-2.0 | bundled dictionary; no runtime network; optional ICU extras are not installed |

`uv add` resolved and built these exact versions on Windows/Python 3.12. Tests verify expected word-level segmentation for one representative fixture per language and direct canonical code-point spans. The adapters are imported lazily; segmentation metadata reports the adapter/version and marks the remaining unsupported scripts as fallback. This is not a claim of universal multilingual segmentation; segmentation quality must be validated on additional native-language corpora before making accuracy claims.

Official/primary API and license references:

- Jieba: https://github.com/fxsjy/jieba
- TinySegmenter: http://tinysegmenter.tuxfamily.org/ and https://github.com/ikegami-yukino/tiny-segmenter
- Kiwi: https://github.com/bab2min/kiwipiepy
- PyThaiNLP newmm implementation/API: https://github.com/PyThaiNLP/pythainlp/blob/dev/pythainlp/tokenize/newmm.py and https://pythainlp.org/docs/5.4/api/tokenize.html

## Iteration 2 — YAKE candidates and fuzzy overlaps

The user's iteration 2 explicitly requests statistical phrase candidates and near-duplicate evidence. The two reviewed libraries were added at pinned versions:

| Package | Version | Role | License / platform evidence | Limitations |
|---|---:|---|---|---|
| `yake` | 0.7.3 | Boundary-separated surface-token phrase candidates; score, parameters and reproducible KWIC occurrence IDs are exported. | Installed wheel metadata reports LGPLv3; dependency resolution succeeds on Windows/Python 3.12. | Only runs when YAKE's package contains a stopword file for the page language. Unsupported languages get an explicit status; no `noLang` fallback. Scores are heuristic and lower-is-better, not SEO quality. |
| `rapidfuzz` | 3.14.7 | Near-duplicate candidate scoring with `fuzz.ratio`; candidates are generated from shared character trigrams and same fragment kind. | MIT metadata; Windows wheel resolved and installed successfully. | Threshold 85, minimum normalized length 16, length ratio 0.8, and high-frequency shingle postings over 500 are excluded. Fuzzy similarity is not semantic equivalence; candidate generation can miss pairs. |

YAKE does not lemmatize or call models. Its stopword language set is checked in the installed distribution at runtime, and its parameters/status are exported. RapidFuzz rows share `statistics/overlaps.jsonl` with SHA-256 exact duplicate rows and expose `comparison_method`, candidate method, threshold, normalization, and limits. Source text is never removed. YAKE introduces its LGPLv3 distribution terms; deployments should review those terms before redistribution.

References: https://github.com/INESCTEC/yake, https://pypi.org/project/yake/, https://rapidfuzz.github.io/RapidFuzz/, https://github.com/rapidfuzz/RapidFuzz/blob/main/LICENSE
