import re
from datetime import date, datetime
from enum import StrEnum
from pathlib import Path
from typing import Any

from pydantic import AwareDatetime, Field, field_validator, model_validator

from .config import (
    Contract,
    Identifier,
    LocalPath,
    NonEmpty,
    SiteConfig,
    Status,
    Visibility,
    validate_model,
)
from .diagnostics import ProjectError
from .files import files_under, load_yaml, project_path, read_text
from .urls import parse_route


class PageFormat(StrEnum):
    HTML_JINJA = ".html.j2"
    MARKDOWN_JINJA = ".md.j2"
    MARKDOWN = ".md"


class PageSEO(Contract):
    images: list[LocalPath] = Field(default_factory=list)
    author: NonEmpty | None = None
    title: NonEmpty | None = None
    description: str | None = None
    image: LocalPath | None = None


class FrontMatter(Contract):
    id: Identifier | None = None
    title: NonEmpty
    description: str | None = None
    layout: LocalPath | None = None
    route: str | None = None
    status: Status | None = None
    visibility: Visibility = "public"
    publish_at: AwareDatetime | None = None
    unpublish_at: AwareDatetime | None = None
    date: date | datetime | None = None
    updated: date | datetime | None = None
    image: LocalPath | None = None
    image_alt: str | None = None
    tags: list[NonEmpty] = Field(default_factory=list)
    image_profile: Identifier | None = None
    seo: PageSEO = Field(default_factory=PageSEO)
    metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("publish_at", "unpublish_at", mode="before")
    @classmethod
    def timestamp(cls, value):
        if value is not None and not isinstance(value, (str, datetime)):
            raise ValueError("ожидается время ISO 8601 с часовым поясом")
        if isinstance(value, str) and not re.match(r"^\d{4}-\d{2}-\d{2}[T ]", value):
            raise ValueError("ожидается время ISO 8601 с часовым поясом")
        return value

    @model_validator(mode="after")
    def publication_window(self):
        if (
            self.publish_at
            and self.unpublish_at
            and self.publish_at >= self.unpublish_at
        ):
            raise ValueError("publish_at должно предшествовать unpublish_at")
        return self


class Page(FrontMatter):
    id: Identifier
    explicit_id: bool
    source_path: Path
    format: PageFormat
    route: str
    status: Status
    content: str = Field(repr=False)
    body_offset: int


def split_front_matter(source: Path, text: str) -> tuple[dict, str, int]:
    lines = text.splitlines(keepends=True)
    if lines and lines[0].rstrip("\n") == "---":
        for index, line in enumerate(lines[1:], 1):
            if line.rstrip("\n") == "---":
                matter = load_yaml("".join(lines[1:index]), source, 1)
                if isinstance(matter, dict):
                    return matter, "".join(lines[index + 1 :]), index + 1
                break
    raise ProjectError(
        "E201", "Ожидается объект Front Matter между строками ---", source, 1
    )


def read_page(
    source: Path, relative: str, format: PageFormat, config: SiteConfig
) -> Page:
    matter, body, offset = split_front_matter(source, read_text(source))
    fields = validate_model(FrontMatter, matter, source, 2)
    stem = relative.removesuffix(format)
    default_route = stem.removesuffix("/index") if stem != "index" else "/"
    try:
        route = parse_route(
            fields.route if fields.route is not None else default_route,
            config.build.trailing_slash,
        )
    except ValueError as error:
        raise ProjectError("E202", str(error), source, 2) from error
    derived_id = re.sub("[^a-z0-9]+", "-", stem.lower()).strip("-")
    return validate_model(
        Page,
        {
            **fields.model_dump(),
            "id": fields.id or derived_id,
            "explicit_id": fields.id is not None,
            "source_path": source,
            "format": format,
            "route": route,
            "status": fields.status or config.publishing.default_status,
            "content": body,
            "body_offset": offset,
        },
        source,
        2,
    )


def discover_pages(root: Path, config: SiteConfig) -> dict[str, Page]:
    content = project_path(root, config.paths.content)
    pages: dict[str, Page] = {}
    routes: dict[str, Page] = {}
    for source in files_under(content):
        relative = source.relative_to(content).as_posix()
        if relative.startswith("snippets/"):
            continue
        for format in PageFormat:
            if relative.endswith(format):
                page = read_page(source, relative, format, config)
                if page.id in pages:
                    raise ProjectError(
                        "E203",
                        f"Повторный ID {page.id}, первый источник {pages[page.id].source_path}",
                        source,
                    )
                if page.route in routes:
                    raise ProjectError(
                        "E204",
                        f"Повторный маршрут {page.route}, первый источник {routes[page.route].source_path}",
                        source,
                    )
                pages[page.id] = routes[page.route] = page
                break
    return pages
