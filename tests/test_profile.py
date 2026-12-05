import json
import subprocess
import sys
from datetime import date, timedelta

import pytest

from engine import profile, store


def answers(**kw):
    base = {"goal": "retirement", "horizon_years": 7, "emergency_fund": True,
            "fall_30_reaction": "hold", "tax_slab_pct": 30, "exclusions": []}
    base.update(kw)
    return base


def test_short_horizon_conservative():
    assert profile.derive_band(answers(horizon_years=3, fall_30_reaction="buy_more")) == "Conservative"


def test_sell_on_fall_conservative():
    assert profile.derive_band(answers(horizon_years=15, fall_30_reaction="sell")) == "Conservative"


def test_long_buy_more_growth():
    assert profile.derive_band(answers(horizon_years=10, fall_30_reaction="buy_more")) == "Growth"


def test_default_balanced():
    assert profile.derive_band(answers()) == "Balanced"


def test_stale_profile_returns_none():
    p = profile.save(answers())
    p["saved_at"] = (date.today() - timedelta(days=215)).isoformat()
    store.write_json("profile.json", p)
    assert profile.load() is None


def test_load_missing_returns_none():
    assert profile.load() is None


def test_save_and_load_roundtrip():
    saved = profile.save(answers(horizon_years=12, fall_30_reaction="buy_more"))
    assert saved["band"] == "Growth"
    assert saved["saved_at"] == date.today().isoformat()
    loaded = profile.load()
    assert loaded["band"] == "Growth" and loaded["tax_slab_pct"] == 30


def test_save_rejects_bad_answers():
    with pytest.raises(ValueError):
        profile.save(answers(fall_30_reaction="panic"))
    bad = answers()
    del bad["goal"]
    with pytest.raises(ValueError):
        profile.save(bad)


def test_cli_save_and_show(tmp_path, data_dir):
    f = tmp_path / "a.json"
    f.write_text(json.dumps(answers()))
    import os
    env = {**os.environ, "INVEST_DATA_DIR": str(data_dir)}
    r = subprocess.run([sys.executable, "-m", "engine", "profile-save", "--json", str(f)],
                       capture_output=True, text=True, env=env)
    out = json.loads(r.stdout)
    assert out["ok"] and out["data"]["profile"]["band"] == "Balanced"
    assert out["data"]["limits"]["smallcap_max"] == 0.15
    r = subprocess.run([sys.executable, "-m", "engine", "profile-show"],
                       capture_output=True, text=True, env=env)
    assert json.loads(r.stdout)["data"]["profile"]["band"] == "Balanced"
