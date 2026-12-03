from collections.abc import Callable
from datetime import datetime, timezone
from hashlib import sha256
from importlib.resources import files
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from .assets import Artifacts, AssetCatalog
from .collections import (
    load_collections,
    load_data,
    load_navigation,
    resolve_navigation,
)
from .components import Components, PageComponents
from .config import load_config
from .content import Page, discover_pages
from .diagnostics import Diagnostic, ProjectError, apply_levels
from .files import dump_json, project_path
from .images import ImageMeasurement
from .html import DocumentSlots, component_tags, inject_head
from .online import TIMEOUT_SECONDS, NetworkResult
from .output import MANIFEST, write_output
from .references import References
from .scheduling import publishable
from .seo import generate, page_tags
from .templating import Renderer
from .urls import URLResolver, page_output
from .validation import Quality, validate_encoding


class BuildResult(BaseModel):
    operation: Literal["build", "check", "report"]
    as_of: datetime = Field(description="Применённый срез в UTC")
    output_written: bool = Field(description="Результат этой операции записан на диск")
    planned_output_dir: Path = Field(
        description="Настроенный каталог для записи при build"
    )
    output_dir: Path | None = Field(description="Каталог, записанный этой операцией")
    pages_built: int = Field(description="Количество отрендеренных материалов")
    assets_processed: int = Field(
        description="Количество выходных файлов ресурсов, рассчитанных сборкой"
    )
    assets_written: int = Field(
        description="Количество файлов ресурсов, записанных на диск"
    )
    diagnostics: list[Diagnostic]
    manifest_path: Path | None = Field(
        description="Путь к манифесту, записанному этой операцией"
    )
    manifest_sha256: str | None = Field(description="SHA-256 записанного манифеста")
    image_measurements: dict[str, ImageMeasurement] = Field(default_factory=dict)
    network_checks: list[NetworkResult]


class BuildResponse(BuildResult):
    ok: Literal[True]


def build(
    root: Path,
    as_of: datetime,
    *,
    write: bool = True,
    online: bool = False,
    online_timeout: float = TIMEOUT_SECONDS,
    report: bool = False,
) -> BuildResult:
    if as_of.utcoffset() is None:
        raise ProjectError("E601", "Для as_of требуется часовой пояс")
    as_of = as_of.astimezone(timezone.utc)
    config = load_config(root)
    validate_encoding(root, config)
    pages = discover_pages(root, config)
    eligible = {key: page for key, page in pages.items() if publishable(page, as_of)}
    definitions, diagnostics = load_collections(root, config, pages)
    collections = {
        name: collection.published(as_of) for name, collection in definitions.items()
    }
    data, sources = load_data(root, config)
    navigation = load_navigation(
        data,
        sources.get("navigation", root / config.paths.data / "navigation.yml"),
        pages,
    )
    registry = Components(root, config)
    assets = AssetCatalog(root, config, registry.files)
    output = Artifacts()
    renderer = Renderer(root, config)
    renderer.validate_sources(pages)
    urls = URLResolver(config)
    menu = resolve_navigation(navigation.root, eligible, urls)
    graph = {}
    runtime_data = files("afcms").joinpath("component-runtime.js").read_bytes()
    runtime = "_afcms/components.js"
    if config.build.fingerprint_assets:
        runtime = f"_afcms/{sha256(runtime_data).hexdigest()[:16]}/components.js"
    use_runtime = False
    for page in eligible.values():
        context = {
            "page": page,
            "site": config.site,
            "collections": collections,
            "data": data,
            "navigation": menu,
            "as_of": as_of,
        }
        references = References(page, eligible, urls)
        components = PageComponents(registry, assets, page.source_path)
        helpers = {
            "url_for": references.url_for,
            "canonical_url": references.canonical_url,
            "asset_url": asset_helper(assets, page),
        }
        html = renderer.render(page, context, helpers, components)
        styles, modules = components.resources()
        use_runtime |= bool(modules)
        slots = DocumentSlots(html)
        if "head" not in slots.positions:
            raise ProjectError(
                "E701",
                "Выходной HTML должен содержать закрывающий тег head",
                page.source_path,
            )
        tags = page_tags(page, config, urls, assets, slots)
        html = inject_head(
            html, slots, tags + component_tags(styles, modules, urls.path(runtime))
        )
        output.text(page_output(page.route), html, page.source_path)
        graph[page.id] = {
            "components": list(components.used),
            "references": sorted(references.ids),
            "source": page.source_path.relative_to(root).as_posix(),
            "templates": sorted(
                path.relative_to(root).as_posix()
                for path in renderer.loader.dependencies
            ),
            "url": urls.page(page.route),
        }
        diagnostics.extend(references.diagnostics)
    diagnostics.extend(renderer.diagnostics)
    if use_runtime:
        output.add(runtime, runtime_data, root / "site.yml")
    before_assets = len(output)
    assets.collect(output)
    asset_count = len(output) - before_assets + int(use_runtime)
    generate(output, list(eligible.values()), config, urls, root / "site.yml")
    quality = Quality(root, config, output)
    quality.result(
        list(eligible.values()),
        assets,
        set(registry.items),
        {component for entry in graph.values() for component in entry["components"]},
    )
    network_checks = quality.check_online(timeout=online_timeout) if online else []
    diagnostics.extend(quality.diagnostics)
    diagnostics = apply_levels(diagnostics, config.quality.levels)
    for page_id, entry in graph.items():
        entry["links"] = sorted(quality.links[page_id])
    manifest = {
        "version": 1,
        "pages": graph,
        "files": {
            name: sha256(artifact.data).hexdigest() for name, artifact in output.items()
        },
    }
    output.text(MANIFEST, dump_json(manifest), root / "site.yml")
    destination = project_path(root, config.paths.output)
    if write:
        write_output(destination, output)
    return BuildResult(
        operation="build" if write else ("report" if report else "check"),
        as_of=as_of,
        output_written=write,
        planned_output_dir=destination,
        output_dir=destination if write else None,
        pages_built=len(eligible),
        assets_processed=asset_count,
        assets_written=asset_count if write else 0,
        diagnostics=diagnostics,
        manifest_path=destination / MANIFEST if write else None,
        manifest_sha256=sha256(output[MANIFEST].data).hexdigest() if write else None,
        network_checks=network_checks,
        image_measurements=quality.image_measurements,
    )


def asset_helper(assets: AssetCatalog, page: Page) -> Callable:
    def asset_url(name: str, *, absolute: bool = False) -> str:
        return assets.url(name, page.source_path, absolute=absolute)

    return asset_url
