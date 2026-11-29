# Сайт AFCMS

`site.yml` задаёт настройки сайта. `AGENTS.md` описывает рабочий цикл и поиск контрактов.
Примеры в `content/` можно заменить материалами сайта.

Используйте Python 3.12 и колесо AFCMS той версии, которая указана в `afcms-version.txt`.
После публикации Core в вашем реестре пакетов в CI будет доступна установка по имени и версии.

```sh
python -m venv .venv
. .venv/bin/activate
pip install --require-hashes -r requirements.lock
pip install --no-deps "afcms==$(cat afcms-version.txt)"
afcms check
afcms build
afcms preview
```

Для GitHub Pages откройте Settings → Pages и выберите GitHub Actions в качестве источника.
При использовании домена репозитория укажите его URL с префиксом в `site.base_url`.
Для собственного домена владелец настраивает DNS, подтверждает Custom domain и включает HTTPS в GitHub.
Запуски по расписанию проверяют актуальные границы публикаций в UTC примерно каждые 15 минут. GitHub может задержать запуск.
