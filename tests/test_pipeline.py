from hashlib import sha256

import pytest

from afcms.cli import main
from afcms.config import load_config
from afcms.content import discover_pages
from afcms.diagnostics import ProjectError

from conftest import put

AS_OF = "2026-12-01T05:00:00Z"


def test_markdown_vertical_slice(site):
    put(
        site,
        "content/index.md",
        "---\ntitle: Город\nstatus: published\n---\n# Сделано\n\n{{ no_jinja }}\n",
    )

    def clean_build():
        assert main(["build", "--root", str(site), "--as-of", AS_OF]) == 0
        path = site / ".build/site"
        return path, {
            file.relative_to(path).as_posix(): sha256(file.read_bytes()).hexdigest()
            for file in path.rglob("*")
            if file.is_file()
        }

    output, first = clean_build()
    html = (output / "index.html").read_text(encoding="utf-8")
    assert (
        "<title>Город</title>" in html
        and "<h1>Сделано</h1>" in html
        and "{{ no_jinja }}" in html
    )
    output.rename(site / "first-build")
    assert clean_build()[1] == first


@pytest.mark.parametrize(
    "metadata,code",
    [
        ("title: Первый\ntitle: Второй", "E103"),
        ("title: Первый\nunknown: true", "E104"),
        ("title: Первый\npublish_at: 2026-12-01T05:00:00", "E104"),
        ("title: Первый\nroute: /a/../b/", "E202"),
    ],
)
def test_invalid_front_matter(site, metadata, code):
    put(site, "content/index.md", f"---\n{metadata}\n---\n")
    with pytest.raises(ProjectError) as failure:
        discover_pages(site, load_config(site))
    assert failure.value.diagnostic.code == code


def test_jinja_formats_and_layout_inheritance(site):
    put(
        site,
        "design/layouts/base.html.j2",
        '<!doctype html><html lang="ru"><head><title>{{ page.title }}</title></head>'
        '<body>{% include "partials/header.html.j2" %}{% block content %}{% endblock %}</body></html>',
    )
    put(site, "design/partials/header.html.j2", "<header>Город</header>")
    put(
        site,
        "design/macros/text.md.j2",
        "{% macro strong(value) %}**{{ value | md_escape }}**{% endmacro %}",
    )
    put(
        site,
        "content/hybrid.md.j2",
        "---\ntitle: Город\nstatus: published\n---\n"
        '{% import "macros/text.md.j2" as text %}{{ text.strong("<em>[Текст]</em>") }}\n\n<b>сырой</b>',
    )
    put(
        site,
        "content/special.html.j2",
        '---\ntitle: "<город>"\nstatus: published\n---\n'
        '{% extends "layouts/base.html.j2" %}{% block content %}<p>{{ page.title }}</p>{% endblock %}',
    )
    assert main(["build", "--root", str(site), "--as-of", AS_OF]) == 0
    output = site / ".build/site"
    hybrid = (output / "hybrid/index.html").read_text(encoding="utf-8")
    special = (output / "special/index.html").read_text(encoding="utf-8")
    assert "<strong>&lt;em&gt;[Текст]&lt;/em&gt;</strong>" in hybrid
    assert "&lt;b&gt;сырой&lt;/b&gt;" in hybrid
    assert "<header>Город</header><p>&lt;город&gt;</p>" in special


def test_undefined_points_to_template_source(site, capsys):
    source = put(site, "design/partials/broken.html.j2", "{{ unknown }}\n")
    put(
        site,
        "content/index.html.j2",
        "---\ntitle: Город\nstatus: published\n---\n"
        '{% include "partials/broken.html.j2" %}\n',
    )
    assert (
        main(["build", "--root", str(site), "--as-of", AS_OF, "--format", "json"]) == 1
    )
    import json

    diagnostic = json.loads(capsys.readouterr().out)["diagnostics"][0]
    assert diagnostic["code"] == "E301"
    assert diagnostic["file"] == str(source)
    assert diagnostic["line"] == 1
