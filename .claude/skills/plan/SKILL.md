---
name: plan
description: Use when the owner has an amount to invest ("I have Rs 10,000, what should I buy?", "Rs 5,000 every month", "where should I put this money") and wants exact instruments and quantities.
---

# Plan

Turns an amount into a plan of named instruments: a core fund plus a few quality stocks, with exact quantities. For one named stock or fund use `check`; for what the owner already holds use `portfolio`.

## Steps
1. Profile: `uv run python -m engine profile-show`. If `data.profile` is null, run the `setup` skill's profile questions first. Note `band`, `horizon_years`, `exclusions`.
2. Ask only what is missing: lump sum or monthly SIP, and the emergency fund if the profile says it is not covered.
3. Market mood: `uv run python -m engine market-pulse`. Use `data.mood` and `data.deploy_advice`.
4. Stocks: `uv run python -m engine plan-candidates --universe nifty100` (or `midcap150`, `both`; `--band B`, `--exclude X,Y` override the profile). It screens the universe and runs the full Yahoo quality and valuation check on the finalists. Then run `uv run python -m engine stock-check "<SYMBOL>"` on the top 3-4 for a verdict, price and red-flag news. If `universe_stale` is true, say so.
5. Core fund: run the `check` skill's fund steps on 2-3 direct index funds of the same index and pick the cheapest with the lowest tracking error. Name it exactly: full scheme name, direct plan, scheme code, expense ratio. For an ETF, run `etf-check` and pass `poor_buy`; prefer the index fund when the ETF is a poor buy.
   - **Short horizon (under 5 years)**: the safe home is a named debt fund, not equity. Check 2-3 named funds in the right bucket (liquid under 1 year; short or low duration for 1-3 years), compare expense ratio, AUM and NAV stability, and name the best. Say plainly it is judged on cost, size and stability, not a Buy/Wait verdict.
6. Write candidates to `data/tmp/candidates.json`: a list of `{symbol, name, price, verdict, kind (stock|fund|etf), code (funds), poor_buy and index (ETFs/funds)}`. Then:
   `uv run python -m engine plan <amount> --mode lump|sip --mood <Mood> --candidates-file data/tmp/candidates.json` (optional `--band`, `--horizon YEARS`, `--holdings-file data/tmp/holdings.json` with `{"symbol","value"}` so the single-stock cap counts existing holdings). Never compute quantities yourself.
7. Present a table: instrument (exact name, symbol or scheme code), amount or quantity x price, verdict, one-line reason. Show leftover cash, `tranches` ("buy in 3 parts over about 6 weeks"), and all warnings.
   - Short horizon: give two named plans. Plan A (recommended) is the debt fund with exact amount and manual steps. Plan B (equity) is shown only if the owner says they accept a 30-50% fall and a long recovery, labelled "higher risk: may lose value within your window". No Plan B orders until they confirm in their own words.
8. Ask: approve, revise or reject. Approve: hand stock and ETF lines to `order-desk` as `[{"side":"BUY","symbol","qty","last_price"}]`. Fund lines are not orders: give manual steps for the broker app (choose the direct plan, enter the amount or SIP date). Revise: change and re-run step 6. Reject: stop.

## Rules
- Always name exact instruments with quantity or rupee amount; never a category ("a large-cap stock", "an index fund").
- Exclude Wait and Avoid candidates; never recommend SME stocks.
- Stocks are whole shares; funds take exact rupee amounts. Under Rs 25,000: core plus at most 2 stocks.
- Orders only through order-desk, paper mode by default.
- Under about 250 words unless asked for the numbers. End with: `Personal research tool, not SEBI-registered advice.`
