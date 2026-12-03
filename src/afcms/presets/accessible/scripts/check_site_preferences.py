"""Проверить панель чтения, уведомление и подключённые ресурсы в готовой сборке."""

import argparse
import json
from pathlib import Path
from urllib.parse import unquote, urljoin, urlsplit

import html5lib

from afcms.config import load_config
from afcms.diagnostics import ProjectError
from afcms.files import project_path
from afcms.preferences import preference_problems
from afcms.urls import URLResolver


def check(root, output):
    config = load_config(root)
    options = config.quality.site_preferences
    if options is None:
        raise ValueError("Включите quality.site_preferences в site.yml")
    resolver = URLResolver(config)
    origin = urlsplit(resolver.base)
    output = output or project_path(root, config.paths.output)
    pages = json.loads((output / "_afcms/manifest.json").read_text())["pages"]
    urls = {key: urljoin(resolver.base, page["url"]) for key, page in pages.items()}
    problems = []

    def local(url):
        parsed = urlsplit(url)
        path = unquote(parsed.path)
        if (parsed.scheme, parsed.netloc) != (
            origin.scheme,
            origin.netloc,
        ) or not path.startswith(resolver.prefix + "/"):
            raise ValueError(f"Адрес вне сборки {url}")
        relative = path[len(resolver.prefix) + 1 :]
        return project_path(
            output, relative + "index.html" if path.endswith("/") else relative
        )

    for page_id, url in urls.items():
        try:
            doc = html5lib.parse(
                local(url).read_text(encoding="utf-8"), namespaceHTMLElements=False
            )
            messages = list(preference_problems(doc, page_id, urls, options))
            for node in doc.iter():
                if node.get("type") == "module" or node.get("rel") in {
                    "stylesheet",
                    "modulepreload",
                }:
                    asset = urljoin(url, node.get("src") or node.get("href") or "")
                    if (
                        urlsplit(asset).netloc == origin.netloc
                        and not local(asset).is_file()
                    ):
                        messages.append(f"Отсутствует ресурс {asset}")
        except (OSError, ValueError, ProjectError) as error:
            messages = [str(error)]
        problems.extend({"page": page_id, "message": message} for message in messages)
    if not urls:
        problems.append({"message": "В манифесте нет опубликованных страниц"})
    return {"ok": not problems, "pages_checked": len(pages), "problems": problems}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    try:
        result = check(args.root.resolve(), args.output)
    except (OSError, ValueError, KeyError, ProjectError) as exc:
        result = {"ok": False, "pages_checked": 0, "problems": [{"message": str(exc)}]}
    print(json.dumps(result, ensure_ascii=False, indent=2))
    raise SystemExit(0 if result["ok"] else 1)
