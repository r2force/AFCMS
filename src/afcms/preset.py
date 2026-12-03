import os
import re
from hashlib import sha256
from importlib.metadata import version
from importlib.resources import files
from importlib.resources.abc import Traversable
from pathlib import Path
from urllib.parse import urlsplit

import yaml

from .config import Site, validate_model
from .diagnostics import ProjectError
from .files import dump_json, http_url, project_path
from .indexing import contracts

PRESETS = ("minimal", "editorial", "accessible")
DIRECTORIES = {
    "content/snippets",
    "data/collections",
    "design/layouts",
    "design/partials",
    "design/macros",
    "design/tokens",
    "components",
    "assets/css",
    "assets/js",
    "assets/images",
    "assets/fonts",
    "static/files",
    "schemas/content",
    "tests/integration",
    ".cms",
}


def resource_files(root: Traversable, prefix: str = ""):
    for item in sorted(root.iterdir(), key=lambda path: path.name):
        if item.name == "__pycache__" or item.name.endswith(".pyc"):
            continue
        target = f"{prefix}{item.name}"
        if item.is_dir():
            yield from resource_files(item, target + "/")
        else:
            yield target, item.read_bytes()


def generate_site(
    root: Path,
    preset: str,
    options: dict,
    *,
    dry_run: bool,
    wheel_url: str | None = None,
    wheel_path: Path | None = None,
    wheel_sha256: str | None = None,
) -> dict:
    if preset not in PRESETS:
        raise ProjectError("E801", f"Неизвестный preset: {preset}")
    site = validate_model(Site, options, root / "site.yml")
    resources = files("afcms").joinpath("presets")
    content = dict(resource_files(resources.joinpath("common")))
    if preset == "accessible":
        content.update(resource_files(resources.joinpath("editorial")))
    content.update(resource_files(resources.joinpath(preset)))
    content = {destination(name): data for name, data in content.items()}
    data = {
        "cms": {"version": 1},
        "site": site.model_dump(exclude_defaults=True) | {"default_layout": "article"},
    }
    if preset == "accessible":
        data["quality"] = {"site_preferences": {}}
    content["site.yml"] = yaml.safe_dump(
        data, allow_unicode=True, sort_keys=False
    ).encode("utf-8")
    package_version = version("afcms")
    installation = {"source": "index"}
    if wheel_url is not None or wheel_path is not None:
        if wheel_sha256 is None or not re.fullmatch(r"[a-fA-F0-9]{64}", wheel_sha256):
            raise ProjectError(
                "E806", "SHA-256 должен содержать 64 шестнадцатеричных знака"
            )
        if wheel_path is None:
            try:
                filename = urlsplit(http_url(wheel_url)).path.rsplit("/", 1)[-1]
            except ValueError as error:
                raise ProjectError("E806", str(error)) from error
        else:
            filename = wheel_path.name
        if not re.fullmatch(
            r"afcms-[A-Za-z0-9_.+-]+\.whl", filename
        ) or not filename.startswith(f"afcms-{package_version}-"):
            raise ProjectError(
                "E806", f"Ожидается имя файла wheel AFCMS {package_version}"
            )
        installation = {"filename": filename, "sha256": wheel_sha256.lower()}
        if wheel_path is None:
            installation.update(source="url", url=wheel_url)
        else:
            try:
                wheel = wheel_path.read_bytes()
            except OSError as error:
                raise ProjectError(
                    "E806", "Не удалось прочитать локальный wheel", wheel_path
                ) from error
            if sha256(wheel).hexdigest() != installation["sha256"]:
                raise ProjectError(
                    "E806", "SHA-256 локального wheel не совпадает", wheel_path
                )
            installation["source"] = "local"
            content[f"vendor/{filename}"] = wheel
    content["afcms-install.json"] = dump_json(installation).encode("utf-8")
    content["afcms-version.txt"] = (package_version + "\n").encode("utf-8")
    for contract, schema in contracts().items():
        name = (
            "schemas/content/front-matter.json"
            if contract == "front_matter"
            else f"schemas/{contract}.json"
        )
        content[name] = dump_json(schema).encode("utf-8")
    plan = {name: project_path(root, name) for name in sorted(content)}
    required = DIRECTORIES if preset != "minimal" else {".cms"}
    expected_dirs = required | {
        parent.as_posix()
        for name in plan
        for parent in Path(name).parents
        if parent != Path(".")
    }
    directories = [project_path(root, name) for name in sorted(expected_dirs)]
    conflicts = [str(path) for path in plan.values() if os.path.lexists(path)]
    conflicts.extend(
        str(path) for path in directories if path.exists() and not path.is_dir()
    )
    if root.exists() and not root.is_dir():
        conflicts.insert(0, str(root))
    if conflicts:
        raise ProjectError(
            "E802", "Конфликт с существующими путями: " + ", ".join(conflicts), root
        )
    if not dry_run:
        created = []
        try:
            for directory in directories:
                directory.mkdir(parents=True, exist_ok=True)
            for name, path in plan.items():
                with path.open("xb") as handle:
                    created.append(path)
                    handle.write(content[name])
        except OSError as error:
            for path in reversed(created):
                path.unlink(missing_ok=True)
            raise ProjectError(
                "E802", f"Не удалось создать файлы сайта (errno {error.errno})", root
            ) from error
    return {
        "preset": preset,
        "preset_version": 1,
        "root": str(root),
        "dry_run": dry_run,
        "files": list(plan),
    }


def destination(name: str) -> str:
    if name == "gitignore.txt":
        return ".gitignore"
    if name.startswith("workflows/"):
        return ".github/" + name
    if name.startswith("skills/"):
        return ".agents/" + name
    return name
