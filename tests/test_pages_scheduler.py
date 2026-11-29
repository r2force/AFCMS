import io
import json
import runpy

import pytest

from afcms.preset import generate_site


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
