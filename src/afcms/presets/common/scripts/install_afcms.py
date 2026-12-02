"""Установка закреплённой версии AFCMS в текущий Python."""

import hashlib
import json
import shutil
import subprocess
import sys
from email.parser import BytesParser
from importlib.metadata import version
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.request import urlopen
from zipfile import BadZipFile, ZipFile


def verify_wheel(path, expected_sha, expected_version, lock):
    with path.open("rb") as handle:
        digest = hashlib.file_digest(handle, "sha256").hexdigest()
    if digest != expected_sha:
        raise ValueError(f"SHA-256 wheel не совпадает ({digest})")
    with ZipFile(path) as wheel:
        metadata = BytesParser().parsebytes(
            wheel.read(f"afcms-{expected_version}.dist-info/METADATA")
        )
        if metadata["Name"] != "afcms" or metadata["Version"] != expected_version:
            raise ValueError("Имя или версия пакета внутри wheel не совпадает")
        if wheel.read("afcms/presets/common/requirements.lock") != lock.read_bytes():
            raise ValueError(
                "requirements.lock отличается от файла в проверенном wheel"
            )


def fetch_wheel(root, source, expected_version, lock):
    filename = source["filename"]
    if Path(filename).name != filename or not filename.endswith(".whl"):
        raise ValueError("Некорректное имя файла wheel")
    expected_sha = source["sha256"]
    if source["source"] == "local":
        path = root / "vendor" / filename
        verify_wheel(path, expected_sha, expected_version, lock)
        return path
    if source["source"] != "url":
        raise ValueError("Неизвестный источник AFCMS")
    cache = root / ".cms" / "wheels"
    cache.mkdir(parents=True, exist_ok=True)
    path = cache / filename
    if path.is_file():
        try:
            verify_wheel(path, expected_sha, expected_version, lock)
        except (ValueError, OSError, BadZipFile, KeyError):
            pass
        else:
            return path
    with TemporaryDirectory(dir=cache) as directory:
        temporary = Path(directory) / filename
        with (
            urlopen(source["url"], timeout=30) as response,
            temporary.open("wb") as handle,
        ):
            shutil.copyfileobj(response, handle)
        verify_wheel(temporary, expected_sha, expected_version, lock)
        temporary.replace(path)
    return path


def install(root):
    if sys.version_info < (3, 12):
        raise ValueError("Для AFCMS требуется Python 3.12 или новее")
    expected = (root / "afcms-version.txt").read_text(encoding="utf-8").strip()
    source = json.loads((root / "afcms-install.json").read_text(encoding="utf-8"))
    lock = root / "requirements.lock"
    if source["source"] == "index":
        package = f"afcms=={expected}"
        reinstall = []
    else:
        package = str(fetch_wheel(root, source, expected, lock))
        reinstall = ["--force-reinstall"]
    pip = [sys.executable, "-m", "pip", "install"]
    subprocess.run([*pip, "--require-hashes", "-r", str(lock)], check=True, cwd=root)
    subprocess.run([*pip, "--no-deps", *reinstall, package], check=True, cwd=root)
    actual = version("afcms")
    if actual != expected:
        raise ValueError(f"Ожидалась версия AFCMS {expected}, установлена {actual}")
    print(f"afcms {actual}")


if __name__ == "__main__":
    try:
        install(Path(__file__).resolve().parents[1])
    except (
        OSError,
        ValueError,
        KeyError,
        BadZipFile,
        subprocess.CalledProcessError,
    ) as error:
        raise SystemExit(f"Не удалось установить AFCMS ({error})") from error
