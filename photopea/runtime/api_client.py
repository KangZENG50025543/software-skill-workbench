"""Small synchronous OpenAI-compatible client shared by benchmark executors."""

import http.client
import json
import socket
import ssl
import time
from collections import Counter
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit, urlunsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener


RETRY_SECONDS = 10
REQUEST_TIMEOUT_SECONDS = 180


class APIError(RuntimeError):
    """A terminal error. Its public fields do not contain headers or provider bodies."""

    def __init__(self, kind, status=None, *, attempts=0, elapsed_seconds=0.0, retry_counts=None):
        self.kind = kind
        self.status = status
        self.attempts = attempts
        self.elapsed_seconds = elapsed_seconds
        self.retry_counts = dict(retry_counts or {})
        suffix = f" (HTTP {status})" if status is not None else ""
        super().__init__(f"API {kind}{suffix}")


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _chat_url(base_url):
    try:
        parsed = urlsplit(base_url)
        valid = bool(parsed.hostname) and parsed.username is None and parsed.password is None
        valid = valid and not (parsed.query or parsed.fragment)
        tls_or_loopback = parsed.scheme == "https" or (
            parsed.scheme == "http" and parsed.hostname in {"localhost", "127.0.0.1", "::1"}
        )
        # Accessing .port validates any supplied port before sending credentials.
        _ = parsed.port
    except (TypeError, ValueError):
        raise APIError("invalid_endpoint") from None
    if not (valid and tls_or_loopback):
        raise APIError("invalid_endpoint")
    path = parsed.path.rstrip("/")
    if not path.endswith("/chat/completions"):
        path += "/chat/completions"
    return urlunsplit((parsed.scheme, parsed.netloc, path, "", ""))


def _classify(status, detail):
    if isinstance(detail, dict) and isinstance(detail.get("error"), dict):
        detail = detail["error"]
    if isinstance(detail, dict):
        detail = " ".join(str(detail.get(key, "")) for key in ("code", "type", "message", "detail"))
    message = str(detail).lower()
    if status == 402 or any(token in message for token in (
        "insufficient_quota", "insufficient_balance", "insufficient balance", "insufficient funds",
        "insufficient credit", "balance is insufficient", "balance is not enough", "余额不足", "欠费",
    )):
        return "billing"
    if status == 401:
        return "authentication"
    if status == 403:
        return "permission"
    if status == 429:
        return "rate_limit"
    if status == 408:
        return "request_timeout"
    if 500 <= status < 600:
        return "server"
    if 300 <= status < 400:
        return "redirect"
    return "invalid_request"


def _decode(body):
    try:
        return json.loads(body)
    except (UnicodeError, ValueError):
        return None


def chat(messages, *, model, base_url, api_key, max_tokens, temperature, seed=None, json_mode=False, thinking=None):
    """Return the standard completion and bounded, non-secret local transport metadata."""
    if not (isinstance(api_key, str) and api_key.strip() and isinstance(model, str) and model.strip()):
        raise APIError("configuration")
    if any(char in api_key for char in "\r\n"):
        raise APIError("configuration")
    endpoint = _chat_url(base_url)
    if thinking not in (None, "enabled", "disabled"):
        raise APIError("configuration")
    payload = {"model": model, "messages": messages, "max_tokens": max_tokens,
               "temperature": temperature, "stream": False}
    if thinking is None and urlsplit(endpoint).hostname == "api.deepseek.com" and model == "deepseek-flash":
        thinking = "disabled"
    if thinking is not None:
        payload["thinking"] = {"type": thinking}
    if seed is not None:
        payload["seed"] = seed
    if json_mode:
        payload["response_format"] = {"type": "json_object"}
    request = Request(endpoint, data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                      headers={"Authorization": "Bearer " + api_key, "Content-Type": "application/json"},
                      method="POST")
    opener = build_opener(_NoRedirect())
    retries = Counter()
    attempts = 0
    began = time.monotonic()
    while True:
        attempts += 1
        started = time.monotonic()
        status = None
        try:
            with opener.open(request, timeout=REQUEST_TIMEOUT_SECONDS) as response:
                status = response.status
                data = _decode(response.read())
            if isinstance(data, dict) and data.get("error"):
                kind = _classify(status, data)
            elif (isinstance(data, dict) and isinstance(data.get("choices"), list) and data["choices"]
                  and isinstance(data["choices"][0], dict) and isinstance(data["choices"][0].get("message"), dict)):
                data["_transport"] = {"attempts": attempts, "retries": attempts - 1,
                                      "retry_counts": dict(retries), "request_seconds": time.monotonic() - started,
                                      "elapsed_seconds": time.monotonic() - began}
                return data
            else:
                kind = "invalid_response"
        except HTTPError as exc:
            status = exc.code
            try:
                body = exc.read(65536)
            except (OSError, http.client.HTTPException):
                body = b""
            finally:
                exc.close()
            kind = _classify(status, _decode(body) or body.decode("utf-8", errors="replace"))
        except (URLError, OSError, http.client.HTTPException) as exc:
            cause = getattr(exc, "reason", exc)
            if isinstance(cause, ssl.SSLCertVerificationError):
                kind = "tls_certificate"
            elif isinstance(cause, (TimeoutError, socket.timeout)):
                kind = "transport_timeout"
            else:
                kind = "network"
        if attempts >= 3 or kind not in {"server", "rate_limit", "request_timeout", "transport_timeout", "network"}:
            raise APIError(kind, status, attempts=attempts, elapsed_seconds=time.monotonic()-began,
                           retry_counts=retries) from None
        retries[kind] += 1
        time.sleep(RETRY_SECONDS)
