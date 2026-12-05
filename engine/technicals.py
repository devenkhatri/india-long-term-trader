"""Pure-computation technical indicators. No network."""
import numpy as np
import pandas as pd

TRADING_DAYS_52W = 252
TRADING_DAYS_6M = 126


def sma(s: pd.Series, n: int) -> pd.Series:
    return s.rolling(n).mean()


def rsi(s: pd.Series, n: int = 14) -> pd.Series:
    """Wilder RSI: first average is a simple mean of n changes, then Wilder smoothing."""
    delta = s.astype(float).diff()
    gain = delta.clip(lower=0).to_numpy()
    loss = (-delta.clip(upper=0)).to_numpy()
    out = np.full(len(s), np.nan)
    if len(s) > n:
        ag = np.nanmean(gain[1:n + 1])
        al = np.nanmean(loss[1:n + 1])
        for i in range(n, len(s)):
            if i > n:
                ag = (ag * (n - 1) + gain[i]) / n
                al = (al * (n - 1) + loss[i]) / n
            out[i] = 100.0 if al == 0 else 100.0 - 100.0 / (1 + ag / al)
    return pd.Series(out, index=s.index)


def _num(x):
    return None if x is None or pd.isna(x) else float(x)


def _return_pct(close: pd.Series, days: int):
    if len(close) <= days:
        return None
    return (close.iloc[-1] / close.iloc[-1 - days] - 1) * 100


def price_health(df: pd.DataFrame, nifty: pd.DataFrame) -> dict:
    close = df["close"].astype(float)
    price = float(close.iloc[-1])
    dma50 = _num(sma(close, 50).iloc[-1])
    dma200_s = sma(close, 200)
    dma200 = _num(dma200_s.iloc[-1])
    prev = dma200_s.iloc[-21] if len(dma200_s) > 20 else None
    slope = None
    if dma200 is not None and prev is not None and not pd.isna(prev) and prev != 0:
        slope = (dma200 / float(prev) - 1) * 100

    above50 = None if dma50 is None else price > dma50
    above200 = None if dma200 is None else price > dma200

    window = df.tail(TRADING_DAYS_52W)
    high, low = float(window["high"].max()), float(window["low"].min())
    r = rsi(close, 14).iloc[-1]

    stock_ret = _return_pct(close, TRADING_DAYS_6M)
    nifty_ret = _return_pct(nifty["close"].astype(float), TRADING_DAYS_6M)
    rel = None if stock_ret is None or nifty_ret is None else stock_ret - nifty_ret

    vol = df["volume"].astype(float)
    vol_ratio = None
    if len(vol) >= 100:
        v100 = vol.tail(100).mean()
        vol_ratio = float(vol.tail(20).mean() / v100) if v100 else None

    if above50 and above200 and slope is not None and slope > 0:
        trend = "healthy"
    elif above200 is False and slope is not None and slope <= 0:
        trend = "weak"
    else:
        trend = "mixed"

    return {
        "price": price,
        "dma50": dma50,
        "dma200": dma200,
        "above_dma50": above50,
        "above_dma200": above200,
        "dma200_slope_pct_20d": slope,
        "rsi14": _num(r),
        "pct_from_52w_high": (price / high - 1) * 100,
        "pct_from_52w_low": (price / low - 1) * 100,
        "rel_strength_6m_pct": rel,
        "volume_trend_ratio": vol_ratio,
        "trend": trend,
    }
