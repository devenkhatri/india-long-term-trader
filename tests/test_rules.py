import pytest

from engine import rules


def test_rules_reads_yaml_block():
    assert rules.get("quality.roce_min") == 15
    assert rules.get("orders.limit_band") == 0.005


def test_rules_nested_and_lists():
    assert rules.get("planner.allocations.Balanced.core") == 0.6
    assert "Cement" in rules.get("cyclical.sectors")
    assert rules.get("alerts.time") == "16:15"


def test_rules_missing_key_raises():
    with pytest.raises(KeyError):
        rules.get("nope.missing")
