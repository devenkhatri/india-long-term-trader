# Going live: checklist for the owner

This tool starts in paper mode (nothing is sent to a broker). Switching to live and placing the first real order are your own actions. Claude will not do either on its own. Personal research tool, not SEBI-registered advice.

## 1. Review your paper history
- `uv run python -m engine track-record` shows how past verdicts and paper trades performed.
- Open `data/orders.jsonl` and read the paper proposals, approvals and fills. Check the amounts, limit prices and symbols look like what you intended.
- Only go on if you are happy with how the flow behaved.

## 2. Connect an order-capable broker
- Use the broker-onboard skill. Groww and Dhan (hosted) can place equity orders. Zerodha needs self-hosting: see `docs/zerodha-self-host.md`. Upstox and hosted Kite are read only.
- Run `uv run python -m engine broker-list`. Your broker must show `place_equity_order` in its capabilities and list its order tool names under `order_tools`. If `order_tools` is empty or wrong, redo onboarding before going further.

## 3. Optional extra protection (your decision, not added for you)
The hooks are speed bumps. For stronger protection you can add Claude Code permission deny rules to `.claude/settings.json` yourself. Nothing in this project adds them. They would look roughly like:

```json
{
  "permissions": {
    "deny": [
      "Edit(data/approved.json)", "Write(data/approved.json)",
      "Edit(data/settings.json)", "Write(data/settings.json)",
      "Edit(data/owner_prompts/**)", "Write(data/owner_prompts/**)",
      "Edit(data/brokers.json)", "Write(data/brokers.json)",
      "WebFetch(domain:api.kite.trade)", "WebFetch(domain:api.groww.in)", "WebFetch(domain:api.dhan.co)"
    ]
  }
}
```
Adjust the broker domains to yours. Trade-off: rules on `data/brokers.json` also stop onboarding from registering a broker, so you would lift them while onboarding. Deny rules do not stop your own terminal.

## 4. Switch to live
Ask Claude to go live. order-desk will ask you to type, as your whole message, exactly:

`yes, switch to live`

Anything extra in that message makes it invalid. It must be sent within 2 minutes of Claude running the switch, and can be used once. Switching mode cancels every open approval.

## 5. Your first live order
- Choose one share of a liquid large cap (for example RELIANCE or TCS).
- Go through the full flow: Claude shows the table under a `MODE: LIVE (real money)` banner, you type exactly `yes, place these` (and `yes, confirm` if the list is above Rs 2,00,000), prices are re-checked, then the order is placed as a LIMIT, CNC (delivery) order.
- Afterwards check the broker app (order status, price, quantity) and `data/orders.jsonl` (the `broker_response` entry). They must agree.

## 6. Switching back to paper
Tell Claude "switch to paper", or run `uv run python -m engine order-mode paper`. No confirmation is needed. Open approvals are cancelled.

## 7. What each safety layer does, and its limits
- **Prompt capture hook**: records your own typed message. Approvals and the live switch can only come from it, so Claude cannot approve on your behalf. Limit: it trusts the hook is configured and running.
- **Order gate hook**: blocks broker order tools unless you are in live mode with a matching, fresh, unused approval (symbol, side, quantity, price, CNC, same session). One approval allows one broker call. Replays, changed quantities and other sessions are refused. Limit: an unusual read-only tool from a broker can be blocked until you add it to `read_tools` in `data/brokers.json`. Keep `order_tools` accurate for your broker.
- **Write guard hook**: blocks shell commands and edits that touch the approval, settings, prompt, proposal and broker files, or call broker order URLs. Limit: it is pattern matching (a regex speed bump). A determined or tricked session could get around it, and it can wrongly block harmless commands that merely mention those file names.
- **Engine rules**: delivery only, LIMIT only, no F&O, margin or stop-loss orders, a second confirmation above Rs 2,00,000, and a re-approval if the price moves more than 1%.
- **Not covered**: your own terminal, your broker's app, and anything outside this project. Keep broker-side limits and alerts on.
