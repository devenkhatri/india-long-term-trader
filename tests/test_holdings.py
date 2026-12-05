import json
from pathlib import Path

import pytest

from engine import holdings

FX = Path(__file__).parent / "fixtures"


def _load(name):
    return json.loads((FX / name).read_text())


def test_kite_normalise_adds_t1_and_keeps_isin():
    rows = holdings.normalise(_load("kite_holdings.json"), "kite")
    tcs = next(r for r in rows if r["symbol"] == "TCS")
    assert tcs["qty"] == 12 and tcs["avg_price"] == 3200.5 and tcs["isin"] == "INE467B01029"
    assert tcs["broker"] == "kite" and tcs["kind"] == "equity" and tcs["buy_date"] is None


def test_kite_mf_is_mf_kind():
    rows = holdings.normalise(_load("kite_mf_holdings.json"), "kite")
    assert rows[0]["kind"] == "mf" and rows[0]["qty"] == 120.5 and rows[0]["folio"] == "1234567/89"


def test_groww_normalise():
    rows = holdings.normalise(_load("groww_holdings.json"), "groww")
    assert {r["symbol"] for r in rows} == {"INFY", "ITC"}
    assert next(r for r in rows if r["symbol"] == "ITC")["avg_price"] == 410.25


def test_dhan_normalise_keeps_security_id():
    rows = holdings.normalise(_load("dhan_holdings.json"), "dhan")
    assert rows[0]["symbol"] == "RELIANCE" and rows[0]["security_id"] == "2885"
    assert rows[0]["qty"] == 5 and rows[0]["avg_price"] == 2400.0


def test_upstox_normalise():
    rows = holdings.normalise(_load("upstox_holdings.json"), "upstox")
    assert rows[0]["symbol"] == "SBIN" and rows[0]["qty"] == 40 and rows[0]["last_price"] == 780.0


def test_csv_import():
    rows = holdings.from_csv(FX / "holdings.csv")
    assert len(rows) == 3
    tcs = next(r for r in rows if r["symbol"] == "TCS")
    assert tcs["buy_date"] == "2024-01-15" and tcs["broker"] == "kite"
    assert next(r for r in rows if r["symbol"] == "INFY")["buy_date"] is None
    assert next(r for r in rows if r["kind"] == "mf")["qty"] == 120.5


def test_unrecognised_shape_errors():
    with pytest.raises(ValueError) as e:
        holdings.normalise([{"foo": 1, "bar": 2}], "mystery")
    msg = str(e.value)
    assert "symbol" in msg and "qty" in msg and "avg_price" in msg
    with pytest.raises(ValueError):
        holdings.normalise({"unexpected": 1}, "mystery")
    with pytest.raises(ValueError, match="qty"):  # never a silent zero
        holdings.normalise([{"tradingsymbol": "TCS", "average_price": 1}], "kite")


def test_merge_keeps_same_isin_as_separate_lots_and_totals_sum():
    a = holdings.normalise([{"tradingsymbol": "TCS", "isin": "X1", "quantity": 5, "average_price": 100}], "kite")
    b = holdings.normalise([{"trading_symbol": "TCS", "isin": "X1", "quantity": 5, "average_price": 200}], "groww")
    m = holdings.merge([a, b])
    assert len(m) == 2
    t = holdings.totals(m)
    assert len(t) == 1 and t[0]["qty"] == 10 and t[0]["avg_price"] == 150 and set(t[0]["brokers"]) == {"kite", "groww"}


def test_tradebook_fifo_assigns_lot_dates():
    rows = [{"broker": "kite", "symbol": "TCS", "isin": None, "qty": 10, "avg_price": 100.0,
             "buy_date": None, "kind": "equity"}]
    tb = [{"symbol": "TCS", "side": "BUY", "qty": 10, "date": "2023-01-10"},
          {"symbol": "TCS", "side": "SELL", "qty": 4, "date": "2023-06-01"},
          {"symbol": "TCS", "side": "BUY", "qty": 4, "date": "2024-02-01"}]
    out = holdings.apply_tradebook(rows, tb)
    assert [(r["qty"], r["buy_date"]) for r in out] == [(6, "2023-01-10"), (4, "2024-02-01")]


def test_tradebook_short_leaves_unknown_remainder():
    rows = [{"broker": "kite", "symbol": "TCS", "isin": None, "qty": 10, "avg_price": 100.0,
             "buy_date": None, "kind": "equity"}]
    out = holdings.apply_tradebook(rows, [{"symbol": "TCS", "side": "BUY", "qty": 3, "date": "2024-02-01"}])
    assert [(r["qty"], r["buy_date"]) for r in out] == [(3, "2024-02-01"), (7, None)]


def test_cli_holdings_import_merges_and_saves(tmp_path, capsys):
    from engine import cli
    out = tmp_path / "h.json"
    cli.main(["holdings-import", "--broker", "kite", "--file", str(FX / "kite_holdings.json"),
              "--csv", str(FX / "holdings.csv"), "--out", str(out)])
    res = json.loads(capsys.readouterr().out)
    assert res["ok"] and res["data"]["count"] == 5
    assert len(json.loads(out.read_text())) == 5
