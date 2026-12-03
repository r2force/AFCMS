import re
from hashlib import sha256
from pathlib import Path

from jinja2 import (
    BaseLoader,
    StrictUndefined,
    TemplateError,
    TemplateNotFound,
    TemplateSyntaxError,
)
from jinja2.sandbox import SandboxedEnvironment
from markdown_it import MarkdownIt
from markupsafe import Markup

from .components import PageComponents
from .config import SiteConfig
from .content import Page, PageFormat
from .diagnostics import Diagnostic, ProjectError
from .legacy import clean_markup
from .files import files_under, project_path, read_text
from .urls import URLResolver


class SiteLoader(BaseLoader):
    def __init__(self, root: Path, config: SiteConfig):
        self.roots = {
            "layouts": project_path(root, config.paths.design) / "layouts",
            "partials": project_path(root, config.paths.design) / "partials",
            "macros": project_path(root, config.paths.design) / "macros",
            "snippets": project_path(root, config.paths.content) / "snippets",
            "components": project_path(root, config.paths.components),
        }
        self.pages: dict[str, Page] = {}
        self.dependencies: set[Path] = set()

    def get_source(self, environment, template):
        if template in self.pages:
            page = self.pages[template]
            return "\n" * page.body_offset + page.content, str(page.source_path), None
        scope, _, name = template.partition("/")
        if scope not in self.roots or not name.endswith((".j2", ".md", ".html")):
            raise TemplateNotFound(template)
        root = self.roots[scope]
        if root.is_symlink():
            raise ProjectError("E105", "Символическая ссылка в пути шаблона", root)
        path = project_path(root, name)
        if not path.is_file():
            raise TemplateNotFound(template)
        self.dependencies.add(path)
        return read_text(path), str(path), None


def markdown_escape(value) -> str:
    escaped = re.sub(
        r"([!\x22#\x24%&\x27()*+,\-./:;<=>?@\[\\\]^_`{|}~])", r"\\\1", str(value)
    )
    return " ".join(escaped.splitlines())


class Renderer:
    def __init__(self, root: Path, config: SiteConfig):
        self.diagnostics = []
        self.config = config
        self.urls = URLResolver(config)
        self.loader = SiteLoader(root, config)
        self.markdown = MarkdownIt("commonmark", {"html": config.build.markdown_html})
        self.markdown.core.ruler.after("inline", "afcms_links", self.markdown_links)
        self.html_environment = self.environment(autoescape=True)
        self.md_environment = self.environment(autoescape=False)

    def environment(self, *, autoescape: bool):
        environment = SandboxedEnvironment(
            loader=self.loader,
            undefined=StrictUndefined,
            autoescape=autoescape,
            cache_size=0,
            keep_trailing_newline=True,
        )
        environment.globals.clear()
        del environment.filters["random"]
        environment.filters["md_escape"] = markdown_escape
        return environment

    def validate_sources(self, pages: dict[str, Page]):
        for page in pages.values():
            if page.format != PageFormat.MARKDOWN:
                self.compile_template(
                    page.source_path,
                    "\n" * page.body_offset + page.content,
                    page.format,
                )
        for root in self.loader.roots.values():
            for path in files_under(root):
                if path.suffix == ".j2":
                    format = (
                        PageFormat.MARKDOWN_JINJA
                        if path.name.endswith(".md.j2")
                        else PageFormat.HTML_JINJA
                    )
                    self.compile_template(path, read_text(path), format)

    def compile_template(self, path: Path, text: str, format: PageFormat):
        environment = (
            self.md_environment
            if format == PageFormat.MARKDOWN_JINJA
            else self.html_environment
        )
        try:
            environment.compile(text, filename=str(path))
        except TemplateError as error:
            raise self.template_error(error, path) from error

    def markdown_links(self, state):
        prefix = self.urls.prefix
        for block in state.tokens:
            for token in block.children or []:
                attribute = {"link_open": "href", "image": "src"}.get(token.type)
                if (
                    token.type == "image"
                    and (src := token.attrGet("src"))
                    and src.startswith("asset:")
                ):
                    token.attrSet(
                        "src", state.env["asset_url"](src.removeprefix("asset:"))
                    )
                    continue
                if (
                    prefix
                    and attribute
                    and (url := token.attrGet(attribute))
                    and url.startswith("/")
                    and not url.startswith("//")
                ):
                    if url != prefix and not url.startswith(
                        (prefix + "/", prefix + "#", prefix + "?")
                    ):
                        token.attrSet(attribute, prefix + url)

    def audit_markup(self, page, body, *, markdown, source=False):
        if not self.config.quality.legacy_markup:
            return
        try:
            cleaned = clean_markup(body, markdown=markdown)
        except ValueError as error:
            raise ProjectError("E713", str(error), page.source_path) from error
        if body == cleaned:
            return
        before = body.splitlines()
        after = cleaned.splitlines()
        changed = next(
            (n for n, pair in enumerate(zip(before, after)) if pair[0] != pair[1]),
            min(len(before), len(after)),
        )
        fragment = before[min(changed, len(before) - 1)].strip()[:160]
        self.diagnostics.append(
            Diagnostic(
                code="W713",
                severity="warning",
                file=str(page.source_path),
                line=page.body_offset + changed + 1 if source else None,
                message=f"Устаревшая разметка материала: {fragment}",
                hint="Посмотрите diff команды python scripts/clean_legacy_markup.py перед записью.",
            )
        )

    def render(
        self, page: Page, context: dict, helpers: dict, components: PageComponents
    ) -> str:
        name = f"_page/{page.id}"
        self.loader.pages[name] = page
        self.loader.dependencies.clear()
        components.scope = sha256((page.id + page.content).encode("utf-8")).hexdigest()[
            :16
        ]

        def render_template(template, props):
            return self.html_environment.get_template(template).render(
                context, props=props
            )

        def component(name: str, /, **props):
            return components.render(name, render_template, props)

        for environment in (self.html_environment, self.md_environment):
            environment.globals.update(helpers, component=component)
        try:
            if page.format == PageFormat.HTML_JINJA:
                template = self.html_environment.get_template(name)
                if not self.config.quality.legacy_markup:
                    return template.render(context).lstrip("\n")
                self.audit_markup(page, page.content, markdown=False, source=True)
                render_context = template.new_context(context)
                blocks = render_context.blocks.get("content")
                if blocks:
                    original = blocks[0]

                    def audited(ctx):
                        fragment = "".join(original(ctx))
                        self.audit_markup(page, fragment, markdown=False)
                        yield fragment

                    blocks[0] = audited
                return "".join(template.root_render_func(render_context)).lstrip("\n")
            body = page.content
            if page.format == PageFormat.MARKDOWN_JINJA:
                components.markdown_mode = True
                body = self.md_environment.get_template(name).render(context)
                components.markdown_mode = False
            self.audit_markup(
                page, body, markdown=True, source=page.format == PageFormat.MARKDOWN
            )
            html = self.markdown.render(body, {"asset_url": helpers["asset_url"]})
            for index, fragment in enumerate(components.placeholders):
                placeholder = f"<p>AFCMSCOMPONENT{components.scope}X{index}END</p>"
                if html.count(placeholder) != 1:
                    raise ProjectError(
                        "E408",
                        "В Markdown компонент должен занимать отдельный блок",
                        page.source_path,
                    )
                html = html.replace(placeholder, fragment)
            return self.render_layout(
                page.layout or self.config.site.default_layout, context, html
            )
        except (
            TemplateError,
            ArithmeticError,
            LookupError,
            TypeError,
            ValueError,
            RecursionError,
        ) as error:
            raise self.template_error(error, page.source_path) from error
        finally:
            del self.loader.pages[name]
            for environment in (self.html_environment, self.md_environment):
                environment.globals.clear()

    def render_layout(self, name: str, context: dict, html: str) -> str:
        layout = self.html_environment.get_template(f"layouts/{name}.html.j2")
        return layout.render(context, content=Markup(html))

    @staticmethod
    def template_error(error: Exception, source: Path) -> ProjectError:
        line = None
        if isinstance(error, TemplateSyntaxError):
            source = Path(error.filename) if error.filename else source
            line = error.lineno
        else:
            trace = error.__traceback__
            while trace:
                frame = trace.tb_frame
                if frame.f_code.co_name in {
                    "top-level template code",
                    "template",
                    "block",
                } or (
                    "environment" in frame.f_globals
                    and frame.f_code.co_filename.endswith(".j2")
                ):
                    source, line = Path(frame.f_code.co_filename), trace.tb_lineno
                trace = trace.tb_next
        message = "Не удалось отрендерить шаблон"
        if isinstance(error, TemplateNotFound):
            message = "Шаблон не найден"
        return ProjectError("E301", f"{message} ({error})", source, line)
