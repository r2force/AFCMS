import json

import pytest

from afcms.build import build
from afcms.diagnostics import ProjectError
from afcms.scheduling import parse_as_of

from conftest import put
from test_pipeline import AS_OF


def component(site, name, dependencies=(), js=False):
    directory = f"components/{name}"
    put(
        site,
        f"{directory}/component.yml",
        f"api_version: 1\nname: {name}\ndependencies: {list(dependencies)!r}\n"
        f"assets:\n  css: [styles.css]\n  js: {'[script.js]' if js else '[]'}\n",
    )
    put(
        site,
        f"{directory}/schema.json",
        '{"type":"object","properties":{"value":{"type":"string"}},"additionalProperties":false}',
    )
    put(
        site,
        f"{directory}/template.html.j2",
        '<span>{{ props.value | default("Город") }}</span>',
    )
    put(site, f"{directory}/styles.css", f".c-{name} {{ color: #111; }}")
    if js:
        put(site, f"{directory}/script.js", "export function mount(root, props) {}")


def test_components_and_prefix(site):
    component(site, "base")
    component(site, "card", ("base",), js=True)
    component(site, "unused")
    put(site, "assets/css/main.css", ".site { color: #111; }")
    put(
        site,
        "content/index.md.j2",
        "---\nid: home\ntitle: Дом\nstatus: published\n---\n"
        '[Страница]({{ url_for("another") }})\n\n'
        '{{ component("card", value="<script>") }}\n{{ component("card") }}',
    )
    put(
        site,
        "content/another.md",
        "---\nid: another\ntitle: Страница\nstatus: published\n---\nТекст",
    )
    result = build(site, parse_as_of(AS_OF))
    html = (result.output_dir / "index.html").read_text(encoding="utf-8")
    assert 'href="/project/another/"' in html
    assert html.count('data-afcms-component="card"') == 2
    assert "&lt;script&gt;" in html and "<span><script>" not in html
    assert (
        html.count("card/styles.css")
        == html.count("base/styles.css")
        == html.count("card/script.js")
        == 1
    )
    assert "unused/" not in result.manifest_path.read_text(encoding="utf-8")
    manifest = json.loads(result.manifest_path.read_text(encoding="utf-8"))
    assert manifest["pages"]["home"]["references"] == ["another"]
    assert manifest["pages"]["home"]["components"] == ["base", "card"]
    assert manifest["pages"]["home"]["templates"] == [
        "components/card/template.html.j2",
        "design/layouts/article.html.j2",
    ]


def test_component_unknown_props(site):
    component(site, "card")
    put(
        site,
        "content/index.md.j2",
        '---\ntitle: Город\nstatus: published\n---\n{{ component("card", other=2) }}',
    )
    with pytest.raises(ProjectError) as failure:
        build(site, parse_as_of(AS_OF))
    assert failure.value.diagnostic.code == "E407"


@pytest.mark.parametrize(
    ("dependencies", "phrase"), [(("other",), "Неизвестная"), (("card",), "Цикл")]
)
def test_component_graph_errors(site, dependencies, phrase):
    component(site, "card", dependencies)
    with pytest.raises(ProjectError, match=phrase) as failure:
        build(site, parse_as_of(AS_OF))
    assert failure.value.diagnostic.code == "E405"


def test_collision_keeps_previous_output_and_success_removes_stale_files(site):
    put(site, "content/index.md", "---\ntitle: Город\nstatus: published\n---\nТекст")
    static = put(site, "static/stale.txt", "Старый файл")
    result = build(site, parse_as_of(AS_OF))
    first = result.manifest_path.read_bytes()
    static.unlink()
    conflict = put(site, "static/index.html", "Конфликт")
    with pytest.raises(ProjectError, match="static/index.html") as failure:
        build(site, parse_as_of(AS_OF))
    assert failure.value.diagnostic.code == "E501"
    assert result.manifest_path.read_bytes() == first
    assert (result.output_dir / "stale.txt").is_file()
    conflict.unlink()
    build(site, parse_as_of(AS_OF))
    assert not (result.output_dir / "stale.txt").exists()


def test_collections_publish_at_and_unpublish_at(site):
    put(site, "data/collections/places.yml", "paths: [places]\norder: title\n")
    put(
        site,
        "content/index.md.j2",
        "---\nid: home\ntitle: Дом\nstatus: published\n---\n"
        "{% for item in collections.places %}- [{{ item.title }}]({{ url_for(item.id) }})\n{% endfor %}",
    )
    put(
        site,
        "content/places/example.md",
        "---\nid: example\ntitle: Парк\nstatus: published\n"
        "publish_at: 2026-12-01T05:00:00Z\nunpublish_at: 2026-12-01T06:00:00Z\n---\nТекст",
    )
    put(
        site,
        "content/places/private.md",
        "---\nid: private\ntitle: Скрытый парк\nstatus: published\n"
        "visibility: unlisted\n---\nТекст",
    )
    for moment, published in [
        ("2026-12-01T04:59:59Z", False),
        (AS_OF, True),
        ("2026-12-01T06:00:00Z", False),
    ]:
        output = build(site, parse_as_of(moment)).output_dir
        html = (output / "index.html").read_text(encoding="utf-8")
        assert ('href="/project/places/example/"' in html) is published
        assert (output / "places/example/index.html").exists() is published
        assert "Скрытый парк" not in html
        assert (output / "places/private/index.html").exists()
