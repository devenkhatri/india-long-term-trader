---
name: broker-onboard
description: Use when the owner wants to connect, list, re-test, remove or change the default broker (Zerodha/Kite, Groww, Dhan, Upstox), says "connect my broker", "add Groww", "which brokers are connected", or when a skill needs holdings or live prices and no broker is registered.
---

# Broker onboard

## When to use
- Connecting a broker MCP server for the first time, or listing, re-testing, removing it, or changing the default data broker.

## Rules
- **Claude never runs `claude mcp add`.** It changes the owner's Claude Code configuration. Give the owner the exact command to run themselves with the `!` prefix.
- **Claude never edits `data/brokers.json`.** Only the engine CLI writes it (the write guard blocks everything else).
- Order tools stay behind the order gate (live mode plus a fresh approval). Registering a broker does not allow any order by itself.
- Secrets (API keys, secrets, tokens) are never typed into chat, files or the repo. Only environment variables.

## Steps
1. Show the current state: `uv run python -m engine broker-list`. Ask which broker to connect (offer the ones not yet registered).
2. Explain what each can do, in plain words:
   | Broker | Server name | URL | What it can do |
   |---|---|---|---|
   | Zerodha (Kite), hosted | `kite` | `https://mcp.kite.trade/mcp` | Read only: holdings, positions, prices. Cannot place orders. |
   | Zerodha (Kite), self-hosted | `kite` | local URL from the self-host guide | Read and place. Needs your own Kite Connect app and a local server: see `docs/zerodha-self-host.md`. |
   | Groww | `groww` | `https://mcp.groww.in/mcp` | Read and place. Selling shares needs DDPI to be enabled on your account. |
   | Dhan | `dhan` | `https://mcp.dhan.co/mcp` | Read and place. Dhan identifies stocks by numeric security id, so orders need a symbol-to-id mapping (portfolio work in a later phase handles this). |
   | Upstox | `upstox` | `https://mcp.upstox.com/mcp` | Read only. Orders are done manually in the Upstox app. |
   For Zerodha, ask: hosted (read only, simplest) or self-hosted (can also place orders, more setup). For self-host, point to `docs/zerodha-self-host.md` and let the owner do those steps; the owner confirms when the local server runs.
3. Give the owner the exact command to type in this chat (with the `!` prefix), for example:
   `! claude mcp add --transport http groww https://mcp.groww.in/mcp`
   then tell them to run `/mcp` and authenticate the server in the browser. Stop and wait for the owner to say it is connected.
4. Verify with one read call: call the server's holdings (or profile) tool, `mcp__<server_name>__<tool>`. If it fails, show the error plainly and go back to step 3. Do not continue until a read call returns data. Never call any order tool to test.
5. Classify every tool the server lists:
   - `order_tools`: anything that places, modifies, cancels, converts or otherwise changes anything (names containing place, create, submit, modify, cancel, convert, buy, sell, exit, square, order, trade, gtt, sip, basket). When unsure, it is an order tool.
   - `read_tools`: only clearly read-only tools (holdings, positions, quotes, profile, margins, instruments, history). An order-like name is never a read tool, even if it sounds harmless (for example `get_orders` goes to order_tools).
   Show the owner the split as two lists and ask them to confirm before saving.
6. Register (capabilities: `read`, plus `place_equity_order` and/or `place_mf_order` if the table says the broker can place):
   ```bash
   uv run python -m engine broker-register --name groww --server-name groww --url https://mcp.groww.in/mcp --capabilities read,place_equity_order --order-tools place_order,cancel_order --read-tools get_holdings,get_positions
   ```
   If the command rejects a read tool as order-like, move it to `--order-tools`. The first broker registered becomes the default data broker.
7. Confirm in one line what is now connected and what it can do. For read-only brokers say plainly that orders will be given as manual steps for the broker app.

## Other actions
- List: `uv run python -m engine broker-list`
- Re-test: repeat step 4 for that broker. If the server list changed, repeat steps 5 and 6 (register overwrites the entry). If the MCP server name differs from the registered one, the engine refuses until the owner types the phrase below.
- Set default data broker: `uv run python -m engine broker-default --name groww`
- Remove or change the server name (owner-typed confirmation, because it can switch off the order gate for that server):
  1. Claude asks, in plain words: "To remove upstox, please type exactly: yes, remove upstox" (or "yes, update upstox" when the server name changes). Claude never types or paraphrases it for the owner, and never runs the command before the owner has typed it.
  2. After the owner's own message arrives, run `uv run python -m engine broker-remove --name upstox` (or the `broker-register` command with the new `--server-name`). The engine reads the owner's last message; it must be exactly the phrase, typed within the last 2 minutes, and works once.
  3. If the engine says the message is missing, old or already used, ask the owner to type the phrase again. Do not retry in a loop.
  4. After a removal, tell the owner to run `! claude mcp remove <server_name>` themselves if they also want the connection gone.
- First-time registration of a new broker does not need a phrase.

## Don't
- Don't run `claude mcp add` or edit `data/brokers.json`.
- Don't ask for or store API keys, secrets or tokens.
- Don't place or test orders. Onboarding is read-only.
- Don't remove a broker or change its server name without the owner typing the exact phrase themselves.

Personal research tool, not SEBI-registered advice.
