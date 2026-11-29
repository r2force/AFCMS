import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from pydantic import Field, TypeAdapter

from .config import Contract, Identifier, LocalPath, SiteConfig, validate_model
from .content import Page
from .diagnostics import ProjectError
from .files import files_under, load_yaml, project_path, read_text


class CollectionSpec(Contract):
    ids: list[Identifier] = Field(default_factory=list)
    paths: list[LocalPath] = Field(default_factory=list)
    order: Literal["id", "title", "date_desc"] = "id"


class NavigationItem(Contract):
    id: Identifier
    label: str


class Navigation(Contract):
    items: list[NavigationItem]


def load_navigation(
    root: Path,
    config: SiteConfig,
    data: dict,
    pages: dict[str, Page],
    eligible: dict[str, Page],
) -> list[NavigationItem]:
    source = project_path(root, f"{config.paths.data}/navigation.yml")
    navigation = validate_model(
        Navigation, {"items": data.get("navigation", [])}, source
    )
    for item in navigation.items:
        if item.id not in pages or not pages[item.id].explicit_id:
            raise ProjectError(
                "E206",
                f"Навигации нужен явный ID существующей страницы: {item.id}",
                source,
            )
    return [
        item
        for item in navigation.items
        if item.id in eligible and eligible[item.id].visibility == "public"
    ]


def load_data(root: Path, config: SiteConfig) -> dict:
    directory = project_path(root, config.paths.data)
    data = {}
    for source in files_under(directory):
        if source.parent != directory or source.suffix not in {
            ".yml",
            ".yaml",
            ".json",
        }:
            continue
        if source.stem in data:
            raise ProjectError(
                "E206", f"Повторное имя файла данных: {source.stem}", source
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
    return data


def load_collections(
    root: Path, config: SiteConfig, pages: dict[str, Page], eligible: dict[str, Page]
):
    content = project_path(root, config.paths.content)
    collection_root = project_path(root, f"{config.paths.data}/collections")
    collections = {}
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
        for page_id in spec.ids:
            if page_id not in pages or not pages[page_id].explicit_id:
                raise ProjectError(
                    "E206",
                    f"Коллекции нужен явный ID существующей страницы: {page_id}",
                    source,
                )
        matches = [
            page
            for page in eligible.values()
            if page.visibility == "public"
            and (
                page.id in spec.ids
                or any(
                    page.source_path.relative_to(content).is_relative_to(path)
                    for path in spec.paths
                )
            )
        ]
        if spec.order == "title":
            matches.sort(key=lambda page: (page.title.casefold(), page.id))
        elif spec.order == "date_desc":
            matches.sort(key=lambda page: page.id)
            matches.sort(key=ordering_date, reverse=True)
        else:
            matches.sort(key=lambda page: page.id)
        collections[name] = matches
    return collections


def ordering_date(page: Page) -> str:
    date = page.date
    if isinstance(date, datetime) and date.utcoffset() is not None:
        date = date.astimezone(timezone.utc)
    return date.isoformat() if date else ""
