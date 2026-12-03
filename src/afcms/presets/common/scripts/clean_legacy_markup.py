"""Показать очистку материалов в виде diff. --write применяет изменения."""

import argparse
from difflib import unified_diff
from pathlib import Path

from afcms.config import load_config
from afcms.content import discover_pages
from afcms.files import read_text
from afcms.legacy import clean_page


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--write", action="store_true")
    parser.add_argument(
        "--plain-markdown",
        action="store_true",
        help="Переименовать .md.j2 без выражений Jinja в .md",
    )
    args = parser.parse_args()
    root = args.root.resolve()
    changes = {}
    config = load_config(root)
    for page in discover_pages(root, config).values():
        path = page.source_path
        before = read_text(path)
        after = clean_page(before, markdown=not path.name.endswith(".html.j2"))
        destination = path
        if (
            args.plain_markdown
            and path.name.endswith(".md.j2")
            and not any(marker in page.content for marker in ("{{", "{%", "{#"))
        ):
            destination = path.with_suffix("")
            if destination.exists() or destination.is_symlink():
                parser.error(f"Целевой файл уже существует: {destination}")
            print(f"{path} → {destination}")
        if before != after or path != destination:
            changes[path] = destination, after
            print(
                "".join(
                    unified_diff(
                        before.splitlines(True),
                        after.splitlines(True),
                        fromfile=str(path),
                        tofile=str(destination),
                    )
                ),
                end="",
            )
    if args.write:
        for path, (destination, after) in changes.items():
            if destination == path:
                path.write_text(after, encoding="utf-8", newline="\n")
            else:
                with destination.open("x", encoding="utf-8", newline="\n") as target:
                    target.write(after)
                path.unlink()
    return int(bool(changes) and not args.write)


if __name__ == "__main__":
    raise SystemExit(main())
