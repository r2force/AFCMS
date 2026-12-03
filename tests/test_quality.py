from io import BytesIO

import pytest
from PIL import Image

from afcms.build import build
from afcms.cli import main
from afcms.diagnostics import ProjectError
from afcms.scheduling import parse_as_of

from conftest import put
from test_pipeline import AS_OF


@pytest.mark.parametrize("raw", [b"\xef\xbb\xbf# x\n", b"# \xff\n", b"# x\r\n"])
def test_encoding_validation(site, raw, capsys):
    source = put(site, "AGENTS.md", "")
    source.write_bytes(raw)
    assert main(["validate", "--root", str(site)]) == 1
    assert "E102" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("field", "code"), [("id: home\n", "E203"), ("route: /\n", "E204")]
)
def test_duplicates(site, field, code):
    put(
        site,
        "content/index.md",
        "---\nid: home\ntitle: Главная\nstatus: published\n---\nТекст",
    )
    put(
        site,
        "content/page.md",
        f"---\n{field}title: Страница\nstatus: published\n---\nТекст",
    )
    with pytest.raises(ProjectError) as error:
        build(site, parse_as_of(AS_OF))
    assert error.value.diagnostic.code == code


def test_output_diagnostics_and_anchors(site):
    source = put(
        site,
        "content/index.html.j2",
        """---
title: Главная
status: published
---
<!doctype html><html lang="ru"><head></head><body>
<a href="/project/#good">Рабочая ссылка</a><section id="good"></section>
<a href="/project/missing/">Нет страницы</a><a href="/project/#bad">Нет якоря</a>
<img src="/project/missing.webp">
</body></html>
""",
    )
    with pytest.raises(ProjectError) as error:
        build(site, parse_as_of(AS_OF))
    failures = [
        diagnostic
        for diagnostic in error.value.diagnostics
        if diagnostic.severity == "error"
    ]
    assert {diagnostic.code for diagnostic in failures} == {
        "E703",
        "E704",
        "E705",
        "E707",
    }
    assert all(diagnostic.file == str(source) for diagnostic in failures)
    assert not (site / ".build/site").exists()


def test_image_profiles_and_warning_levels(site):
    file = put(site, "assets/images/park.png", "")
    image = BytesIO()
    Image.new("RGB", (64, 32)).save(image, format="PNG")
    file.write_bytes(image.getvalue())
    put(
        site,
        "data/image-profiles.yml",
        "profiles:\n  cover:\n    min_width: 128\n    aspect_ratio: 2\n    formats: [png]\n    max_size: 1kb\n",
    )
    put(
        site,
        "content/index.md",
        "---\nid: home\ntitle: Главная\ndescription: Описание\nstatus: published\n"
        "image: images/park.png\nimage_alt: Парк\nimage_profile: cover\n---\nТекст",
    )
    result = build(site, parse_as_of(AS_OF), write=False)
    assert [item.code for item in result.diagnostics] == ["W708"]
    config = site / "site.yml"
    config.write_text(
        config.read_text(encoding="utf-8") + "quality:\n  levels:\n    W708: error\n",
        encoding="utf-8",
    )
    with pytest.raises(ProjectError) as failure:
        build(site, parse_as_of(AS_OF))
    assert failure.value.diagnostic.code == "W708"


def test_seo_and_domain_change(site):
    put(
        site,
        "content/index.md",
        "---\nid: home\ntitle: Главная\ndescription: Описание\n"
        "status: published\ndate: 2026-10-01\n---\nТекст",
    )
    put(
        site,
        "content/secondary.md",
        "---\nid: secondary\ntitle: Вторичная\n"
        "status: published\nvisibility: unlisted\ndate: 2026-10-01\n---\nТекст",
    )
    config = site / "site.yml"
    for domain in ("https://example.org/project", "https://another.example"):
        config.write_text(
            f"site:\n  name: Город\n  base_url: {domain}\n", encoding="utf-8"
        )
        result = build(site, parse_as_of(AS_OF))
        html = (result.output_dir / "index.html").read_text(encoding="utf-8")
        assert f'<link rel="canonical" href="{domain}/">' in html
        assert f'<meta property="og:url" content="{domain}/">' in html
        assert '<script type="application/ld+json">' in html
        for artifact in ("sitemap.xml", "rss.xml", "robots.txt"):
            text = (result.output_dir / artifact).read_text(encoding="utf-8")
            assert f"{domain}/" in text and "secondary" not in text
        secondary = (result.output_dir / "secondary/index.html").read_text(
            encoding="utf-8"
        )
        assert '<meta name="robots" content="noindex">' in secondary
        assert (result.output_dir / "404.html").is_file()


def test_seo_static_collision_keeps_output(site):
    put(
        site,
        "content/index.md",
        "---\nid: home\ntitle: Главная\nstatus: published\n---\nТекст",
    )
    result = build(site, parse_as_of(AS_OF))
    sitemap = result.output_dir / "sitemap.xml"
    previous = sitemap.read_bytes()
    put(site, "static/sitemap.xml", "<conflict/>")
    with pytest.raises(ProjectError) as failure:
        build(site, parse_as_of(AS_OF))
    diagnostic = failure.value.diagnostic
    assert diagnostic.code == "E501"
    assert (
        "static/sitemap.xml" in diagnostic.message and "site.yml" in diagnostic.message
    )
    assert sitemap.read_bytes() == previous


def test_trailing_slash_false_urls(site):
    config = site / "site.yml"
    config.write_text(
        config.read_text(encoding="utf-8") + "build:\n  trailing_slash: false\n",
        encoding="utf-8",
    )
    put(
        site,
        "content/index.md.j2",
        '---\ntitle: Дом\nstatus: published\n---\n[Раздел]({{ url_for("section") }})',
    )
    put(
        site,
        "content/section.md",
        "---\nid: section\ntitle: Раздел\nstatus: published\n---\nТекст",
    )
    result = build(site, parse_as_of(AS_OF))
    assert (result.output_dir / "section.html").is_file()
    assert 'href="/project/section.html"' in (
        result.output_dir / "index.html"
    ).read_text(encoding="utf-8")


def test_unmanaged_output_and_symlink_are_preserved(site):
    put(site, "content/index.md", "---\ntitle: Город\nstatus: published\n---\nТекст")
    keep = put(site, ".build/site/photos.txt", "сохранить")
    with pytest.raises(ProjectError) as failure:
        build(site, parse_as_of(AS_OF))
    assert failure.value.diagnostic.code == "E502"
    assert keep.read_text(encoding="utf-8") == "сохранить"
    asset = site / "assets/css"
    asset.parent.mkdir()
    asset.symlink_to(keep.parent, target_is_directory=True)
    with pytest.raises(ProjectError) as failure:
        build(site, parse_as_of(AS_OF))
    assert failure.value.diagnostic.code == "E105"


def test_online_mode_is_explicit(site, monkeypatch):
    from afcms.online import TIMEOUT_SECONDS, NetworkResult

    put(
        site,
        "content/index.md",
        "---\nid: home\ntitle: Город\nstatus: published\n---\n"
        "[Источник](https://other.example/info)",
    )
    seen = []

    def fetch(url, source, context, *, timeout):
        assert context.check_hostname
        assert timeout == TIMEOUT_SECONDS
        seen.append(url)
        return NetworkResult(
            url=url,
            final_url=url,
            method="HEAD",
            http_status=200,
            error_type=None,
            duration_ms=1,
            timeout_seconds=timeout,
            attempts=1,
            source=str(source),
            redirects=[],
        )

    monkeypatch.setattr("afcms.validation.check_url", fetch)
    assert build(site, parse_as_of(AS_OF), write=False).network_checks == []
    assert seen == []
    checked = build(site, parse_as_of(AS_OF), write=False, online=True)
    assert seen == ["https://example.org/project/", "https://other.example/info"]
    assert [result.url for result in checked.network_checks] == seen


def test_navigation_follows_publication(site):
    put(
        site,
        "data/navigation.yml",
        "- id: hidden\n  label: Секрет\n- id: future\n  label: Будущее\n",
    )
    put(
        site,
        "content/index.md.j2",
        "---\nid: home\ntitle: Главная\nstatus: published\n---\n"
        "{% for entry in navigation %}[{{ entry.label }}]({{ url_for(entry.id) }}){% endfor %}",
    )
    put(
        site,
        "content/hidden.md",
        "---\nid: hidden\ntitle: Секрет\nstatus: published\nvisibility: unlisted\n---\nТекст",
    )
    put(
        site,
        "content/future.md",
        "---\nid: future\ntitle: Будущее\nstatus: published\n"
        "publish_at: 2026-12-01T05:00:00Z\n---\nТекст",
    )
    for timestamp, visible in (("2026-12-01T04:59:59Z", False), (AS_OF, True)):
        output = build(site, parse_as_of(timestamp)).output_dir
        html = (output / "index.html").read_text(encoding="utf-8")
        assert ("Будущее" in html) is visible
        assert "Секрет" not in html


def test_invalid_template_expression_has_source_diagnostic(site):
    source = put(
        site,
        "content/index.md.j2",
        "---\nid: home\ntitle: Город\nstatus: published\n---\n{{ 1 / 0 }}",
    )
    with pytest.raises(ProjectError) as failure:
        build(site, parse_as_of(AS_OF))
    diagnostic = failure.value.diagnostic
    assert diagnostic.code == "E301"
    assert diagnostic.file == str(source) and diagnostic.line == 6
