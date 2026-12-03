# Работа с сайтом AFCMS

Начни с `site.yml`. Материалы лежат в `content/`, данные в `data/`, шаблоны в `design/`, компоненты в `components/`. URL сайта задаётся в `site.base_url`.

Описание команд, проверок и типовых сценариев работы есть в [справке AFCMS CLI](AFCMS-CLI.md).

При работе с кодом можно использовать `codebase-memory`. Для базовых задач достаточно CLI и файлов сайта. Список задач доступен через `afcms context --list-tasks`. Для ID, маршрутов, схем и примеров используй `afcms context --task content`, `afcms inspect` и `afcms index`. Для дизайна запроси `afcms context --task page-design`, для компонента `afcms context --task component:имя`.

Для обычного текста используй `.md`, для данных и компонентов в Markdown используй `.md.j2`, для особых страниц используй `.html.j2`. Закрепляй ID материалов, на которые ссылаются шаблоны. URL формируй через `url_for()` и `asset_url()`. Редактируй исходники и собирай сайт заново.

Запусти `afcms validate`, затем `afcms check` и `afcms build`. Для сравнения сборок укажи один `--as-of` с часовым поясом. При изменении дизайна открой `afcms preview` и проверь разные размеры экрана, клавиатуру и консоль браузера. Внешние URL проверяй отдельно через `afcms check --online`. В отчёте укажи команды и результаты ручной проверки. Владелец сайта настраивает DNS и Custom domain в GitHub Pages.

## Encoding policy

- All text files MUST use UTF-8.
- UTF-8 BOM is forbidden.
- Use LF line endings.
- Never guess or auto-detect encoding.
- Never use Windows-1251 or other legacy encodings.
- All generated text files MUST be UTF-8.
