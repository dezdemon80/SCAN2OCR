# scan2ocr

Распознавание сканированных документов (PDF) в `.docx` — форматированный
текст без встроенных изображений. Сгенерированный файл открывается
в R7-Office и MS Word.

## Конвейер

1. `pdftoppm` (poppler-utils) растеризует каждую страницу PDF в PNG,
   по умолчанию 300 DPI.
2. Дескью — OpenCV `findContours` + `minAreaRect` исправляет перекос
   страницы.
3. RapidOCR (rapidocr 3.x, ONNX Runtime) распознаёт текст по локальным
   `.onnx`-моделям из `models/`: языконезависимый детектор PP-OCRv4 плюс
   кириллический распознаватель. Классификатор ориентации отключён
   (`Global.use_cls = False`), поэтому модель классификатора не
   поставляется.
4. `img2table.detect_tables()` с обёрткой RapidOCR находит таблицы;
   каждая ячейка вырезается и распознаётся отдельно.
5. Анализ макета — заголовки, абзацные отступы первой строки,
   выравнивание, абзацы.
6. Построитель HTML — HTML с инлайн-стилями, `rowspan`/`colspan` для
   объединённых ячеек.
7. `pandoc` конвертирует HTML в DOCX (WordprocessingML).

## Зависимости

Системные пакеты (доступны в репозиториях Astra Linux 1.7/1.8, x86-64):
`poppler-utils`, `pandoc`, `libgl1`, `libglib2.0-0`. На Astra 1.7 SE
интерпретатор `python3.11` также ставится из apt (дополнительный
репозиторий пакетов, см. «Установка на Astra»). В portable-сборке для
Windows 10 `pdftoppm` (poppler) и `pandoc` встроены в архив — системные
пакеты там не нужны (см. «Windows 10»).

Пакеты Python, закреплённые в `requirements.txt` (Python >= 3.10):

- `rapidocr>=3.10.0,<4.0` — API 3.x (`from rapidocr import RapidOCR`)
- `onnxruntime>=1.16.0`
- `img2table[rapidocr]>=1.0.11`
- `opencv-contrib-python>=4.8` — один cv2: rapidocr использует
  `cv2.ximgproc` (в headless-сборке его нет), а два провайдера cv2
  конфликтовали бы при импорте
- `numpy>=1.24`

Для разработки — `pip install -r requirements.txt` в тот интерпретатор,
которым запускается приложение (системный `python3` или собственный
venv). Установленное приложение вообще не использует pip: `.deb`
встраивает эти колёса в распакованном виде в `/usr/share/scan2ocr/vendor`,
и лаунчеры импортируют оттуда (см. «Сборка .deb» и «Установка на Astra»).

## Модели

Всё загружается из `models/` (при установке — `/usr/share/scan2ocr/models`,
переопределяется через `SCAN2OCR_MODEL_DIR`). Копия исходников работает
без установки: приложение сначала ищет каталог `models/` рядом со своими
исходниками. Сетевого доступа во время работы нет.

Поставляемые файлы:

| Файл | Что это |
| --- | --- |
| `ch_PP-OCRv4_det_infer.onnx` | детектор текста PP-OCRv4, языконезависимый (4,75 МБ), из репозитория RapidOCR на ModelScope по тегу `v3.4.0` |
| `rec_ru.onnx` | кириллический распознаватель, `inference.onnx` из репозитория Hugging Face `metrika-labs/PP-OCRv6_medium_rec_cyrillic_onnx` (59,86 МБ) |
| `rec_ru.yml` | `inference.yml` того репозитория |
| `rec_ru.txt` | его `character_dict`, экспортированный по одному ключу в строку |

Модуля `ch_ppocr_mobile_v2.0_cls_infer.onnx` нет: классификатор
ориентации отключён, поэтому модель классификатора не нужна.

Веса `.onnx` **не** хранятся в этом репозитории. Установите их командой:

```bash
python scripts/fetch-models.py
```

Скрипт скачивает перечисленные ниже источники в `models/` под теми именами,
которые ожидает приложение, и перед установкой сверяет каждый файл
с записанной SHA-256:

| Файл | Источник | SHA-256 |
| --- | --- | --- |
| `ch_PP-OCRv4_det_infer.onnx` | `https://www.modelscope.cn/models/RapidAI/RapidOCR/resolve/v3.4.0/onnx/PP-OCRv4/det/ch_PP-OCRv4_det_infer.onnx` | `d2a7720d45a54257208b1e13e36a8479894cb74155a5efe29462512d42f49da9` |
| `rec_ru.onnx` | `https://huggingface.co/metrika-labs/PP-OCRv6_medium_rec_cyrillic_onnx/resolve/4f35024ef590b24c12101abfa5184c7fbb5f7299/inference.onnx` | `997e543cc73c2f99935fce99a79a74a5165602c816e15cf2b3e923e5a3420ac0` |

Для URL детектора нужен сегмент ревизии `v3.4.0` — тот же путь без тега
отдаёт 404. URL модели распознавания зафиксирован на ревизии
`4f35024e` (v2.0 от 2026-11-01): ветка `main` перепубликована
2026-12-07 и отдаёт уже другой файл при том же размере.
Начиная с rapidocr 3.8.0 этот файл переименован в
`ch_PP-OCRv4_det_mobile.onnx` (те же байты), поэтому именно закреплённый
тег обеспечивает воспроизводимость. Флаг `--force` перезаписывает уже
существующие файлы.

`ocr_engine.py` применяет рецепт из карточки модели: холст распознавателя
устанавливается в `[3, 48, 640]`, а затем распознаватель патчится так,
чтобы холст никогда не становился уже `REC_IMG_WIDTH`, при этом каждая
рамка текста сохраняет свои пропорции. Если в установленном rapidocr нет
распознавателя `text_rec`, движок бросает `RuntimeError` на английском
с рекомендацией установить `rapidocr>=3.10.0,<4.0`.

## Переменные окружения

| Переменная | По умолчанию | Назначение |
| --- | --- | --- |
| `SCAN2OCR_ROOT` | `/usr/share/scan2ocr` | корень приложения, используется как резервный путь к каталогу моделей |
| `SCAN2OCR_MODEL_DIR` | `models/` рядом с исходниками, иначе `$SCAN2OCR_ROOT/models` | где лежат `.onnx`-файлы и файл ключей |
| `SCAN2OCR_REC_IMG_WIDTH` | `640` | ширина холста распознавания; понижайте при подстановке распознавателя, обученного на другой ширине |
| `SCAN2OCR_DPI` | `300` | разрешение растеризации по умолчанию |
| `SCAN2OCR_PANDOC` | `pandoc` | путь к исполняемому файлу pandoc |
| `SCAN2OCR_PDFTOPPM` | `pdftoppm` | путь к исполняемому файлу pdftoppm (poppler); в portable-сборке Windows по умолчанию берётся встроенный `_internal/tools/poppler/bin/pdftoppm.exe` |
| `SCAN2OCR_PYTHON` | `python3.11` | интерпретатор, используемый установленными сценариями-лаунчерами |
| `SCAN2OCR_DESKEW_MIN_DEGREES` | `0.5` | измеренный перекос меньше этого значения оставляет страницу нетронутой (без ресемплинга) |
| `SCAN2OCR_DESKEW_MAX_DEGREES` | `5` | максимальный учитываемый перекос и ограничение при коррекции |
| `SCAN2OCR_DESKEW_STEP_DEGREES` | `0.5` | шаг поиска углов-кандидатов |

## Использование

### CLI

```bash
scan2ocr scan.pdf -o result.docx
scan2ocr *.pdf -o ~/documents --dpi 300 --no-deskew --keep-temp
scan2ocr-gui   # GUI на Tkinter
```

Опции:

- `-o, --output OUTPUT` — путь к `.docx` для одного входного файла или
  каталог для нескольких
- `--dpi N` — разрешение растра (по умолчанию 300)
- `--no-deskew` — пропустить коррекцию перекоса
- `--keep-temp` — сохранять временные PNG-растры после обработки

Для каждого входного файла CLI печатает строку сводки: страницы, блоки,
таблицы, слова. Ошибки выводятся в stderr, код возврата — 1.

### GUI

Интерфейс Tkinter: список файлов, выбор каталога вывода, поле DPI,
флажок дескью, полоса прогресса и панель журнала. Обработка идёт в
рабочем потоке, поэтому окно остаётся отзывчивым.

## Сборка .deb

### Через GitHub Actions (рекомендуется)

`.github/workflows/build-deb.yml` собирает пакет при каждом пуше в `main`,
на каждом теге `v*` и по ручному запуску. Рабочий процесс скачивает модели
и колёса cp311, устанавливает стек из скачанных колёс (проверяя, что они
целы и импортируемы на Linux x86-64), запускает оба набора тестов,
собирает пакет через `scripts/build_deb_manual.py` (чистая стандартная
библиотека, инструменты dpkg не нужны) и проверяет результат через
`scripts/verify_deb.py`. Каждый запуск выгружает `scan2ocr_<version>_all.deb`
и его SHA-256 как артефакт рабочего процесса; тег `v*` дополнительно
прикрепляет их к релизу GitHub.

### Локально

Сначала скачайте веса моделей и дерево колёс — `debian/rules` уронит
сборку без них:

```bash
python3 scripts/fetch-models.py
python3 scripts/fetch-wheels.py && python3 scripts/vendor-wheels.py
python3 scripts/build_deb_manual.py               # -> scan2ocr_<version>_all.deb
python3 scripts/verify_deb.py scan2ocr_*_all.deb  # структурная проверка, без dpkg
```

Артефакт встраивает `models/` (веса `.onnx`) и `vendor/` (распакованные
колёса), поэтому пакет устанавливается и работает полностью офлайн.
При наличии инструментов dpkg то же дерево можно собрать и классическим
способом через debhelper: `debuild -b -uc -us` или `./scripts/build.sh`
(Docker). `fetch-wheels.py` скачивает колёса cp311 для Linux (целевая
платформа — python3.11 на x86-64), поэтому его можно запускать на любой
сборочной машине с сетью, а не только на целевой.

## Установка на Astra Linux SE 1.8

Astra 1.8 SE — это Debian bookworm, и её системный `python3` — 3.11,
то есть интерпретатор, под который нацелен этот стек, поэтому ничего
дополнительно включать не нужно и пакет ставится из основного
репозитория. Все зависимости Python встроены, поэтому при установке
ничего не скачивается:

```bash
sudo apt install ./scan2ocr_0.4.2_all.deb
# или
sudo dpkg -i scan2ocr_0.4.2_all.deb && sudo apt -f install
```

Для GUI (не CLI) дополнительно нужен `python3-tk` — он указан в
`Depends`, поэтому `apt install` подтягивает его автоматически
(bookworm собирает его для того же интерпретатора 3.11); при простой
установке через `dpkg -i` его нужно поставить отдельно.

На Astra 1.7 SE (Debian buster) системный `python3` — 3.7.3, на нём этот
стек не запустится; там интерпретатор даёт пакет `python3.11` из
дополнительного репозитория пакетов Astra (поток 1.7.5 поставляет
`python3.11` 3.11.2-6; в более старых потоках 1.7 то же поколение
представлено как `idle-python3.11` / `libpython3.11`). Включите этот
репозиторий по вики Astra, если он не включён; затем тот же .deb
ставится как описано выше.

Пакет устанавливает:

- `/usr/share/scan2ocr/scan2ocr/` — исходники Python и входные сценарии
- `/usr/share/scan2ocr/models/` — веса `.onnx` и ключи
- `/usr/share/scan2ocr/vendor/` — распакованные сторонние колёса (cp311)
- `/usr/bin/scan2ocr`, `/usr/bin/scan2ocr-gui` — sh-обёртки, запускающие
  `${SCAN2OCR_PYTHON:-python3.11} -E -s`
- `/usr/share/applications/scan2ocr.desktop` — пункт меню

Копия исходников тоже работает: `python3.11 -m pip install -r requirements.txt`
этим интерпретатором, либо распакуйте колёса через
`scripts/fetch-wheels.py` + `scripts/vendor-wheels.py` и положите `vendor/`
рядом с исходниками.

Если `.deb` нельзя собрать или установить на целевой машине (нет
инструментов сборки, нет поддержки `apt install ./file.deb`), установите
подготовленное дерево вручную с той же раскладкой:

```bash
sudo sh scripts/install-astra.sh   # нужны models/ и vendor/
```

Если сам `.deb` нужно получить на машине без `dpkg-buildpackage`,
используйте `python3 scripts/build_deb_manual.py` — чистая стандартная
библиотека, та же раскладка и те же метаданные, что у пакета, собранного
dpkg.

При установке собранного `.deb` используйте
`sudo apt install ./scan2ocr_0.4.2_all.deb` или
`sudo dpkg -i <точное имя файла>` — `aptitude install /path/name.deb`
печатает `Не удалось find package matching …` и перечисляет посторонние
пакеты, если путь не совпадает с существующим файлом точь-в-точь
(тогда он ищет пакет по *имени*).

## Windows 10

Portable-сборка для Windows 10 x64 не требует установки и работает полностью
офлайн: в архиве лежат и Python-окружение, и модели, и внешние инструменты
(`pdftoppm` из poppler и `pandoc`).

### Получение и запуск

1. Скачайте `scan2ocr-0.4.2-windows-x64.zip` (и рядом `.sha256`) из релизов
   GitHub и распакуйте в удобную папку.
2. GUI: запустите `scan2ocr\scan2ocr-gui.exe` — то же окно, что и
   `scan2ocr-gui` на Astra. CLI: в той же папке
   `scan2ocr.exe scan.pdf -o result.docx`.
3. Проверка архива: `certutil -hashfile scan2ocr-0.4.2-windows-x64.zip SHA256`
   должен совпасть с файлом `.sha256`.

Ничего устанавливать не нужно: всё приложение — папка `scan2ocr/` с двумя
`.exe` и каталогом `_internal/` (модели, poppler, pandoc, Python). Сетевых
запросов во время работы нет. `.exe` не подписаны сертификатом, поэтому
SmartScreen или антивирус могут показать предупреждение при первом запуске —
«Подробнее» → «Выполнить в любом случае».

### Сборка из исходников

Нужен Python 3.11 (сборка проверялась на 3.11.16); интернет нужен только на
этапе сборки:

```powershell
uv venv .venv-win --python 3.11    # либо любой Python 3.11 в venv
.venv-win\Scripts\python.exe -m pip install -r requirements.txt pyinstaller
python scripts\fetch-models.py
python scripts\fetch-win-tools.py  # poppler + pandoc, с проверкой SHA-256
.venv-win\Scripts\python.exe scripts\build_windows.py
```

Результат: `dist-win\scan2ocr\` (папка приложения) и
`release_check\scan2ocr-<версия>-windows-x64.zip` + `.sha256`. Сборка —
PyInstaller onedir по спеку `windows\scan2ocr.spec`: два `.exe`
(`scan2ocr.exe` — консольный, `scan2ocr-gui.exe` — оконный) на одном общем
`_internal/`.

## Тесты

```bash
python -m unittest discover -s tests -p 'test_units.py' -v
python -m unittest discover -s tests -p 'test_pipeline.py' -v
# или: python -m pytest tests/   # ./scripts/test.sh делает это внутри Docker
```

`tests/test_units.py` покрывает config, layout и html_builder без внешних
зависимостей; `tests/test_pipeline.py` прогоняет `convert_pdf()` с моками,
поэтому ни один набор не требует настоящих моделей, pandoc или poppler.

## Структура проекта

```
src/scan2ocr/
├── __init__.py       # версия 0.4.2
├── __main__.py       # python -m scan2ocr
├── cli.py            # CLI на argparse
├── gui.py            # GUI на Tkinter
├── launch_cli.py     # CLI-вход установленного дерева: управляет sys.path, включая vendor/
├── launch_gui.py     # GUI-вход установленного дерева
├── config.py         # пути, DPI, файлы моделей, переопределения из окружения
├── pdf_utils.py      # pdftoppm + дескью (OpenCV)
├── ocr_engine.py     # RapidOCRWrapper (rapidocr 3.x, офлайн-параметры)
├── table_extractor.py# обёртка img2table.detect_tables
├── layout.py         # заголовки, отступы, выравнивание, абзацы
├── html_builder.py   # HTML с инлайн-стилями -> pandoc
└── pipeline.py       # ScanError + конвейер convert_pdf()
.github/workflows/    # CI: сборка .deb на GitHub Actions (build-deb.yml)
windows/              # spec + entry-точки PyInstaller portable-сборки Windows
tests/                # юнит-тесты + тесты конвейера с моками
debian/               # control, rules, changelog, сценарии-лаунчеры, .desktop
scripts/              # build.sh, test.sh, verify.sh, probe_stack.sh,
                      # fetch-models.py, fetch-wheels.py, vendor-wheels.py,
                      # fetch-win-tools.py, install-astra.sh,
                      # build_deb_manual.py, verify_deb.py, build_windows.py
models/               # rec_ru.yml / rec_ru.txt; веса .onnx приходят из scripts/fetch-models.py
samples/              # настоящие сканы юридических документов, в репозитории не хранятся
docker/               # образ сборщика для .deb
```

## Ограничения

- Точный макет скана не воспроизводится: заголовки, отступы и выравнивание
  берутся из эвристик, а не из исходной вёрстки.
- Курсив не распознаётся (только полужирный — по плотности краски).
- На плотных сканах RapidOCR может склеивать слова — помогает `--dpi 300`
  или выше.
- GUI (Tkinter) требует X11/Wayland и `tkinter`, собранный для того же
  интерпретатора, что и лаунчер (`_tkinter...cpython-311`). Начиная с
  0.4.1 пакет имеет `Depends: python3-tk`, поэтому `apt install`
  обеспечивает его на Astra 1.8 SE (bookworm собирает его для системного
  3.11). На Astra 1.7 SE бустеровский `python3-tk` обслуживает системный
  Python 3.7, так что проверьте, поставляет ли дополнительный репозиторий
  tkinter для своего `python3.11`. CLI в этом не нуждается.
- Модели загружаются исключительно из `models/` /
  `/usr/share/scan2ocr/models/`; сетевых запросов нет, поэтому
  отсутствующий файл модели падает быстро с ошибкой
  `OCR models not found: ...`.