import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Annotated, Literal

from pydantic import AfterValidator, Field, RootModel, TypeAdapter

from .config import (
    Contract,
    Identifier,
    LocalPath,
    NonEmpty,
    SiteConfig,
    validate_model,
)
from .content import Page
from .diagnostics import Diagnostic, ProjectError
from .files import files_under, http_url, load_yaml, project_path, read_text
from .scheduling import public_exclusion
from .urls import URLResolver


class CollectionSpec(Contract):
    ids: list[Identifier] = Field(default_factory=list)
    paths: list[LocalPath] = Field(default_factory=list)
    order: Literal["id", "title", "date_desc"] = "id"


class NavigationItem(Contract):
    label: NonEmpty
    children: list["NavigationEntry"] = Field(default_factory=list)


class NavigationPage(NavigationItem):
    id: Identifier


class NavigationLink(NavigationItem):
    href: Annotated[
        str, Field(pattern=r"^[Hh][Tt][Tt][Pp][Ss]?://"), AfterValidator(http_url)
    ]


class NavigationGroup(NavigationItem):
    type: Literal["group"]
    children: list["NavigationEntry"] = Field(min_length=1)


NavigationEntry = NavigationPage | NavigationLink | NavigationGroup
for model in (NavigationItem, NavigationPage, NavigationLink, NavigationGroup):
    model.model_rebuild()


class Navigation(RootModel[list[NavigationEntry]]):
    pass


class ResolvedNavigationItem(Contract):
    label: str
    id: str | None = None
    href: str | None = None
    children: list["ResolvedNavigationItem"]


def load_navigation(data: dict, source: Path, pages: dict[str, Page]) -> Navigation:
    navigation = validate_model(Navigation, data.get("navigation", []), source)
    pending = list(navigation.root)
    while pending:
        item = pending.pop()
        if isinstance(item, NavigationPage) and (
            item.id not in pages or not pages[item.id].explicit_id
        ):
            raise ProjectError(
                "E206",
                f"Навигации нужен явный ID существующей страницы: {item.id}",
                source,
            )
        pending.extend(reversed(item.children))
    return navigation


def resolve_navigation(
    items: list[NavigationEntry],
    eligible: dict[str, Page],
    urls: URLResolver,
) -> list[ResolvedNavigationItem]:
    resolved = []
    for item in items:
        page = None
        if isinstance(item, NavigationPage):
            page = eligible.get(item.id)
            if page is None or page.visibility != "public":
                continue
        children = resolve_navigation(item.children, eligible, urls)
        if isinstance(item, NavigationGroup) and not children:
            continue
        resolved.append(
            ResolvedNavigationItem(
                label=item.label,
                id=page.id if page else None,
                href=urls.page(page.route) if page else getattr(item, "href", None),
                children=children,
            )
        )
    return resolved


def load_data(root: Path, config: SiteConfig) -> tuple[dict, dict[str, Path]]:
    directory = project_path(root, config.paths.data)
    data = {}
    sources = {}
    for source in files_under(directory):
        if source.parent != directory or source.suffix not in {
            ".yml",
            ".yaml",
            ".json",
        }:
            continue
        if source.stem in data:
            other = sources[source.stem]
            raise ProjectError(
                "E206",
                f"Повторное имя данных {source.stem!r}: {other.relative_to(root)} и {source.relative_to(root)}",
                source,
            )
        contents = read_text(source)
        try:
            data[source.stem] = (
                json.loads(contents)
                if source.suffix == ".json"
                else load_yaml(contents, source)
            )
        except json.JSONDecodeError as error:
            raise ProjectError(
                "E103", "Некорректный JSON в файле данных", source, error.lineno
            ) from error
        sources[source.stem] = source
    return data, sources


@dataclass
class Collection:
    source: Path
    spec: CollectionSpec
    matches: list[Page]

    def published(self, as_of: datetime) -> list[Page]:
        return [page for page in self.matches if public_exclusion(page, as_of) is None]

    def inspect(self, as_of: datetime) -> dict:
        exclusions = {
            page.id: reason
            for page in self.matches
            if (reason := public_exclusion(page, as_of)) is not None
        }
        published = [page.id for page in self.matches if page.id not in exclusions]
        empty_reason = (
            None if published else "no_publications" if self.matches else "no_matches"
        )
        return {
            "selectors": self.spec.model_dump(mode="json"),
            "matched_ids": sorted(page.id for page in self.matches),
            "published_ids": published,
            "excluded": [
                {"id": key, "reason": reason}
                for key, reason in sorted(exclusions.items())
            ],
            "empty_reason": empty_reason,
        }


def load_collections(
    root: Path,
    config: SiteConfig,
    pages: dict[str, Page],
) -> tuple[dict[str, Collection], list[Diagnostic]]:
    content = project_path(root, config.paths.content)
    collection_root = project_path(root, f"{config.paths.data}/collections")
    collections = {}
    diagnostics = []
    source_paths = {
        page.id: page.source_path.relative_to(content) for page in pages.values()
    }
    for source in files_under(collection_root):
        if source.suffix not in {".yml", ".yaml"}:
            continue
        try:
            name = TypeAdapter(Identifier).validate_python(source.stem)
        except ValueError as error:
            raise ProjectError("E206", "Некорректное имя коллекции", source) from error
        if name in collections:
            raise ProjectError("E206", f"Повторное имя коллекции: {name}", source)
        spec = validate_model(
            CollectionSpec, load_yaml(read_text(source), source), source
        )
        matches = set(spec.ids)
        for page_id in spec.ids:
            if page_id not in pages or not pages[page_id].explicit_id:
                raise ProjectError(
                    "E206",
                    f"Коллекции нужен явный ID существующей страницы: {page_id}",
                    source,
                )
        for path in dict.fromkeys(spec.paths):
            matched = {
                page_id
                for page_id, relative in source_paths.items()
                if relative.is_relative_to(path)
            }
            if not matched:
                diagnostics.append(
                    Diagnostic(
                        code="W711",
                        severity="warning",
                        file=str(source),
                        message=f"Пути коллекции {name!r} не соответствует ни один исходный материал: {path}",
                    )
                )
            matches.update(matched)
        ordered = [pages[page_id] for page_id in sorted(matches)]
        if spec.order == "title":
            ordered.sort(key=lambda page: page.title.casefold())
        elif spec.order == "date_desc":
            ordered.sort(key=ordering_date, reverse=True)
        collections[name] = Collection(source, spec, ordered)
    return collections, diagnostics


def ordering_date(page: Page) -> str:
    date = page.date
    if isinstance(date, datetime) and date.utcoffset() is not None:
        date = date.astimezone(timezone.utc)
    return date.isoformat() if date else ""
