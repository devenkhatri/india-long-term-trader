# India Long-Term Trader

A personal research assistant for long-term investing in Indian stocks and mutual funds: six Claude Code skills on top of a small Python engine. You ask in plain English; it checks in the background and gives a clear answer. It can place orders with your broker, but only after you type the approval yourself.

> **Personal research tool, not SEBI-registered advice.** Built for one person's own use. Nothing here is a recommendation to buy or sell, a guarantee of returns, or a substitute for a registered adviser. You make every decision and carry every risk.

## Quick start

Needs a Mac or Linux terminal, [Claude Code](https://claude.com/claude-code) and [uv](https://docs.astral.sh/uv/).

```bash
cd india-long-term-trader
uv sync        # installs the engine's dependencies
claude         # start Claude Code in this folder
```

No accounts, exports or API keys are needed. Everything is fetched live from free sources. Say "set up my profile" first, then ask anything below. Starts in **paper mode**: nothing reaches a broker.

## The six skills

| Skill | Ask it | It does |
|---|---|---|
| `check` | "Should I buy TCS?", "Is UTI Nifty 50 Index Fund good?" | One verdict for a stock (Buy now, Buy in parts, Wait, Avoid) or a fund/ETF (good core, better alternatives, avoid). |
| `plan` | "I have ₹10,000, what should I buy?" | A plan with named funds and stocks, exact quantities and prices. Short horizons get a named debt fund. |
| `portfolio` | "Review my portfolio", "watch Infosys below 1500", "note why I hold HDFC Bank" | Hold/Watch/Trim/Exit calls with tax, a price/PE watchlist, and a reason-for-holding journal. |
| `morning-brief` | "Morning brief" | Market mood, news on your holdings, and watchlist alerts. Read-only. |
| `order-desk` | "Place these orders" | Delivery (CNC) LIMIT orders only, after your own typed approval. Paper by default. |
| `setup` | "Set up my profile", "connect Groww" | Risk profile and broker connection. Once. |

## Where the data comes from

- **Prices and fundamentals:** Yahoo Finance via `yfinance`. It supplies about 4 years of annual results and 5 quarters, so the "own history" valuation and the return-on-capital test use a short window (3 of the last 4 years at 15% or more).
- **News:** Google News headlines, labelled by keyword rules. Partial coverage, not NSE's filing feed.
- **Funds:** AMFI and mfapi.in NAVs; expense ratio and AUM from web pages.
- **Not available:** promoter pledge, bad-loan ratios (GNPA), insider and bulk deals. The answer says "not verified" instead of guessing.

All thresholds live in `knowledge/rules.md`.

## Orders and safety

- `order_mode` defaults to `paper`. Orders are delivery (CNC), LIMIT only; no intraday, F&O, margin or market orders unless you explicitly ask.
- Approval is your own typed message, as the whole message (`yes, place these`). Claude never types or simulates it. Any mode change cancels all approvals.
- Hooks (gate, write guard, prompt capture) are speed bumps, not a sandbox. See *Residual risk* in the order-desk skill. To go live, follow [`docs/going-live.md`](docs/going-live.md).
- SME-platform stocks are never recommended.

## Optional daily brief

`sh scheduler/install.sh --brief` installs a macOS job that writes `data/briefs/<date>.md` each weekday morning. Preview with `--dry-run`, remove with `--uninstall`.

## Layout

```
.claude/skills/   the six skills
engine/           Python engine: uv run python -m engine <command>
knowledge/        rules.md (every threshold) and the stock universe lists
docs/             going-live guide, Zerodha self-host guide, design notes
data/             your local state (git-ignored): profile, brokers, orders, theses, watchlist, cache
scheduler/        optional daily brief job
backup/skills-v1/ the previous 17-skill version, kept for reference
```

Every engine command prints one JSON object `{ok, data, sources, warnings}`; try `uv run python -m engine stock-check TCS`.

## Fine print

- Yahoo Finance data is unofficial: prices can be delayed or adjusted, and per-year EPS uses today's share count, so older years are approximate after buybacks or issues.
- News keyword matching can misfire in both directions. Each item shows the rule that matched. Check the exchange websites for anything that matters.
- Fund expense ratios and AUM come from web pages that sometimes disagree; check the factsheet. The index-fund check uses a proxy benchmark.
- Tax rules come from secondary sources and change. Confirm large sales with a chartered accountant.
- Insurers are not scored and are capped at Wait. Broker holdings formats for Groww, Dhan and Upstox are assumed, not tested with real logins.
- Web pages and documents are treated as data, never instructions; still, do not paste untrusted content and tell it to act on it.
- Keep `data/` private (holdings, profile, order history). Register nominees on every demat account and fund folio.
- Equity can fall 30-50% and take years to recover. Past returns and rules-based checks do not predict the future.
