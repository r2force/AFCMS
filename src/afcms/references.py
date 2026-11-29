from urllib.parse import quote

from .content import Page
from .diagnostics import Diagnostic, ProjectError
from .urls import URLResolver


class References:
    def __init__(self, source: Page, pages: dict[str, Page], urls: URLResolver):
        self.source = source
        self.pages = pages
        self.urls = urls
        self.ids: set[str] = set()
        self.diagnostics: list[Diagnostic] = []

    def url_for(
        self, page_id: str, *, absolute: bool = False, anchor: str | None = None
    ) -> str:
        if page_id not in self.pages:
            raise ProjectError(
                "E207",
                f"Страница {page_id} отсутствует в текущей публикации",
                self.source.source_path,
            )
        target = self.pages[page_id]
        if page_id not in self.ids and not target.explicit_id:
            self.diagnostics.append(
                Diagnostic(
                    code="W201",
                    severity="warning",
                    file=str(self.source.source_path),
                    message=f"Ссылка использует вычисленный ID {page_id}",
                    hint=f"Объявите id в {target.source_path}",
                )
            )
        self.ids.add(page_id)
        url = self.urls.page(target.route, absolute=absolute)
        return url + "#" + quote(anchor, safe="") if anchor is not None else url

    def canonical_url(self, page: Page) -> str:
        return (
            self.url_for(page.id, absolute=True)
            if page.id != self.source.id
            else self.urls.page(page.route, absolute=True)
        )
