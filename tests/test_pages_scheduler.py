import io
import json
import runpy

import pytest

from afcms.build import build
from afcms.preset import generate_site
from afcms.scheduling import parse_as_of

from test_pipeline import AS_OF


@pytest.mark.parametrize(
    ("scheduled", "enabled", "remote", "changed"),
    [
        (True, True, {"files": {"index.html": "digest"}}, False),
        (True, True, {"files": {}}, True),
        (True, False, {"files": {}}, False),
        (False, False, {"files": {}}, True),
    ],
)
def test_pages_manifest_comparison(
    tmp_path, monkeypatch, scheduled, enabled, remote, changed
):
    generate_site(
        tmp_path,
        "minimal",
        {"name": "Сайт", "base_url": "https://example.org"},
        dry_run=False,
    )
    config = tmp_path / "site.yml"
    if not enabled:
        config.write_text(
            config.read_text(encoding="utf-8")
            + "publishing:\n  scheduler_enabled: false\n",
            encoding="utf-8",
        )
    (tmp_path / "manifest.json").write_text(
        '{"files":{"index.html":"digest"}}', encoding="utf-8"
    )
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("AFCMS_SCHEDULED", str(scheduled).lower())
    monkeypatch.setenv("AFCMS_MANIFEST_PATH", "manifest.json")
    monkeypatch.setenv("GITHUB_OUTPUT", "workflow.txt")

    def mock_urlopen(request, *, timeout):
        assert scheduled and enabled
        assert request.full_url == "https://example.org/_afcms/manifest.json"
        return io.BytesIO(json.dumps(remote).encode())

    monkeypatch.setattr("urllib.request.urlopen", mock_urlopen)
    runpy.run_path("scripts/pages_changed.py", run_name="__main__")
    assert (tmp_path / "workflow.txt").read_text(
        encoding="utf-8"
    ) == f"changed={str(changed).lower()}\n"


def test_scheduled_deploy_follows_editorial_publication(tmp_path, monkeypatch):
    base_url = "https://example.org/AFCMS"
    generate_site(
        tmp_path, "editorial", {"name": "Город", "base_url": base_url}, dry_run=False
    )
    before_publication = "2026-12-01T04:59:59Z"
    initial = build(tmp_path, parse_as_of(before_publication))
    deployed_manifest = initial.manifest_path.read_bytes()
    workflow_output = tmp_path / "workflow.txt"
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("AFCMS_SCHEDULED", "true")
    monkeypatch.setenv("AFCMS_MANIFEST_PATH", str(initial.manifest_path))
    monkeypatch.setenv("GITHUB_OUTPUT", str(workflow_output))

    def published_manifest(request, *, timeout):
        assert request.full_url == f"{base_url}/_afcms/manifest.json"
        return io.BytesIO(deployed_manifest)

    monkeypatch.setattr("urllib.request.urlopen", published_manifest)
    route = "/places/observation-deck/"
    for moment, visible, changed in [
        (before_publication, False, False),
        (AS_OF, True, True),
        ("2026-12-15T04:59:59Z", True, False),
        ("2026-12-15T05:00:00Z", False, True),
        ("2026-12-15T05:15:00Z", False, False),
    ]:
        result = build(tmp_path, parse_as_of(moment))
        listing = (result.output_dir / "places/index.html").read_text(encoding="utf-8")
        sitemap = (result.output_dir / "sitemap.xml").read_text(encoding="utf-8")
        assert (
            result.output_dir / route.strip("/") / "index.html"
        ).is_file() is visible
        assert ("Смотровая площадка" in listing) is visible
        assert (f'href="/AFCMS{route}"' in listing) is visible
        assert (f"<loc>{base_url}{route}</loc>" in sitemap) is visible

        workflow_output.unlink(missing_ok=True)
        runpy.run_path("scripts/pages_changed.py", run_name="__main__")
        decision = workflow_output.read_text(encoding="utf-8")
        assert decision == f"changed={str(changed).lower()}\n", moment
        if decision == "changed=true\n":
            deployed_manifest = result.manifest_path.read_bytes()
