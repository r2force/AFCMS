import json
from dataclasses import dataclass
from html import escape
from pathlib import Path
from typing import Literal

from jsonschema import Draft202012Validator, SchemaError
from markupsafe import Markup
from pydantic import Field
from referencing import Registry
from referencing.exceptions import Unresolvable

from .assets import AssetCatalog
from .config import Contract, Identifier, LocalPath, SiteConfig, validate_model
from .diagnostics import ProjectError
from .files import files_under, load_yaml, project_path, read_text


class ComponentAssets(Contract):
    css: list[LocalPath] = Field(default_factory=list)
    js: list[LocalPath] = Field(default_factory=list)
    files: list[LocalPath] = Field(default_factory=list)


class ComponentSpec(Contract):
    api_version: Literal[1]
    name: Identifier
    description: str = ""
    entrypoint: LocalPath = "template.html.j2"
    schema_path: LocalPath = Field("schema.json", alias="schema")
    assets: ComponentAssets = Field(default_factory=ComponentAssets)
    dependencies: list[Identifier] = Field(default_factory=list)


@dataclass
class Component:
    spec: ComponentSpec
    source: Path
    validator: Draft202012Validator

    @property
    def entrypoint(self) -> str:
        return f"components/{self.spec.name}/{self.spec.entrypoint}"


class Components:
    def __init__(self, root: Path, config: SiteConfig):
        self.root = project_path(root, config.paths.components)
        self.items: dict[str, Component] = {}
        self.files: dict[str, Path] = {}
        self.dependencies: dict[str, tuple[str, ...]] = {}
        for source in files_under(self.root):
            if source.name == "component.yml" and source.parent.parent == self.root:
                self.add(source)
        for name in self.items:
            self.closure(name, ())

    def add(self, source: Path):
        spec = validate_model(
            ComponentSpec, load_yaml(read_text(source), source), source
        )
        if spec.name != source.parent.name:
            raise ProjectError(
                "E401", "Имя компонента должно совпадать с именем каталога", source
            )
        path = project_path(source.parent, spec.schema_path)
        try:
            schema = json.loads(read_text(path))
            Draft202012Validator.check_schema(schema)
        except (json.JSONDecodeError, SchemaError) as error:
            raise ProjectError(
                "E402", "Некорректная JSON Schema параметров компонента", path
            ) from error
        if (
            not isinstance(schema, dict)
            or schema.get("type") != "object"
            or schema.get("additionalProperties") is not False
        ):
            raise ProjectError(
                "E402",
                "Схема должна объявлять объект с additionalProperties: false",
                path,
            )
        self.items[spec.name] = Component(
            spec, source, Draft202012Validator(schema, registry=Registry())
        )
        entrypoint = project_path(source.parent, spec.entrypoint)
        if not entrypoint.is_file() or not spec.entrypoint.endswith(".html.j2"):
            raise ProjectError(
                "E403", "Не найден HTML entrypoint компонента", entrypoint
            )
        for kind, names in spec.assets:
            for name in names:
                key = f"{spec.name}/{name}"
                asset = project_path(source.parent, name)
                valid_type = kind == "files" or asset.suffix in (
                    (".js", ".mjs") if kind == "js" else (".css",)
                )
                if not valid_type or not asset.is_file() or key in self.files:
                    raise ProjectError(
                        "E404",
                        "Отсутствующий, повторный или неподдерживаемый ресурс компонента",
                        asset,
                    )
                self.files[key] = asset

    def closure(self, name: str, stack: tuple[str, ...]) -> tuple[str, ...]:
        if name in stack or name not in self.items:
            source = self.items[stack[-1]].source if stack else self.root
            message = (
                "Цикл зависимостей" if name in stack else "Неизвестная зависимость"
            )
            raise ProjectError(
                "E405", f"{message} компонента: {' → '.join((*stack, name))}", source
            )
        if name not in self.dependencies:
            chain: dict[str, None] = {}
            for dependency in self.items[name].spec.dependencies:
                chain.update(dict.fromkeys(self.closure(dependency, (*stack, name))))
            chain[name] = None
            self.dependencies[name] = tuple(chain)
        return self.dependencies[name]


class PageComponents:
    def __init__(self, registry: Components, assets: AssetCatalog, source: Path):
        self.registry = registry
        self.assets = assets
        self.source = source
        self.used: dict[str, None] = {}
        self.stack: list[str] = []
        self.placeholders: list[str] = []
        self.scope = ""
        self.markdown_mode = False

    def render(self, name: str, render_template, props: dict):
        if name not in self.registry.items or name in self.stack:
            raise ProjectError(
                "E406", f"Неизвестный или рекурсивный компонент: {name}", self.source
            )
        component = self.registry.items[name]
        try:
            problem = next(component.validator.iter_errors(props), None)
        except Unresolvable as error:
            raise ProjectError(
                "E402", "В схеме компонента не разрешилась ссылка", component.source
            ) from error
        if problem is not None:
            field = ".".join(map(str, problem.absolute_path))
            raise ProjectError(
                "E407",
                f"Компонент {name}: параметры нарушают {problem.validator} ({field or 'объект'})",
                self.source,
            )
        try:
            payload = json.dumps(
                props, sort_keys=True, ensure_ascii=False, allow_nan=False
            )
        except (TypeError, ValueError) as error:
            raise ProjectError(
                "E407",
                f"Компонент {name}: параметры должны быть JSON-совместимыми",
                self.source,
            ) from error
        self.used.update(dict.fromkeys(self.registry.dependencies[name]))
        outer_mode = self.markdown_mode
        self.markdown_mode = False
        self.stack.append(name)
        try:
            body = render_template(component.entrypoint, props)
        finally:
            self.stack.pop()
            self.markdown_mode = outer_mode
        html = f'<div data-afcms-component="{name}" data-afcms-props="{escape(payload, quote=True)}">{body}</div>'
        if not outer_mode:
            return Markup(html)
        index = len(self.placeholders)
        token = f"AFCMSCOMPONENT{self.scope}X{index}END"
        self.placeholders.append(html)
        return f"\n\n{token}\n\n"

    def resources(self) -> tuple[list[str], dict[str, list[str]]]:
        styles = []
        modules = {}
        for name in self.used:
            spec = self.registry.items[name].spec
            urls = {
                kind: [
                    self.assets.url(f"{name}/{path}", self.source, "_components")
                    for path in paths
                ]
                for kind, paths in spec.assets
            }
            styles.extend(urls["css"])
            if urls["js"]:
                modules[name] = urls["js"]
        return styles, modules
