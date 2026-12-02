import importlib.util
import io
import json
from hashlib import sha256
from importlib.metadata import version
from pathlib import Path
from urllib.error import URLError
from zipfile import ZipFile

import pytest

from afcms.cli import main

SCRIPT = Path(__file__).parents[1] / "src/afcms/presets/common/scripts/install_afcms.py"


@pytest.fixture
def installer():
    spec = importlib.util.spec_from_file_location("install_afcms", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def wheel(tmp_path):
    metadata_version = version("afcms")
    path = tmp_path / f"afcms-{metadata_version}-py3-none-any.whl"
    with ZipFile(path, "w") as archive:
        archive.writestr(
            f"afcms-{metadata_version}.dist-info/METADATA",
            f"Name: afcms\nVersion: {metadata_version}\n",
        )
        archive.write(
            SCRIPT.parent.parent / "requirements.lock",
            "afcms/presets/common/requirements.lock",
        )
    return path, sha256(path.read_bytes()).hexdigest()


def test_local_wheel_is_vendored_and_force_installed(
    tmp_path, capsys, wheel, installer, monkeypatch
):
    path, digest = wheel
    site = tmp_path / "site"
    args = [
        "init-site",
        "--format",
        "json",
        "--root",
        str(site),
        "--wheel-path",
        str(path),
    ]
    assert main(args) == 2
    assert not site.exists()
    capsys.readouterr()
    assert main([*args, "--wheel-sha256", "0" * 64]) == 1
    assert not site.exists()
    capsys.readouterr()
    args.extend(["--wheel-sha256", digest])
    assert main([*args, "--dry-run"]) == 0
    assert f"vendor/{path.name}" in json.loads(capsys.readouterr().out)["files"]
    assert not site.exists()
    assert main(args) == 0
    vendor = site / "vendor" / path.name
    assert vendor.read_bytes() == path.read_bytes()
    for file in (
        "README.md",
        ".github/workflows/validate.yml",
        ".github/workflows/deploy.yml",
    ):
        assert "python scripts/install_afcms.py" in (site / file).read_text()
    calls = []

    def pip(args, *, check, cwd):
        assert check and cwd == site
        calls.append(args)

    monkeypatch.setattr(installer.subprocess, "run", pip)
    monkeypatch.setattr(installer, "version", lambda _: version("afcms"))
    installer.install(site)
    assert "--require-hashes" in calls[0]
    assert "--force-reinstall" in calls[1]
    assert calls[1][-1] == str(vendor)
    vendor.write_bytes(b"corrupt")
    with pytest.raises(ValueError, match="SHA-256"):
        installer.install(site)
    assert len(calls) == 2


def test_url_download_is_verified_before_atomic_replace(
    tmp_path, capsys, wheel, installer, monkeypatch
):
    path, digest = wheel
    site = tmp_path / "url-site"
    url = f"https://example.org/releases/{path.name}"
    assert (
        main(
            [
                "init-site",
                "--root",
                str(site),
                "--wheel-url",
                url,
                "--wheel-sha256",
                digest,
            ]
        )
        == 0
    )
    capsys.readouterr()
    source = json.loads((site / "afcms-install.json").read_text())
    lock = site / "requirements.lock"
    cache = site / ".cms/wheels" / path.name
    cache.parent.mkdir(parents=True)
    cache.write_bytes(b"previous")

    def unavailable(url, *, timeout):
        raise URLError("недоступен")

    monkeypatch.setattr(installer, "urlopen", unavailable)
    with pytest.raises(URLError):
        installer.fetch_wheel(site, source, version("afcms"), lock)
    assert list(cache.parent.iterdir()) == [cache]
    assert cache.read_bytes() == b"previous"
    monkeypatch.setattr(
        installer, "urlopen", lambda url, timeout: io.BytesIO(b"bad download")
    )
    with pytest.raises(ValueError, match="SHA-256"):
        installer.fetch_wheel(site, source, version("afcms"), lock)
    assert cache.read_bytes() == b"previous"
    monkeypatch.setattr(
        installer, "urlopen", lambda url, timeout: io.BytesIO(path.read_bytes())
    )
    assert installer.fetch_wheel(site, source, version("afcms"), lock) == cache
    assert cache.read_bytes() == path.read_bytes()
    monkeypatch.setattr(installer, "urlopen", unavailable)
    assert installer.fetch_wheel(site, source, version("afcms"), lock) == cache
