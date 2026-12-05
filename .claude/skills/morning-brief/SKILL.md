---
name: morning-brief
description: Use when the owner asks for the morning brief, or when scheduler/brief.sh runs it headlessly. Read-only daily summary of mood, global cues, holdings news, smart-money deals, alerts and upcoming events.
---

# Morning brief

Read-only. Never propose or place orders. If something needs action, say "ask me to run stock-check/portfolio-review" for that name. Under 300 words. Skip any section you cannot fill and say why in one line; never invent figures.

## Sections, in this order
1. **Mood**: follow the market-pulse skill; one line `Mood: <label>` plus the main Indian market headline.
2. **Global cues**: US close, Brent crude, USD/INR. Use the market-pulse engine output (yfinance) and WebSearch for the US close.
3. **Holdings: red flags and positives**: per news-check, for each holding (latest `data/cache/holdings_*.json`) search recent news. List only serious red flags (pledge, SEBI, auditor, fraud, downgrade) and clear positives, one line each, with source. If no holdings file exists, say so.
4. **Insider/bulk/block deals**: per smart-money, for holdings and watchlist (`uv run python -m engine watch-list`). Web-sourced, so label it partial.
5. **Alerts fired**: `uv run python -m engine alerts-unseen --mark-seen`. List each alert; if none, say "none".
6. **Next 7 days**: per events-calendar with `--days 7`.
7. **Data dates**: the as-of date of each source used.

End with: "Information only, not advice. Verify before acting."
