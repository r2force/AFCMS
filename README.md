# AFCMS

AFCMS собирает статические сайты из Markdown, Jinja и данных в Git.
Архитектура и контракты описаны в [плане реализации](plan/AFCMS_ARCHITECTURE_AND_IMPLEMENTATION_PLAN.md).

## Быстрый старт

Требуются Python 3.12 или новее и `uv`. Пример разворачивает редакционный сайт во временном каталоге и собирает его на фиксированный момент.

```sh
uv sync --locked --python 3.12
demo="$(mktemp -d)"
uv run --locked afcms init-site --root "$demo" --preset editorial --base-url https://example.org/demo
uv run --locked afcms check --root "$demo" --as-of 2026-12-01T05:00:00Z
uv run --locked afcms build --root "$demo" --as-of 2026-12-01T05:00:00Z
uv run --locked afcms preview --root "$demo"
```

В этом примере предпросмотр доступен по адресу `http://127.0.0.1:8000/demo/`. Для сайта с настройками чтения, озвучиванием, уведомлением о cookie и готовыми проверками используйте `--preset accessible`. Для пустого каркаса используйте `--preset minimal`.

Команды `afcms context --task content`, `afcms inspect component gallery` и `afcms index` работают из корня сайта. Установку в новых сайтах выполняет `python scripts/install_afcms.py`. Для индекса пакетов используется закреплённая версия, для Release wheel укажите `init-site --wheel-url URL --wheel-sha256 ХЕШ`. Параметр `--wheel-path ПУТЬ --wheel-sha256 ХЕШ` помещает wheel в генерируемый `vendor/` для чистого checkout. Workflow демо в этом репозитории устанавливает Core из текущего checkout. Назначение команд, параметры, проверки, JSON и пошаговые сценарии работы описаны в [справке CLI](src/afcms/presets/common/AFCMS-CLI.md).

Демо публикуется через GitHub Actions. В форке для автоматической публикации выберите GitHub Actions в Settings → Pages. Пока этот источник не выбран, сборка по push или ручному запуску доступна как артефакт `demo-site`. [Открыть демосайт](https://r2force.github.io/AFCMS/)

Ручной запуск workflow демонстрационного сайта с параметром `scheduled` сравнивает текущую сборку с опубликованным манифестом и публикует её при изменении файлов.

## Проверки и пакет

```sh
python3 scripts/check_repo.py
uv run --locked ruff check src tests
uv run --locked ruff format --check src tests
uv run --locked pytest -q
uv build
.venv/bin/python scripts/check_wheel.py dist/afcms-0.3.1-py3-none-any.whl
```

Для браузерной проверки демо выполните `uv run --locked --group browser playwright install chromium` и `AFCMS_BROWSER_TESTS=1 uv run --locked --group browser pytest -q -m browser`.

В CI браузерный тест также сравнивает вид главной, статьи и списка мест с PNG-эталонами для мобильного и настольного размеров. Для обновления эталонов запустите workflow «Проверка AFCMS Core» с параметром `update_visual_snapshots`, скачайте артефакт `visual-snapshots` и перенесите проверенные PNG в `tests/golden/visual/`. Эталоны создаются на Ubuntu 24.04 с закреплённым Chromium.

`uv run --locked pytest -q tests/test_pages_scheduler.py` проверяет сценарий F из плана. Тест собирает демо на фиксированных границах `publish_at` и `unpublish_at`, затем проверяет состав сайта и решение планировщика по сравнению с манифестом предыдущей публикации.

## Выпуск AFCMS

Отправьте в `origin` тег `v<версия>` на коммите с соответствующей версией в `pyproject.toml`. Workflow проверит соответствие, соберёт wheel, установит его и соберёт демо из установленного пакета. После проверки он создаст релиз с файлами `.whl` и `.whl.sha256`. [GitHub Releases](https://github.com/r2force/AFCMS/releases)
