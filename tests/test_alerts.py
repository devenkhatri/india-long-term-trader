import subprocess
from datetime import datetime

import pytest

from engine import alerts, store, watchlist

REAL_NOTIFY = alerts._notify
WED = datetime(2026, 12, 2, 16, 15)
SAT = datetime(2026, 12, 5, 16, 15)
HOLIDAY = datetime(2026, 12, 25, 16, 15)  # Friday, Christmas


@pytest.fixture(autouse=True)
def fake(monkeypatch):
    calls = []
    monkeypatch.setattr(alerts, "_notify", lambda m: calls.append(m))
    monkeypatch.setattr(alerts, "_last_close", lambda s: 90.0)
    monkeypatch.setattr(alerts, "_dma200", lambda s: (110.0, 100.0))
    monkeypatch.setattr(alerts, "_latest_eps", lambda s: 5.0)
    return calls


def test_price_below_fires():
    watchlist.add("TCS", {"type": "price_below", "level": 100})
    out = alerts.run(WED)
    assert len(out) == 1 and out[0]["kind"] == "fired" and out[0]["seen"] is False
    assert store.read_jsonl("alerts.jsonl")[0]["symbol"] == "TCS"


def test_price_below_not_fired():
    watchlist.add("TCS", {"type": "price_below", "level": 80})
    assert alerts.run(WED) == []


def test_pe_below_fires():
    watchlist.add("TCS", {"type": "pe_below", "level": 20})  # 90/5 = 18
    out = alerts.run(WED)
    assert out[0]["detail"]["pe"] == 18.0


def test_above_dma200_fires():
    watchlist.add("TCS", {"type": "above_dma200", "level": None})
    assert alerts.run(WED)[0]["detail"]["dma200"] == 100.0


def test_session_items_recorded_one_notification(fake):
    watchlist.add("TCS", {"type": "results_filed", "level": None})
    watchlist.add("INFY", {"type": "insider_buying", "level": None})
    watchlist.add("WIPRO", {"type": "price_below", "level": 100})
    out = alerts.run(WED)
    assert sorted(r["kind"] for r in out) == ["check_in_session", "check_in_session", "fired"]
    assert len(fake) == 1


def test_paused_not_evaluated():
    watchlist.add("TCS", {"type": "price_below", "level": 100})
    watchlist.pause("TCS")
    assert alerts.run(WED) == []


def test_weekend_skipped():
    watchlist.add("TCS", {"type": "price_below", "level": 100})
    assert alerts.run(SAT) == []
    assert store.read_jsonl("alerts.jsonl") == []


def test_holiday_skipped():
    watchlist.add("TCS", {"type": "price_below", "level": 100})
    assert alerts.run(HOLIDAY) == []


def test_fired_once_not_repeated_same_day(fake):
    watchlist.add("TCS", {"type": "price_below", "level": 100})
    assert len(alerts.run(WED)) == 1
    assert alerts.run(WED.replace(hour=18)) == []
    assert len(fake) == 1
    assert len(alerts.run(datetime(2026, 12, 3, 16, 15))) == 1  # next day fires again


def test_pe_trigger_without_export_cannot_evaluate(monkeypatch):
    def boom(s):
        raise FileNotFoundError("No Screener export")
    monkeypatch.setattr(alerts, "_latest_eps", boom)
    watchlist.add("TCS", {"type": "pe_below", "level": 20})
    out = alerts.run(WED)
    assert out[0]["kind"] == "cannot_evaluate"
    assert alerts.run(datetime(2026, 12, 3, 16, 15)) == []  # reported once


def test_unseen_and_mark_seen():
    watchlist.add("TCS", {"type": "price_below", "level": 100})
    alerts.run(WED)
    assert len(alerts.unseen()) == 1
    assert len(alerts.unseen(mark_seen=True)) == 1
    assert alerts.unseen() == []


def test_notification_called(monkeypatch):
    seen = []
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: seen.append((a, k)))
    REAL_NOTIFY("hello")
    assert seen and seen[0][0][0][0] == "osascript"


def test_notification_args_not_shell(monkeypatch):
    seen = []
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: seen.append((a, k)))
    REAL_NOTIFY('X"; do shell script "rm -rf ~"; "')
    args, kw = seen[0]
    assert isinstance(args[0], list) and not kw.get("shell")
    script = args[0][2]
    assert 'X\\"; do shell script \\"rm' in script  # quotes escaped
