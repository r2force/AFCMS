from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from tempfile import NamedTemporaryFile

from .build import BuildResponse
from .collections import (
    Collection,
    CollectionSpec,
    Navigation,
    load_collections,
    load_data,
    load_navigation,
    resolve_navigation,
)
from .components import Components, ComponentSpec
from .config import SiteConfig, load_config
from .content import FrontMatter, Page, discover_pages
from .diagnostics import Diagnostic, ProjectError, apply_levels
from .files import dump_json, files_under, project_path
from .images import load_profiles
from .scheduling import publishable
from .urls import URLResolver
from .validation import validate_encoding


@dataclass
class Project:
    root: Path
    config: SiteConfig
    pages: dict[str, Page]
    components: Components
    collections: dict[str, Collection]
    diagnostics: list[Diagnostic]
    navigation: Navigation
    navigation_source: Path | None

    @classmethod
    def load(cls, root: Path):
        config = load_config(root)
        validate_encoding(root, config)
        pages = discover_pages(root, config)
        collections, diagnostics = load_collections(root, config, pages)
        data, sources = load_data(root, config)
        source = sources.get("navigation")
        navigation = load_navigation(
            data, source or root / config.paths.data / "navigation.yml", pages
        )
        load_profiles(root, config)
        return cls(
            root,
            config,
            pages,
            Components(root, config),
            collections,
            diagnostics,
            navigation,
            source,
        )

    def relative(self, path: Path) -> str:
        return path.relative_to(self.root).as_posix()

    def summary(self) -> dict:
        urls = URLResolver(self.config)
        layouts = self.root / self.config.paths.design / "layouts"
        return {
            "version": 1,
            "site": {
                "name": self.config.site.name,
                "base_url": self.config.site.base_url,
            },
            "paths": self.config.paths.model_dump(),
            "content_types": sorted(
                {
                    entry.source_path.relative_to(
                        self.root / self.config.paths.content
                    ).parts[0]
                    for entry in self.pages.values()
                    if len(
                        entry.source_path.relative_to(
                            self.root / self.config.paths.content
                        ).parts
                    )
                    > 1
                }
            ),
            "pages": [
                {
                    "id": page.id,
                    "title": page.title,
                    "route": page.route,
                    "url": urls.page(page.route),
                    "format": page.format,
                    "source": self.relative(page.source_path),
                    "status": page.status,
                    "visibility": page.visibility,
                    "tags": page.tags,
                    "layout": (page.layout or self.config.site.default_layout)
                    if page.format != ".html.j2"
                    else None,
                }
                for page in sorted(self.pages.values(), key=lambda item: item.id)
            ],
            "layouts": [
                {
                    "name": path.relative_to(layouts)
                    .as_posix()
                    .removesuffix(".html.j2"),
                    "source": self.relative(path),
                }
                for path in files_under(layouts)
                if path.name.endswith(".html.j2")
            ],
            "components": [
                {
                    "name": name,
                    "description": component.spec.description,
                    "source": self.relative(component.source),
                    "schema": self.relative(
                        component.source.parent / component.spec.schema_path
                    ),
                    "examples": [
                        self.relative(path)
                        for path in files_under(component.source.parent / "examples")
                        if path.suffix in {".md", ".j2"}
                    ],
                    "dependencies": component.spec.dependencies,
                }
                for name, component in sorted(self.components.items.items())
            ],
            "assets": [
                {
                    "source": self.relative(path),
                    "name": path.relative_to(
                        self.root / self.config.paths.assets
                    ).as_posix(),
                }
                for path in files_under(self.root / self.config.paths.assets)
            ],
            "collections": [
                self.relative(collection.source)
                for collection in self.collections.values()
            ],
            "commands": ["afcms validate", "afcms check", "afcms build"],
        }

    def collection_items(self) -> list[dict]:
        return [
            {"name": name, "source": self.relative(collection.source)}
            for name, collection in sorted(self.collections.items())
        ]

    def quality_diagnostics(self) -> list[dict]:
        return [
            item.model_dump()
            for item in apply_levels(self.diagnostics, self.config.quality.levels)
        ]

    def inspect_collection(self, name: str, as_of: datetime) -> dict:
        collection = self.collections.get(name)
        if collection is None:
            raise ProjectError("E803", f"Коллекция {name} не найдена")
        return {
            "name": name,
            "source": self.relative(collection.source),
            "as_of": as_of.isoformat(),
            **collection.inspect(as_of),
        }

    def inspect_navigation(self, as_of: datetime) -> dict:
        eligible = {
            key: page for key, page in self.pages.items() if publishable(page, as_of)
        }
        resolved = resolve_navigation(
            self.navigation.root, eligible, URLResolver(self.config)
        )
        return {
            "source": self.relative(self.navigation_source)
            if self.navigation_source
            else None,
            "as_of": as_of.isoformat(),
            "items": self.navigation.model_dump(mode="json", exclude_unset=True),
            "resolved": [item.model_dump(mode="json") for item in resolved],
        }

    def inspect(self, kind: str, name: str) -> dict:
        listing = self.summary()
        key = "id" if kind == "page" else "name"
        for item in listing[kind + "s"]:
            if item[key] != name:
                continue
            if kind == "page":
                item["front_matter"] = self.pages[name].model_dump(
                    mode="json",
                    include=set(FrontMatter.model_fields),
                )
            if kind == "component":
                component = self.components.items[name]
                item["parameters"] = component.validator.schema
                item["contract"] = component.spec.model_dump(mode="json", by_alias=True)
            return item
        raise ProjectError("E803", f"Сущность {name} не найдена")

    def search(self, query: str, limit: int) -> list[dict]:
        needle = query.casefold()
        matches = []
        for page in sorted(self.pages.values(), key=lambda item: item.id):
            if any(
                needle in value.casefold()
                for value in (page.id, page.title, page.description or "", *page.tags)
            ):
                matches.append(
                    {
                        "id": page.id,
                        "title": page.title,
                        "source": self.relative(page.source_path),
                    }
                )
                continue
            for line, text in enumerate(
                page.content.splitlines(), page.body_offset + 1
            ):
                if needle in text.casefold():
                    matches.append(
                        {
                            "id": page.id,
                            "title": page.title,
                            "source": self.relative(page.source_path),
                            "line": line,
                            "excerpt": text.strip()[:200],
                        }
                    )
                    break
        return matches[:limit]


def write_index(project: Project, summary: dict) -> Path:
    target = project_path(project.root, ".cms/index.json")
    target.parent.mkdir(parents=True, exist_ok=True)
    temp = None
    try:
        with NamedTemporaryFile(
            mode="w", encoding="utf-8", newline="\n", dir=target.parent, delete=False
        ) as handle:
            temp = Path(handle.name)
            handle.write(dump_json(summary))
        temp.replace(target)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)
    return target


CONTRACT_MODELS = {
    "site": SiteConfig,
    "front_matter": FrontMatter,
    "component": ComponentSpec,
    "collection": CollectionSpec,
    "navigation": Navigation,
    "build_result": BuildResponse,
}


def contracts() -> dict:
    return {name: model.model_json_schema() for name, model in CONTRACT_MODELS.items()}
