"""Verdict engine: quality, valuation, trend, mood, red flags, results, smart money."""

BUY_NOW, PARTS, WAIT, AVOID = "Buy now", "Buy in parts", "Wait", "Avoid"
# Waits that cluster buying by promoters is allowed to upgrade.
_UPGRADABLE = {"trend", "downgrade"}


def _avoid(reasons, overrides):
    return {"verdict": AVOID, "reasons": reasons, "wait_trigger": None, "overrides": overrides}


def stock_verdict(quality, valuation, trend, market_mood, red_flags, results=None, smart=None) -> dict:
    results = results or {}
    smart = smart or {}
    quality = quality or {}
    valuation = valuation or {}
    trend = trend or {}
    reasons: list[str] = []
    overrides: list[str] = []

    # Rule 1: serious red flags
    serious = [f for f in (red_flags or []) if f.get("severity") == "serious"]
    if serious:
        for f in serious:
            reasons.append(f.get("text") or f.get("message") or "Serious red flag found")
        return _avoid(reasons, ["serious_red_flag"])
    if results.get("audit_modified"):
        return _avoid(["The auditor has qualified the accounts, which is a serious warning sign"],
                      ["audit_modified"])
    if smart.get("promoter_selling_with_pledge_rise"):
        return _avoid(["Promoters are selling shares while pledging more of what they hold"],
                      ["promoter_selling_pledge"])

    # Rule 2: quality
    if quality.get("pass") is False:
        return _avoid(["The business fails our basic quality checks"], [])

    healthy = trend.get("trend") == "healthy"
    # Anything but Calm/Cautious/Opportunity (Stressed, Unknown, missing) is never read as a calm market.
    stressed = market_mood not in ("Calm", "Cautious", "Opportunity")
    market_why = "market is stressed" if market_mood == "Stressed" else "market data is unavailable"
    band = valuation.get("band")
    wait_trigger = None
    origin = None  # why the verdict is Wait: data / valuation / cycle / trend

    priced = {"Cheap": "Cheap against its own history",
              "Cycle-based": "Profits are not at the top of the business cycle"}.get(band, "Fairly priced")

    def follow_trend():
        if healthy and not stressed:
            return BUY_NOW, [f"{priced}, the price trend is healthy and the market is {(market_mood or '').lower()}"]
        why = market_why if stressed else "price trend is not clearly healthy"
        return PARTS, [f"{priced}, but the {why}, so buy in small parts"]

    if quality.get("pass") is None:
        verdict, origin = WAIT, "data"
        reasons.append("Insufficient data to judge the business quality")
    elif band in (None, "Insufficient data"):
        verdict, origin = WAIT, "data"
        reasons.append("Insufficient data to judge whether the price is fair")
    elif band == "Very expensive":
        verdict, origin = WAIT, "valuation"
        reasons.append("The price is very high compared with its own history")
        level = valuation.get("fair_pe_level")
        if level is not None:
            wait_trigger = {"type": "pe", "level": level}
    elif band in ("Cheap", "Fair"):
        verdict, r = follow_trend()
        reasons += r
    elif band == "Expensive":
        if healthy:
            verdict = PARTS
            reasons.append("The price is on the high side, but the trend is healthy, so buy in small parts")
        else:
            verdict, origin = WAIT, "trend"
            reasons.append("The price is on the high side and the trend is not healthy")
    elif band == "Cycle-based":
        late = valuation.get("late_cycle")
        if late is None:
            verdict, origin = WAIT, "data"
            reasons.append("Insufficient data to judge where this cyclical business is in its cycle")
        elif late:
            verdict, origin = WAIT, "cycle"
            reasons.append("Profits look near the top of the business cycle")
        else:
            verdict, r = follow_trend()
            reasons += r
    else:
        verdict, origin = WAIT, "data"
        reasons.append("Insufficient data to judge the valuation")

    # Rule 8: weak results downgrade one step
    if results.get("verdict") == "Weak" and results.get("flags") and verdict in (BUY_NOW, PARTS):
        verdict, wait_trigger = (PARTS, None) if verdict == BUY_NOW else (WAIT, None)
        if verdict == WAIT:
            origin = "downgrade"
        overrides.append("results_downgrade")
        reasons.append("Latest quarterly results were weak, so the call is one step more cautious")

    # Rule 9: promoter cluster buying
    if smart.get("cluster_buying") and verdict == WAIT and origin in _UPGRADABLE:
        verdict, origin = PARTS, None
        overrides.append("smart_money_upgrade")
        reasons.append("Several promoters are buying shares, which supports buying in small parts")

    return {"verdict": verdict, "reasons": reasons, "wait_trigger": wait_trigger, "overrides": overrides}
