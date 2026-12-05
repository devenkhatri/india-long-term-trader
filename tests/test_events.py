import json
from datetime import date

from engine import events, store, watchlist

TODAY = date(2026, 12, 7)  # Monday


def _it(symbol, d, type=None, detail="x"):
    r = {"symbol": symbol, "date": d, "detail": detail, "source": "s", "url": "u"}
    if type:
        r["type"] = type
    return r


def test_parses_dividend_ex_date():
    out = events.upcoming(events.normalise([_it("TCS", "2026-12-10", "dividend", "Ex-date for Rs 10 dividend")]), ["TCS"], today=TODAY)
    assert out[0]["type"] == "dividend" and out[0]["date"] == "2026-12-10"
    assert "price drop on ex-date is not a loss" in out[0]["note"]


def test_buyback_note():
    out = events.upcoming(events.normalise([_it("TCS", "2026-12-10", "buyback")]), ["TCS"], today=TODAY)
    assert "taxed as capital gains from 1 April 2026" in out[0]["note"]


def test_sorted_by_date():
    items = events.normalise([_it("TCS", "2026-12-20", "agm"), _it("INFY", "2026-12-09", "results")])
    out = events.upcoming(items, ["TCS", "INFY"], today=TODAY)
    assert [e["date"] for e in out] == ["2026-12-09", "2026-12-20"]
    assert "results-analyst will run after this" in out[0]["note"]


def test_window_filter():
    items = events.normalise([_it("TCS", "2026-12-08", "agm"), _it("TCS", "2027-02-20", "agm"),
                              _it("TCS", "2026-12-01", "agm"), _it("WIPRO", "2026-12-09", "agm")])
    assert [e["date"] for e in events.upcoming(items, ["TCS"], days=30, today=TODAY)] == ["2026-12-08"]
    assert len(events.upcoming(items, ["TCS"], days=90, today=TODAY)) == 2


def test_type_inferred_from_text():
    out = events.normalise([_it("TCS", "2026-12-10", None, "Board to consider buyback of shares"),
                            _it("TCS", "2026-12-11", None, "Stock split record date"),
                            _it("TCS", "2026-12-12", None, "Annual General Meeting")])
    assert [e["type"] for e in out] == ["buyback", "split", "agm"]


def test_dedupe():
    out = events.normalise([_it("tcs", "2026-12-10", "dividend"), _it("TCS", "2026-12-10", "dividend", "dup")])
    assert len(out) == 1


def test_holiday_date_flagged():
    items = events.normalise([_it("TCS", "2026-12-25", "agm"), _it("TCS", "2026-12-12", "agm"), _it("TCS", "2026-12-15", "agm")])
    out = {e["date"]: e["note"] for e in events.upcoming(items, ["TCS"], days=30, today=TODAY)}
    assert "market closed that day" in out["2026-12-25"]
    assert "market closed that day" in out["2026-12-12"]  # Saturday
    assert "market closed that day" not in out["2026-12-15"]


def test_default_symbols_from_holdings_and_watchlist(data_dir):
    store.write_json("cache/holdings_2026-12-05.json", [{"symbol": "TCS", "kind": "equity"}, {"symbol": "HDFCBANK-MF", "kind": "mf"}])
    watchlist.add("INFY", {"type": "price_below", "level": 1000})
    assert events.default_symbols() == ["INFY", "TCS"]
    f = data_dir / "ev.json"
    f.write_text(json.dumps([_it("TCS", "2026-12-10", "agm"), _it("ZZZ", "2026-12-10", "agm")]))
    from engine import cli
    import io, contextlib
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        cli.main(["events", "--file", str(f), "--days", "30", "--today", "2026-12-07"])
    d = json.loads(buf.getvalue())["data"]
    assert [e["symbol"] for e in d["events"]] == ["TCS"]
