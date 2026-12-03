import json
import shlex
from hashlib import sha256
from pathlib import Path
from subprocess import run

import html5lib
import pytest
from jsonschema import Draft202012Validator

from afcms.cli import main, parser

from conftest import put
from test_pipeline import AS_OF


def read(root, capsys, *args, exit_code=0):
    assert main([*args, "--root", str(root), "--format", "json"]) == exit_code
    result = json.loads(capsys.readouterr().out)
    assert result["ok"] == (exit_code == 0)
    return result


def init(root, capsys):
    read(root, capsys, "init-site", "--base-url", "https://example.org/csdbf16/")


def page(root, path, page_id, title, **fields):
    extra = "".join(f"{key}: {value}\n" for key, value in fields.items())
    return put(
        root,
        "content/" + path,
        f"---\nid: {page_id}\ntitle: {title}\n{extra}---\nМатериал\n",
    )


def test_context_prefers_project_skill_and_falls_back_to_package(tmp_path, capsys):
    init(tmp_path, capsys)
    args = ("context", "--task", "overview")
    packaged = read(tmp_path, capsys, *args)
    skill = tmp_path / packaged["skill"]
    assert packaged["rules"] == skill.read_text(encoding="utf-8")
    custom = "Инструкция сайта\n"
    skill.write_text(custom, encoding="utf-8")
    assert read(tmp_path, capsys, *args)["rules"] == custom
    skill.unlink()
    assert read(tmp_path, capsys, *args) == packaged


def test_task_catalog_examples_and_budget(tmp_path, capsys):
    catalog = read(tmp_path, capsys, "context", "--list-tasks")["tasks"]
    init(tmp_path, capsys)
    for number in range(10):
        page(
            tmp_path,
            f"articles/aa-{number}.md",
            f"aa-{number}",
            "Статья",
            status="published",
        )
    commands = {}
    for entry in catalog:
        result = read(tmp_path, capsys, "context", "--task", entry["name"])
        commands[entry["name"]] = result["commands"]
        for command in result["commands"]:
            assert shlex.split(command)[0] == "afcms"
            parser().parse_args(shlex.split(command)[1:])
        assert set(result["command_effects"]) == set(result["commands"])
    assert "afcms validate" in commands["quality"]
    assert "afcms scheduling" in commands["publishing"]
    assert "afcms schema collection" in commands["content-modeling"]
    result = read(tmp_path, capsys, "context", "--task", "content-modeling")
    assert any("/pages/" in example["source"] for example in result["examples"])
    assert any("/articles/" in example["source"] for example in result["examples"])
    assert result["collections"][0]["name"] == "places"
    assert result["omitted"]["examples"]["retrieve"] == "afcms list pages"
    for arguments, code, diagnostic in [
        (["--task", "quality", "--target", "missing"], 2, "E001"),
        (["--task", "content", "--target", "missing"], 1, "E803"),
        (["--task", "component:"], 2, "E001"),
        (["--task", "component:gallery", "--target", "hero"], 2, "E001"),
        (["--task", "component:missing"], 1, "E803"),
        (["--list-tasks", "--target", "hero"], 2, "E001"),
    ]:
        error = read(tmp_path, capsys, "context", *arguments, exit_code=code)
        assert error["diagnostics"][0]["code"] == diagnostic
    result = read(
        tmp_path,
        capsys,
        "context",
        "--task",
        "component:gallery",
        "--target",
        "gallery",
    )
    assert result["target"]["name"] == "gallery"
    skill = ".agents/skills/content-modeling/SKILL.md"
    put(tmp_path, skill, "Длинная инструкция\n" * 2000)
    assert (
        main(
            [
                "context",
                "--task",
                "content-modeling",
                "--root",
                str(tmp_path),
                "--format",
                "json",
            ]
        )
        == 0
    )
    payload = capsys.readouterr().out
    assert len(payload.encode("utf-8")) <= 12000
    assert json.loads(payload)["omitted"]["rules"]["retrieve"] == skill


def test_help_and_existing_inspect_commands(tmp_path, capsys):
    for command in (
        "context",
        "schema",
        "list",
        "inspect",
        "report",
        "init-site",
        "doctor",
    ):
        with pytest.raises(SystemExit) as error:
            main([command, "--help"])
        assert error.value.code == 0
        assert f"afcms {command}" in capsys.readouterr().out
    init(tmp_path, capsys)
    for arguments, field in [
        (("page", "home"), "front_matter"),
        (("component", "gallery"), "contract"),
        (("asset", "images/river.svg"), "source"),
        (("layout", "article"), "source"),
    ]:
        assert field in read(tmp_path, capsys, "inspect", *arguments)["item"]


def test_check_and_report_use_current_sources_without_writing(tmp_path, capsys):
    init(tmp_path, capsys)
    for command in ("check", "report"):
        result = read(tmp_path, capsys, command, "--as-of", AS_OF)
        assert result["operation"] == command and not result["output_written"]
        assert result["as_of"] == AS_OF
        assert result["assets_processed"] > 0 and result["assets_written"] == 0
        assert (
            result["output_dir"]
            is result["manifest_path"]
            is result["manifest_sha256"]
            is None
        )
        assert not Path(result["planned_output_dir"]).exists()
    result = read(tmp_path, capsys, "build", "--as-of", AS_OF)
    schema = read(tmp_path, capsys, "schema", "build_result")["schema"]
    Draft202012Validator(schema).validate(result)
    manifest = Path(result["manifest_path"])
    original = manifest.read_bytes()
    assert result["manifest_sha256"] == sha256(original).hexdigest()
    assert result["operation"] == "build" and result["output_written"]
    for name, digest in json.loads(original)["files"].items():
        assert (
            sha256((Path(result["output_dir"]) / name).read_bytes()).hexdigest()
            == digest
        )
    assert read(tmp_path, capsys, "build", "--as-of", AS_OF) == result
    page(tmp_path, "pages/added.md", "added", "Добавлено", status="published")
    for command in ("check", "report"):
        recalculated = read(tmp_path, capsys, command, "--as-of", AS_OF)
        assert recalculated["pages_built"] == result["pages_built"] + 1
        assert recalculated["manifest_path"] is None
    assert manifest.read_bytes() == original


@pytest.mark.parametrize("git_checkout", [False, True])
def test_source_excludes_keep_checks_for_loaded_sources(site, capsys, git_checkout):
    if git_checkout:
        run(["git", "init", "-q", str(site)], check=True)
    put(site, ".gitignore", "migration/cache/\n")
    put(site, "migration/cache/source.html", "").write_bytes(b"<p>cache</p>\r\n")
    fail = read(site, capsys, "check", "--as-of", AS_OF, exit_code=1)["diagnostics"][0]
    assert fail["code"] == "E102" and "общий обход" in fail["hint"]
    cfg = site / "site.yml"
    cfg.write_text(
        cfg.read_text() + "paths:\n  content: custom/inputs\nquality:\n"
        "  source_excludes: [migration/cache, custom, .agents, .github, design/layouts]\n"
    )
    read(site, capsys, "build", "--as-of", AS_OF)
    content = put(site, "custom/inputs/index.md", "")
    for invalid in (b"---\r\n", b"\xff"):
        content.write_bytes(invalid)
        fail = read(site, capsys, "validate", exit_code=1)["diagnostics"][0]
        assert fail["code"] == "E102" and "загружает" in fail["hint"]
    content.unlink()
    put(site, "design/layouts/used.html.j2", "").write_bytes(b"<head></head>\r\n")
    fail = read(site, capsys, "validate", exit_code=1)["diagnostics"][0]
    assert fail["code"] == "E102" and "загружает" in fail["hint"]


@pytest.mark.parametrize(
    "order, expected",
    [
        ("id", ["a", "b", "c"]),
        ("title", ["b", "c", "a"]),
        ("date_desc", ["b", "a", "c"]),
    ],
)
def test_collection_selection_matches_rendering(site, capsys, order, expected):
    page(site, "articles/a.md", "a", "Я", status="published", date="2026-01-01")
    page(site, "articles/b.md", "b", "А", status="published", date="2026-02-01")
    page(site, "special/c.md", "c", "А", status="published", date="2026-01-01")
    page(site, "drafts/draft.md", "draft", "Черновик", status="draft")
    page(
        site,
        "articles/future.md",
        "future",
        "Позже",
        status="published",
        publish_at="2026-12-02T00:00:00Z",
    )
    put(
        site,
        "content/index.md.j2",
        "---\nid: home\ntitle: Коллекция\nstatus: published\n---\n"
        "{{ collections.news | map(attribute='id') | join(',') }}\n",
    )
    (site / "content/empty").mkdir()
    put(
        site,
        "data/collections/news.yml",
        f"paths: [articles, empty, typo]\nids: [a, c, draft]\norder: {order}\n",
    )
    put(site, "data/collections/drafts.yaml", "paths: [drafts]\n")
    listing = read(site, capsys, "list", "collections")
    assert listing["items"] == [
        {"name": "drafts", "source": "data/collections/drafts.yaml"},
        {"name": "news", "source": "data/collections/news.yml"},
    ]
    inspected = read(site, capsys, "inspect", "collection", "news", "--as-of", AS_OF)
    assert inspected["item"]["published_ids"] == expected
    assert inspected["item"]["matched_ids"] == ["a", "b", "c", "draft", "future"]
    assert inspected["item"]["excluded"] == [
        {"id": "draft", "reason": "draft"},
        {"id": "future", "reason": "scheduled"},
    ]
    assert (
        read(site, capsys, "inspect", "collection", "drafts", "--as-of", AS_OF)["item"][
            "empty_reason"
        ]
        == "no_publications"
    )
    assert len([x for x in inspected["diagnostics"] if x["code"] == "W711"]) == 2
    assert len(read(site, capsys, "validate")["diagnostics"]) == 2
    result = read(site, capsys, "build", "--as-of", AS_OF)
    assert len([x for x in result["diagnostics"] if x["code"] == "W711"]) == 2
    assert ",".join(expected) in (Path(result["output_dir"]) / "index.html").read_text()
    assert (
        read(site, capsys, "inspect", "collection", "missing", exit_code=1)[
            "diagnostics"
        ][0]["code"]
        == "E803"
    )


def test_navigation_schema_resolved_menu_and_html(tmp_path, capsys):
    init(tmp_path, capsys)
    page(
        tmp_path,
        "pages/hidden.md",
        "hidden",
        "Скрытая",
        status="published",
        visibility="hidden",
    )
    page(
        tmp_path,
        "pages/future.md",
        "future",
        "Позже",
        status="published",
        publish_at="2027-01-01T00:00:00Z",
    )
    put(
        tmp_path,
        "data/navigation.yml",
        "\n".join(
            [
                "- id: about",
                "  label: О городе",
                "  children:",
                "  - href: https://outside.example/?x=y&z=w",
                "    label: Сайт",
                "    children:",
                "    - id: contacts",
                "      label: Контакты",
                "- type: group",
                "  label: Справка",
                "  children:",
                "  - id: places",
                "    label: Места",
                "- id: hidden",
                "  label: Скрытая",
                "  children:",
                "  - id: contacts",
                "    label: Скрытый потомок",
                "- type: group",
                "  label: Пустая группа",
                "  children:",
                "  - id: future",
                "    label: Позже",
                "",
            ]
        ),
    )
    data = read(tmp_path, capsys, "inspect", "navigation", "--as-of", AS_OF)["item"]
    schema = read(tmp_path, capsys, "schema", "navigation")["schema"]
    Draft202012Validator(schema).validate(data["items"])
    assert [item["label"] for item in data["resolved"]] == ["О городе", "Справка"]
    assert data["resolved"][0]["href"] == "/csdbf16/about/"
    result = read(tmp_path, capsys, "build", "--as-of", AS_OF)
    html = (Path(result["output_dir"]) / "index.html").read_text()
    nav = html5lib.parse(html, namespaceHTMLElements=False).find(".//nav")
    assert nav.attrib["aria-label"] == "Навигация"
    assert [(node.text, node.attrib["href"]) for node in nav.findall(".//a")] == [
        ("О городе", "/csdbf16/about/"),
        ("Сайт", "https://outside.example/?x=y&z=w"),
        ("Контакты", "/csdbf16/contacts/"),
        ("Места", "/csdbf16/places/"),
    ]
    assert nav.find("ul/li/ul/li/ul/li/a").text == "Контакты"
    assert nav.find(".//span").text == "Справка"
    assert all("tabindex" not in node.attrib for node in nav.findall(".//a"))


@pytest.mark.parametrize(
    "source, code",
    [
        ("- id: missing\n  label: Нет\n", "E206"),
        ("- href: javascript:alert(1)\n  label: Нет\n", "E104"),
        ("- id: home\n  href: https://example.net\n  label: Два назначения\n", "E104"),
        ("- &item\n  type: group\n  label: Цикл\n  children: [*item]\n", "E104"),
    ],
)
def test_navigation_validation(site, capsys, source, code):
    page(site, "index.md", "home", "Главная", status="published")
    put(site, "data/navigation.yml", source)
    result = read(site, capsys, "validate", exit_code=1)["diagnostics"][0]
    assert result["code"] == code and result["file"].endswith("/data/navigation.yml")


def test_data_collision_names_both_sources(site, capsys):
    put(site, "data/source-taxonomy.json", "{}")
    put(site, "data/source-taxonomy.yaml", "{}")
    message = read(site, capsys, "validate", exit_code=1)["diagnostics"][0]
    assert message["code"] == "E206"
    assert "data/source-taxonomy.json" in message["message"]
    assert "data/source-taxonomy.yaml" in message["message"]
