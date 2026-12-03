"""Проверка UTF-8 и LF в исходниках и документации AFCMS."""
from pathlib import Path
import os
import subprocess
import sys

TEXT_SUFFIXES = {
    ".cjs", ".css", ".html", ".j2", ".js", ".json", ".lock", ".md", ".py",
    ".svg", ".toml", ".txt", ".xml", ".yaml", ".yml",
}


def main():
    files = subprocess.check_output(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"]
    )
    failed = False
    for name in sorted(set(files.split(b"\0")) - {b""}):
        path = Path(os.fsdecode(name))
        if path.suffix not in TEXT_SUFFIXES and path.name not in {"LICENSE", ".gitignore"}:
            continue
        if path.is_symlink() or not path.is_file():
            continue
        data = path.read_bytes()
        try:
            data.decode("utf-8")
        except UnicodeDecodeError:
            problem = "некорректный UTF-8"
        else:
            if data.startswith(b"\xef\xbb\xbf"):
                problem = "обнаружен BOM"
            elif b"\r" in data:
                problem = "используй окончания строк LF"
            else:
                continue
        print(f"{path}: {problem}", file=sys.stderr)
        failed = True
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
