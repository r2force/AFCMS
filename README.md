# AFCMS

AFCMS 0.1 собирает статические сайты из Markdown, Jinja и данных в Git.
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

В этом примере предпросмотр доступен по адресу `http://127.0.0.1:8000/demo/`. Для пустого каркаса используйте `--preset minimal`.

Команды `afcms context --task content`, `afcms inspect component gallery` и `afcms index` работают из корня сайта. Шаблоны GitHub Actions сгенерированного сайта используют версию из `afcms-version.txt` и хешированный `requirements.lock`. Для самостоятельного репозитория опубликуйте колесо AFCMS в реестре, доступном его CI, или настройте установку из собственного хранилища артефактов. Workflow демо в этом репозитории устанавливает Core из текущего checkout.

Готовую сборку демо можно скачать как артефакт `demo-site` в GitHub Actions. Для автоматической публикации демо выберите GitHub Actions в Settings → Pages.

## Проверки и пакет

```sh
python3 scripts/check_repo.py
uv run --locked ruff check src tests
uv run --locked ruff format --check src tests
uv run --locked pytest -q
uv build
```

Для браузерной проверки демо выполните `uv run --locked --group browser playwright install chromium` и `AFCMS_BROWSER_TESTS=1 uv run --locked --group browser pytest -q -m browser`.
