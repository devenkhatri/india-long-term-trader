"""Market pulse: mood and deploy advice. yfinance for prices; PE and flows are optional inputs."""
import hashlib
import json
import time
from datetime import date

from engine import cli, prices, rules, store, technicals

TICKERS = {"nifty": "^NSEI", "vix": "^INDIAVIX", "usdinr": "INR=X", "brent": "BZ=F"}
OVERRIDE_KEYS = ["fii_net_cr", "dii_net_cr", "nifty_pe", "nifty_pe_5y_avg", "smallcap_pe"]


def _fetch(ticker: str):
    """Single network entry point."""
    return prices._normalize(prices._fetch_yf(ticker, 2))


def advice(mood_name: str) -> str:
    return rules.get("market.deploy_advice")[mood_name]


def mood(inputs: dict) -> str:
    """Pure. inputs: nifty (price_health dict), vix, nifty_pe, nifty_pe_5y_avg (any may be None)."""
    if not inputs.get("nifty"):
        return "Unknown"  # no Nifty data: never read missing data as a calm market
    n = inputs.get("nifty") or {}
    vix, pe, avg = inputs.get("vix"), inputs.get("nifty_pe"), inputs.get("nifty_pe_5y_avg")
    vix_max, dd_max = rules.get("market.vix_stress"), rules.get("market.drawdown_pct")
    dd = -n["pct_from_52w_high"] if n.get("pct_from_52w_high") is not None else None
    below200 = n.get("above_dma200") is False
    below50 = n.get("above_dma50") is False
    vix_stress = vix is not None and vix > vix_max
    deep = dd is not None and dd > dd_max
    pe_known = pe is not None and avg is not None

    if below200 and vix_stress:
        return "Stressed"
    if deep and pe_known and pe < avg:
        return "Opportunity"
    if below200 and deep:
        return "Stressed"
    if below50 or (pe_known and pe > rules.get("market.pe_premium_cautious") * avg):
        return "Cautious"
    return "Calm"


def _cache_path(overrides: dict):
    key = hashlib.sha1(json.dumps(overrides, sort_keys=True).encode()).hexdigest()[:8]
    return store.data_dir() / "cache" / f"market_{key}.json"


def snapshot(overrides: dict | None = None, use_cache: bool = True) -> dict:
    ov = {k: v for k, v in (overrides or {}).items() if k in OVERRIDE_KEYS and v is not None}
    path = _cache_path(ov)
    if use_cache and path.exists() and time.time() - path.stat().st_mtime < rules.get("market.cache_minutes") * 60:
        return json.loads(path.read_text(encoding="utf-8"))

    warnings: list[str] = []
    frames = {}
    for name, ticker in TICKERS.items():
        try:
            frames[name] = _fetch(ticker)
        except Exception as e:
            frames[name] = None
            warnings.append(f"{name} ({ticker}) unavailable: {e}")
    nifty_df = frames["nifty"]
    nifty = technicals.price_health(nifty_df, nifty_df) if nifty_df is not None else None

    def last(name):
        df = frames[name]
        return None if df is None else float(df["close"].iloc[-1])

    vix = last("vix")
    if vix is None:
        warnings.append("India VIX missing: mood computed without it")
    snap = {
        "nifty": nifty, "vix": vix, "usdinr": last("usdinr"), "brent": last("brent"),
        "nifty_pe": ov.get("nifty_pe"), "nifty_pe_5y_avg": ov.get("nifty_pe_5y_avg"),
        "smallcap_pe": ov.get("smallcap_pe"),
        "fii_net_cr_5d": ov.get("fii_net_cr"), "dii_net_cr_5d": ov.get("dii_net_cr"),
        "as_of": nifty_df.index[-1].date().isoformat() if nifty_df is not None else date.today().isoformat(),
    }
    if snap["nifty_pe"] is None or snap["nifty_pe_5y_avg"] is None:
        warnings.append("Nifty PE or its 5y average not supplied: PE rules skipped, Opportunity cannot trigger")
    if snap["smallcap_pe"] is None:
        warnings.append("Smallcap 250 PE not supplied")
    if snap["fii_net_cr_5d"] is None or snap["dii_net_cr_5d"] is None:
        warnings.append("FII/DII 5-day net flows not supplied")
    if nifty is None:
        warnings.append("Nifty history unavailable: market mood is Unknown (treated as not calm)")
    snap["mood"] = mood(snap)
    snap["deploy_advice"] = advice(snap["mood"])
    snap["warnings"] = warnings
    if nifty is None:
        return snap  # do not cache a failed fetch
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(snap, default=str), encoding="utf-8")
    tmp.replace(path)
    return snap


FLAGS = {"--fii-net-cr": "fii_net_cr", "--dii-net-cr": "dii_net_cr", "--nifty-pe": "nifty_pe",
         "--nifty-pe-5y-avg": "nifty_pe_5y_avg", "--smallcap-pe": "smallcap_pe"}


@cli.command("market-pulse")
def _cmd(argv: list[str]) -> None:
    ov, i = {}, 0
    while i < len(argv):
        if argv[i] not in FLAGS:
            cli.fail(f"unknown argument {argv[i]}; flags: {sorted(FLAGS)}")
        if i + 1 >= len(argv):
            cli.fail(f"{argv[i]} needs a value")
        try:
            ov[FLAGS[argv[i]]] = float(argv[i + 1])
        except ValueError:
            cli.fail(f"{argv[i]} needs a number, got {argv[i + 1]}")
        i += 2
    s = snapshot(ov)
    warns = s.pop("warnings")
    cli.emit(s, sources=[{"name": "yfinance", "url": "https://finance.yahoo.com", "as_of": s["as_of"]}], warnings=warns)
