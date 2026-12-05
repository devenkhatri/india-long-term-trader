import pytest

from engine import watchlist


def test_add_list_remove():
    watchlist.add("tcs", {"type": "price_below", "level": 3000}, "stock-check")
    items = watchlist.list()
    assert items[0]["symbol"] == "TCS" and items[0]["trigger"]["level"] == 3000.0
    assert items[0]["source"] == "stock-check" and items[0]["paused"] is False
    assert watchlist.remove("TCS") == 1
    assert watchlist.list() == []


def test_add_same_trigger_replaces():
    watchlist.add("TCS", {"type": "price_below", "level": 3000})
    watchlist.add("TCS", {"type": "price_below", "level": 2900})
    assert len(watchlist.list()) == 1 and watchlist.list()[0]["trigger"]["level"] == 2900.0


def test_pe_alias_and_validation():
    assert watchlist.add("TCS", {"type": "pe", "level": 25})["trigger"]["type"] == "pe_below"
    with pytest.raises(ValueError):
        watchlist.add("TCS", {"type": "bogus", "level": 1})
    with pytest.raises(ValueError):
        watchlist.add("TCS", {"type": "price_below", "level": None})


def test_pause_resume():
    watchlist.add("TCS", {"type": "above_dma200", "level": None})
    watchlist.add("INFY", {"type": "price_below", "level": 1000})
    watchlist.pause("TCS")
    assert [i["paused"] for i in watchlist.list()] == [True, False]
    watchlist.pause()
    assert all(i["paused"] for i in watchlist.list())
    watchlist.resume()
    assert not any(i["paused"] for i in watchlist.list(include_paused=True))
