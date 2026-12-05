# Zerodha: self-hosting the Kite MCP server (to place orders)

The hosted server `https://mcp.kite.trade/mcp` is read only. To place orders through Claude you run `zerodha/kite-mcp-server` yourself, with your own Kite Connect app. Orders still pass through this project's order gate (live mode plus your approval).

**Verify every step below against Zerodha's current documentation (kite.trade/docs/connect and the `zerodha/kite-mcp-server` README) when you set up. They can change.**

## 1. Create a Kite Connect app
1. Log in at developers.kite.trade with your Zerodha account and create an app. Kite Connect is a paid subscription; check the current fee.
2. Set the redirect URL to the one the kite-mcp-server README asks for (for a local run this is usually a localhost URL).
3. Note the API key and API secret.

## 2. Keep the secrets out of the repo
Put them in environment variables only, for example in your shell profile or a password manager that exports them:

```bash
export KITE_API_KEY="..."
export KITE_API_SECRET="..."
```

Never type them into Claude chat, never put them in a file inside this project, never commit them. Use the exact variable names the server README specifies.

## 3. Clone and run the server locally
Do this outside this project's folder, for example in `~/tools`:

```bash
git clone https://github.com/zerodha/kite-mcp-server.git
cd kite-mcp-server
# build and run as the README says (Go build or Docker), with the env vars above set
```

Note the local MCP URL it prints (the README gives the port and path).

## 4. Connect it to Claude Code
In this chat, run (with the `!` prefix) the command with the local URL from step 3:

```
! claude mcp add --transport http kite <local-url>
```

Then run `/mcp` if it asks you to authenticate. Then ask Claude to continue the broker-onboard skill: it verifies a read call, shows you the read/order tool split and registers the broker with the `place_equity_order` capability.

## 5. Daily login
Kite access tokens expire every day (around 6 AM). Each trading day, before using Claude with Zerodha, complete the Kite login flow the server offers (usually through its login tool, which gives you a link to open and sign in). If calls fail with a token or session error, log in again.

## 6. Static IP
SEBI rules require registered static IPs for API order placement through retail brokers; Zerodha has been rolling this out. Check Zerodha's current requirement for your account. If a static IP is required, orders from a home connection with a changing IP may be rejected until you register one in your Kite developer console.

## Safety reminders
- The project starts in paper mode. Live orders need you to switch to live explicitly and approve each order list.
- Only delivery (CNC) equity orders are allowed by the gate; F&O, margin and stop-loss orders are blocked.
