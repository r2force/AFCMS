# Сайт AFCMS

`site.yml` задаёт настройки сайта. `AGENTS.md` описывает рабочий цикл и поиск контрактов.
Примеры в `content/` можно заменить материалами сайта. Описание всех команд, проверок и типовых сценариев находится в [AFCMS-CLI.md](AFCMS-CLI.md).

Используйте Python 3.12 или новее. Локальная установка, проверка PR и деплой запускают один
сценарий `scripts/install_afcms.py`. Он читает версию из `afcms-version.txt`, источник
пакета из `afcms-install.json` и хешированный список зависимостей из `requirements.lock`.

Источник `index` требует опубликованной версии в индексе pip, доступном локально и в CI.
Источник `url` использует закреплённые URL и SHA-256. Для `local` добавьте созданный
генератором wheel в `vendor/` в Git, чтобы CI получил его при checkout.
Кэш загрузок находится в `.cms/wheels/`.

```sh
python -m venv .venv
. .venv/bin/activate
python scripts/install_afcms.py
afcms check
afcms build
afcms preview
```

Для GitHub Pages откройте Settings → Pages и выберите GitHub Actions в качестве источника.
При использовании домена репозитория укажите его URL с префиксом в `site.base_url`.
Для собственного домена владелец настраивает DNS, подтверждает Custom domain и включает HTTPS в GitHub.
Запуски по расписанию проверяют актуальные границы публикаций в UTC примерно каждые 15 минут. GitHub может задержать запуск.

Preset accessible включает версию для слабовидящих и уведомление о cookie. Инструкции обновления существующего сайта, команды проверки HTML и Chromium находятся в AFCMS-CLI.md.
