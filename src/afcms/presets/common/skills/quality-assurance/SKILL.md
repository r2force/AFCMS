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
