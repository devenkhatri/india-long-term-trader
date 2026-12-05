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

# The phrase must be the owner's WHOLE message (I2): trailing conditions are not approval.
APPROVAL_RE = re.compile(r"^\s*yes,?\s+place\s+(these|this|it)\s*[.!]?\s*$", re.I)
SECOND_CONFIRM_RE = re.compile(r"^\s*yes,?\s+confirm\s*[.!]?\s*$", re.I)
LIVE_RE = re.compile(r"^\s*yes,?\s+switch\s+to\s+live\s*[.!]?\s*$", re.I)
LIVE_PROMPT_MAX_AGE = timedelta(minutes=2)
USED_FILE = "owner_prompt_used.json"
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


def _id(lines: list[dict], created_at: str) -> str:
    canon = [{k: l[k] for k in ("side", "symbol", "qty", "order_type", "product", "limit_price")}
             for l in lines]
    canon.append({"nonce": created_at})  # same lines proposed again get a NEW id (C1)
    return hashlib.sha256(json.dumps(canon, sort_keys=True).encode()).hexdigest()


def propose(lines: list[dict], broker: str | None, allow_market: bool = False) -> dict:
    if not lines:
        raise ValueError("no order lines")
    out = [_clean(l, allow_market) for l in lines]
    total = round(sum(l["qty"] * l["limit_price"] for l in out), 2)
    created_at = _now().isoformat()
    prop = {
        "proposal_id": _id(out, created_at),
        "broker": broker,
        "lines": out,
        "total": total,
        "needs_second_confirm": total > rules.get("orders.second_confirm_above"),
        "mode": store.settings().get("order_mode", "paper"),
        "created_at": created_at,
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


def _read_owner_prompt() -> dict | None:
    """The owner's latest typed message, written only by the UserPromptSubmit hook."""
    try:
        return store.read_json("owner_prompts/last.json")
    except (OSError, ValueError):
        return None


def _take_owner_prompt(regex, newer_than: datetime, reader, what: str) -> dict:
    """Return the owner's last message if it is the phrase, newer than `newer_than`, and unused; mark it used."""
    p = (reader or _read_owner_prompt)()
    if not isinstance(p, dict) or not isinstance(p.get("text"), str):
        raise ValueError("no owner message on record: the owner must type the phrase themselves")
    if not regex.match(p["text"]):
        raise ValueError(f"the owner's last message is not {what}")
    try:
        ts = datetime.fromisoformat(p["ts"])
    except (KeyError, TypeError, ValueError):
        raise ValueError("owner message has no valid time")
    if ts.tzinfo is None or ts <= newer_than:
        raise ValueError(f"the owner's message is too old for this step: ask again for {what}")
    pid = p.get("id")
    if not isinstance(pid, str) or not pid:
        raise ValueError("owner message has no id")
    used = store.read_json(USED_FILE, []) or []
    if pid in used:
        raise ValueError("that owner message was already used: the owner must type it again")
    store.write_json(USED_FILE, (used + [pid])[-200:])
    return p


def approve(proposal_id: str, *, reader=None) -> dict:
    """Approve a proposal from the owner's own last message (read from the hook-written file).

    `reader` is only for tests. Above the second-confirm limit this takes two owner messages:
    the first call (phrase) records the first step and raises; the second call ("yes, confirm") approves.
    """
    props = store.read_json("proposals.json", {}) or {}
    prop = props.get(proposal_id)
    if not prop:
        raise ValueError("unknown proposal; propose again")
    existing = store.read_json("approved.json")
    if prop.get("approved") or (isinstance(existing, dict) and existing.get("proposal_id") == proposal_id):
        raise ValueError("this proposal was already approved (or used): create a new proposal")
    if prop.get("mode") != store.settings().get("order_mode", "paper"):
        raise ValueError("mode changed since this list was shown — I'll show it again: propose a new order list")
    created = datetime.fromisoformat(prop["created_at"])
    first = prop.get("first_step")
    peek = (reader or _read_owner_prompt)()
    peek_text = peek.get("text") if isinstance(peek, dict) else None
    if prop["needs_second_confirm"] and first and isinstance(peek_text, str) and SECOND_CONFIRM_RE.match(peek_text):
        p = _take_owner_prompt(SECOND_CONFIRM_RE, datetime.fromisoformat(first["ts"]), reader, '"yes, confirm"')
        second_text = p["text"]
        approval_text = first["text"]
        approval_session = p.get("session_id")
    else:
        p = _take_owner_prompt(APPROVAL_RE, created, reader, 'exactly "yes, place these"')
        if prop["needs_second_confirm"]:
            prop["first_step"] = {"ts": p["ts"], "text": p["text"], "session_id": p.get("session_id")}
            props[proposal_id] = prop
            store.write_json("proposals.json", props)
            raise ValueError('order list is above the limit: second confirmation needed (owner types "yes, confirm")')
        second_text, approval_text, approval_session = None, p["text"], p.get("session_id")
    now = _now()
    approved = {
        "proposal_id": proposal_id,
        "mode": store.settings().get("order_mode", "paper"),
        "session_id": approval_session,
        "approved_at": now.isoformat(),
        "expires_at": (now + timedelta(minutes=rules.get("orders.approval_ttl_minutes"))).isoformat(),
        "lines": [{**l, "consumed": False} for l in prop["lines"]],
    }
    store.write_json("approved.json", approved)
    props[proposal_id] = {**prop, "approved": True}
    store.write_json("proposals.json", props)
    _log("approval", proposal_id=proposal_id, approval_text=approval_text,
         second_confirm_text=second_text, mode=approved["mode"], expires_at=approved["expires_at"])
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
    if a.get("mode") != "paper":
        raise ValueError("this approval was not given in paper mode")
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


def set_mode(mode: str, confirm_text: str | None = None, *, reader=None) -> None:
    """Switch paper/live. Going live needs the owner's own fresh message (read from the hook file).

    Every mode change revokes any open approval and stamps `mode_changed_at`, so an approval given
    under the other mode can never be used (C1). `confirm_text` is ignored; kept for old callers.
    """
    if mode not in ("paper", "live"):
        raise ValueError("mode must be paper or live")
    text = ""
    if mode == "live":
        p = _take_owner_prompt(LIVE_RE, _now() - LIVE_PROMPT_MAX_AGE, reader, 'exactly "yes, switch to live"')
        text = p["text"]
    s = store.read_json("settings.json", {}) or {}
    now = _now()
    s["order_mode"] = mode
    s["mode_changed_at"] = now.isoformat()
    store.write_json("approved.json", {"revoked": True, "expires_at": now.isoformat(), "lines": []})
    store.write_json("settings.json", s)
    _log("mode_change", mode=mode, confirm_text=text)


# ---- CLI (the only way order state is changed from a shell; see engine/hooks/guard_writes.py) ----
import json as _json  # noqa: E402

from engine import cli  # noqa: E402


def _opts(argv: list[str], flags: set[str]) -> dict:
    out, i = {}, 0
    while i < len(argv):
        a = argv[i]
        if a == "--allow-market":
            out["allow_market"] = True
            i += 1
        elif a in flags and i + 1 < len(argv):
            out[a[2:].replace("-", "_")] = argv[i + 1]
            i += 2
        else:
            cli.fail(f"bad argument: {a}")
    return out


def _run(fn):
    try:
        return fn()
    except (ValueError, OSError, KeyError) as e:
        cli.fail(str(e))


@cli.command("order-propose")
def _c_propose(argv):
    o = _opts(argv, {"--lines", "--broker"})
    if "lines" not in o:
        cli.fail("usage: order-propose --lines FILE [--broker NAME] [--allow-market]")
    def go():
        with open(o["lines"], encoding="utf-8") as f:
            return propose(_json.load(f), o.get("broker"), allow_market=o.get("allow_market", False))
    cli.emit(_run(go))


@cli.command("order-approve")
def _c_approve(argv):
    o = _opts(argv, {"--id"})
    if "id" not in o:
        cli.fail("usage: order-approve --id PROPOSAL_ID  (reads the owner's own last message)")
    cli.emit(_run(lambda: approve(o["id"])))


@cli.command("order-fresh")
def _c_fresh(argv):
    o = _opts(argv, {"--id", "--prices"})
    if "id" not in o or "prices" not in o:
        cli.fail('usage: order-fresh --id PROPOSAL_ID --prices \'{"SYMBOL": 123.4}\'')
    cli.emit(_run(lambda: check_fresh(o["id"], _json.loads(o["prices"]))))


@cli.command("order-paper-fill")
def _c_paper(argv):
    o = _opts(argv, {"--id"})
    if "id" not in o:
        cli.fail("usage: order-paper-fill --id PROPOSAL_ID")
    cli.emit(_run(lambda: paper_fill(o["id"])))


@cli.command("order-record")
def _c_record(argv):
    o = _opts(argv, {"--id", "--line", "--response-file"})
    if not {"id", "line", "response_file"} <= set(o):
        cli.fail("usage: order-record --id PROPOSAL_ID --line N --response-file FILE")
    def go():
        with open(o["response_file"], encoding="utf-8") as f:
            record(o["id"], int(o["line"]), _json.load(f))
        return {"recorded": True}
    cli.emit(_run(go))


@cli.command("order-mode")
def _c_mode(argv):
    if len(argv) != 1 or argv[0] not in ("paper", "live"):
        cli.fail("usage: order-mode paper|live  (live reads the owner's own last message)")
    _run(lambda: set_mode(argv[0]))
    cli.emit({"order_mode": argv[0]})
