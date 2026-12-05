import json

import pytest

from engine import news


def item(title, summary="", date="2026-11-20", url=None, kind="headline", source="ET"):
    return {"date": date, "source": source, "title": title, "summary": summary,
            "url": url or f"https://x.example/{abs(hash(title))}", "kind": kind}


def one(title, summary=""):
    return news.classify([item(title, summary)])[0]


@pytest.mark.parametrize("title", [
    "SEBI bars promoters of Acme Ltd for two years",
    "SEBI imposes Rs 5 crore penalty on Acme Ltd",
    "NSE debarred Acme promoter from trading",
    "Acme credit rating downgraded to D by CRISIL",
    "ICRA downgrades Acme to BB+ from BBB-",
    "Acme bonds cut to junk by rating agency",
    "Acme defaults on loan repayment",
    "Acme statutory auditor resigns mid-term",
    "Auditor resignation at Acme raises concerns",
    "Acme board orders forensic audit",
    "Promoter pledge rises by 15 percentage points at Acme",
    "Acme accused of fund diversion",
    "Acme promoter siphoned funds, says report",
    "Forgery case filed against Acme directors",
    "Fraud at Acme: ED raids offices",
])
def test_serious(title):
    r = one(title)
    assert r["label"] == "Red flag" and r["severity"] == "serious", title
    assert r["matched_rule"]


@pytest.mark.parametrize("title", [
    "SEBI approves new rules for mutual funds",
    "Acme rating upgraded to AA by CRISIL",
    "Acme has no pledge on promoter holding",
    "Acme credit rating downgraded to BBB+ from A-",
    "Acme launches anti-fraud platform",
    "Promoter pledge rises by 3 percentage points at Acme",
    "Promoter pledge rises to 45%",
    "Board meeting on December 12 to consider dividend",
])
def test_not_serious(title):
    assert one(title)["severity"] != "serious", title


def test_downgrade_within_investment_grade_is_normal_red_flag():
    r = one("Acme credit rating downgraded to BBB+ from A-")
    assert r["label"] == "Red flag" and r["severity"] == "normal"


def test_sebi_order_in_summary():
    r = one("Acme update", "SEBI has passed an order against the company's promoters.")
    assert r["severity"] == "serious"


def test_pledge_threshold_comes_from_rules(monkeypatch):
    real = news.rules.get
    monkeypatch.setattr(news.rules, "get", lambda k: 2 if k == "red_flags.pledge_jump_pp" else real(k))
    r = one("Promoter pledge rises by 3 percentage points at Acme")
    assert r["severity"] == "serious"


def test_board_meeting_neutral():
    r = news.classify([item("Board meeting on Dec 12 to consider dividend", kind="announcement")])[0]
    assert (r["label"], r["severity"], r["route"]) == ("Neutral", None, None)


def test_results_routed_to_analyst():
    r = one("Acme Q2 FY27 financial results: profit up 12%")
    assert r["label"] == "Neutral" and r["route"] == "results-analyst"


@pytest.mark.parametrize("title", [
    "Acme bags Rs 500 crore order from Railways",
    "Acme wins contract worth Rs 200 crore",
    "CRISIL upgrades Acme rating to AA+",
    "Acme board approves buyback at Rs 1,200",
    "Acme announces capacity expansion at Pune plant",
])
def test_positive(title):
    r = one(title)
    assert r["label"] == "Positive" and r["severity"] is None


def test_serious_beats_positive():
    assert one("Acme wins order but SEBI penalty on promoter")["label"] == "Red flag"


def test_output_has_all_keys_and_keeps_input():
    r = one("Acme wins contract")
    assert {"date", "source", "title", "summary", "url", "kind", "label", "severity", "route", "matched_rule"} <= set(r)


def test_dedupe_same_url_and_near_title():
    items = [
        item("Acme wins order", url="https://a/1"),
        item("Something else", url="https://a/1"),
        item("Acme wins Rs 500 cr order!", date="2026-11-21", url="https://b/1"),
        item("Acme wins Rs 500 cr order", date="2026-11-21", url="https://c/1"),
        item("Acme wins Rs 500 cr order", date="2026-11-22", url="https://d/1"),
    ]
    out = news.classify(items)
    assert len(out) == 3


def test_sorted_red_then_positive_then_neutral_newest_first():
    items = [
        item("Board meeting", date="2026-11-30"),
        item("Acme wins order", date="2026-11-01"),
        item("Acme wins contract", date="2026-11-10"),
        item("SEBI penalty on Acme", date="2026-10-01"),
        item("Acme auditor resigns", date="2026-10-15"),
    ]
    out = news.classify(items)
    assert [i["date"] for i in out] == ["2026-10-15", "2026-10-01", "2026-11-10", "2026-11-01", "2026-11-30"]


def test_empty():
    assert news.classify([]) == []


def test_cli(tmp_path, capsys):
    f = tmp_path / "n.json"
    f.write_text(json.dumps([item("Acme auditor resigns")]))
    from engine import cli
    assert cli.main(["news-classify", "--items", str(f)]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["ok"] and out["data"]["items"][0]["severity"] == "serious"
    assert out["data"]["counts"]["serious"] == 1
    assert any("partial" in w.lower() for w in out["warnings"])


def test_cli_bad_file(tmp_path, capsys):
    from engine import cli
    with pytest.raises(SystemExit):
        cli.main(["news-classify", "--items", str(tmp_path / "missing.json")])
    assert json.loads(capsys.readouterr().out)["ok"] is False


# ---- C4 / N-I2 (R21): negation only cancels a match it directly precedes ----
@pytest.mark.parametrize("title", [
    "Company says no fraud at listed entity, SEBI bars promoter from markets",
    "No penalty yet, SEBI bars promoter for fund diversion",
    "No fraud found; SEBI bars promoter for two years",
    "Acme denies wrongdoing but SEBI bars promoter",
])
def test_c4_comma_negation_does_not_hide(title):
    assert one(title)["severity"] == "serious", title


@pytest.mark.parametrize("title", [
    "SAT rules in favour of SEBI, upholds ban on promoter",
    "Supreme Court rules in favour of SEBI in fund diversion case against promoter",
    "SEBI rules in favour of minority shareholders, bars promoter for 2 years",
    "SEBI bars promoter, company says it will appeal in favour of shareholders",
    "SAT quashes relief, SEBI ban on Acme promoter stays",
])
def test_ni2_sat_upholds_ban_serious(title):
    assert one(title)["severity"] == "serious", title


@pytest.mark.parametrize("title", [
    "Acme has no pledge on promoter holding",
    "Acme says there is no fraud",
])
def test_c4_adjacent_negation_still_cancels(title):
    assert one(title)["severity"] != "serious", title
