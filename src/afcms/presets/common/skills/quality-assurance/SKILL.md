---
name: quality-assurance
description: Применяй для задачи quality-assurance на сайте AFCMS.
---

Выполни проверку исходников и собери сайт на одном UTC-срезе.

```sh
as_of=$(date -u +%FT%TZ)
afcms validate
afcms check --as-of "$as_of"
afcms build --as-of "$as_of"
```

Для отдельной сетевой проверки выполни `afcms check --online --as-of "$as_of"`.
Укажи команды, результаты и наблюдения в отчёте.

Для режима чтения и уведомления о cookie используйте готовый проект из `afcms init-site --preset accessible`. Подключение к своему layout и команды проверки описаны в AFCMS-CLI.md, раздел «Версия для слабовидящих и cookie».

Добавляйте содержательное описание к каждому изображению в материале. У декоративного изображения явно укажите role="presentation" и пустой alt. При импорте сверяйте подпись с источником. Для обычного Markdown используйте `![Берег реки](asset:images/river.svg)`.

При импорте проверьте diff команды `python scripts/clean_legacy_markup.py`. Уберите оформление старой CMS, лишние обёртки, переносы и директивы. Сохраните таблицы, якоря, текст, ссылки, изображения и примеры кода. Включите quality.legacy_markup для проверки результата Jinja.
