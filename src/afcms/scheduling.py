from datetime import datetime, timezone

from .content import Page
from .diagnostics import ProjectError


def parse_as_of(value: str | None) -> datetime:
    if value is None:
        return datetime.now(timezone.utc)
    try:
        moment = datetime.fromisoformat(value)
        if moment.utcoffset() is None:
            raise ValueError
        return moment.astimezone(timezone.utc)
    except ValueError as error:
        raise ProjectError(
            "E601", "Укажите --as-of в формате ISO 8601 с часовым поясом"
        ) from error


def publishable(page: Page, as_of: datetime) -> bool:
    return publication_exclusion(page, as_of) is None


def publication_exclusion(page: Page, as_of: datetime) -> str | None:
    if page.status != "published":
        return "draft"
    if page.visibility == "hidden":
        return "hidden"
    if page.publish_at is not None and as_of < page.publish_at:
        return "scheduled"
    if page.unpublish_at is not None and as_of >= page.unpublish_at:
        return "expired"
    return None


def public_exclusion(page: Page, as_of: datetime) -> str | None:
    reason = publication_exclusion(page, as_of)
    if reason is None and page.visibility == "unlisted":
        return "unlisted"
    return reason


def events(pages: dict[str, Page], as_of: datetime, limit: int) -> list[dict[str, str]]:
    pending = sorted(
        (moment, page.id, kind)
        for page in pages.values()
        if page.visibility != "hidden" and page.status == "published"
        for kind, moment in (
            ("publish", page.publish_at),
            ("unpublish", page.unpublish_at),
        )
        if moment is not None and as_of < moment
    )
    return [
        {"at": moment.astimezone(timezone.utc).isoformat(), "id": name, "event": kind}
        for moment, name, kind in pending[:limit]
    ]
