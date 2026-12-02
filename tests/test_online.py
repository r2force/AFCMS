import json
import socket
import ssl
from contextlib import contextmanager
from urllib.error import HTTPError, URLError

import pytest
from jsonschema import Draft202012Validator

from afcms.cli import main
from afcms.online import TIMEOUT_SECONDS, check_url

from conftest import put
from test_pipeline import AS_OF

URL = "https://start.example/test"
TARGET = "https://end.example/target"


class Transport:
    def __init__(self, responses, redirects, timeout):
        self.responses = iter(responses)
        self.redirects = redirects
        self.timeout = timeout
        self.methods = []

    @contextmanager
    def open(self, request, *, timeout):
        assert request.full_url == URL
        assert timeout == self.timeout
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


@pytest.mark.parametrize("timeout", [None, 12.5])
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
    monkeypatch, tmp_path, responses, final_status, error_type, methods, timeout
):
    transports = []

    def opener(handler, https):
        transport = Transport(responses, handler, timeout or TIMEOUT_SECONDS)
        transports.append(transport)
        return transport

    monkeypatch.setattr("afcms.online.build_opener", opener)
    source = tmp_path / "index.md"
    timeout_option = {} if timeout is None else {"timeout": timeout}
    result = check_url(URL, source, ssl.create_default_context(), **timeout_option)
    assert result.http_status == final_status
    assert result.error_type == error_type
    assert transports[0].methods == methods
    assert result.method == methods[-1] and result.attempts == len(methods)
    assert result.source == str(source) and result.url == URL
    assert result.final_url == responses[-1][1]
    assert result.duration_ms >= 0
    assert result.timeout_seconds == (timeout or TIMEOUT_SECONDS)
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

    def check(url, source, context, *, timeout):
        return NetworkResult(
            url=url,
            final_url=TARGET,
            method="HEAD",
            http_status=404,
            error_type="http",
            duration_ms=1,
            timeout_seconds=timeout,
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
    text = capsys.readouterr().err
    assert "HEAD, HTTP 404" in text
    assert f"тайм-аут сокета {TIMEOUT_SECONDS} с" in text
    command += ["--online-timeout", "12.5"]
    assert main([*command, "--format", "json"]) == 0
    output = json.loads(capsys.readouterr().out)
    assert len(output["network_checks"]) == 2
    assert all(result["timeout_seconds"] == 12.5 for result in output["network_checks"])
    assert main(["schema", "build_result", "--format", "json"]) == 0
    schema = json.loads(capsys.readouterr().out)["schema"]
    Draft202012Validator(schema).validate(output)
    assert "timeout_seconds" in schema["$defs"]["NetworkResult"]["required"]
    warning = next(item for item in output["diagnostics"] if item["code"] == "W710")
    assert warning["details"]["final_url"] == TARGET
    assert warning["details"]["timeout_seconds"] == 12.5
    cfg = site / "site.yml"
    cfg.write_text(cfg.read_text() + "quality:\n  levels:\n    W710: error\n")
    assert main([*command, "--format", "json"]) == 1
    error = json.loads(capsys.readouterr().out)
    assert any(
        item["code"] == "W710"
        and item["severity"] == "error"
        and item["details"]["timeout_seconds"] == 12.5
        for item in error["diagnostics"]
    )
    monkeypatch.setenv("SSL_CERT_FILE", str(site / "private-setting"))
    assert main(["doctor", "--root", str(site / "content"), "--format", "json"]) == 0
    stdout = capsys.readouterr().out
    doctor = json.loads(stdout)
    assert doctor["project_root"] == str(site)
    assert doctor["ssl"]["cafile_override"]
    assert "private-setting" not in stdout


@pytest.mark.parametrize(
    "arguments",
    [["--online-timeout", "12"]]
    + [
        ["--online", f"--online-timeout={value}"]
        for value in ("0", "-1", "nan", "inf", "1e30", "долго")
    ],
)
def test_invalid_online_timeout(capsys, arguments):
    assert main(["check", "--format", "json", *arguments]) == 2
    output = json.loads(capsys.readouterr().out)
    assert output["ok"] is False
    assert output["diagnostics"][0]["code"] == "E001"
    assert "--online-timeout" in output["diagnostics"][0]["message"]
