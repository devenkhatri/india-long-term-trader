---
name: budget-planner
description: Use when the owner has an amount to invest ("I have Rs 10,000, which shares are safe to pick up?", "Rs 5,000 every month", "where should I put this money") and wants a split into a core fund plus a few quality stocks with exact quantities.
---

# Budget planner

## When to use
- The owner gives an amount to invest, one-time or monthly, and wants a concrete plan with quantities.
- Not for analysing one named stock (use stock-check) or for reviewing existing holdings (portfolio-review).

## Steps
1. Load the profile from the project root:
   ```bash
   uv run python -m engine profile-show
   ```
   If `data.profile` is null, run the investor-profile skill first. Note `band`, `horizon_years` and `exclusions`.
2. Ask whether the money is a one-time lump sum or a monthly SIP, unless already stated. Ask the emergency-fund question if the profile shows it is not covered.
3. Market mood. Run the market-pulse skill to get the mood (Calm, Cautious, Stressed, Opportunity).
   Stock picks, in order:
   - `uv run python -m engine plan-candidates --universe nifty100` (or `midcap150`, or `both`; add `--band B` and `--exclude X,Y` to override the profile). Stage 1 screens the universe on public yfinance numbers (ROE, debt/equity, PE) and gives up to 10 finalists marked `stage: 1`, confidence low. Finalists with a Screener export in `data/screener/` get the full quality and valuation check (`stage: 2`); the rest carry `needs_export: true`.
   - If `universe_stale` is true or a warning says the universe file is old, say so and offer to refresh `knowledge/universe.md` (Nifty 100 and Midcap 150 lists, after the March and September rebalances).
   - Tell the owner which 2-4 Screener exports would complete the check (`exports_to_raise_confidence`): open the company page on screener.in, Export to Excel, save as `data/screener/<SYMBOL>.xlsx`. This is optional; without it the picks stay low confidence and the table must say so.
   - Run the stock-check skill (light: quality, valuation and serious news flags) on the top 3-4 picks. Candidate stocks need a verdict (Buy now, Buy in parts, Wait, Avoid), a last price and a one-line reason.
4. Core candidate: run the fund-check skill for an index fund (and `etf-check` for any ETF). For an ETF pass `poor_buy` from `etf-check`; for a fund pass its `code`. Pass the same `index` on an ETF and its index fund so the planner can swap a poor ETF for the fund.
5. Write the candidates to `data/tmp/candidates.json`, a list of objects: `symbol`, `name`, `price`, `verdict`, `kind` (`stock`, `fund` or `etf`), plus `code` for funds, `poor_buy` and `index` for ETFs/funds. Then plan:
   ```bash
   uv run python -m engine plan 10000 --mode lump --mood Calm --candidates-file data/tmp/candidates.json
   ```
   Optional: `--band`, `--horizon YEARS` (default from the profile), `--holdings-file data/tmp/holdings.json` (list of `{"symbol","value"}` so the single-stock cap counts existing holdings). For a SIP use `--mode sip` and the monthly amount. Never compute quantities yourself.
6. Present the result as a table: line (fund, ETF or stock), name, amount (quantity x price for stocks, monthly amount for SIP), verdict, one-line reason. Show leftover cash, `tranches` (if above 1, say "buy in 3 parts over about 6 weeks"), and every warning, including "equity not suitable for money needed within 5 years" (then the plan has only the core line and a debt fund or deposit is the better home).
7. Ask: approve, revise or reject.
   - Approve: hand the stock and ETF lines to the order-desk skill as `[{"side":"BUY","symbol","qty","last_price"}]`. Fund lines are not orders: give manual steps for the broker app (open the fund, choose the direct plan, enter the amount, or set up the SIP date and amount) unless the broker supports mutual fund orders.
   - Revise: apply the owner's change (amount, stocks, removing a line) and re-run step 5.
   - Reject: stop; nothing is placed.

## Output
Lead with one line, for example "Plan for Rs 10,000: 60% in an index fund, 2 stocks, Rs 38 left over". Then the table, warnings, data sources and data date. Under about 250 words unless the owner asks "show me the numbers". End with: `Personal research tool, not SEBI-registered advice.`

## Rules
- Exclude Wait and Avoid candidates; never recommend SME-platform stocks.
- Stocks are whole shares only; funds take exact rupee amounts. Leftover from stock rounding goes to the core fund, or is shown as cash when the core is an ETF.
- Below Rs 25,000: core plus at most 2 stocks. No single stock above the band's cap of (amount + holdings value).
- Prefer index funds over an ETF flagged as a poor buy.
- Orders only through order-desk, in paper mode by default.
