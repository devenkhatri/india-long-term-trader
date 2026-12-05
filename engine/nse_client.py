"""Single gateway for all NSE requests.

NSE has no official API. Its website JSON only answers browser-like sessions
that first visited the homepage (cookies). This client sends a browser
User-Agent, warms cookies once, limits to 1 request/second and retries 3 times.
Failures (401/403, HTML instead of JSON, exhausted retries) raise NSEUnavailable.
"""
import json
import time
from pathlib import Path

import httpx

HOME = "https://www.nseindia.com"
API_BASE = "https://www.nseindia.com/api/"
UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")
HEADERS = {
    "User-Agent": UA,
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "en-US,en;q=0.9",
    "Referer": HOME + "/",
}
MIN_INTERVAL = 1.0
RETRIES = 3
BACKOFF = 1.0


class NSEUnavailable(Exception):
    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


class NSEClient:
    def __init__(self, transport: httpx.BaseTransport | None = None,
                 clock=time.monotonic, sleep=time.sleep, timeout: float = 30.0):
        self._client = httpx.Client(transport=transport, headers=HEADERS,
                                    timeout=timeout, follow_redirects=True)
        self._clock = clock
        self._sleep = sleep
        self._last: float | None = None
        self._warmed = False

    def _throttle(self) -> None:
        if self._last is not None:
            wait = MIN_INTERVAL - (self._clock() - self._last)
            if wait > 0:
                self._sleep(wait)
        self._last = self._clock()

    def _send(self, url: str, params: dict | None = None) -> httpx.Response:
        self._throttle()
        return self._client.get(url, params=params)

    def _warm(self) -> None:
        if self._warmed:
            return
        try:
            r = self._send(HOME + "/")
        except httpx.HTTPError as e:
            raise NSEUnavailable(f"could not reach nseindia.com: {e}") from e
        if r.status_code in (401, 403):
            raise NSEUnavailable(f"NSE blocked the session (HTTP {r.status_code})")
        self._warmed = True

    def _request(self, url: str, params: dict | None = None) -> httpx.Response:
        self._warm()
        last = "unknown error"
        for attempt in range(RETRIES):
            if attempt:
                self._sleep(BACKOFF * attempt)
            try:
                r = self._send(url, params)
            except httpx.HTTPError as e:
                last = f"network error: {e}"
                continue
            if r.status_code in (401, 403):
                raise NSEUnavailable(f"NSE refused the request (HTTP {r.status_code})")
            if r.status_code >= 400:
                last = f"HTTP {r.status_code}"
                continue
            return r
        raise NSEUnavailable(f"NSE request failed after {RETRIES} attempts: {last}")

    def get_json(self, path: str, params: dict | None = None) -> dict | list:
        r = self._request(API_BASE + path.lstrip("/"), params or {})
        try:
            return json.loads(r.text)
        except ValueError as e:
            raise NSEUnavailable("NSE returned a non-JSON response (likely blocked "
                                 "or endpoint changed)") from e

    def download(self, url: str, dest: Path) -> Path:
        r = self._request(url)
        dest = Path(dest)
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_name(dest.name + ".tmp")
        tmp.write_bytes(r.content)
        tmp.replace(dest)
        return dest
