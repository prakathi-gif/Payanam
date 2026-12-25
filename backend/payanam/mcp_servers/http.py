"""One small JSON-over-HTTPS helper for the live tools."""
import json
import urllib.error
import urllib.parse
import urllib.request


class ApiError(RuntimeError):
    """Safe to show: never contains the URL, because the URL can hold a key."""


def get_json(base_url: str, params: dict) -> dict:
    url = f"{base_url}?{urllib.parse.urlencode(params)}"
    request = urllib.request.Request(url, headers={"User-Agent": "travel-planner"})
    try:
        with urllib.request.urlopen(request, timeout=20) as reply:
            data = json.load(reply)
    except urllib.error.HTTPError as error:
        raise ApiError(f"the API answered HTTP {error.code}") from None
    except (OSError, ValueError) as error:
        raise ApiError(f"the API could not be read ({type(error).__name__})") from None
    if not isinstance(data, dict):
        raise ApiError("the API reply was not a JSON object")
    return data
