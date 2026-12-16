"""HTTP with timeouts and a small retry policy."""
import logging
import time

import requests

log = logging.getLogger("bot.http")
TIMEOUT = 15
MAX_RETRIES = 2


class HttpError(Exception):
    """A request failed for good. The message never contains the URL."""


def request(method: str, url: str, **kwargs) -> requests.Response:
    """Send a request, retrying with exponential backoff.

    POSTs are retried only when the server cannot have accepted them
    (connect timeout or 429), so a slow reply never causes a double post.
    """
    kwargs.setdefault("timeout", TIMEOUT)
    safe = method.upper() == "GET"
    for attempt in range(MAX_RETRIES + 1):
        wait = 2 ** attempt
        try:
            response = requests.request(method, url, **kwargs)
        except requests.RequestException as exc:
            retry = safe or isinstance(exc, requests.ConnectTimeout)
            problem = type(exc).__name__
        else:
            if response.ok:
                return response
            code = response.status_code
            retry = code == 429 or (safe and code >= 500)
            problem = f"HTTP {code}"
            if code == 429:
                try:
                    wait = min(float(response.headers.get("Retry-After", wait)), 30)
                except ValueError:
                    pass
        if not retry or attempt == MAX_RETRIES:
            raise HttpError(problem)
        log.warning("%s, retrying in %.0fs", problem, wait)
        time.sleep(wait)
