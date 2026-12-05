import json
from pathlib import Path

import httpx
import pytest

from engine.nse_client import NSEClient, NSEUnavailable

FIX = Path(__file__).parent / "fixtures"
ANN = (FIX / "nse_announcements_tcs.json").read_text()
HTML = (FIX / "nse_html_block.html").read_text()


class Clock:
    def __init__(self):
        self.t = 1000.0
        self.sleeps = []

    def now(self):
        return self.t

    def sleep(self, s):
        self.sleeps.append(s)
        self.t += s


def make(handler, **kw):
    clk = Clock()
    c = NSEClient(transport=httpx.MockTransport(handler), clock=clk.now,
                  sleep=clk.sleep, **kw)
    return c, clk


def ok_handler(log):
    def h(req: httpx.Request):
        log.append(req)
        if req.url.path == "/":
            return httpx.Response(200, text="<html>home</html>",
                                  headers={"set-cookie": "nsit=abc; Path=/"})
        return httpx.Response(200, text=ANN, headers={"content-type": "application/json"})
    return h


def test_warms_cookies_first():
    log = []
    c, _ = make(ok_handler(log))
    res = c.get_json("corporate-announcements", {"index": "equities", "symbol": "TCS"})
    assert log[0].url.host == "www.nseindia.com" and log[0].url.path == "/"
    assert log[1].url.path == "/api/corporate-announcements"
    assert log[1].url.params["symbol"] == "TCS"
    assert "nsit=abc" in log[1].headers.get("cookie", "")
    assert isinstance(res, list) and res[0]["symbol"] == "TCS"
    c.get_json("corporate-announcements", {})
    assert sum(1 for r in log if r.url.path == "/") == 1


def test_sends_browser_user_agent():
    log = []
    c, _ = make(ok_handler(log))
    c.get_json("x", {})
    for r in log:
        assert "Mozilla/5.0" in r.headers["user-agent"]


def test_html_response_raises_unavailable():
    def h(req):
        return httpx.Response(200, text=HTML, headers={"content-type": "text/html"})
    c, _ = make(h)
    with pytest.raises(NSEUnavailable) as e:
        c.get_json("x", {})
    assert e.value.reason


def test_403_raises_unavailable():
    calls = []

    def h(req):
        calls.append(req)
        return httpx.Response(403, text="denied")
    c, _ = make(h)
    with pytest.raises(NSEUnavailable):
        c.get_json("x", {})


def test_rate_limit_one_per_second():
    log = []
    c, clk = make(ok_handler(log))
    c.get_json("a", {})
    t_after_first = clk.t
    c.get_json("b", {})
    # requests: home, a, b -> consecutive requests at least 1s apart
    assert clk.sleeps and sum(clk.sleeps) >= 2.0 - 1e-9
    assert clk.t - t_after_first >= 1.0


def test_retries_three_times_then_unavailable():
    n = {"api": 0}

    def h(req):
        if req.url.path == "/":
            return httpx.Response(200, text="home")
        n["api"] += 1
        return httpx.Response(500, text="boom")
    c, _ = make(h)
    with pytest.raises(NSEUnavailable):
        c.get_json("x", {})
    assert n["api"] == 3


def test_retry_recovers():
    n = {"api": 0}

    def h(req):
        if req.url.path == "/":
            return httpx.Response(200, text="home")
        n["api"] += 1
        if n["api"] < 3:
            return httpx.Response(503, text="x")
        return httpx.Response(200, text="[1]")
    c, _ = make(h)
    assert c.get_json("x", {}) == [1]


def test_download_writes_file(tmp_path):
    def h(req):
        if req.url.path == "/":
            return httpx.Response(200, text="home")
        return httpx.Response(200, content=b"a,b\n1,2\n")
    c, _ = make(h)
    dest = tmp_path / "sub" / "f.csv"
    out = c.download("https://nsearchives.nseindia.com/content/f.csv", dest)
    assert out == dest and dest.read_bytes() == b"a,b\n1,2\n"
    assert not list(dest.parent.glob("*.tmp"))


def test_download_403_raises(tmp_path):
    def h(req):
        if req.url.path == "/":
            return httpx.Response(200, text="home")
        return httpx.Response(403)
    c, _ = make(h)
    with pytest.raises(NSEUnavailable):
        c.download("https://nsearchives.nseindia.com/x", tmp_path / "f")


@pytest.mark.live
def test_live_announcements_tcs():
    res = NSEClient().get_json("corporate-announcements",
                               {"index": "equities", "symbol": "TCS"})
    assert isinstance(res, list)
