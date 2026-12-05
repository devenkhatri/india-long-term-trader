---
name: market-pulse
description: Use when the owner asks "how is the market", "is it a good time to invest", "market mood today", or when stock-check, budget-planner or portfolio-review needs today's market mood and deploy advice.
---

# Market pulse

## When to use
- The owner asks about today's market, or whether to invest now.
- Another skill needs the mood (Calm / Cautious / Stressed / Opportunity) as context.

## Steps
1. Gather the optional figures with WebSearch, noting the date of each. Do not invent any. Skip what you cannot find.
   - FII and DII net flows for the last 5 sessions, in crore rupees (NSE or Moneycontrol FII/DII pages).
   - Nifty 50 PE now, and its 5-year average PE (NSE index factsheet figures as reported by financial media).
   - Nifty Smallcap 250 PE.
2. Run from the project root, passing only what you found:
   ```bash
   uv run python -m engine market-pulse --fii-net-cr <N> --dii-net-cr <N> --nifty-pe <X> --nifty-pe-5y-avg <X> --smallcap-pe <X>
   ```
   Nifty, India VIX, USD/INR and Brent come from yfinance inside the engine. The result is cached for 1 hour.
3. WebSearch for today's main Indian market news and pick one line.

## Output
Line 1: `Mood: <Calm|Cautious|Stressed|Opportunity>`, exactly as `data.mood` says.
Then 3-4 plain bullets on why, for example Nifty vs its 50 and 200 day averages and distance from the 52-week high, VIX level, PE vs its 5-year average, FII/DII direction, USD/INR and Brent.
Then `Deploy advice:` with `data.deploy_advice`.
Then one line of today's main market news (with source).
Finish with the data date (`data.as_of`), sources (yfinance plus where you got PE and flows, with their dates), engine warnings in one line, and: Personal research tool, not SEBI-registered advice.

## Rules
- Take the mood from the engine, not from your own judgement.
- Missing PE or flows are fine: say which are missing. Without PE the mood cannot be Opportunity.
- Never present a figure without its date. Do not use NSE or niftyindices endpoints directly.
- Stay under about 250 words unless the owner asks "show me the numbers".
