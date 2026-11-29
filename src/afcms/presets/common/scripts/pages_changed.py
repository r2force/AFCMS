"""Сравнить локальный и опубликованный манифесты GitHub Pages."""

import json
import os
from pathlib import Path
from urllib.error import URLError
from urllib.request import Request, urlopen

import yaml


def main():
    with Path("site.yml").open(encoding="utf-8") as file:
        config = yaml.safe_load(file)
    changed = True
    if os.environ["AFCMS_SCHEDULED"] == "true":
        if not config.get("publishing", {}).get("scheduler_enabled", True):
            changed = False
        else:
            manifest = Path(os.environ["AFCMS_MANIFEST_PATH"])
            local = json.loads(manifest.read_text(encoding="utf-8"))
            url = config["site"]["base_url"].rstrip("/") + "/_afcms/manifest.json"
            try:
                request = Request(url, headers={"Cache-Control": "no-cache"})
                with urlopen(request, timeout=10) as response:
                    deployed = json.load(response)
                changed = deployed.get("files") != local["files"]
            except (URLError, OSError, ValueError, AttributeError):
                print("Опубликованный манифест недоступен, будет выполнена публикация.")
    with Path(os.environ["GITHUB_OUTPUT"]).open(
        "a", encoding="utf-8", newline="\n"
    ) as file:
        file.write(f"changed={str(changed).lower()}\n")


if __name__ == "__main__":
    main()
