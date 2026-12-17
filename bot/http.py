"""HTTP with timeouts and a small retry policy."""
import logging
import math
import time
from dataclasses import dataclass

import requests

log = logging.getLogger("bot.http")
TIMEOUT = 15
MAX_RETRIES = 2


class HttpError(Exception):
    """A request failed for good. The message never contains the URL."""


@dataclass
class RetryBudget:
    """Share a bounded retry allowance across one logical provider call."""
    remaining: int = MAX_RETRIES

    def take(self) -> bool:
        if self.remaining <= 0:
            return False
        self.remaining -= 1
        return True


def request(method: str, url: str, *, budget: RetryBudget | None = None,
            **kwargs) -> requests.Response:
    """Send a request with at most two retries, even across AI validation retries.

    POSTs are retried only for connect timeouts or 429. Do not follow POST
    redirects: a redirect could replay a delivery or look like a false success.
    """
    kwargs.setdefault("timeout", TIMEOUT)
    safe = method.upper() == "GET"
    if not safe:
        kwargs["allow_redirects"] = False
    budget = budget if budget is not None else RetryBudget()
    for attempt in range(MAX_RETRIES + 1):
        wait = 2 ** attempt
        try:
            response = requests.request(method, url, **kwargs)
        except requests.RequestException as exc:
            retry = safe or isinstance(exc, requests.ConnectTimeout)
            problem = type(exc).__name__
        else:
            code = response.status_code
            if (safe and response.ok) or (not safe and 200 <= code < 300):
                return response
            retry = code == 429 or (safe and code >= 500)
            problem = f"HTTP {code}"
            if code == 429:
                try:
                    hint = float(response.headers.get("Retry-After", wait))
                    if math.isfinite(hint) and hint >= 0:
                        wait = max(wait, min(hint, 30))
                except (TypeError, ValueError):
                    pass
        if not retry or attempt == MAX_RETRIES or not budget.take():
            raise HttpError(problem)
        log.warning("%s, retrying in %.0fs", problem, wait)
        time.sleep(wait)
