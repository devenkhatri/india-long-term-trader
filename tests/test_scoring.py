import json

from engine import scoring, store, verdicts

GOOD_Q = {"pass": True, "checks": {}, "confidence": "high"}


def val(band, fair=20.0, late=None):
    return {"band": band, "pe": 30, "fair_pe_level": fair, "late_cycle": late}


def run(band="Fair", trend="healthy", mood="Calm", q=GOOD_Q, flags=None, results=None, smart=None, **kw):
    return scoring.stock_verdict(q, val(band, **kw), {"trend": trend}, mood, flags or [], results, smart)


def test_rule1_serious_flag_avoids():
    r = run(flags=[{"severity": "serious", "text": "auditor resigned"}])
    assert r["verdict"] == "Avoid" and "serious_red_flag" in r["overrides"]


def test_minor_flag_does_not_avoid():
    assert run(flags=[{"severity": "minor"}])["verdict"] == "Buy now"


def test_rule2_failed_quality_avoids():
    assert run(q={"pass": False})["verdict"] == "Avoid"


def test_rule2_insufficient_data_waits():
    r = run(q={"pass": None})
    assert r["verdict"] == "Wait" and "insufficient data" in r["reasons"][0].lower()
    assert r["wait_trigger"] is None


def test_insufficient_valuation_waits():
    r = run(band="Insufficient data")
    assert r["verdict"] == "Wait" and r["wait_trigger"] is None
    assert any("insufficient data" in x.lower() for x in r["reasons"])


def test_rule3_very_expensive_waits_with_pe_trigger():
    r = run(band="Very expensive", fair=22.5)
    assert r["verdict"] == "Wait"
    assert r["wait_trigger"] == {"type": "pe", "level": 22.5}


def test_rule4_fair_healthy_calm_buy_now():
    assert run("Fair")["verdict"] == "Buy now"
    assert run("Cheap")["verdict"] == "Buy now"


def test_rule5_weak_trend_or_stressed_buys_in_parts():
    assert run("Fair", trend="weak")["verdict"] == "Buy in parts"
    assert run("Cheap", trend="mixed")["verdict"] == "Buy in parts"
    assert run("Fair", mood="Stressed")["verdict"] == "Buy in parts"


def test_rule6_expensive():
    assert run("Expensive")["verdict"] == "Buy in parts"
    assert run("Expensive", trend="weak")["verdict"] == "Wait"


def test_rule7_late_cycle_waits_else_follows_trend():
    assert run("Cycle-based", late=True)["verdict"] == "Wait"
    assert run("Cycle-based", late=False)["verdict"] == "Buy now"
    assert run("Cycle-based", late=False, trend="weak")["verdict"] == "Buy in parts"


def test_rule8_weak_results_downgrade():
    r = run(results={"verdict": "Weak", "flags": ["profit fell"]})
    assert r["verdict"] == "Buy in parts" and "results_downgrade" in r["overrides"]
    r = run(trend="weak", results={"verdict": "Weak", "flags": ["x"]})
    assert r["verdict"] == "Wait"
    assert run(results={"verdict": "Weak", "flags": []})["verdict"] == "Buy now"


def test_rule8_audit_modified_avoids():
    assert run(results={"audit_modified": True})["verdict"] == "Avoid"


def test_rule9_cluster_buying_upgrades_trend_wait():
    r = run("Expensive", trend="weak", smart={"cluster_buying": True})
    assert r["verdict"] == "Buy in parts" and "smart_money_upgrade" in r["overrides"]


def test_rule9_upgrades_results_downgrade_wait():
    r = run(trend="weak", results={"verdict": "Weak", "flags": ["x"]}, smart={"cluster_buying": True})
    assert r["verdict"] == "Buy in parts"


def test_rule9_does_not_upgrade_very_expensive_wait():
    assert run("Very expensive", smart={"cluster_buying": True})["verdict"] == "Wait"


def test_rule9_does_not_upgrade_insufficient_data_wait():
    assert run(q={"pass": None}, smart={"cluster_buying": True})["verdict"] == "Wait"
    assert run("Insufficient data", smart={"cluster_buying": True})["verdict"] == "Wait"


def test_rule9_does_not_upgrade_late_cycle_wait():
    assert run("Cycle-based", late=True, smart={"cluster_buying": True})["verdict"] == "Wait"


def test_rule9b_promoter_selling_pledge_avoids():
    r = run(smart={"promoter_selling_with_pledge_rise": True})
    assert r["verdict"] == "Avoid"


def test_smart_money_never_upgrades_avoid():
    r = run(q={"pass": False}, smart={"cluster_buying": True})
    assert r["verdict"] == "Avoid"


def test_good_chart_cannot_override_failed_quality():
    r = run("Cheap", trend="healthy", q={"pass": False})
    assert r["verdict"] == "Avoid"


def test_verdict_log(tmp_path, monkeypatch):
    monkeypatch.setenv("INVEST_DATA_DIR", str(tmp_path))
    verdicts.log("stock_check", "TCS", "Wait", 3500.0, {"why": "x"})
    rows = store.read_jsonl("verdicts.jsonl")
    assert rows[0]["symbol"] == "TCS" and rows[0]["kind"] == "stock_check"
    assert rows[0]["verdict"] == "Wait" and rows[0]["price"] == 3500.0
    assert rows[0]["extra"] == {"why": "x"} and len(rows[0]["date"]) == 10
