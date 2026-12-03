import re
import ssl
from collections import Counter, defaultdict
from pathlib import Path
from xml.etree import ElementTree
from urllib.parse import unquote, urljoin, urlsplit

import html5lib

from .assets import Artifacts, AssetCatalog
from .config import SiteConfig
from .content import Page
from .diagnostics import Diagnostic, ProjectError
from .files import TEXT_SUFFIXES, project_path, read_text
from .images import audit_images, load_profiles
from .seo import inspect_metadata
from .preferences import preference_problems
from .online import TIMEOUT_SECONDS, check_url, failure_message
from .urls import URLResolver, page_output

IGNORED = {
    ".git",
    ".venv",
    ".build",
    ".cms",
    ".ruff_cache",
    ".pytest_cache",
    "__pycache__",
    "node_modules",
}


def validate_encoding(root: Path, config: SiteConfig):
    output = project_path(root, config.paths.output)
    excluded = {root / name for name in config.quality.source_excludes}
    for directory, directories, names in root.walk():
        directories[:] = sorted(
            name
            for name in directories
            if directory / name not in excluded
            and directory / name != output
            and (
                (name not in IGNORED and not name.startswith("."))
                or (directory == root and name in {".agents", ".github"})
            )
        )
        for name in sorted(names):
            path = directory / name
            if path in excluded:
                continue
            if path.suffix.lower() in TEXT_SUFFIXES or name in {
                ".gitignore",
                "LICENSE",
                ".nojekyll",
            }:
                path = project_path(root, path.relative_to(root).as_posix())
                if not path.is_file():
                    raise ProjectError("E105", "Ожидается обычный текстовый файл", path)
                read_text(path, reason="Файл входит в общий обход исходников проекта")


class Quality:
    def __init__(self, root: Path, config: SiteConfig, output: Artifacts):
        self.root = root
        self.config = config
        self.output = output
        self.urls = URLResolver(config)
        self.documents: dict[str, object] = {}
        self.anchors: dict[str, set[str]] = {}
        self.html_issues: dict[str, tuple[list, Counter]] = {}
        self.diagnostics: list[Diagnostic] = []
        self.external: dict[str, Path] = {}
        self.image_measurements = {}
        self.images: dict[str, list[tuple[Path, str | None]]] = defaultdict(list)
        self.inbound: set[str] = set()
        self.used: set[str] = set()
        self.links: dict[str, set[str]] = defaultdict(set)
        self.metadata: dict[tuple[str, str], Path] = {}

    def add(self, code: str, page: Path, message: str, line: int | None = None):
        self.diagnostics.append(
            Diagnostic(
                code=code,
                severity="warning" if code.startswith("W") else "error",
                file=str(page),
                message=message,
                line=line,
            )
        )

    def document(self, name: str, *, errors=False):
        if name not in self.documents:
            artifact = self.output[name]
            parser = html5lib.HTMLParser(namespaceHTMLElements=False)
            doc = parser.parse(artifact.data.decode("utf-8"))
            self.documents[name] = doc
            ids = Counter(node.get("id") for node in doc.iter() if node.get("id"))
            names = {node.get("name") for node in doc.iter("a") if node.get("name")}
            self.anchors[name] = set(ids) | names
            self.html_issues[name] = (parser.errors, ids)
        if errors:
            source = self.output[name].source
            parse_errors, ids = self.html_issues[name]
            for (line, _), code, _ in parse_errors:
                self.add(
                    "E701", source, f"Синтаксис выходного HTML, строка {line}: {code}"
                )
            for anchor, count in sorted(ids.items()):
                if count > 1:
                    self.add("E702", source, f"Повторный HTML ID {anchor}")
        return self.documents[name]

    def local_target(
        self, value: str, base: str, page: Path, *, asset: bool, anchor: bool
    ) -> str | None:
        if asset and value.startswith("#"):
            return None
        try:
            resolved = urlsplit(urljoin(base, value))
        except ValueError:
            self.add("E703", page, f"Некорректный URL {value}")
            return None
        if resolved.scheme not in {"http", "https"}:
            return None
        origin = urlsplit(self.urls.base)
        if (resolved.scheme, resolved.netloc) != (origin.scheme, origin.netloc):
            self.external.setdefault(resolved._replace(fragment="").geturl(), page)
            return None
        path = unquote(resolved.path)
        prefix = self.urls.prefix
        if prefix and not path.startswith(prefix + "/") and path != prefix:
            self.add("E703", page, f"Ссылка выходит за путь сайта: {value}")
            return None
        name = path.removeprefix(prefix).lstrip("/")
        if not name or name.endswith("/"):
            name += "index.html"
        if name not in self.output:
            self.add(
                "E704" if asset else "E703",
                page,
                f"Не найден {'ресурс' if asset else 'адрес'} {value}",
            )
            return None
        if anchor and resolved.fragment and name.endswith((".html", ".htm")):
            self.document(name, errors=False)
            if unquote(resolved.fragment) not in self.anchors[name]:
                self.add("E705", page, f"Не найден якорь {value}")
        return name

    def page(self, page: Page, assets: AssetCatalog):
        name = page_output(page.route)
        source = page.source_path
        base = self.urls.page(page.route, absolute=True)
        doc = self.document(name, errors=True)
        titles = [
            title.text
            for title in doc.iter("title")
            if title.text and title.text.strip()
        ]
        if not titles:
            self.add("E706", source, "Нет title в выходном HTML")
        canonical = [
            node.get("href")
            for node in doc.iter("link")
            if "canonical" in node.get("rel", "").lower().split()
        ]
        if canonical != [base]:
            self.add("E710", source, f"Ожидается один canonical URL {base}")
        description = next(
            (
                el.get("content")
                for el in doc.iter("meta")
                if el.get("name") == "description"
            ),
            None,
        )
        if not description or not description.strip():
            self.add("W701", source, "У страницы нет SEO-описания")
        if page.visibility == "public":
            for key, value in (
                ("title", titles[0] if titles else None),
                ("description", description),
            ):
                if (
                    value
                    and (
                        first := self.metadata.setdefault(
                            (key, value.strip().casefold()), source
                        )
                    )
                    != source
                ):
                    self.add(
                        "W703",
                        source,
                        f"Повторное SEO-поле {key}, первый источник {first}",
                    )

        def track_image(reference):
            target = self.local_target(
                reference, base, source, asset=True, anchor=False
            )
            if target:
                self.images[target].append((source, page.image_profile))

        inspect_metadata(
            doc,
            page,
            base,
            lambda message: self.add("W715", source, message),
            track_image,
        )
        if page.image and not (page.image_alt or "").strip():
            self.add("W712", source, f"Укажите image_alt для обложки {page.image}")
        main = doc.find(".//main")
        if len(list(doc.iter("h1"))) != 1:
            self.add("W714", source, "Ожидается один основной заголовок h1")
        if main is not None:
            for img in main.iter("img"):
                if (
                    "alt" in img.attrib
                    and not img.get("alt", "").strip()
                    and img.get("role") not in {"presentation", "none"}
                    and img.get("aria-hidden") != "true"
                ):
                    self.add(
                        "W712",
                        source,
                        f"Добавьте описание изображения {img.get('src')}",
                    )
        for node in doc.iter():
            if node.tag == "img" and "alt" not in node.attrib:
                self.add(
                    "E707",
                    source,
                    'Для изображения требуется alt; для декоративного используйте alt=""',
                )
            is_image = node.tag in {"img", "image"} or (
                node.tag == "meta"
                and (
                    node.get("property") == "og:image"
                    or node.get("name") == "twitter:image"
                )
            )
            for attr in ("href", "src", "poster", "srcset", "content"):
                value = node.get(attr)
                if not value or (attr == "content" and not is_image):
                    continue
                link = node.tag in {"a", "area"} and attr == "href"
                values = [value]
                if attr == "srcset":
                    values = [
                        entry.split()[0]
                        for entry in value.split(",")
                        if entry.strip() and not value.lstrip().startswith("data:")
                    ]
                for reference in values:
                    target = self.local_target(
                        reference, base, source, asset=not link, anchor=link
                    )
                    if target is None:
                        continue
                    self.used.add(target)
                    if link:
                        self.links[page.id].add(target)
                    if link and target != name:
                        self.inbound.add(target)
                    if (
                        is_image
                        or attr == "poster"
                        or (node.tag == "source" and attr == "srcset")
                    ):
                        self.images[target].append(
                            (source, node.get("data-afcms-image-profile"))
                        )
        for image in sorted({page.image, page.seo.image, *page.seo.images} - {None}):
            path = assets.output_path(image)
            if path not in self.output:
                self.add("E704", source, f"Ресурс не найден: {image}")
                continue
            self.used.add(path)
            self.images[path].append((source, page.image_profile))

    def stylesheet(self, name: str):
        artifact = self.output[name]
        base = self.urls.absolute(name)
        css = re.sub(r"/\*.*?\*/", "", artifact.data.decode("utf-8"), flags=re.DOTALL)
        for value in re.findall(r"""url\(\s*['"]?([^'")]+)""", css):
            value = value.strip()
            if value.startswith("#"):
                continue
            target = self.local_target(
                value, base, artifact.source, asset=True, anchor=False
            )
            if target:
                self.used.add(target)

    def result(
        self,
        pages: list[Page],
        assets: AssetCatalog,
        components: set[str],
        used_components: set[str],
    ):
        preferences = self.config.quality.site_preferences
        if preferences is not None:
            urls = {
                page.id: self.urls.page(page.route, absolute=True) for page in pages
            }
            for page in pages:
                doc = self.document(page_output(page.route))
                for message in preference_problems(doc, page.id, urls, preferences):
                    self.diagnostics.append(
                        Diagnostic(
                            code="E712",
                            file=str(page.source_path),
                            message=f"{page.id}: {message}",
                            hint="Сверьте общий layout и partials с примером accessible.",
                        )
                    )
        for page in pages:
            self.page(page, assets)
        if self.config.seo.sitemap:
            found = [
                el.text
                for el in ElementTree.fromstring(
                    self.output["sitemap.xml"].data
                ).findall("{*}url/{*}loc")
            ]
            indexable = {
                self.urls.page(page.route, absolute=True)
                for page in pages
                if page.visibility == "public"
                and not any(
                    {"none", "noindex"}
                    & set(re.split(r"[,\s]+", n.get("content", "").lower()))
                    for n in self.document(page_output(page.route)).iter("meta")
                    if n.get("name", "").lower() == "robots"
                )
            }
            if set(found) != indexable or len(found) != len(indexable):
                self.add(
                    "W715",
                    self.root / "site.yml",
                    "Состав sitemap расходится с индексируемыми страницами",
                )
            if (
                self.config.seo.robots
                and f"Sitemap: {self.urls.absolute('sitemap.xml')}"
                not in self.output["robots.txt"].data.decode().splitlines()
            ):
                self.add(
                    "W715",
                    self.root / "site.yml",
                    "Проверьте адрес sitemap в robots.txt",
                )
        for name in sorted(self.output):
            if name.endswith(".css"):
                self.stylesheet(name)
        for page in pages:
            output_path = page_output(page.route)
            if (
                page.visibility == "public"
                and page.route != "/"
                and output_path not in self.inbound
            ):
                self.add("W702", page.source_path, "На страницу нет внутренних ссылок")
        for (group, name), artifact in assets.files.items():
            if (
                group == "assets"
                and (group, name) not in assets.used
                and assets.output_path(name) not in self.used
            ):
                self.add(
                    "W704",
                    artifact.source,
                    "Ресурс отсутствует в ссылках опубликованных страниц",
                )
        for name in sorted(components - used_components):
            self.add(
                "W709",
                project_path(
                    self.root, f"{self.config.paths.components}/{name}/component.yml"
                ),
                "Компонент отсутствует на опубликованных страницах",
            )
        self.diagnostics.extend(
            audit_images(
                self.output,
                load_profiles(self.root, self.config),
                self.images,
                self.image_measurements,
            )
        )

    def check_online(self, *, timeout: float = TIMEOUT_SECONDS):
        self.external.setdefault(self.urls.absolute("/"), self.root / "site.yml")
        context = ssl.create_default_context()
        results = []
        for url, source in sorted(self.external.items()):
            result = check_url(url, source, context, timeout=timeout)
            results.append(result)
            if result.error_type:
                self.diagnostics.append(
                    Diagnostic(
                        code="W710",
                        severity="warning",
                        file=str(source),
                        message=failure_message(result),
                        details=result.model_dump(mode="json"),
                    )
                )
        return results
