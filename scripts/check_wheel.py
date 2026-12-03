"""Проверить поставку AFCMS в двух чистых окружениях."""

import json
import shlex
import subprocess
import sys
import venv
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

AS_OF = "2026-12-02T00:00:00Z"
SKILL_PREFIX = "afcms/presets/common/skills/"


def execute(*args, cwd=None):
    return subprocess.run(args, cwd=cwd, check=True)


def json_command(python, cwd, *args):
    return json.loads(
        subprocess.check_output(
            [python, "-m", "afcms", *args, "--format", "json"], cwd=cwd
        )
    )


def check(wheel_path, root):
    initializer = root / "initializer"
    venv.create(initializer, with_pip=True)
    python = initializer / "bin/python"
    with ZipFile(wheel_path) as wheel:
        assert not any(path.endswith(".pyc") for path in wheel.namelist())
        wheel.extract("afcms/presets/common/requirements.lock", root)
        skills = {
            ".agents/skills/" + name.removeprefix(SKILL_PREFIX): wheel.read(name)
            for name in wheel.namelist()
            if name.startswith(SKILL_PREFIX) and name.endswith("/SKILL.md")
        }
    lock = root / "afcms/presets/common/requirements.lock"
    execute(python, "-m", "pip", "install", "--require-hashes", "-r", lock)
    execute(python, "-m", "pip", "install", "--no-deps", wheel_path)

    site = root / "site"
    digest = sha256(wheel_path.read_bytes()).hexdigest()
    args = (
        "init-site",
        "--root",
        str(site),
        "--wheel-path",
        str(wheel_path),
        "--wheel-sha256",
        digest,
    )
    planned = json_command(python, root, *args, "--dry-run")
    assert not site.exists()
    created = json_command(python, root, *args)
    assert planned["files"] == created["files"]
    assert (
        sorted(
            str(path.relative_to(site)) for path in site.rglob("*") if path.is_file()
        )
        == created["files"]
    )
    assert "scripts/install_afcms.py" in created["files"]
    assert "AFCMS-CLI.md" in created["files"]
    for name in ("site", "navigation", "collection", "build_result"):
        schema = json_command(python, site, "schema", name)["schema"]
        assert schema == json.loads((site / f"schemas/{name}.json").read_text())

    installation = root / "installation"
    venv.create(installation, with_pip=True)
    python = installation / "bin/python"
    execute(python, "scripts/install_afcms.py", cwd=site)
    execute(python, "scripts/install_afcms.py", cwd=site)
    assert json_command(python, site, "doctor")["version_source"] == "archive"

    tasks = json_command(python, site, "context", "--list-tasks")["tasks"]
    for task in tasks:
        pack = json_command(python, site, "context", "--task", task["name"])
        skill_path = site / pack["skill"]
        assert skill_path.read_bytes() == skills[pack["skill"]]
        assert pack["rules"] == skills[pack["skill"]].decode("utf-8")
        for command, effects in pack["command_effects"].items():
            arguments = shlex.split(command)[1:]
            if effects["network"]:
                execute(python, "-m", "afcms", arguments[0], "--help", cwd=site)
                continue
            if arguments[0] in {"build", "check", "scheduling", "inspect"}:
                arguments.extend(("--as-of", AS_OF))
            assert json_command(python, site, *arguments)["ok"]

    skill = ".agents/skills/cms-overview/SKILL.md"
    (site / skill).unlink()
    overview = json_command(python, site, "context", "--task", "overview")
    assert overview["skill"] == skill and overview["rules"] == skills[skill].decode("utf-8")

    first = json_command(python, site, "build", "--as-of", AS_OF)
    assert first == json_command(python, site, "build", "--as-of", AS_OF)
    checked = json_command(python, site, "report", "--as-of", AS_OF)
    assert not checked["output_written"] and checked["manifest_path"] is None
    assert (
        first["manifest_sha256"]
        == sha256(Path(first["manifest_path"]).read_bytes()).hexdigest()
    )
    accessible = root / "accessible"
    json_command(python, root, "init-site", "--preset", "accessible", "--root", str(accessible),
                 "--base-url", "https://example.org/library")
    response = json_command(python, accessible, "build", "--as-of", AS_OF)
    probe = subprocess.check_output([python, "scripts/check_site_preferences.py"], cwd=accessible)
    assert json.loads(probe) == {"ok": True, "pages_checked": response["pages_built"], "problems": []}
    assert (accessible / "scripts/check_site_preferences.cjs").is_file()
    print(f"Проверена установка {wheel_path.name}, SHA-256 {digest}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Использование python3 scripts/check_wheel.py ПУТЬ_К_WHEEL")
    with TemporaryDirectory(prefix="afcms-wheel-") as directory:
        check(Path(sys.argv[1]).resolve(), Path(directory))
