import json
import socket
import ssl
from contextlib import contextmanager
from urllib.error import HTTPError, URLError

import pytest

from afcms.cli import main
from afcms.online import TIMEOUT_SECONDS, check_url

from conftest import put
from test_pipeline import AS_OF

URL = "https://start.example/test"
TARGET = "https://end.example/target"


class Transport:
    def __init__(self, responses, redirects):
        self.responses = iter(responses)
        self.redirects = redirects
        self.methods = []

    @contextmanager
    def open(self, request, *, timeout):
        assert request.full_url == URL
        assert timeout == TIMEOUT_SECONDS
        self.methods.append(request.get_method())
        status, target = next(self.responses)
        if target != URL:
            redirected = self.redirects.redirect_request(
                request, None, 302, "", {}, target
            )
            assert redirected.get_method() == request.get_method()
        if isinstance(status, Exception):
            raise URLError(status)
        if status >= 400:
            raise HTTPError(target, status, "", {}, None)

        class Response:
            def geturl(self):
                return target

        response = Response()
        response.status = status
        yield response


@pytest.mark.parametrize(
    "responses, final_status, error_type, methods",
    [
        ([(200, URL)], 200, None, ["HEAD"]),
        ([(200, TARGET)], 200, None, ["HEAD"]),
        ([(404, TARGET)], 404, "http", ["HEAD"]),
        ([(405, URL), (200, URL)], 200, None, ["HEAD", "GET"]),
        ([(501, URL), (200, TARGET)], 200, None, ["HEAD", "GET"]),
        ([(503, URL), (200, URL)], 200, None, ["HEAD", "HEAD"]),
        ([(TimeoutError(), TARGET)] * 2, None, "timeout", ["HEAD", "HEAD"]),
        ([(socket.gaierror(socket.EAI_NONAME, "DNS"), URL)], None, "dns", ["HEAD"]),
        (
            [(ssl.SSLCertVerificationError(1, "TLS"), TARGET)],
            None,
            "tls_verification",
            ["HEAD"],
        ),
    ],
)
def test_network_result(
    monkeypatch, tmp_path, responses, final_status, error_type, methods
):
    transports = []

    def opener(handler, https):
        transport = Transport(responses, handler)
        transports.append(transport)
        return transport

    monkeypatch.setattr("afcms.online.build_opener", opener)
    source = tmp_path / "index.md"
    result = check_url(URL, source, ssl.create_default_context())
    assert result.http_status == final_status
    assert result.error_type == error_type
    assert transports[0].methods == methods
    assert result.method == methods[-1] and result.attempts == len(methods)
    assert result.source == str(source) and result.url == URL
    assert result.final_url == responses[-1][1]
    assert result.duration_ms >= 0
    if result.final_url == TARGET:
        assert result.redirects[0].model_dump() == {
            "status": 302,
            "from_url": URL,
            "to_url": TARGET,
        }
    if error_type == "tls_verification":
        assert result.tls["certificate_verification"]
        assert result.tls["hostname_verification"]


def test_network_json_text_policy_and_doctor(site, capsys, monkeypatch):
    from afcms.online import NetworkResult

    def check(url, source, context):
        return NetworkResult(
            url=url,
            final_url=TARGET,
            method="HEAD",
            http_status=404,
            error_type="http",
            duration_ms=1,
            attempts=1,
            source=str(source),
            redirects=[],
        )

    monkeypatch.setattr("afcms.validation.check_url", check)
    put(
        site,
        "content/index.md",
        f"---\nid: home\ntitle: Город\nstatus: published\n---\n[Источник]({URL})\n",
    )
    command = ["check", "--online", "--as-of", AS_OF, "--root", str(site)]
    assert main(command) == 0
    assert "HEAD, HTTP 404" in capsys.readouterr().err
    assert main([*command, "--format", "json"]) == 0
    output = json.loads(capsys.readouterr().out)
    assert len(output["network_checks"]) == 2
    warning = next(item for item in output["diagnostics"] if item["code"] == "W710")
    assert warning["details"]["final_url"] == TARGET
    cfg = site / "site.yml"
    cfg.write_text(cfg.read_text() + "quality:\n  levels:\n    W710: error\n")
    assert main([*command, "--format", "json"]) == 1
    error = json.loads(capsys.readouterr().out)
    assert any(
        item["code"] == "W710" and item["severity"] == "error"
        for item in error["diagnostics"]
    )
    monkeypatch.setenv("SSL_CERT_FILE", str(site / "private-setting"))
    assert main(["doctor", "--root", str(site / "content"), "--format", "json"]) == 0
    stdout = capsys.readouterr().out
    doctor = json.loads(stdout)
    assert doctor["project_root"] == str(site)
    assert doctor["ssl"]["cafile_override"]
    assert "private-setting" not in stdout
