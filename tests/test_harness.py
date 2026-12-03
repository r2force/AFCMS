import json
from hashlib import sha256
from pathlib import Path

import pytest

from afcms.cli import main

from conftest import put
from test_pipeline import AS_OF

GOLDEN = Path(__file__).with_name("golden")


def snapshot(root):
    return {
        file.relative_to(root).as_posix(): sha256(file.read_bytes()).hexdigest()
        for file in root.rglob("*")
        if file.is_file()
    }


@pytest.mark.parametrize("preset", ["minimal", "editorial", "accessible"])
def test_presets(tmp_path, capsys, monkeypatch, preset):
    root = tmp_path / "site"
    arguments = [
        "init-site",
        "--preset",
        preset,
        "--root",
        str(root),
        "--format",
        "json",
    ]
    assert main([*arguments, "--dry-run"]) == 0
    planned = json.loads(capsys.readouterr().out)["files"]
    assert (
        planned
        == (GOLDEN / f"{preset}-files.txt").read_text(encoding="utf-8").splitlines()
    )
    assert not root.exists()
    assert main(arguments) == 0
    capsys.readouterr()
    previous = snapshot(root)
    assert sorted(previous) == planned
    assert main(arguments) == 1
    assert json.loads(capsys.readouterr().out)["diagnostics"][0]["code"] == "E802"
    assert snapshot(root) == previous
    assert "можно использовать `codebase-memory`" in (root / "AGENTS.md").read_text(
        encoding="utf-8"
    )

    def forbid_network(*args, **kwargs):
        pytest.fail("Обычная сборка обращается к сети")

    monkeypatch.setattr("afcms.validation.check_url", forbid_network)
    assert main(["check", "--root", str(root), "--as-of", AS_OF]) == 0
    assert not (root / ".build/site").exists()
    assert main(["build", "--root", str(root), "--as-of", AS_OF]) == 0
    first = snapshot(root / ".build/site")
    assert main(["build", "--root", str(root), "--as-of", AS_OF]) == 0
    assert snapshot(root / ".build/site") == first


def test_harness_content_component_and_search(tmp_path, capsys):
    root = ["--root", str(tmp_path)]
    assert main(["init-site", "--preset", "editorial", *root]) == 0
    capsys.readouterr()

    def read(command, *arguments):
        assert main([command, *arguments, *root, "--format", "json"]) == 0
        value = json.loads(capsys.readouterr().out)
        assert value["ok"]
        return value

    content = read("context", "--task", "content", "--target", "example-article")
    assert content["target"]["source"] == "content/articles/example-article.md"
    gallery = read("context", "--task", "component:gallery")["target"]
    assert gallery["parameters"]["additionalProperties"] is False
    assert gallery["examples"] == ["components/gallery/examples/basic.md"]
    page_schema = read("schema", "front_matter")["schema"]
    assert page_schema == json.loads(
        (tmp_path / "schemas/content/front-matter.json").read_text(encoding="utf-8")
    )
    put(
        tmp_path,
        "content/articles/notes.md",
        "---\nid: notes\ntitle: Заметки\ndescription: Подборка\n"
        "status: published\n---\n\nГородской маршрут проходит вдоль воды.",
    )
    results = read("search", "городской маршрут")["items"]
    assert results[0]["id"] == "notes" and results[0]["line"] == 8
    index_path = Path(read("index")["path"])
    index = json.loads(index_path.read_text(encoding="utf-8"))
    assert index["version"] == 1
    assert any(page["id"] == "notes" for page in index["pages"])
    assert (
        read("scheduling", "--as-of", "2026-12-01T04:59:59Z")["events"][0]["event"]
        == "publish"
    )
    assert main(["check", "--as-of", AS_OF, *root]) == 0


def test_exit_code_and_json_for_invalid_cli_arguments(capsys):
    assert main(["list", "invalid", "--format=json"]) == 2
    output = json.loads(capsys.readouterr().out)
    assert output["diagnostics"][0]["code"] == "E001"
