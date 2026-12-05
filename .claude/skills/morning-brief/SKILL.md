---
name: morning-brief
description: Use when the owner asks for the morning brief, "how is the market", "is it a good time to invest", or when scheduler/brief.sh runs it headlessly. Read-only daily summary of market mood, holdings news and watchlist alerts.
---

# Morning brief

Read-only. Never propose or place orders; if something needs action, say "ask me to check <name>". Under 250 words. Skip any section you cannot fill and say why in one line; never invent figures.

## Sections
1. **Mood**: `uv run python -m engine market-pulse`. Line one is `Mood: <data.mood>` exactly, then 2-3 bullets (Nifty vs 50/200-day averages, VIX, USD/INR, Brent) and `data.deploy_advice`. Take the mood from the engine, not your own judgement. Add one WebSearch line for the main Indian market headline and the US close, with source and date.
2. **Holdings news**: for each stock in the latest `data/cache/holdings.json` (if none, say so), `uv run python -m engine news "<SYMBOL> share news"`. List only red flags (pledge, SEBI, auditor, fraud, downgrade) and clear positives, one line each with source.
3. **Watchlist and alerts**: `uv run python -m engine alerts-run` then `alerts-unseen --mark-seen`. List each fired alert, or "none".
4. **Data dates** for each source used.

End with: "Information only, not advice. Verify before acting."
