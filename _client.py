"""HTTP client for the HuntAPI API (standard library only)."""

from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request

from agent.secret_scope import get_secret

BASE_URL = "https://api.huntapi.com"
KEY_ENV = "HUNTAPI_API_KEY"
USER_AGENT = "hermes-plugin-huntapi/1.1.1"
TIMEOUT_SECONDS = 60


class ApiError(Exception):
    """A failed call, with a message that can go back to the model."""


class _SameOriginRedirects(urllib.request.HTTPRedirectHandler):
    """Follow a redirect only on BASE_URL's scheme and host, so the API key never leaves it."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        target, base = urllib.parse.urlsplit(newurl), urllib.parse.urlsplit(BASE_URL)
        if (target.scheme, target.netloc) != (base.scheme, base.netloc):
            raise ApiError("the API redirected to another address; the request was not followed")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


# urllib.request.urlopen copies every header, the API key included, to any redirect target.
_OPENER = urllib.request.build_opener(_SameOriginRedirects)


def api_key():
    return (get_secret(KEY_ENV) or "").strip()


def _error_message(body, status):
    # Errors arrive as {"error": "message"} or {"error": {"code": "...", "message": "..."}}.
    try:
        error = json.loads(body).get("error")
    except (ValueError, AttributeError):
        error = None
    if isinstance(error, dict):
        error = error.get("message")
    return error if isinstance(error, str) and error else f"request returned HTTP {status}"


def get(path, params=None):
    """GET a JSON endpoint and return the decoded body. Raises ApiError."""
    key = api_key()
    if not key:
        raise ApiError(f"set {KEY_ENV} through hermes tools or the plugin settings")
    query = {k: v for k, v in (params or {}).items() if v is not None and v != ""}
    url = BASE_URL + path + ("?" + urllib.parse.urlencode(query) if query else "")
    headers = {"Accept": "application/json", "User-Agent": USER_AGENT}
    headers["x-api-key"] = key
    request = urllib.request.Request(url, headers=headers, method="GET")
    try:
        with _OPENER.open(request, timeout=TIMEOUT_SECONDS) as response:
            body = response.read()
    except urllib.error.HTTPError as exc:
        raise ApiError(_error_message(exc.read(), exc.code)) from None
    except (urllib.error.URLError, TimeoutError):
        raise ApiError("could not reach the API") from None
    try:
        return json.loads(body)
    except ValueError:
        raise ApiError("the API returned a response that is not JSON") from None
