import pytest

from engine import cli, theses


def _add(sym="HDFCBANK", **kw):
    args = dict(why="Compounder", wrong_if="NPA spikes", horizon_years=5, price=1500.0)
    args.update(kw)
    return theses.add(sym, **args)


def test_add_get():
    t = _add()
    assert t["status"] == "open" and t["notes"] == [] and t["opened_at"]
    got = theses.get("hdfcbank")
    assert got["why"] == "Compounder" and got["horizon_years"] == 5 and got["price"] == 1500.0


def test_add_while_open_updates():
    _add()
    t = _add(why="Better why", price=1600.0)
    assert t["why"] == "Better why" and t["price"] == 1600.0
    assert len(theses.list(open_only=False)) == 1


def test_update_note_and_fields():
    _add()
    t = theses.update("HDFCBANK", note="Q3 fine", wrong_if="ROE < 12")
    assert t["wrong_if"] == "ROE < 12" and t["notes"][0]["text"] == "Q3 fine" and t["notes"][0]["date"]
    with pytest.raises(ValueError):
        theses.update("NOPE", note="x")


def test_close_keeps_history():
    _add(price=1500.0)
    c = theses.close("HDFCBANK", "Sold on target", 1800.0)
    assert c["status"] == "closed" and c["return_pct"] == pytest.approx(20.0)
    assert c["outcome"] == "Sold on target" and c["sell_price"] == 1800.0 and c["closed_at"]
    assert theses.get("HDFCBANK") is None
    _add(price=1700.0)
    assert theses.get("HDFCBANK")["price"] == 1700.0
    assert len(theses.list(open_only=False)) == 2
    with pytest.raises(ValueError):
        theses.close("NOPE", "x", 1.0)


def test_list_open_only():
    _add("AAA"); _add("BBB")
    theses.close("AAA", "done", 10.0)
    assert [t["symbol"] for t in theses.list()] == ["BBB"]
    assert len(theses.list(open_only=False)) == 2


def test_cli(capsys):
    cli.main(["thesis-add", "--symbol", "TCS", "--why", "w", "--wrong-if", "x", "--horizon-years", "3", "--price", "100"])
    cli.main(["thesis-update", "--symbol", "TCS", "--note", "hi"])
    cli.main(["thesis-show", "--symbol", "TCS"])
    cli.main(["thesis-list"])
    cli.main(["thesis-close", "--symbol", "TCS", "--outcome", "o", "--sell-price", "110"])
    out = capsys.readouterr().out
    assert '"return_pct": 10.0' in out and '"hi"' in out
    with pytest.raises(SystemExit):
        cli.main(["thesis-show", "--symbol", "ZZZ"])
