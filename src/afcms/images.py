import re
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from typing import Annotated
from xml.etree.ElementTree import ParseError, fromstring

from PIL import Image
from pydantic import Field, field_validator

from .assets import Artifact
from .config import Contract, SiteConfig, validate_model
from .diagnostics import Diagnostic
from .files import load_yaml, project_path, read_text

IMAGE_SUFFIXES = {
    ".svg",
    ".avif",
    ".webp",
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".bmp",
    ".ico",
    ".tif",
    ".tiff",
}


class ImageMeasurement(Contract):
    width: int
    height: int
    area: int
    aspect_ratio: float | None
    format: str
    bytes: int
    sources: list[str]


class ImageProfile(Contract):
    width: int | None = Field(None, gt=0)
    height: int | None = Field(None, gt=0)
    min_area: int | None = Field(None, gt=0)
    aspect_ratios: list[Annotated[float, Field(gt=0, allow_inf_nan=False)]] = Field(
        default_factory=list
    )
    min_width: int | None = Field(None, gt=0)
    min_height: int | None = Field(None, gt=0)
    aspect_ratio: float | None = Field(None, gt=0, allow_inf_nan=False)
    formats: list[str] = Field(default_factory=list)
    max_size: int | None = Field(None, gt=0)

    @field_validator("max_size", mode="before")
    @classmethod
    def size_in_bytes(cls, value):
        if isinstance(value, str):
            match = re.fullmatch(r"(\d+)\s*(kb|mb|b)", value.lower())
            if not match:
                raise ValueError("размер должен быть в байтах, KB или MB")
            return int(match[1]) * {"b": 1, "kb": 1024, "mb": 1024**2}[match[2]]
        return value


class Profiles(Contract):
    profiles: dict[str, ImageProfile] = Field(default_factory=dict)


def load_profiles(root: Path, config: SiteConfig) -> Profiles:
    path = project_path(root, f"{config.paths.data}/image-profiles.yml")
    if not path.exists():
        return Profiles()
    return validate_model(Profiles, load_yaml(read_text(path), path), path)


def dimensions(data: bytes, suffix: str) -> tuple[int, int, str]:
    if suffix == ".svg":
        root = fromstring(data)
        if root.tag not in {"svg", "{http://www.w3.org/2000/svg}svg"}:
            raise ValueError
        viewbox = (root.get("viewBox") or "").replace(",", " ").split()
        if len(viewbox) == 4:
            width, height = (int(float(value)) for value in viewbox[2:])
        else:
            width, height = (
                int(float(root.get(name, "0").removesuffix("px")))
                for name in ("width", "height")
            )
        return width, height, "svg"
    with Image.open(BytesIO(data)) as image:
        width, height = image.size
        format = image.format.lower()
        image.verify()
    with Image.open(BytesIO(data)) as image:
        image.load()
    return width, height, format


def audit_images(
    output: dict[str, Artifact],
    profiles: Profiles,
    used: dict[str, list[tuple[Path, str | None]]],
    measurements: dict[str, ImageMeasurement],
) -> list[Diagnostic]:
    diagnostics = []
    hashes = {}
    for name, artifact in sorted(output.items()):
        suffix = Path(name).suffix.lower()
        if suffix not in IMAGE_SUFFIXES and name not in used:
            continue
        file = str(artifact.source)
        try:
            width, height, format = dimensions(artifact.data, suffix)
        except (
            OSError,
            ValueError,
            SyntaxError,
            ParseError,
            OverflowError,
            Image.DecompressionBombError,
        ):
            diagnostics.append(
                Diagnostic(
                    code="E708", file=file, message="Изображение не декодируется"
                )
            )
            continue
        normalized = {"jpeg": "jpg", "tiff": "tif"}
        expected = normalized.get(suffix[1:], suffix[1:])
        format = normalized.get(format, format)
        measurements[name] = ImageMeasurement(
            width=width,
            height=height,
            area=width * height,
            aspect_ratio=width / height if height else None,
            format=format,
            bytes=len(artifact.data),
            sources=sorted({str(source) for source, _ in used.get(name, [])}),
        )
        if expected and expected != format:
            diagnostics.append(
                Diagnostic(
                    code="W707",
                    severity="warning",
                    file=file,
                    message=f"Расширение не соответствует формату {format}",
                )
            )
        digest = sha256(artifact.data).digest()
        if digest in hashes:
            diagnostics.append(
                Diagnostic(
                    code="W705",
                    severity="warning",
                    file=file,
                    message=f"Дубликат изображения {hashes[digest]}",
                )
            )
        hashes.setdefault(digest, file)
        if name not in used:
            diagnostics.append(
                Diagnostic(
                    code="W706",
                    severity="warning",
                    file=file,
                    message="Изображение отсутствует в ссылках опубликованных страниц",
                )
            )
        for page, profile_name in dict.fromkeys(used.get(name, [])):
            if profile_name is None:
                continue
            profile = profiles.profiles.get(profile_name)
            if profile is None:
                diagnostics.append(
                    Diagnostic(
                        code="E709",
                        file=str(page),
                        message=f"Неизвестный профиль {profile_name}",
                    )
                )
                continue
            invalid = []
            for key, correct in {
                "min_area": profile.min_area is None
                or width * height >= profile.min_area,
                "aspect_ratios": not profile.aspect_ratios
                or any(
                    height > 0 and abs(width / height / ratio - 1) <= 0.01
                    for ratio in profile.aspect_ratios
                ),
                "width": profile.width is None or width == profile.width,
                "height": profile.height is None or height == profile.height,
                "min_width": profile.min_width is None or width >= profile.min_width,
                "min_height": profile.min_height is None
                or height >= profile.min_height,
                "aspect_ratio": profile.aspect_ratio is None
                or (
                    height > 0
                    and abs(width / height / profile.aspect_ratio - 1) <= 0.01
                ),
                "formats": not profile.formats
                or format in {normalized.get(item, item) for item in profile.formats},
                "max_size": profile.max_size is None
                or len(artifact.data) <= profile.max_size,
            }.items():
                if not correct:
                    invalid.append(key)
            if invalid:
                diagnostics.append(
                    Diagnostic(
                        code="W708",
                        severity="warning",
                        file=file,
                        message=f"Профиль {profile_name}: нарушены {', '.join(invalid)}",
                        details={
                            "width": width,
                            "height": height,
                            "area": width * height,
                            "bytes": len(artifact.data),
                            "format": format,
                            "page": str(page),
                        },
                        hint=str(page),
                    )
                )
    return diagnostics
