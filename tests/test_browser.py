import os
import subprocess
import sys
from io import BytesIO
from pathlib import Path

import pytest
from PIL import Image, ImageChops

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


@pytest.fixture(scope="module")
def editorial_endpoint(tmp_path_factory):
    tmp_path = tmp_path_factory.mktemp("editorial")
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
            startup = server.stdout.readline().strip()
            if not startup:
                pytest.fail(f"Не запустился предпросмотр: {server.stderr.read()}")
            yield startup.split()[-1]
        finally:
            server.terminate()
            server.wait(timeout=5)


@pytest.fixture(scope="module")
def chromium():
    from playwright.sync_api import sync_playwright

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            executable_path=os.environ.get("AFCMS_CHROMIUM_EXECUTABLE")
        )
        try:
            yield browser
        finally:
            browser.close()


@pytest.fixture(params=[(390, 844), (1280, 900)], ids=["mobile", "desktop"])
def editorial_page(chromium, request):
    width, height = request.param
    page = chromium.new_page(viewport={"width": width, "height": height})
    try:
        yield page
    finally:
        page.close()


def test_editorial_browser(editorial_endpoint, editorial_page):
    from playwright.sync_api import expect

    page = editorial_page
    endpoint = editorial_endpoint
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
    expect(page.get_by_role("heading", level=1)).to_have_text("Места для прогулок")
    expect(page.get_by_role("link", name="Смотровая площадка")).to_be_visible()
    expect(page.locator("html")).to_have_attribute("lang", "ru")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.keyboard.press("Tab")
    expect(page.get_by_role("link", name="К содержимому")).to_be_focused()

    galleries = page.locator('[data-afcms-component="gallery"]')
    expect(galleries).to_have_count(2)
    first, second = galleries.nth(0), galleries.nth(1)
    expect(first.get_by_alt_text("Река между двумя берегами")).to_be_visible()
    expect(second.get_by_alt_text("Парк с аллеей")).to_be_visible()
    first.get_by_role("button", name="Следующая иллюстрация").click()
    expect(first.get_by_alt_text("Деревья в парке")).to_be_visible()
    expect(second.get_by_alt_text("Парк с аллеей")).to_be_visible()
    expect(second.get_by_alt_text("Изгиб реки")).to_be_hidden()

    assert any(url.endswith("/gallery/script.js") for url in loaded)
    assert any(url.endswith("/css/site.css") for url in loaded)
    assert any(url.endswith("/images/park.svg") for url in loaded)
    assert not failures


@pytest.mark.skipif(
    os.environ.get("AFCMS_VISUAL_TESTS") != "1",
    reason="Визуальные эталоны рассчитаны для Chromium в CI на Ubuntu 24.04",
)
@pytest.mark.parametrize(
    ("name", "route"),
    [("home", ""), ("article", "articles/river/"), ("places", "places/")],
)
def test_editorial_visual(editorial_endpoint, editorial_page, tmp_path, name, route):
    page = editorial_page
    assert page.goto(editorial_endpoint + route).ok
    page.evaluate("document.fonts.ready")
    snapshot = page.screenshot(full_page=True, animations="disabled")
    filename = f"{name}-{page.viewport_size['width']}.png"
    baseline = Path(__file__).with_name("golden") / "visual" / filename
    if os.environ.get("AFCMS_UPDATE_VISUAL_SNAPSHOTS") == "1":
        baseline.parent.mkdir(parents=True, exist_ok=True)
        baseline.write_bytes(snapshot)
        return

    actual_path = tmp_path / filename
    actual_path.write_bytes(snapshot)
    with Image.open(baseline) as expected, Image.open(BytesIO(snapshot)) as actual:
        assert actual.size == expected.size, actual_path
        assert (
            ImageChops.difference(
                expected.convert("RGB"), actual.convert("RGB")
            ).getbbox()
            is None
        ), actual_path


def test_nested_navigation_keyboard(tmp_path, chromium):
    from playwright.sync_api import expect

    generate_site(
        tmp_path,
        "editorial",
        {"name": "Город", "base_url": "https://example.org"},
        dry_run=False,
    )
    (tmp_path / "data/navigation.yml").write_text(
        "- id: about\n  label: О городе\n  children:\n"
        "  - href: https://example.net\n    label: Внешний сайт\n"
        "  - id: contacts\n    label: Контакты\n"
        "- type: group\n  label: Каталог\n  children:\n"
        "  - id: places\n    label: Места\n",
        encoding="utf-8",
    )
    result = build(tmp_path, parse_as_of(AS_OF))
    page = chromium.new_page()
    try:
        page.goto((result.output_dir / "index.html").as_uri())
        menu = page.get_by_role("navigation", name="Навигация")
        about = menu.get_by_role("link", name="О городе")
        about.focus()
        for label in ("Внешний сайт", "Контакты", "Места"):
            page.keyboard.press("Tab")
            expect(menu.get_by_role("link", name=label)).to_be_focused()
        page.keyboard.press("Shift+Tab")
        expect(menu.get_by_role("link", name="Контакты")).to_be_focused()
    finally:
        page.close()


@pytest.mark.parametrize("prefix", ["", "/library"])
def test_preferences_browser(tmp_path, prefix):
    from playwright import __file__ as playwright_path

    generate_site(
        tmp_path,
        "accessible",
        {"name": "Город", "base_url": f"https://example.org{prefix}"},
        dry_run=False,
    )
    result = build(tmp_path, parse_as_of(AS_OF))
    driver = Path(playwright_path).parent / "driver"
    subprocess.run(
        [
            driver / "node",
            tmp_path / "scripts/check_site_preferences.cjs",
            result.output_dir,
        ],
        env={**os.environ, "AFCMS_PLAYWRIGHT": str(driver / "package")},
        check=True,
        timeout=120,
    )
