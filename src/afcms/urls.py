import re
from urllib.parse import quote, urlsplit

from .config import SiteConfig

SEGMENT = re.compile(r"[a-z0-9][a-z0-9_-]*", re.IGNORECASE | re.ASCII)


def parse_route(value: str, trailing_slash: bool) -> str:
    if value == "/":
        return value
    parts = value.removeprefix("/").removesuffix("/").split("/")
    if any(not SEGMENT.fullmatch(part) for part in parts):
        raise ValueError(
            "маршрут должен содержать сегменты из букв ASCII, цифр, дефисов и подчёркиваний"
        )
    return (
        "/" + "/".join(part.lower() for part in parts) + ("/" if trailing_slash else "")
    )


def page_output(route: str) -> str:
    if route.endswith("/"):
        return route.lstrip("/") + "index.html"
    return route.lstrip("/") + ".html"


class URLResolver:
    def __init__(self, config: SiteConfig):
        self.base = config.site.base_url
        self.prefix = urlsplit(self.base).path

    def path(self, public_path: str) -> str:
        return self.prefix + "/" + quote(public_path.lstrip("/"), safe="/")

    def absolute(self, public_path: str) -> str:
        return self.base + "/" + quote(public_path.lstrip("/"), safe="/")

    def page(self, route: str, *, absolute: bool = False) -> str:
        public = route if route.endswith("/") else page_output(route)
        return self.absolute(public) if absolute else self.path(public)
