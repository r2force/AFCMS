from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from unicodedata import normalize

from .config import SiteConfig
from .diagnostics import ProjectError
from .files import TEXT_SUFFIXES, files_under, project_path, read_text, relative_path
from .urls import URLResolver


@dataclass(frozen=True)
class Artifact:
    data: bytes
    source: Path


class Artifacts(dict[str, Artifact]):
    def add(self, path: str, data: bytes, source: Path) -> None:
        self[path] = Artifact(data, source)

    def __init__(self):
        super().__init__()
        self._paths: dict[str, tuple[str, Path, bool]] = {}

    def __setitem__(self, name: str, artifact: Artifact) -> None:
        try:
            relative_path(name)
        except ValueError as error:
            raise ProjectError(
                "E501", f"Некорректный выходной путь {name!r}", artifact.source
            ) from error
        parts = name.split("/")
        for i in range(1, len(parts) + 1):
            path = "/".join(parts[:i])
            is_dir = i < len(parts)
            key = normalize("NFC", path).casefold()
            conflict = self._paths.get(key)
            if conflict and (conflict[0] != path or not (is_dir and conflict[2])):
                raise ProjectError(
                    "E501",
                    f"Конфликт выходного пути {path}: {conflict[1]} и {artifact.source}",
                    artifact.source,
                )
            self._paths.setdefault(key, (path, artifact.source, is_dir))
        super().__setitem__(name, artifact)

    def text(self, path: str, text: str, source: Path) -> None:
        self.add(
            path, text.replace("\r\n", "\n").replace("\r", "\n").encode("utf-8"), source
        )


class AssetCatalog:
    def __init__(
        self, root: Path, config: SiteConfig, component_files: dict[str, Path]
    ):
        self.urls = URLResolver(config)
        self.assets = project_path(root, config.paths.assets)
        self.static = project_path(root, config.paths.static)
        self.groups = {
            "assets": {
                path.relative_to(self.assets).as_posix(): path
                for path in files_under(self.assets)
            },
            "_components": component_files,
        }
        self.files = {
            (group, name): Artifact(asset_bytes(path), path)
            for group, members in self.groups.items()
            for name, path in members.items()
        }
        self.prefixes = {
            group: f"{group}/{self.fingerprint(group)}"
            if config.build.fingerprint_assets
            else group
            for group in self.groups
        }
        self.used: set[tuple[str, str]] = set()

    def fingerprint(self, group: str) -> str:
        digest = sha256()
        for name in sorted(self.groups[group]):
            digest.update(name.encode("utf-8") + b"\0")
            digest.update(sha256(self.files[group, name].data).digest())
        return digest.hexdigest()[:16]

    def output_path(self, name: str, group: str = "assets") -> str:
        return f"{self.prefixes[group]}/{name}"

    def url(
        self, name: str, source: Path, group: str = "assets", *, absolute=False
    ) -> str:
        if (group, name) not in self.files:
            raise ProjectError("E205", f"Ресурс не найден: {name}", source)
        self.used.add((group, name))
        public = self.output_path(name, group)
        return self.urls.absolute(public) if absolute else self.urls.path(public)

    def collect(self, output: Artifacts) -> None:
        for (group, name), artifact in sorted(self.files.items()):
            if group == "assets" or (group, name) in self.used:
                output[self.output_path(name, group)] = artifact
        for path in files_under(self.static):
            output.add(
                path.relative_to(self.static).as_posix(), asset_bytes(path), path
            )


def asset_bytes(path: Path) -> bytes:
    if path.suffix.lower() in TEXT_SUFFIXES:
        return read_text(path).encode("utf-8")
    return path.read_bytes()
