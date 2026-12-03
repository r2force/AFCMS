import json
import subprocess
import sys

import pytest

from afcms.build import build
from afcms.diagnostics import ProjectError
from afcms.preset import generate_site
from afcms.scheduling import parse_as_of

from test_pipeline import AS_OF


@pytest.mark.parametrize("defect", ["panel", "link", "stylesheet", "module"])
def test_preferences_report_page_and_fail(tmp_path, defect):
    generate_site(
        tmp_path,
        "accessible",
        {"name": "Сайт", "base_url": "https://example.org/lib"},
        dry_run=False,
    )
    result = build(tmp_path, parse_as_of(AS_OF))
    script = [sys.executable, "scripts/check_site_preferences.py"]
    layout = tmp_path / "design/layouts/base.html.j2"
    if defect == "link":
        layout = tmp_path / "design/partials/cookie-notice.html.j2"
    before, after = {
        "link": ("url_for('cookie-info')", "url_for('home')"),
        "panel": ('{% include "partials/low-vision.html.j2" %}', ""),
        "stylesheet": ("data-preferences-style", "data-other-style"),
        "module": ("data-preferences-script", "data-other-script"),
    }[defect]
    layout.write_text(layout.read_text().replace(before, after))
    with pytest.raises(ProjectError) as failure:
        build(tmp_path, parse_as_of(AS_OF), write=False)
    assert any(
        n.code == "E712" and n.file and n.hint for n in failure.value.diagnostics
    )
    if defect == "stylesheet":
        next(result.output_dir.rglob("low-vision.css")).unlink()
    else:
        html = result.output_dir / "index.html"
        html.write_text(html.read_text().replace("data-cookie-dismiss", "data-other"))
    completed = subprocess.run(script, cwd=tmp_path, capture_output=True, text=True)
    assert completed.returncode == 1
    assert any(
        issue["page"] == "home" for issue in json.loads(completed.stdout)["problems"]
    )
