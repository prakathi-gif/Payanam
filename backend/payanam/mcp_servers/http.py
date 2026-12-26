"""One small JSON-over-HTTPS helper for the live tools."""
import json
import urllib.error
import urllib.parse
import urllib.request
from typing import Any


class ApiError(RuntimeError):
    """Safe to show: never contains the URL or headers, which can hold a key."""


def get_json(base_url: str, params: dict, headers: dict | None = None, timeout: int = 20) -> Any:
    """Return the parsed reply, or None if the API answered "no content"."""
    url = f"{base_url}?{urllib.parse.urlencode(params)}"
    request = urllib.request.Request(url, headers={"User-Agent": "travel-planner", **(headers or {})})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as reply:
            body = reply.read()
            return json.loads(body) if body.strip() else None
    except urllib.error.HTTPError as error:
        raise ApiError(f"the API answered HTTP {error.code}") from None
    except (OSError, ValueError) as error:
        raise ApiError(f"the API could not be read ({type(error).__name__})") from None
