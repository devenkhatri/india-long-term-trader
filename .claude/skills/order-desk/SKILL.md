---
name: order-desk
description: Use when an order list needs to be placed or simulated, when the owner says "place these orders", "buy it", "sell it", "go live" or "switch to paper", or when stock-check, budget-planner or portfolio-review hands over BUY/SELL lines.
---

# Order desk

## When to use
- Another skill (stock-check, budget-planner, portfolio-review) hands over order lines, or the owner asks to buy or sell something.
- The owner asks to switch between paper and live mode.

## Steps
1. Collect the lines: `side` (BUY/SELL), `symbol`, `qty` (whole number) and `price` (last price). Sells only come from portfolio-review or an explicit owner request, never unprompted. Ask which broker to use if more than one can place orders; for sells default to the broker that holds the stock. If the broker cannot place orders, or the order is for a mutual fund or an Upstox account, give exact manual steps for the broker app and stop.
2. Write the lines to `data/tmp/order-lines.json` and propose, from the project root:
   ```bash
   uv run python -c "import json; from engine import orders; print(json.dumps(orders.propose(json.load(open('data/tmp/order-lines.json')), 'BROKER_NAME')))"
   ```
   Add `allow_market=True` only if the owner explicitly asked for a market order. Read `proposal_id`, `lines`, `total`, `needs_second_confirm` and `mode` from the output. Never compute prices or totals yourself.
3. Show the order table. It must start with a banner line: `MODE: PAPER (nothing is sent to your broker)` or `MODE: LIVE (real money)`, using `mode` from the output. Columns: broker, side, stock, qty, order type (LIMIT), limit price, product (CNC), approx value; then the total.
4. Ask the owner to reply exactly `yes, place these`. Anything else ("ok", "sure", "yes") means revise or cancel: do not approve. If `needs_second_confirm` is true (list above Rs 2,00,000), also ask for a second reply `yes, confirm`.
5. Approve with the owner's exact words:
   ```bash
   uv run python -c "from engine import orders; orders.approve('PROPOSAL_ID', 'OWNER_TEXT', None)"
   ```
   Pass the second reply instead of `None` when one was needed. An error means not approved: tell the owner why.
6. Re-fetch live prices for every symbol and check freshness:
   ```bash
   uv run python -c "from engine import orders; print(orders.check_fresh('PROPOSAL_ID', {'SYMBOL': 123.4}))"
   ```
   If `stale` is true, the approval is cancelled. Tell the owner the price moved more than 1%, propose again with the new prices and ask again.
7. Paper mode: `orders.paper_fill('PROPOSAL_ID')` and show the simulated fills, tagged paper.
   Live mode: place each line, one by one, with the broker's order tool, exactly as approved (same symbol, side, quantity, LIMIT type, limit price, product CNC, regular variety). The hook uses up each approved line the moment it allows a call (one approval = one broker call). After each broker response, immediately run `orders.record('PROPOSAL_ID', LINE_INDEX, BROKER_RESPONSE_DICT)` and report the result. If the hook blocks a call, report the reason; never retry with changed fields. If a broker call errors, do not retry it: the hook will block with "already used". Tell the owner and ask them to approve again (start from step 2).
8. After buys, offer to capture a one-line thesis for thesis-journal (skippable).
9. Switching mode: to go live, the owner must say `yes, switch to live`, then run `orders.set_mode('live', 'OWNER_TEXT')`. Switching back to paper needs no confirmation: `orders.set_mode('paper', '')`.

## Output
Lead with one line: what was placed, simulated or cancelled. Then the table with the MODE banner, per-line results, and the total. Keep it under about 250 words. End with: `Personal research tool, not SEBI-registered advice.`

## Rules
- Never call a broker order tool (place, modify or anything that buys or sells) except through this flow, after approval, in live mode. A hook blocks other calls anyway.
- Approval is valid only for the exact list shown. Any change to quantity, price, symbol or list means start again from step 2.
- Delivery (CNC) only. Never MIS, intraday, F&O, margin or MTF orders.
- LIMIT orders only, unless the owner explicitly asks for a market order, which still needs the exact approval phrase.
- Show the MODE banner on every order table. Default mode is paper.
- Do not edit `data/approved.json` or `data/settings.json` by hand.
