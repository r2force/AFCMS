import re
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    field_validator,
    model_validator,
)

from .diagnostics import ProjectError
from .files import load_yaml, project_path, read_text, relative_path

Identifier = Annotated[str, Field(pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$")]
NonEmpty = Annotated[str, Field(min_length=1, pattern=r"\S")]
LocalPath = Annotated[str, AfterValidator(relative_path)]
Status = Literal["draft", "published"]
Visibility = Literal["public", "unlisted", "hidden"]


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CMS(Contract):
    version: Literal[1] = 1


class Site(Contract):
    name: NonEmpty
    description: str = ""
    base_url: str
    language: Annotated[
        str, Field(pattern=r"^[a-zA-Z]{2,8}(?:-[a-zA-Z0-9]{1,8})*$")
    ] = "ru"
    timezone: str = "Europe/Moscow"
    default_layout: LocalPath = "article"

    @field_validator("base_url")
    @classmethod
    def validate_url(cls, value: str) -> str:
        url = urlsplit(value)
        if (
            url.scheme not in {"https", "http"}
            or not url.hostname
            or url.username is not None
            or url.password is not None
            or url.query
            or url.fragment
            or any(char in value for char in "?#")
            or any(char.isspace() or ord(char) < 32 for char in value)
            or "\\" in value
            or url.port == 0
            or not re.fullmatch(r"(?:/[a-zA-Z0-9._~-]+)*/?", url.path)
            or any(part in {".", ".."} for part in url.path.split("/"))
        ):
            raise ValueError("ожидается HTTP(S) URL сайта без параметров и фрагмента")
        return value.rstrip("/")

    @field_validator("timezone")
    @classmethod
    def validate_timezone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except (ValueError, ZoneInfoNotFoundError) as error:
            raise ValueError("неизвестная часовая зона IANA") from error
        return value


class Paths(Contract):
    content: LocalPath = "content"
    data: LocalPath = "data"
    design: LocalPath = "design"
    components: LocalPath = "components"
    assets: LocalPath = "assets"
    static: LocalPath = "static"
    output: LocalPath = ".build/site"

    @model_validator(mode="after")
    def separate(self):
        paths = [(name, Path(value)) for name, value in self]
        for index, (name, path) in enumerate(paths):
            if path.parts[0].casefold() in {
                "site.yml",
                ".git",
                ".cms",
                ".agents",
                ".github",
            }:
                raise ValueError(f"зарезервированный путь paths.{name}")
            for other_name, other in paths[:index]:
                left = Path(str(path).casefold())
                right = Path(str(other).casefold())
                if left.is_relative_to(right) or right.is_relative_to(left):
                    raise ValueError(f"пересекаются paths.{name} и paths.{other_name}")
        return self


class BuildOptions(Contract):
    trailing_slash: bool = True
    fingerprint_assets: bool = True
    markdown_html: bool = False


class Publishing(Contract):
    default_status: Status = "draft"
    scheduler_enabled: bool = True


class SEOOptions(Contract):
    sitemap: bool = True
    robots: bool = True
    rss: bool = True
    json_ld: bool = True
    error_page: bool = True


class SitePreferences(Contract):
    cookie_page: Identifier = "cookie-info"
    privacy_page: Identifier = "privacy-policy"


class QualityOptions(Contract):
    legacy_markup: bool = False
    site_preferences: SitePreferences | None = None
    source_excludes: list[LocalPath] = Field(default_factory=list)
    levels: dict[
        Annotated[str, Field(pattern=r"^W[0-9]{3}$")],
        Literal["warning", "error", "off"],
    ] = Field(
        default_factory=dict,
    )


class SiteConfig(Contract):
    cms: CMS = Field(default_factory=CMS)
    site: Site
    paths: Paths = Field(default_factory=Paths)
    build: BuildOptions = Field(default_factory=BuildOptions)
    publishing: Publishing = Field(default_factory=Publishing)
    seo: SEOOptions = Field(default_factory=SEOOptions)
    quality: QualityOptions = Field(default_factory=QualityOptions)


VALIDATION_MESSAGES = {
    "extra_forbidden": "неизвестное поле",
    "missing": "поле обязательно",
    "string_type": "ожидается строка",
    "string_pattern_mismatch": "строка не соответствует формату",
    "literal_error": "недопустимое значение",
    "model_type": "ожидается объект",
    "bool_parsing": "ожидается логическое значение",
    "list_type": "ожидается список",
    "dict_type": "ожидается объект",
    "recursion_loop": "циклическая ссылка в данных",
    "timezone_aware": "требуется часовой пояс или смещение UTC",
    "datetime_from_date_parsing": "ожидается дата и время ISO 8601",
}


def validate_model(model, data, source: Path, line: int | None = None):
    try:
        return model.model_validate(data)
    except ValidationError as error:
        problems = []
        for item in error.errors(include_url=False):
            field = ".".join(map(str, item["loc"]))
            custom = item.get("ctx", {}).get("error")
            message = (
                str(custom)
                if custom
                else VALIDATION_MESSAGES.get(item["type"], "недопустимое значение")
            )
            problems.append(f"{field}: {message}" if field else message)
        raise ProjectError("E104", ", ".join(problems), source, line) from error


def load_config(root: Path) -> SiteConfig:
    path = project_path(root, "site.yml")
    return validate_model(SiteConfig, load_yaml(read_text(path), path), path)
