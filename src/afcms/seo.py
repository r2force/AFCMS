from datetime import date, datetime, time, timezone
from email.utils import format_datetime
from html import escape
from pathlib import Path
from xml.etree.ElementTree import Element, SubElement, tostring

from .assets import Artifacts, AssetCatalog
from .config import SiteConfig
from .content import Page
from .html import DocumentSlots, script_json
from .urls import URLResolver


def page_tags(
    page: Page,
    config: SiteConfig,
    urls: URLResolver,
    assets: AssetCatalog,
    slots: DocumentSlots,
) -> str:
    title = page.seo.title or page.title
    description = (
        page.seo.description if page.seo.description is not None else page.description
    )
    canonical = urls.page(page.route, absolute=True)
    image_path = page.seo.image or page.image
    image = (
        assets.url(image_path, page.source_path, absolute=True) if image_path else None
    )
    tags = []
    if "title" not in slots.tags:
        tags.append(f"<title>{escape(title)}</title>")
    if "canonical" not in slots.keys:
        tags.append(f'<link rel="canonical" href="{escape(canonical)}">')
    fields = {
        "description": description,
        "og:type": "article" if page.date else "website",
        "og:title": title,
        "og:description": description,
        "og:url": canonical,
        "og:site_name": config.site.name,
        "og:image": image,
        "twitter:card": "summary_large_image" if image else "summary",
        "twitter:title": title,
        "twitter:description": description,
        "twitter:image": image,
    }
    if page.visibility == "unlisted":
        fields["robots"] = "noindex"
    for name, value in fields.items():
        if value is not None and (name not in slots.keys or name == "robots"):
            attr = "property" if name.startswith("og:") else "name"
            tags.append(f'<meta {attr}="{name}" content="{escape(value)}">')
    if config.seo.json_ld and not slots.json_ld:
        metadata = {
            "@context": "https://schema.org",
            "@type": "Article" if page.date else "WebPage",
            "name": title,
            "url": canonical,
            "inLanguage": config.site.language,
        }
        for key, value in {
            "description": description,
            "image": image,
            "datePublished": page.date.isoformat() if page.date else None,
            "dateModified": page.updated.isoformat() if page.updated else None,
        }.items():
            if value is not None:
                metadata[key] = value
        tags.append(
            f'<script type="application/ld+json">{script_json(metadata)}</script>'
        )
    return "".join(tags)


def xml(element: Element) -> bytes:
    return tostring(element, encoding="utf-8", xml_declaration=True) + b"\n"


def generate(
    output: Artifacts,
    pages: list[Page],
    config: SiteConfig,
    urls: URLResolver,
    source: Path,
):
    public = sorted(
        (page for page in pages if page.visibility == "public"),
        key=lambda page: page.route,
    )
    if config.seo.sitemap:
        sitemap = Element("urlset", xmlns="http://www.sitemaps.org/schemas/sitemap/0.9")
        for page in public:
            node = SubElement(sitemap, "url")
            SubElement(node, "loc").text = urls.page(page.route, absolute=True)
            if page.updated:
                SubElement(node, "lastmod").text = page.updated.isoformat()
        output.add("sitemap.xml", xml(sitemap), source)
    if config.seo.robots:
        robots = "User-agent: *\nDisallow:\n"
        if config.seo.sitemap:
            robots += f"Sitemap: {urls.absolute('sitemap.xml')}\n"
        output.text("robots.txt", robots, source)
    if config.seo.rss:
        rss = Element("rss", version="2.0")
        channel = SubElement(rss, "channel")
        SubElement(channel, "title").text = config.site.name
        SubElement(channel, "link").text = urls.absolute("/")
        SubElement(channel, "description").text = (
            config.site.description or config.site.name
        )
        SubElement(channel, "language").text = config.site.language
        for page in sorted(
            (page for page in public if page.date),
            key=lambda page: rss_time(page.date),
            reverse=True,
        ):
            node = SubElement(channel, "item")
            canonical = urls.page(page.route, absolute=True)
            SubElement(node, "title").text = page.seo.title or page.title
            SubElement(node, "link").text = canonical
            SubElement(node, "guid").text = canonical
            SubElement(node, "description").text = (
                page.seo.description or page.description or page.title
            )
            SubElement(node, "pubDate").text = format_datetime(
                rss_time(page.date), usegmt=True
            )
        output.add("rss.xml", xml(rss), source)
    if config.seo.error_page:
        lang = escape(config.site.language)
        output.text(
            "404.html",
            f'<!doctype html><html lang="{lang}"><head><meta charset="utf-8">'
            '<meta name="robots" content="noindex"><title>Страница не найдена</title></head>'
            "<body><main><h1>Страница не найдена</h1>"
            f'<p><a href="{urls.path("/")}">На главную</a></p></main></body></html>\n',
            source,
        )


def rss_time(value: date | datetime) -> datetime:
    if not isinstance(value, datetime):
        return datetime.combine(value, time(), tzinfo=timezone.utc)
    return (
        value.astimezone(timezone.utc)
        if value.utcoffset() is not None
        else value.replace(tzinfo=timezone.utc)
    )
