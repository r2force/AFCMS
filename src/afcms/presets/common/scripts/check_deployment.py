"""Сверить опубликованный HTTPS-сайт с локальным манифестом после смены домена."""

import argparse
import hashlib
import json
from pathlib import Path
from urllib.error import URLError
from urllib.parse import urlsplit

from urllib.request import urlopen

from afcms.config import load_config
from afcms.files import project_path
from afcms.urls import URLResolver


def response_hash(response):
    digest = hashlib.sha256()
    for block in iter(lambda: response.read(65536), b""):
        digest.update(block)
    return digest.hexdigest()


def verify(url, expected, digest=None):
    result = {"method": "GET", "url": url}
    try:
        with urlopen(url, timeout=15) as response:
            result.update(final_url=response.url, status=response.status)
            if response.url != expected:
                result["error"] = f"Ожидается конечный URL {expected}"
            elif digest and response_hash(response) != digest:
                result["error"] = "Содержимое отличается от проверенной сборки"
    except (OSError, URLError, ValueError) as error:
        result["error"] = str(error)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument(
        "--previous-base-url", help="Проверить переходы со старого адреса"
    )
    args = parser.parse_args()
    root = args.root.resolve()
    config = load_config(root)
    urls = URLResolver(config)
    if urlsplit(urls.base).scheme != "https":
        parser.error("Для проверки публикации укажите HTTPS в site.base_url")
    manifest = project_path(root, config.paths.output) / "_afcms/manifest.json"
    data = json.loads(manifest.read_text(encoding="utf-8"))
    checks = []
    for name, digest in sorted(data["files"].items()):
        path = (
            name.removesuffix("index.html")
            if name.split("/")[-1] == "index.html"
            else name
        )
        url = urls.absolute(path)
        checks.append(verify(url, url, digest))
    for page in data["pages"].values():
        route = page["url"].removeprefix(urls.prefix)
        expected = urls.base + route
        if args.previous_base_url:
            checks.append(verify(args.previous_base_url.rstrip("/") + route, expected))
    checks.append(
        verify("http://" + urls.base.split("://", 1)[1] + "/", urls.absolute("/"))
    )
    ok = all("error" not in check for check in checks)
    print(json.dumps({"ok": ok, "checks": checks}, ensure_ascii=False, indent=2))
    return int(not ok)


if __name__ == "__main__":
    raise SystemExit(main())
