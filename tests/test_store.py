from engine import store


def test_store_roundtrip(data_dir):
    store.write_json("a/b.json", {"x": 1})
    assert store.read_json("a/b.json", None) == {"x": 1}
    assert (data_dir / "a" / "b.json").exists()
    assert not list(data_dir.rglob("*.tmp"))


def test_read_json_default():
    assert store.read_json("missing.json", {"d": 1}) == {"d": 1}


def test_jsonl_append_only():
    store.append_jsonl("log.jsonl", {"n": 1})
    store.append_jsonl("log.jsonl", {"n": 2})
    assert store.read_jsonl("log.jsonl") == [{"n": 1}, {"n": 2}]
    assert store.read_jsonl("none.jsonl") == []


def test_settings_defaults():
    s = store.settings()
    assert s["order_mode"] == "paper"
    assert s["brief_time"] == "08:30"


def test_settings_override_merges():
    store.write_json("settings.json", {"order_mode": "live"})
    s = store.settings()
    assert s["order_mode"] == "live" and s["brief_time"] == "08:30"
