from pathlib import Path

import pytest


def put(root: Path, name: str, content: str):
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8", newline="\n")
    return path


@pytest.fixture
def site(tmp_path):
    put(
        tmp_path,
        "site.yml",
        "site:\n  name: Город\n  base_url: https://example.org/project\n",
    )
    put(
        tmp_path,
        "design/layouts/article.html.j2",
        '<!doctype html><html lang="{{ site.language }}"><head><title>{{ page.title }}</title>'
        "</head><body><main><h1>{{ page.title }}</h1>{{ content }}</main></body></html>\n",
    )
    return tmp_path
