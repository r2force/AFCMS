import os
import socket
import ssl
from dataclasses import dataclass
from errno import ECONNRESET, ETIMEDOUT
from http.client import HTTPException
from pathlib import Path
from time import monotonic
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, HTTPSHandler, Request, build_opener

from pydantic import BaseModel, Field

TIMEOUT_SECONDS = 5
MAX_ATTEMPTS_PER_METHOD = 2
TEMPORARY_HTTP = {408, 500, 502, 503, 504}


class Redirect(BaseModel):
    status: int
    from_url: str
    to_url: str


class NetworkResult(BaseModel):
    url: str
    final_url: str
    method: str
    http_status: int | None
    error_type: str | None
    duration_ms: int
    timeout_seconds: float = Field(
        gt=0, description="Тайм-аут операции сокета в секундах"
    )
    attempts: int
    source: str
    redirects: list[Redirect]
    tls: dict | None = None


@dataclass
class Failure:
    kind: str
    retry: bool = False
    tls: dict | None = None


def ssl_settings(context: ssl.SSLContext) -> dict:
    paths = ssl.get_default_verify_paths()
    return {
        "certificate_verification": context.verify_mode == ssl.CERT_REQUIRED,
        "hostname_verification": context.check_hostname,
        "default_cafile_available": paths.cafile is not None,
        "default_capath_available": paths.capath is not None,
        "cafile_override": bool(os.environ.get(paths.openssl_cafile_env)),
        "capath_override": bool(os.environ.get(paths.openssl_capath_env)),
        "loaded_ca_certificates": context.cert_store_stats()["x509_ca"],
    }


class Redirects(HTTPRedirectHandler):
    def __init__(self):
        self.chain: list[Redirect] = []

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if urlsplit(newurl).scheme not in {"http", "https"}:
            raise HTTPError(
                req.full_url, code, "Недопустимая схема редиректа", headers, fp
            )
        redirect = super().redirect_request(req, fp, code, msg, headers, newurl)
        if redirect is not None:
            redirect.method = req.get_method()
            self.chain.append(
                Redirect(status=code, from_url=req.full_url, to_url=newurl)
            )
        return redirect


def transport_failure(error, context: ssl.SSLContext) -> Failure:
    reason = error.reason if isinstance(error, URLError) else error
    if isinstance(reason, ssl.SSLError):
        kind = (
            "tls_verification"
            if isinstance(reason, ssl.SSLCertVerificationError)
            else "tls"
        )
        return Failure(
            kind,
            tls={
                **ssl_settings(context),
                "verify_code": getattr(reason, "verify_code", None),
                "verify_message": getattr(reason, "verify_message", None),
                "reason": getattr(reason, "reason", None),
            },
        )
    if isinstance(reason, socket.gaierror):
        return Failure("dns", reason.errno == socket.EAI_AGAIN)
    if isinstance(reason, TimeoutError) or getattr(reason, "errno", None) == ETIMEDOUT:
        return Failure("timeout", True)
    if isinstance(reason, ValueError):
        return Failure("invalid_url")
    return Failure("transport", getattr(reason, "errno", None) == ECONNRESET)


def check_url(
    url: str, source: Path, context: ssl.SSLContext, *, timeout: float = TIMEOUT_SECONDS
) -> NetworkResult:
    redirects = Redirects()
    opener = build_opener(redirects, HTTPSHandler(context=context))
    started = monotonic()
    method = "HEAD"
    attempts = 0
    method_attempts = 0
    while True:
        attempts += 1
        method_attempts += 1
        redirects.chain.clear()
        final_url = url
        status = None
        failure = None
        try:
            with opener.open(Request(url, method=method), timeout=timeout) as response:
                final_url = response.geturl()
                status = response.status
        except HTTPError as error:
            with error:
                final_url = error.geturl()
                status = error.code
            if method == "HEAD" and status in {405, 501}:
                method = "GET"
                method_attempts = 0
                continue
            failure = Failure("http", status in TEMPORARY_HTTP)
        except (OSError, ValueError, HTTPException) as error:
            if redirects.chain:
                final_url = redirects.chain[-1].to_url
            failure = transport_failure(error, context)
        if (
            not failure
            or not failure.retry
            or method_attempts >= MAX_ATTEMPTS_PER_METHOD
        ):
            break
    return NetworkResult(
        url=url,
        final_url=final_url,
        method=method,
        http_status=status,
        error_type=failure.kind if failure else None,
        duration_ms=round((monotonic() - started) * 1000),
        timeout_seconds=timeout,
        attempts=attempts,
        source=str(source),
        redirects=redirects.chain,
        tls=failure.tls if failure else None,
    )


def failure_message(result: NetworkResult) -> str:
    descriptions = {
        "tls_verification": "ошибка проверки сертификата TLS",
        "tls": "ошибка TLS",
        "dns": "ошибка DNS",
        "timeout": "истекло время ожидания",
        "transport": "ошибка соединения",
        "invalid_url": "некорректный URL",
    }
    cause = (
        f"HTTP {result.http_status}"
        if result.http_status is not None
        else descriptions.get(result.error_type, "сетевая ошибка")
    )
    if result.tls:
        details = result.tls["verify_message"] or result.tls["reason"]
        if details:
            cause = f"{cause} ({details})"
    return (
        f"URL недоступен: {result.url} → {result.final_url}, {result.method}, "
        f"{cause}, попыток {result.attempts}, {result.duration_ms} мс, "
        f"тайм-аут сокета {result.timeout_seconds:g} с"
    )
