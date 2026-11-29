import ctypes
import errno
import json
import os
import shutil
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path

from .assets import Artifacts
from .diagnostics import ProjectError

MANIFEST = "_afcms/manifest.json"


def owns_directory(output: Path) -> bool:
    manifest = output / MANIFEST
    if manifest.parent.is_symlink() or manifest.is_symlink() or not manifest.is_file():
        return False
    try:
        record = json.loads(manifest.read_text(encoding="utf-8"))
        return (
            isinstance(record, dict)
            and record.get("version") == 1
            and isinstance(record.get("files"), dict)
            and isinstance(record.get("pages"), dict)
        )
    except (OSError, ValueError):
        return False


@contextmanager
def locked_output(output: Path):
    lockfile = output.parent / f".{output.name}.afcms.lock"
    descriptor = os.open(
        lockfile, os.O_CREAT | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0), 0o600
    )
    try:
        if os.name == "posix":
            import fcntl

            fcntl.flock(descriptor, fcntl.LOCK_EX)
        else:
            import msvcrt

            msvcrt.locking(descriptor, msvcrt.LK_LOCK, 1)
        yield
    finally:
        os.close(descriptor)


def exchange_directories(left: Path, right: Path):
    libc = ctypes.CDLL(None, use_errno=True)
    if sys.platform == "darwin":
        result = libc.renamex_np(os.fsencode(left), os.fsencode(right), 0x00000002)
    elif sys.platform.startswith("linux") and hasattr(libc, "renameat2"):
        result = libc.renameat2(-100, os.fsencode(left), -100, os.fsencode(right), 2)
    else:
        raise OSError(
            errno.ENOTSUP, "Платформа не поддерживает атомарный обмен каталогов"
        )
    if result != 0:
        error = ctypes.get_errno()
        raise OSError(error, os.strerror(error))


def write_output(output: Path, artifacts: Artifacts):
    try:
        output.parent.mkdir(parents=True, exist_ok=True)
        with locked_output(output):
            if output.is_symlink() or (output.exists() and not output.is_dir()):
                raise ProjectError(
                    "E502", "Выходной путь должен быть обычным каталогом", output
                )
            if output.exists() and any(output.iterdir()):
                if not owns_directory(output):
                    raise ProjectError(
                        "E502", "Каталог содержит файлы без манифеста AFCMS", output
                    )
            with tempfile.TemporaryDirectory(
                prefix=f".{output.name}-", dir=output.parent
            ) as staging:
                pending = Path(staging) / "site"
                pending.mkdir()
                for name, artifact in sorted(artifacts.items()):
                    path = pending / name
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(artifact.data)
                if output.exists() and any(output.iterdir()):
                    exchange_directories(pending, output)
                    shutil.rmtree(pending, ignore_errors=True)
                else:
                    pending.replace(output)
    except OSError as error:
        raise ProjectError(
            "E502",
            f"Не удалось атомарно записать выходной каталог (errno {error.errno})",
            output,
        ) from error
