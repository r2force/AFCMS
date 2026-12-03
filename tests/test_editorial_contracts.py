import json
from io import BytesIO

import pytest
from PIL import Image

from afcms.build import build
from afcms.diagnostics import ProjectError
from afcms.preset import generate_site
from afcms.scheduling import parse_as_of

from conftest import put
from test_pipeline import AS_OF


@pytest.mark.parametrize("prefix", ["", "/library"])
def test_markdown_publication_enters_all_lists(tmp_path, prefix):
    generate_site(
        tmp_path,
        "accessible",
        {"name": "Город", "base_url": "https://example.org" + prefix},
        dry_run=False,
    )
    article = put(
        tmp_path,
        "content/articles/new.md",
        "---\nid: new\ntitle: Новая статья\ndescription: Новая прогулка.\nstatus: published\n"
        "date: 2026-12-03\npublish_at: 2026-12-03T08:00:00Z\nunpublish_at: 2026-12-03T09:00:00Z\n"
        "image: images/photo.png\nimage_alt: Улица\nimage_profile: article\nseo:\n  author: Автор\n"
        "  images: [images/park.svg]\n---\n![Река](asset:images/river.svg)\n\n![Парк](asset:images/park.svg)\n",
    )
    image = BytesIO()
    Image.new("RGB", (300, 300)).save(image, format="PNG")
    (tmp_path / "assets/images/photo.png").write_bytes(image.getvalue())
    for hour, present in [("07:59:59", False), ("08:00:00", True), ("09:00:00", False)]:
        result = build(tmp_path, parse_as_of(f"2026-12-03T{hour}Z"))
        for file in ["index.html", "archive/index.html", "sitemap.xml", "rss.xml"]:
            assert (
                prefix + "/articles/new/" in (result.output_dir / file).read_text()
            ) == present
        if present:
            html = (result.output_dir / "articles/new/index.html").read_text()
            assert "asset:" not in html and f'src="{prefix}/assets/' in html
            assert 'alt="Река"' in html and 'alt="Парк"' in html
            metadata = json.loads(
                html.split('<script type="application/ld+json">')[1].split("</script>")[
                    0
                ]
            )
            assert (
                metadata["headline"] == "Новая статья"
                and metadata["author"]["name"] == "Автор"
            )
            assert len(metadata["image"]) == 2
            measured = next(
                m
                for path, m in result.image_measurements.items()
                if path.endswith("/photo.png")
            )
            assert measured.area == 90000 and str(article) in measured.sources


def test_warnings_in_material_and_jsonld(site):
    config = site / "site.yml"
    config.write_text(config.read_text() + "quality:\n  legacy_markup: true\n")
    path = put(
        site,
        "content/index.md.j2",
        "---\ntitle: Дом\nstatus: published\n---\n{{ '<font>Пример</font>' }}\n",
    )
    result = build(site, parse_as_of(AS_OF), write=False)
    assert [n for n in result.diagnostics if n.code == "W713" and n.file == str(path)]
    layout = site / "design/layouts/article.html.j2"
    layout.write_text(
        layout.read_text().replace(
            "</head>",
            '<script type="application/ld+json">[{"@graph":[{"@type":"Article","url":"https://wrong.example"}]}]</script></head>',
        )
    )
    assert any(
        n.code == "W715" and "canonical" in n.message
        for n in build(site, parse_as_of(AS_OF), write=False).diagnostics
    )
    config.write_text(config.read_text() + "  levels:\n    W713: error\n")
    with pytest.raises(ProjectError) as failure:
        build(site, parse_as_of(AS_OF))
    assert any(
        n.code == "W713" and n.severity == "error" for n in failure.value.diagnostics
    )


def test_alt_and_image_profile_boundaries(site):
    put(
        site,
        "data/image-profiles.yml",
        "profiles:\n  sample:\n    min_area: 50000\n    aspect_ratios: [1.25, 1]\n",
    )
    path = put(
        site,
        "content/index.md",
        "---\ntitle: Парк\nstatus: published\nimage: images/photo.png\nimage_alt: ' '\nimage_profile: sample\n---\n![](asset:images/photo.png)\n",
    )
    for width, valid in [(250, True), (249, False)]:
        image = BytesIO()
        Image.new("RGB", (width, 200)).save(image, format="PNG")
        target = site / "assets/images/photo.png"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(image.getvalue())
        report = build(site, parse_as_of(AS_OF), write=False)
        invalid = [d for d in report.diagnostics if d.code == "W708"]
        assert bool(invalid) != valid
        if invalid:
            assert invalid[0].details["area"] == width * 200
        assert any(d.file == str(path) and d.code == "W712" for d in report.diagnostics)
