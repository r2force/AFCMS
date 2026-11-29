# Сетка публикаций

Вставьте отдельным блоком в `.md.j2`.

```jinja
{{ component("article-grid", articles=[{"title":"Набережная","url":url_for("example-article")}]) }}
```
