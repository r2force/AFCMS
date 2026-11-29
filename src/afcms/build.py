from collections.abc import Callable
from datetime import datetime
from hashlib import sha256
from importlib.resources import files
from pathlib import Path

from pydantic import BaseModel

from .assets import Artifacts, AssetCatalog
from .collections import load_collections, load_data, load_navigation
from .components import Components, PageComponents
from .config import load_config
from .content import Page, discover_pages
from .diagnostics import CheckError, Diagnostic, ProjectError
from .files import dump_json, project_path
from .html import DocumentSlots, component_tags, inject_head
from .output import MANIFEST, write_output
from .references import References
from .scheduling import publishable
from .seo import generate, page_tags
from .templating import Renderer
from .urls import URLResolver, page_output
from .validation import Quality, validate_encoding


class BuildResult(BaseModel):
    output_dir: Path
    pages_built: int
    assets_written: int
    diagnostics: list[Diagnostic]
    manifest_path: Path


def build(
    root: Path, as_of: datetime, *, write: bool = True, online: bool = False
) -> BuildResult:
    if as_of.utcoffset() is None:
        raise ProjectError("E601", "Для as_of требуется часовой пояс")
    config = load_config(root)
    validate_encoding(root, config)
    pages = discover_pages(root, config)
    eligible = {key: page for key, page in pages.items() if publishable(page, as_of)}
    collections = load_collections(root, config, pages, eligible)
    data = load_data(root, config)
    navigation = load_navigation(root, config, data, pages, eligible)
    registry = Components(root, config)
    assets = AssetCatalog(root, config, registry.files)
    output = Artifacts()
    renderer = Renderer(root, config)
    renderer.validate_sources(pages)
    urls = URLResolver(config)
    graph = {}
    diagnostics = []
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
            "navigation": navigation,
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
    if online:
        quality.check_online()
    diagnostics.extend(quality.diagnostics)
    diagnostics = [
        item.model_copy(
            update={"severity": config.quality.levels.get(item.code, item.severity)}
        )
        for item in diagnostics
        if config.quality.levels.get(item.code) != "off"
    ]
    if any(item.severity == "error" for item in diagnostics):
        raise CheckError(diagnostics)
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
        output_dir=destination,
        pages_built=len(eligible),
        assets_written=asset_count,
        diagnostics=diagnostics,
        manifest_path=destination / MANIFEST,
    )


def asset_helper(assets: AssetCatalog, page: Page) -> Callable:
    def asset_url(name: str, *, absolute: bool = False) -> str:
        return assets.url(name, page.source_path, absolute=absolute)

    return asset_url
