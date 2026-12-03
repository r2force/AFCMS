import json
from pathlib import Path, PurePosixPath
from urllib.parse import urlsplit

import yaml

from .diagnostics import ProjectError

TEXT_SUFFIXES = {
    ".cjs",
    ".css",
    ".csv",
    ".html",
    ".j2",
    ".js",
    ".json",
    ".lock",
    ".md",
    ".mjs",
    ".py",
    ".svg",
    ".toml",
    ".tsv",
    ".txt",
    ".xml",
    ".yaml",
    ".yml",
}


def relative_path(value: str) -> str:
    value.encode("utf-8")
    path = PurePosixPath(value)
    if (
        not path.parts
        or path.is_absolute()
        or any(part in {"", ".", ".."} for part in value.split("/"))
        or any(char in value for char in "\\:\x00\r\n")
        or any(ord(char) < 32 for char in value)
    ):
        raise ValueError("ожидается относительный путь без переходов между каталогами")
    return value


def http_url(value: str) -> str:
    url = urlsplit(value)
    if (
        url.scheme not in {"http", "https"}
        or not url.hostname
        or url.username is not None
        or url.port == 0
        or any(char.isspace() or ord(char) < 32 for char in value)
        or "\\" in value
    ):
        raise ValueError("ожидается HTTP(S) URL без учётных данных и пробелов")
    return value


def project_path(root: Path, name: str) -> Path:
    try:
        relative_path(name)
    except ValueError as error:
        raise ProjectError("E105", str(error), name) from error
    path = root
    for part in PurePosixPath(name).parts:
        path = path / part
        if path.is_symlink():
            raise ProjectError("E105", "Символическая ссылка в пути проекта", path)
    return path


def read_text(path: Path, *, reason="AFCMS загружает файл как исходник") -> str:
    try:
        data = path.read_bytes()
    except OSError as error:
        raise ProjectError("E101", "Не удалось прочитать файл", path) from error
    if data.startswith(b"\xef\xbb\xbf"):
        raise ProjectError("E102", "Обнаружен UTF-8 BOM", path, 1, reason)
    if b"\r" in data:
        raise ProjectError(
            "E102",
            "Требуются окончания строк LF",
            path,
            data[: data.index(b"\r")].count(b"\n") + 1,
            reason,
        )
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError as error:
        line = data[: error.start].count(b"\n") + 1
        raise ProjectError("E102", "Некорректный UTF-8", path, line, reason) from error


class UniqueLoader(yaml.SafeLoader):
    def construct_mapping(self, node, deep=False):
        keys = set()
        for key_node, _ in node.value:
            key = self.construct_object(key_node, deep=deep)
            if not isinstance(key, str) or key in keys:
                raise yaml.constructor.ConstructorError(
                    None,
                    None,
                    "Ожидаются уникальные строковые ключи",
                    key_node.start_mark,
                )
            keys.add(key)
        return super().construct_mapping(node, deep=deep)


def load_yaml(text: str, source: Path, line_offset: int = 0):
    try:
        return yaml.load(text, Loader=UniqueLoader)
    except yaml.YAMLError as error:
        mark = getattr(error, "problem_mark", None)
        raise ProjectError(
            "E103",
            "Некорректный YAML или повторяющийся ключ",
            source,
            mark.line + 1 + line_offset if mark else None,
        ) from error


def dump_json(value) -> str:
    return (
        json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False)
        + "\n"
    )


def files_under(path: Path):
    if path.is_symlink():
        raise ProjectError("E105", "Символическая ссылка в пути проекта", path)
    if not path.exists():
        return
    if not path.is_dir():
        raise ProjectError("E105", "Ожидается каталог", path)

    def walk_error(error):
        raise ProjectError("E101", "Не удалось прочитать каталог", error.filename)

    for directory, dirs, files in path.walk(on_error=walk_error):
        dirs.sort()
        for name in sorted(files):
            file = directory / name
            if file.is_symlink() or not file.is_file():
                raise ProjectError(
                    "E105", "Ожидается обычный файл без символической ссылки", file
                )
            yield file
