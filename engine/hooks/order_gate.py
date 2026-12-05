"""PreToolUse hook (one approval = one broker call): blocks broker order tools unless live mode + a matching, fresh, unconsumed approval.

Exit 0 = allow, exit 2 = block (stderr is shown to Claude). Stdlib only and self-contained,
because it runs under `python -I` (no cwd, no PYTHONPATH). The only write is atomically marking the matched approved line consumed when it allows a call.
Fail closed: any error while deciding on an order tool, or an unreadable tool name, blocks.
"""
import fcntl
import json
import os
import tempfile
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

# Order-capable tool names (I3). Matched on the lower-cased name after `mcp__<server>__`.
# A tool is order-capable when it has an order verb AND an order noun (BuyStock, create_order,
# convert_position, place_gtt, cancel_order...), or a bare buy/sell word, or is listed under
# `order_tools` in data/brokers.json. Read-only names (get_holdings, get_quotes, list_orders) have no verb.
ORDER_VERBS = ("place", "create", "submit", "modify", "cancel", "convert", "buy", "sell", "exit", "square",
               "gtt", "basket", "execute", "amend", "invest", "redeem")
ORDER_NOUNS = ("order", "position", "trade", "stock", "gtt", "basket", "sip", "fund", "share", "equity")
WRITE_VERBS = tuple(v for v in ORDER_VERBS if v not in ("gtt", "basket"))
READ_PREFIX = ("get", "list", "fetch", "search", "show", "view", "read", "describe")
BARE_ORDER_WORDS = re.compile(r"(buy|sell)", re.I)


def bare_tool_name(name: str) -> str:
    return name.split("__", 2)[2] if name.startswith("mcp__") and name.count("__") >= 2 else name


def bare_orig(name: str) -> str:
    return bare_tool_name(name)


def broker_order_tools() -> set:
    p = data_dir() / "brokers.json"
    if not p.exists():
        return set()
    cfg = json.loads(p.read_text(encoding="utf-8"))
    out = set()

    def grab(v):
        if isinstance(v, list):
            out.update(str(x).lower() for x in v)
        elif isinstance(v, dict):
            for x in v.values():
                grab(x)

    if isinstance(cfg, dict):
        grab(cfg.get("order_tools"))
        for b in cfg.values():
            if isinstance(b, dict):
                grab(b.get("order_tools"))
    return out


def is_order_tool(name: str) -> bool:
    low = name.lower()
    bare = bare_tool_name(low)
    if low in broker_order_tools() or bare in broker_order_tools():
        return True
    if re.match(r"(" + "|".join(READ_PREFIX) + r")(_|[A-Z]|$)", bare_orig(name)) and not any(v in bare for v in WRITE_VERBS):
        return False  # read-only name (get_gtts, list_baskets); an exact order_tools entry above still wins
    if BARE_ORDER_WORDS.search(bare):
        return True
    return any(v in bare for v in ORDER_VERBS) and any(n in bare for n in ORDER_NOUNS)


ALIASES = {
    "symbol": ("tradingsymbol", "symbol", "trading_symbol", "security_id"),
    "side": ("transaction_type", "side", "order_side"),
    "qty": ("quantity", "qty"),
    "product": ("product", "product_type"),
    "order_type": ("order_type", "price_type", "ordertype"),
    "price": ("price", "limit_price", "order_price"),
}
OK_PRODUCTS = {"CNC", "DELIVERY", "D"}
FNO_EXCHANGES = {"NFO", "BFO", "MCX", "CDS", "BCD", "NCO"}
BAD_VARIETIES = {"CO", "BO", "ICEBERG", "AUCTION"}


class Block(Exception):
    pass


def data_dir() -> Path:
    env = os.environ.get("INVEST_DATA_DIR")
    return Path(env) if env else Path(__file__).resolve().parents[2] / "data"


def read_json(name: str):
    p = data_dir() / name
    if not p.exists():
        return None
    return json.loads(p.read_text(encoding="utf-8"))


def pick(d: dict, key: str):
    lowered = {str(k).lower(): v for k, v in d.items()}
    for alias in ALIASES[key]:
        if alias in lowered and lowered[alias] not in (None, ""):
            return lowered[alias]
    return None


def normalise(tool_input) -> dict:
    if not isinstance(tool_input, dict):
        raise Block("unrecognised order fields")
    if any(isinstance(v, list) and v and isinstance(v[0], dict) for v in tool_input.values()):
        raise Block("unrecognised order fields: multi-order calls are not allowed, place one order at a time")
    d = tool_input
    if pick(d, "symbol") is None:  # allow one level of nesting, e.g. {"order": {...}}
        nested = [v for v in d.values() if isinstance(v, dict)]
        if len(nested) == 1:
            d = nested[0]
    sym, side, qty, prod = (pick(d, k) for k in ("symbol", "side", "qty", "product"))
    if None in (sym, side, qty, prod):
        raise Block("unrecognised order fields")
    side = str(side).strip().upper()
    if side not in ("BUY", "SELL"):
        raise Block("unrecognised order fields: side must be BUY or SELL")
    if isinstance(qty, bool):
        raise Block("unrecognised order fields: bad quantity")
    try:
        f = float(str(qty).strip())
    except ValueError:
        raise Block("unrecognised order fields: bad quantity")
    if f != int(f) or f <= 0:
        raise Block("unrecognised order fields: quantity must be a positive whole number")
    return {"symbol": str(sym).strip().upper(), "side": side, "qty": int(f),
            "product": str(prod).strip().upper(), "raw": d,
            "order_type": pick(d, "order_type"), "price": pick(d, "price")}


def check_safety(o: dict) -> None:
    if o["product"] not in OK_PRODUCTS:
        raise Block(f"product {o['product']} is not allowed: delivery (CNC) only, no intraday/margin/NRML/MTF")
    raw = {str(k).lower(): v for k, v in o["raw"].items()}
    for key in ("exchange", "segment", "exchange_segment"):
        v = str(raw.get(key, "")).upper()
        if any(x in v for x in FNO_EXCHANGES):
            raise Block("F&O/commodity orders are not allowed")
    if str(raw.get("instrument_type", "")).upper() in ("FUT", "CE", "PE", "OPT", "FUTURES", "OPTIONS", "OPTSTK", "FUTSTK"):
        raise Block("F&O orders are not allowed")
    # FUT suffix, or CE/PE right after a digit (strike). Plain CE/PE endings (RELIANCE) are equities.
    if re.search(r"(FUT|\d(CE|PE))$", o["symbol"]):
        raise Block("symbol looks like F&O (FUT/CE/PE): not allowed")
    if str(raw.get("variety", "")).upper() in BAD_VARIETIES:
        raise Block("order variety not allowed (cover/bracket/iceberg/auction)")
    for k, v in raw.items():
        if ("margin" in k or "leverage" in k) and v not in (None, "", 0, 0.0, False, "0"):
            raise Block("margin/leverage orders are not allowed")
    for k in ("trigger_price", "stoploss", "stop_loss", "squareoff", "trailing_stoploss"):
        if raw.get(k) not in (None, "", 0, 0.0, "0"):
            raise Block("stop-loss/trigger orders are not allowed")


def consume(appr: dict, index: int, tool_name: str) -> None:
    line = appr["lines"][index]
    line["consumed"] = True
    line["consumed_at"] = datetime.now(timezone.utc).isoformat()
    line["consumed_by_tool"] = tool_name
    d = data_dir()
    tmp = None
    try:
        fd, tmp = tempfile.mkstemp(dir=d, prefix="approved.json.", suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(appr, f, ensure_ascii=False, indent=2)
        os.replace(tmp, d / "approved.json")
    except BaseException:
        if tmp and os.path.exists(tmp):
            os.unlink(tmp)
        raise Block("could not mark the approval as used (consume write failed); blocking to be safe")


def decide(tool_input, tool_name: str = "", session_id=None) -> None:
    settings = read_json("settings.json") or {}
    if settings.get("order_mode", "paper") != "live":
        raise Block("order_mode is paper mode: no orders are sent to a broker. Use order-desk paper fills, "
                    "or ask the owner to switch to live explicitly")
    o = normalise(tool_input)
    check_safety(o)
    with open(data_dir() / "approved.lock", "a") as lock:  # serialise parallel hook runs
        fcntl.flock(lock, fcntl.LOCK_EX)
        match_and_consume(o, tool_name, session_id, settings)


def match_and_consume(o: dict, tool_name: str, session_id=None, settings=None) -> None:
    appr = read_json("approved.json")
    if not appr or not appr.get("lines"):
        raise Block("no approval on file: run the order-desk flow and get 'yes, place these'")
    if appr.get("mode") != "live":
        raise Block("this approval was not given in live mode: switch mode, then propose and approve again")
    try:
        approved_at = datetime.fromisoformat(appr["approved_at"])
        if approved_at.tzinfo is None:
            raise ValueError
    except (KeyError, TypeError, ValueError):
        raise Block("approval has an invalid approval time")
    changed = (settings or {}).get("mode_changed_at")
    if changed is not None:
        try:
            changed_at = datetime.fromisoformat(changed)
            if changed_at.tzinfo is None or changed_at >= approved_at:
                raise Block("order mode changed after this approval: approve again")
        except (TypeError, ValueError):
            raise Block("order mode change time is unreadable")
    sid = appr.get("session_id")
    if not isinstance(sid, str) or not sid or sid != session_id:
        raise Block("approval belongs to a different session (or has none): approve again in this conversation")
    exp = datetime.fromisoformat(appr["expires_at"])
    if exp.tzinfo is None:
        raise Block("approval has an invalid expiry")
    if exp <= datetime.now(timezone.utc):
        raise Block("approval expired: propose and get approval again")
    for idx, line in enumerate(appr["lines"]):
        if line.get("consumed") is not False:
            continue
        if (str(line["symbol"]).upper(), line["side"], int(line["qty"])) != (o["symbol"], o["side"], o["qty"]):
            continue
        if str(line.get("product", "")).upper() != "CNC":
            continue
        otype = str(o["order_type"] or "").strip().upper()
        if line["order_type"] == "LIMIT":
            if otype not in ("LIMIT", "L"):
                raise Block("order type must be LIMIT as approved")
            if o["price"] is None or abs(float(o["price"]) - float(line["limit_price"])) > 0.005:
                raise Block("limit price does not match the approved line")
        elif line["order_type"] == "MARKET":
            if otype not in ("MARKET", "MKT"):
                raise Block("order type does not match the approved line")
        else:
            raise Block("approved line has an unknown order type")
        consume(appr, idx, tool_name)
        return
    if any(l.get("consumed") is True and (str(l["symbol"]).upper(), l["side"], int(l["qty"])) == (o["symbol"], o["side"], o["qty"])
           for l in appr["lines"]):
        raise Block("approved line already used (one approval = one broker call); ask the owner to approve again")
    raise Block("order does not match any unconsumed approved line (symbol, side, quantity, product)")


def main() -> int:
    try:
        event = json.loads(sys.stdin.read())
        name = event["tool_name"]
        if not isinstance(name, str) or not name:
            raise ValueError("bad tool_name")
    except Exception:
        print("order gate: could not read the tool call; blocking to be safe", file=sys.stderr)
        return 2
    try:
        order_like = is_order_tool(name)
    except BaseException:
        order_like = True  # unreadable brokers.json: fail closed
    if not order_like:
        return 0
    try:
        decide(event.get("tool_input"), name, event.get("session_id"))
    except Block as b:
        print(f"Order blocked by order gate: {b}", file=sys.stderr)
        return 2
    except BaseException as e:  # fail closed
        print(f"Order blocked by order gate: internal error ({type(e).__name__}); failing closed", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
