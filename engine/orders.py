"""Order proposals, approval, paper fills and the audit log.

Approval state lives in data/approved.json, which the order gate hook
(engine/hooks/order_gate.py) reads. Only this module writes it.
"""
import hashlib
import json
import math
import re
from datetime import datetime, timedelta, timezone

from engine import rules, store

APPROVAL_RE = re.compile(r"^\s*yes,? place (these|this|it)\b", re.I)
SECOND_CONFIRM_RE = re.compile(r"^\s*yes,? confirm\b", re.I)
LIVE_RE = re.compile(r"^\s*yes,? switch to live\b", re.I)
TICK = 0.05


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _log(event: str, **kw) -> None:
    store.append_jsonl("orders.jsonl", {"ts": _now().isoformat(), "event": event, **kw})


def _tick(price: float, up: bool) -> float:
    n = price / TICK
    n = math.ceil(n - 1e-9) if up else math.floor(n + 1e-9)
    return round(n * TICK, 2)


def _clean(raw: dict, allow_market: bool) -> dict:
    side = str(raw.get("side", "")).upper()
    symbol = str(raw.get("symbol", "")).strip().upper()
    qty = raw.get("qty")
    price = raw.get("price", raw.get("last_price"))
    otype = str(raw.get("order_type", "LIMIT")).upper()
    product = str(raw.get("product", "CNC")).upper()
    if side not in ("BUY", "SELL"):
        raise ValueError(f"bad side: {raw.get('side')!r}")
    if not symbol:
        raise ValueError("missing symbol")
    if isinstance(qty, bool) or not isinstance(qty, int) or qty <= 0:
        raise ValueError(f"quantity must be a positive whole number: {qty!r}")
    if isinstance(price, bool) or not isinstance(price, (int, float)) or not price > 0:
        raise ValueError(f"last price must be a positive number: {price!r}")
    if product != "CNC":
        raise ValueError("only CNC (delivery) orders are allowed")
    if otype == "MARKET" and not allow_market:
        raise ValueError("market orders need allow_market=True (owner must ask explicitly)")
    if otype not in ("LIMIT", "MARKET"):
        raise ValueError(f"unsupported order type: {otype}")
    band = rules.get("orders.limit_band")
    if otype == "LIMIT":
        limit = _tick(price * (1 + band), up=False) if side == "BUY" else _tick(price * (1 - band), up=True)
    else:
        limit = round(float(price), 2)  # reference price only; broker fills at market
    return {"side": side, "symbol": symbol, "qty": qty, "order_type": otype, "product": "CNC",
            "limit_price": limit, "ref_price": float(price)}


def _id(lines: list[dict]) -> str:
    canon = [{k: l[k] for k in ("side", "symbol", "qty", "order_type", "product", "limit_price")}
             for l in lines]
    return hashlib.sha256(json.dumps(canon, sort_keys=True).encode()).hexdigest()


def propose(lines: list[dict], broker: str | None, allow_market: bool = False) -> dict:
    if not lines:
        raise ValueError("no order lines")
    out = [_clean(l, allow_market) for l in lines]
    total = round(sum(l["qty"] * l["limit_price"] for l in out), 2)
    prop = {
        "proposal_id": _id(out),
        "broker": broker,
        "lines": out,
        "total": total,
        "needs_second_confirm": total > rules.get("orders.second_confirm_above"),
        "mode": store.settings().get("order_mode", "paper"),
        "created_at": _now().isoformat(),
    }
    props = store.read_json("proposals.json", {}) or {}
    props[prop["proposal_id"]] = prop
    store.write_json("proposals.json", props)
    _log("proposal", proposal_id=prop["proposal_id"], broker=broker, lines=out, total=total,
         mode=prop["mode"], paper=prop["mode"] != "live")
    return prop


def _proposal(pid: str) -> dict:
    prop = (store.read_json("proposals.json", {}) or {}).get(pid)
    if not prop:
        raise ValueError("unknown proposal; propose again")
    return prop


def approve(proposal_id: str, approval_text: str, second_confirm_text: str | None = None) -> dict:
    prop = _proposal(proposal_id)
    if not isinstance(approval_text, str) or not APPROVAL_RE.match(approval_text):
        raise ValueError('approval must be exactly like "yes, place these"')
    if prop["needs_second_confirm"]:
        t = second_confirm_text
        if not isinstance(t, str) or not (SECOND_CONFIRM_RE.match(t) or APPROVAL_RE.match(t)):
            raise ValueError('order list is above the limit: second confirmation needed ("yes, confirm")')
    now = _now()
    approved = {
        "proposal_id": proposal_id,
        "mode": store.settings().get("order_mode", "paper"),
        "approved_at": now.isoformat(),
        "expires_at": (now + timedelta(minutes=rules.get("orders.approval_ttl_minutes"))).isoformat(),
        "lines": [{**l, "consumed": False} for l in prop["lines"]],
    }
    store.write_json("approved.json", approved)
    _log("approval", proposal_id=proposal_id, approval_text=approval_text,
         second_confirm_text=second_confirm_text, expires_at=approved["expires_at"])
    return approved


def _approved(proposal_id: str) -> dict:
    a = store.read_json("approved.json")
    if not a or a.get("proposal_id") != proposal_id:
        raise ValueError("no approval for this proposal")
    if datetime.fromisoformat(a["expires_at"]) <= _now():
        raise ValueError("approval expired")
    return a


def check_fresh(proposal_id: str, live_prices: dict) -> dict:
    a = _approved(proposal_id)
    limit = rules.get("orders.reapprove_move")
    moves, stale = {}, False
    for l in a["lines"]:
        live = live_prices.get(l["symbol"])
        if not isinstance(live, (int, float)) or isinstance(live, bool) or not live > 0:
            moves[l["symbol"]] = None
            stale = True
            continue
        mv = abs(live / l["ref_price"] - 1)
        moves[l["symbol"]] = round(mv, 6)
        if mv > limit:
            stale = True
    if stale:  # approval no longer valid; owner must re-approve a fresh proposal
        store.write_json("approved.json", {**a, "expires_at": _now().isoformat(), "revoked": True,
                                           "lines": [{**l, "consumed": True} for l in a["lines"]]})
        _log("stale", proposal_id=proposal_id, moves=moves)
    return {"stale": stale, "moves": moves}


def record(proposal_id: str, line_index: int, broker_response: dict) -> None:
    a = store.read_json("approved.json")
    if not a or a.get("proposal_id") != proposal_id:
        raise ValueError("no approval for this proposal")
    if not isinstance(line_index, int) or not 0 <= line_index < len(a["lines"]):
        raise ValueError("bad line index")
    line = a["lines"][line_index]
    line["consumed"] = True  # normally already set by the order gate; tolerate either way
    line["broker_response"] = broker_response
    store.write_json("approved.json", a)
    _log("broker_response", proposal_id=proposal_id, line_index=line_index, line={
        k: v for k, v in line.items() if k not in ("consumed", "broker_response")},
        broker_response=broker_response, paper=False)


def paper_fill(proposal_id: str) -> list[dict]:
    if store.settings().get("order_mode") == "live":
        raise ValueError("mode is live; paper fills are not allowed")
    a = _approved(proposal_id)
    if any(l["consumed"] for l in a["lines"]):
        raise ValueError("proposal already filled or partly consumed")
    fills = []
    for i, l in enumerate(a["lines"]):
        l["consumed"] = True
        fills.append({"line_index": i, "side": l["side"], "symbol": l["symbol"], "qty": l["qty"],
                      "price": l["limit_price"], "product": "CNC", "paper": True})
    store.write_json("approved.json", a)
    for f in fills:
        _log("paper_fill", proposal_id=proposal_id, **f)
    return fills


def set_mode(mode: str, confirm_text: str) -> None:
    if mode not in ("paper", "live"):
        raise ValueError("mode must be paper or live")
    if mode == "live" and not (isinstance(confirm_text, str) and LIVE_RE.match(confirm_text)):
        raise ValueError('switching to live needs the exact text "yes, switch to live"')
    s = store.read_json("settings.json", {}) or {}
    s["order_mode"] = mode
    store.write_json("settings.json", s)
    _log("mode_change", mode=mode, confirm_text=confirm_text)
    if mode == "paper":  # leaving live: drop any open approval
        store.write_json("approved.json", {"revoked": True, "expires_at": _now().isoformat(), "lines": []})
