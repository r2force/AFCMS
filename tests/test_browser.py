import os
import subprocess
import sys

import pytest

from afcms.build import build
from afcms.preset import generate_site
from afcms.scheduling import parse_as_of

from test_pipeline import AS_OF

pytestmark = [
    pytest.mark.browser,
    pytest.mark.skipif(
        os.environ.get("AFCMS_BROWSER_TESTS") != "1",
        reason="Запуск браузера включается явно",
    ),
]


@pytest.mark.parametrize("width,height", [(390, 844), (1280, 900)])
def test_editorial_browser(tmp_path, width, height):
    from playwright.sync_api import expect, sync_playwright

    generate_site(
        tmp_path,
        "editorial",
        {
            "name": "Город",
            "base_url": "https://example.org/project",
        },
        dry_run=False,
    )
    build(tmp_path, parse_as_of(AS_OF))
    with subprocess.Popen(
        [
            sys.executable,
            "-m",
            "afcms",
            "preview",
            "--root",
            str(tmp_path),
            "--port",
            "0",
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
    ) as server:
        try:
            endpoint = server.stdout.readline().strip().split()[-1]
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(
                    executable_path=os.environ.get("AFCMS_CHROMIUM_EXECUTABLE")
                )
                page = browser.new_page(viewport={"width": width, "height": height})
                failures = []
                loaded = set()
                page.on("pageerror", lambda error: failures.append(str(error)))
                page.on("requestfailed", lambda request: failures.append(request.url))

                def record(response):
                    if response.status >= 400:
                        failures.append(response.url)
                    else:
                        loaded.add(response.url)

                page.on("response", record)
                response = page.goto(endpoint + "places/")
                assert response.ok
                expect(page.get_by_role("heading", level=1)).to_have_text(
                    "Места для прогулок"
                )
                expect(
                    page.get_by_role("link", name="Смотровая площадка")
                ).to_be_visible()
                expect(page.locator("html")).to_have_attribute("lang", "ru")
                assert page.evaluate(
                    "document.documentElement.scrollWidth <= innerWidth"
                )
                page.keyboard.press("Tab")
                expect(page.get_by_role("link", name="К содержимому")).to_be_focused()

                galleries = page.locator('[data-afcms-component="gallery"]')
                expect(galleries).to_have_count(2)
                first, second = galleries.nth(0), galleries.nth(1)
                expect(
                    first.get_by_alt_text("Река между двумя берегами")
                ).to_be_visible()
                expect(second.get_by_alt_text("Парк с аллеей")).to_be_visible()
                first.get_by_role("button", name="Следующая иллюстрация").click()
                expect(first.get_by_alt_text("Деревья в парке")).to_be_visible()
                expect(second.get_by_alt_text("Парк с аллеей")).to_be_visible()
                expect(second.get_by_alt_text("Изгиб реки")).to_be_hidden()

                assert any(url.endswith("/gallery/script.js") for url in loaded)
                assert any(url.endswith("/css/site.css") for url in loaded)
                assert any(url.endswith("/images/park.svg") for url in loaded)
                assert not failures
                browser.close()
        finally:
            server.terminate()
            server.wait(timeout=5)
