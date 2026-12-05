---
name: setup
description: Use when the owner wants to set up or update their investor profile or risk level, connect, list, re-test or remove a broker (Zerodha/Kite, Groww, Dhan, Upstox), or when another skill finds no saved profile (or one older than 6 months) or no broker.
---

# Setup

Two one-time jobs: the investor profile, and connecting a broker. Do only the one asked for.

## Profile
1. `uv run python -m engine profile-show`. If a profile exists and the owner only asked their level, report it and stop.
2. Ask six questions one at a time, plain English, waiting for each answer:
   1. Goal (retirement, house, education, general wealth, other) -> `goal`
   2. Years before the money is needed -> `horizon_years`
   3. 6 months of expenses already set aside separately? -> `emergency_fund` (true/false)
   4. If investments fell 30%: (a) sell, (b) hold, (c) buy more -> `fall_30_reaction` = sell / hold / buy_more
   5. Income tax slab (0, 5, 10, 15, 20, 30) -> `tax_slab_pct`
   6. Sectors or stocks never to buy, or none -> `exclusions` (list)
3. Write the answers to `data/tmp/profile-answers.json` with exactly those keys, then `uv run python -m engine profile-save --json data/tmp/profile-answers.json`. If `ok` is false, re-ask only the invalid answer.
4. Report in one line, from `data.profile.band` and `data.limits`: "You are a Balanced investor: at most 15% in small-caps and at most 15% in any single stock." (small-cap max 0 means "no small-caps"). Never compute the band yourself.

## Broker
1. `uv run python -m engine broker-list`, then ask which broker to connect.
2. Explain what each can do:
   | Broker | Server name | URL | Can do |
   |---|---|---|---|
   | Zerodha Kite, hosted | `kite` | `https://mcp.kite.trade/mcp` | Read only (holdings, positions, prices) |
   | Zerodha Kite, self-hosted | `kite` | local URL | Read and place; see `docs/zerodha-self-host.md` |
   | Groww | `groww` | `https://mcp.groww.in/mcp` | Read and place (selling needs DDPI) |
   | Dhan | `dhan` | `https://mcp.dhan.co/mcp` | Read and place (numeric security ids) |
   | Upstox | `upstox` | `https://mcp.upstox.com/mcp` | Read only; orders by hand in the app |
3. Give the owner the exact command to run themselves, e.g. `! claude mcp add --transport http groww https://mcp.groww.in/mcp`, then tell them to run `/mcp` and sign in. Wait until they say it is connected.
4. Verify with one read call (holdings or profile tool). If it fails, show the error and go back to step 3. Never call an order tool to test.
5. Split the server's tools: `order_tools` is anything that places, modifies, cancels, converts or otherwise changes something (place, create, submit, modify, cancel, convert, buy, sell, exit, square, order, trade, gtt, sip, basket; `get_orders` counts); when unsure, it is an order tool. `read_tools` are clearly read-only (holdings, positions, quotes, profile, margins, instruments, history). Show both lists and get the owner's confirmation.
6. Register: `uv run python -m engine broker-register --name groww --server-name groww --url https://mcp.groww.in/mcp --capabilities read,place_equity_order --order-tools place_order,cancel_order --read-tools get_holdings,get_positions`. If a read tool is rejected as order-like, move it to `--order-tools`. The first broker becomes the default data broker; change with `broker-default --name X`.
7. Confirm in one line what is connected. For read-only brokers say orders will be manual steps in the broker app.

**Removing a broker or changing its server name** needs the owner's own typed phrase. Ask: "To remove upstox, please type exactly: yes, remove upstox" (or "yes, update upstox"). Never type it for them. After their message arrives run `uv run python -m engine broker-remove --name upstox`. If the engine says the message is missing, old or used, ask again; do not loop. Afterwards they can run `! claude mcp remove <server>` themselves.

## Rules
- Claude never runs `claude mcp add` and never edits `data/brokers.json` (only the engine CLI writes it).
- Secrets (API keys, tokens) are never typed into chat or files; environment variables only.
- Registering a broker does not allow any order; orders stay behind order-desk and the gate.
- Ask one profile question at a time; do not guess unclear answers.
