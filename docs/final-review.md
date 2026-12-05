# Final review: 897630b..f06b2a2 (F3 + Phase 2 + Phase 3)

## Verdict: Ready after fixes (2 Important, both small and local to order-gate classification)

Counts: Critical 0, Important 2, Minor 7. Test suite: 594 passed, 4 deselected. Working tree clean.

Exercised:
- `engine/hooks/order_gate.py` under `python -I` with a throwaway `INVEST_DATA_DIR=data/_final_review_tmp` (since deleted). Probes covered match, replay, other session, no session, mode changed after approval, a list of broker tool names, `brokers.json` read_tools/order_tools, and a corrupt `brokers.json`.
- `run_hook.sh gate` fallback with uv unavailable.
- `news.classify` negation probes.

Results:
- Approval anchoring held: one approval allows exactly one call, a replay is blocked, a different or missing session is blocked, and a mode change after approval is blocked.
- A corrupt `brokers.json` blocks every MCP tool (fails closed).
- `read_tools: ["place_order"]` is ignored.
- The write guard covers `data/brokers.json`. It also blocked one of my read-only commands that only mentioned settings.json, the known false positive.

## Critical
None.

## Important

### I1. The read-only allowlist matches nouns anywhere in the name, so some write-like broker tools skip the gate with no approval
- **Where:** `engine/hooks/order_gate.py:22-28,104-108`. The fallback mirror in `engine/hooks/run_hook.sh:79,83` has the same gap.
- **What happens:** `is_read_name` passes any name that contains `positions|holdings|margins|status|session|login|profile|...` and none of the 14 `WRITE_VERBS`. These names were verified to exit 0 with no approval, from both the Python gate and the wrapper fallback:
  - `mcp__kite__close_positions`, `close_all_positions`
  - `liquidate_holdings`, `pledge_holdings`
  - `mcp__dhan__update_order_status`, `sip_status_update`
  - `mcp__groww__start_sip_session`
- **Failure scenario:** a broker MCP server (now, or after an update) exposes `close_position(s)` or `liquidate_holdings`. Claude calls it and it runs with no approval and in paper mode. Deny-by-default is only as strong as this allowlist.
- **Fix:**
  - Add `close|delete|remove|update|set|start|stop|pledge|unpledge|liquidate|transfer|withdraw|add|new|revoke|logout` to `WRITE_VERBS`, to `ORDER_LIKE_RE` (gate and `engine/brokers.py:16`) and to the sh mirror.
  - Better still, accept noun matches only after a read prefix: `^(get|list|fetch|search|view|show)_`, or an exact read name such as `holdings` or `quote`.
  - Add these names to `tests/test_order_gate.py`.

### I2. `brokers.json` is write-guarded, but the engine CLI can change it with no owner confirmation. Removing a broker whose server name is not a known broker name turns its order gate off.
- **Where:** `engine/brokers.py:61-68` (remove), `:44-58` (register), CLI `:105-111`. The write guard exempts the engine CLI (`guard_writes.py:63`). `scheduler/brief.sh:12` allows `uv run python -m engine *` headlessly.
- **What happens:** `is_broker_tool` treats a server as a broker only if its name matches `kite|zerodha|groww|dhan|upstox|angel`, or if it is in `brokers.json`. Verified: `mcp__mybroker__place_order` exits 0 with no approval when `mybroker` is not registered. Registered, it is blocked.
- **Failure scenario:** the owner installs a broker MCP under a custom name, such as `trading` or `stocks`, and registers it. Later, prompt-injected web content (news, a concall PDF or WebFetch) leads Claude to run `uv run python -m engine broker-remove --name trading`, then call `mcp__trading__place_order`. The order is placed with no approval. The same route works with `broker-register --server-name <other>`, which overwrites the entry's server name.
- **Fix (pick one or more):**
  - (a) `broker-remove`, and `broker-register` when it changes an existing entry's `server_name`, require a fresh owner-typed message through `orders._take_owner_prompt`, the same way `order-mode live` does.
  - (b) The gate also blocks order-like names (`place|order|trade|gtt|sip|buy|sell`) on any MCP server, not only known ones.
  - (c) `broker-onboard` SKILL insists that the server name contains the broker's name.

  (a) plus (b) is cheap.

## Minor
1. **`scheduler/brief.sh:12,26`:** the headless allowlist `Bash(uv run python -m engine *)` also allows commands that change state: `order-mode`, `broker-*`, `profile-save`, `holdings-import`, `watch-remove`, `thesis-close` and `order-record`. Nothing explicitly denies MCP tools. If the owner allows broker MCP tools in user settings, the brief could call them; the gate would still block orders, but I1 and I2 apply. Fix:
   - Add `--disallowedTools "mcp__*,Write,Edit,NotebookEdit"`.
   - Narrow the allowlist to the read commands the brief uses: `watch-list`, `alerts-unseen`, `events`, `market-pulse`.

   Also, the headless `/morning-brief` prompt overwrites `data/owner_prompts/last.json`. That is safe (it can only invalidate a pending approval), but worth a note in `docs/going-live.md`.
2. **`order_gate.py:124`:** Dhan identifies stocks by numeric `security_id`, which is taken as the symbol and never matches the approved `INFY`-style symbol, so every live Dhan order is blocked. This fails safe, but Dhan cannot be used live. Document it, or map the id to the symbol before the gate.
3. **`engine/portfolio.py:66`:** realised gains from live sells use the proposal `limit_price`, not the fill price, and count rejected or failed broker responses as sold. For a SELL LIMIT, the limit is below LTP by `orders.limit_band`, so the realised gain is slightly understated. The leftover exemption is then slightly overstated, and the harvest can go past the ₹1.25L exemption by about band × sale value. Fix: use the `average_price` the broker reports when present, and skip non-filled statuses.
4. **`order_handoff_allowed` (`engine/stock_check.py`)** is enforced only in the stock-check SKILL prose. `order-propose` does not check it. Low risk, since owner approval still holds.
5. **Missing disclaimer:** `.claude/skills/thesis-journal/SKILL.md` and `.claude/skills/broker-onboard/SKILL.md` lack "Personal research tool, not SEBI-registered advice." thesis-journal drafts investment reasons, so add it there at least.
6. **Corrupt `data/brokers.json` blocks all MCP tools,** including non-broker ones (github etc.) with the message "unrecognised order fields". This fails safe, but the message is misleading. Say "brokers.json unreadable".
7. **Unknown verbs on known broker servers are blocked even when harmless** (`mcp__kite__logout`, `delete_gtt_order`) with the message "unrecognised order fields". This is fine (fail safe), but a clearer message would help.

## Verdict and call correctness (checked, no defect found)
- **Portfolio:**
  - A serious red flag, an auditor qualification, promoters selling while pledging more, failed quality checks or a broken thesis put the holding in `bad`, and `bad` always gives **Exit** with the full quantity. This holds even when quality data is missing (`portfolio.py:112-157,223-225`).
  - Missing data only gives Watch ("unknown"), never Hold.
  - A weak price on its own gives Watch, never Trim or Exit.
- **Tax:** `tax.gain_tax` treats more than `ltcg_holding_days` as long-term, applies the exemption net of what has been used, and adds cess. FIFO takes undated lots first and gives them no tax figure. Harvest suggestions use long-term lots only, stay within the remaining exemption and leave out Exit names.
- **Smart money:** `score_pct` is in percent (`weighted / mcap * 100`) and is compared with `traction_threshold_pct` (0.05 = 0.05%), so the units are consistent (`smart_money.py:122-132`). It is a tie-breaker only in the planner and cannot turn Avoid into Buy (SKILL).
- **Track record:** the hit rules are sensible: Buy beats Nifty, Avoid/Trim/Exit lag it, Wait means the price fell, Watch has no hit rate. Horizons not yet reached are left out rather than counted as 0. The approximate TRI is disclosed. Not verified: whether stock returns are price-only (Close) against the approximate TRI. If so, stock calls are penalised by roughly the dividend yield. Worth a one-line check.

## F3 residual verification
| Item | Status | Evidence |
|---|---|---|
| N-I1 / I3 (order-name gaps) | Addressed, with the I1 caveat | Deny-by-default on broker servers. `PlaceOrder`, `delete_gtt_order`, `exit_all_positions` and unknown names are blocked. `square_off`, `new_sip`, `add_trade` and `new_trade` match no read pattern, so they are blocked. |
| N-I2 (negation hides upheld actions) | Addressed | "SAT rules in favour of SEBI, upholds ban on promoter" → serious. A negation now cancels only when it directly precedes the match in the same clause (`news.py:43-52`). |
| C4 | Addressed (over-flags, safe side) | "Forensic audit found no issues" → serious. "Company denies reports of auditor resignation" → serious. Claude can only raise severity. |
| I8 (no-news cap) | Addressed | With no news file, a buy verdict becomes Wait and `order_handoff_allowed` is false. The stock-check SKILL gates the hand-off on it. |
| Minor 13 (ETF iNAV) | Addressed | With no iNAV and no other problem, `poor_buy` is None (`funds.py`). The planner tests `is not False` and falls back to an index fund with the message "not checked for premium (no iNAV)". |
| N1 (paper proposal approvable live) | Addressed | `orders.approve` rejects a proposal whose mode differs from the current mode (`orders.py:148`). The gate rejects approvals older than `mode_changed_at` (verified). |

## Ledger notes triage
- **Final-review note, write-guard false positive:** reproduced (a read-only `cat` of `.claude/settings.json` piped to `grep` was blocked). Accept as a speed bump for now. Later, block only when the protected path is the target of the write operator (the redirect target, `tee`/`cp`/`mv` destination or `sed -i` file) rather than anywhere in the command text. Not blocking.
- **Task 17 (get_orders classed as order tools):** resolved by the read allowlist (`^get_`). The read_tools guard now drops names containing "order", so classification relies on the name pattern, which is fine.
- **Task 24 (calendar vs fiscal quarter labels; pypdf untested on a real transcript):** defer. Add an "FY" label in the concall output before the owner relies on quarter comparisons.
- **Task 26 (brief time falls back to 08:30 silently; `--brief` reinstalls alerts too):** defer. Print the time the brief was installed at (already echoed) and note the fallback. Nothing is auto-installed (verified: no launchctl outside `install.sh`, and the owner runs it).
- **Tasks 2, 6, 13, A1, A3, A4, A5a, A5b (Phase 1 minors):** still deferred. None affects money safety. The A3 negation misfire risk is now reduced, and it fails toward serious.
- **Not reviewed in depth (time-boxed):** `engine/concall.py` and `engine/events.py` parsing, `holdings.py` broker-format importers (covered by fixtures/tests), `docs/going-live.md` prose.
