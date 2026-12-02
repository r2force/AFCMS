---
name: content-modeling
description: Проектировать данные, наборы материалов и навигацию сайта.
---

Начни с `afcms context --task content-modeling`. Получи контракты через
`afcms schema front_matter`, `afcms schema collection` и `afcms schema navigation`.
В дополнительных полях материалов используй `metadata`.

Выполни `afcms list collections`, затем `afcms inspect collection ИМЯ --as-of СРЕЗ`.
Состав меню на том же срезе покажет `afcms inspect navigation --as-of СРЕЗ`.
Перед сборкой проверь исходники через `afcms validate`.
