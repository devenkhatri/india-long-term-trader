import pandas as pd

from engine import peers


def fund(industry, mcap, **kw):
    d = {"industry": industry, "market_cap_cr": mcap, "is_financial": False,
         "sales": [100.0, 110, 121, 133.1], "net_profit": [10.0, 11, 12.1, 13.31],
         "roce_pct": [20.0, 21, 22, 23], "borrowings": [50.0, 50, 50, 50], "equity": [100.0] * 4,
         "pe_current": 25.0, "price": 100.0}
    d.update(kw)
    return d


DATA = {
    "AAA": fund("IT Services", 1000), "BBB": fund("IT Services", 900), "CCC": fund("IT Services", 5000),
    "DDD": fund("IT Services", 1100), "EEE": fund("IT Services", 100), "FFF": fund("Banks", 1000),
    "SMEX-SM": fund("IT Services", 1000),
}


def loader(s):
    return DATA[s]


def test_peers_same_industry_nearest_mcap():
    out = peers.find("AAA", k=3, available=list(DATA), loader=loader)
    assert out == ["BBB", "DDD", "EEE"]  # same industry only, nearest mcap first, no FFF, no SME, not itself


def test_peers_override():
    out = peers.find("AAA", override=["FFF", "EEE"], available=list(DATA), loader=loader)
    assert out == ["FFF", "EEE"]


def test_peers_note_when_few():
    found = peers.find("AAA", k=4, available=["AAA", "BBB"], loader=loader)
    assert found == ["BBB"]
    assert "WebSearch" in peers.note(found, "AAA")
    assert peers.note(["B", "C", "D"], "AAA") is None


def test_table_columns():
    df = pd.DataFrame({"close": [100.0] * 299 + [120.0]},
                      index=pd.bdate_range("2025-01-01", periods=300))
    rows = peers.table(["AAA"], loader=loader, history=lambda s: df)
    r = rows[0]
    assert r["symbol"] == "AAA" and r["roce_pct"] == 23
    assert abs(r["sales_cagr_3y_pct"] - 10) < 0.01 and abs(r["profit_cagr_3y_pct"] - 10) < 0.01
    assert r["debt_equity"] == 0.5 and r["pe"] == 25.0 and r["pb"] is None
    assert abs(r["return_1y_pct"] - 20) < 0.01


def test_table_survives_missing_data():
    def bad(s):
        raise FileNotFoundError(s)
    rows = peers.table(["ZZZ"], loader=bad, history=lambda s: 1 / 0)
    assert rows[0]["symbol"] == "ZZZ" and rows[0]["roce_pct"] is None
