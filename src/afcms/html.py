import json
from html import escape
from html.parser import HTMLParser


class DocumentSlots(HTMLParser):
    def __init__(self, html: str):
        super().__init__()
        self.positions = {}
        self.offsets = [0]
        self.tags: set[str] = set()
        self.keys: set[str] = set()
        self.json_ld = False
        for line in html.split("\n")[:-1]:
            self.offsets.append(self.offsets[-1] + len(line) + 1)
        self.feed(html)
        self.close()

    def handle_starttag(self, tag, attrs):
        if "head" in self.positions:
            return
        self.tags.add(tag)
        attributes = dict(attrs)
        if tag == "link" and (attributes.get("rel") or "").lower() == "canonical":
            self.keys.add("canonical")
        if tag == "meta":
            name = attributes.get("name") or attributes.get("property")
            if name:
                self.keys.add(name.lower())
        if tag == "script" and attributes.get("type") == "application/ld+json":
            self.json_ld = True

    def handle_endtag(self, tag):
        if tag in {"head", "body"} and tag not in self.positions:
            line, column = self.getpos()
            self.positions[tag] = self.offsets[line - 1] + column


def script_json(value) -> str:
    return json.dumps(
        value, ensure_ascii=False, sort_keys=True, allow_nan=False
    ).replace("<", "\\u003c")


def component_tags(
    styles: list[str], modules: dict[str, list[str]], runtime: str
) -> str:
    tags = [
        f'<link rel="stylesheet" href="{escape(style, quote=True)}">'
        for style in styles
    ]
    if modules:
        tags.extend(
            [
                f'<script id="afcms-component-modules" type="application/json">{script_json(list(modules.items()))}</script>',
                f'<script type="module" src="{escape(runtime, quote=True)}"></script>',
            ]
        )
    return "".join(tags)


def inject_head(html: str, slots: DocumentSlots, tags: str) -> str:
    position = slots.positions.get("head")
    if position is None:
        return html
    return html[:position] + tags + html[position:]
