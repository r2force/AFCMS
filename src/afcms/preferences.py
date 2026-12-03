"""Контракт панели чтения и уведомления в опубликованном HTML."""

from urllib.parse import urljoin


def preference_problems(doc, page_id, urls, options):
    if not any(n.get("data-preferences-site") for n in doc.iter()):
        yield "Задайте пространство имён хранилища в data-preferences-site"
    ids = [node.get("id") for node in doc.iter() if node.get("id")]
    panels = doc.findall('.//*[@id="low-vision-panel"]')
    if len(panels) != 1:
        yield "Добавьте одну панель с id=low-vision-panel"
    else:
        panel = panels[0]
        if "hidden" not in panel.attrib or ids.count(panel.get("aria-labelledby")) != 1:
            yield "Свяжите скрытую панель с её заголовком через aria-labelledby"
        for name in ("size", "font", "theme", "rate", "volume"):
            fields = panel.findall(f'.//label/select[@name="{name}"]')
            if len(fields) != 1 or len(fields[0].findall("option")) < 2:
                yield f"Добавьте подписанный список вариантов {name}"
        if panel.find('.//label/input[@type="checkbox"][@name="images"]') is None:
            yield "Добавьте подписанный переключатель изображений"
        for action in (
            "data-read-page",
            "data-stop-reading",
            "data-low-vision-reset",
            "data-low-vision-exit",
        ):
            if panel.find(f'.//button[@type="button"][@{action}]') is None:
                yield f"Добавьте кнопку {action}"
        if panel.find('.//*[@data-speech-status][@role="status"]') is None:
            yield "Добавьте область статуса озвучивания"
    buttons = doc.findall(".//button[@data-low-vision-toggle]")
    if not buttons or any(
        b.get("aria-controls") != "low-vision-panel"
        or b.get("aria-pressed") != "false"
        or b.get("type") != "button"
        for b in buttons
    ):
        yield "Свяжите кнопку режима с панелью через aria-controls и aria-pressed"
    notices = doc.findall(".//*[@data-cookie-notice]")
    if len(notices) != 1:
        yield "Добавьте одно уведомление data-cookie-notice"
    else:
        notice = notices[0]
        if (
            not notice.get("aria-label")
            or "hidden" not in notice.attrib
            or notice.find('.//button[@type="button"][@data-cookie-dismiss]') is None
        ):
            yield "Добавьте подпись уведомления, hidden и кнопку закрытия"
        if not links_to(notice, urls, page_id, options.cookie_page):
            yield f"Укажите ссылку на опубликованную страницу {options.cookie_page}"
    if page_id == options.cookie_page and not links_to(
        doc.find(".//main"), urls, page_id, options.privacy_page
    ):
        yield f"Укажите в тексте ссылку на опубликованную страницу {options.privacy_page}"
    for selector, attr in [
        ('.//link[@rel="stylesheet"][@data-preferences-style]', "href"),
        ('.//script[@type="module"][@data-preferences-script]', "src"),
    ]:
        nodes = doc.findall(selector)
        if len(nodes) != 1 or not nodes[0].get(attr):
            yield f"Проверьте подключение ресурса {selector}"


def links_to(element, urls, current, target):
    return (
        element is not None
        and target in urls
        and any(
            urljoin(urls[current], link.get("href")) == urls[target]
            for link in element.iter("a")
            if link.get("href")
        )
    )
