"""Price history and last price. The only module that imports yfinance/pandas data fetchers."""
import json
from datetime import date, timedelta

import pandas as pd

from engine import cli

COLUMNS = ["open", "high", "low", "close", "volume"]
INDEX_MAP = {"NIFTY50": "^NSEI", "NIFTY": "^NSEI"}


def _fetch_yf(ticker: str, years: int) -> pd.DataFrame:
    """Single network entry point for prices."""
    import yfinance as yf
    df = yf.Ticker(ticker).history(period=f"{years}y", auto_adjust=False)
    if df is None or df.empty:
        return pd.DataFrame()
    df = df.rename(columns=str.lower)
    df.index = pd.to_datetime(df.index).tz_localize(None).normalize()
    df.index.name = "date"
    return df


def _normalize(df: pd.DataFrame) -> pd.DataFrame:
    df = df.rename(columns=str.lower)
    missing = [c for c in COLUMNS if c not in df.columns]
    if missing:
        raise ValueError(f"price data missing columns: {missing}")
    df = df[COLUMNS].astype(float)
    df.index = pd.to_datetime(df.index)
    df.index.name = "date"
    return df[~df.index.duplicated(keep="last")].sort_index().dropna(subset=["close"])


def _from_broker_file(path: str) -> pd.DataFrame:
    with open(path, encoding="utf-8") as f:
        obj = json.load(f)
    rows = obj.get("candles", obj.get("data", [])) if isinstance(obj, dict) else obj
    if not rows:
        raise ValueError(f"no candles in broker file {path}")
    return _normalize(pd.DataFrame(rows).set_index("date"))


def _ticker(symbol: str) -> str:
    s = symbol.strip().upper()
    for x in ("-SM", "-ST"):  # SME suffix is not part of the Yahoo ticker
        if s.endswith(x):
            s = s[:-len(x)]
    return INDEX_MAP.get(s, s if s.startswith("^") or s.endswith(".NS") else f"{s}.NS")


def history(symbol: str, years: int = 10, broker_file: str | None = None) -> pd.DataFrame:
    if broker_file:
        return _from_broker_file(broker_file)
    ticker = _ticker(symbol)
    raw = _fetch_yf(ticker, years)
    if raw is None or raw.empty:
        raise ValueError(f"no price data for {symbol} ({ticker})")
    return _normalize(raw)


def last_price(symbol: str, broker_file: str | None = None) -> dict:
    df = history(symbol, years=1, broker_file=broker_file)
    return {"price": float(df["close"].iloc[-1]),
            "as_of": df.index[-1].date().isoformat(),
            "source": "broker_file" if broker_file else "yfinance"}


@cli.command("price")
def _price_cmd(argv: list[str]) -> None:
    broker = None
    if "--broker-file" in argv:
        i = argv.index("--broker-file")
        broker = argv[i + 1] if i + 1 < len(argv) else None
        argv = argv[:i] + argv[i + 2:]
    if not argv:
        cli.fail("usage: price <symbol> [--broker-file path]")
    try:
        res = last_price(argv[0], broker_file=broker)
    except Exception as e:
        cli.fail(f"price unavailable for {argv[0]}: {e}")
        return
    cli.emit({"symbol": argv[0].upper(), **res},
             sources=[{"name": res["source"], "url": "", "as_of": res["as_of"]}],
             warnings=[] if res["as_of"] >= (date.today() - timedelta(days=5)).isoformat() else ["price is more than 5 days old"])
