---
name: fund-check
description: Use when the owner asks "is this mutual fund good", "check this index fund", "check this ETF", "which fund should I pick", or when budget-planner needs a fund or ETF checked before recommending it.
---

# Fund check

## When to use
- The owner names a mutual fund, index fund or ETF and wants to know if it is any good.
- budget-planner is about to recommend a fund or ETF (always run this first for ETFs).

## Steps
1. Resolve the fund. From the project root:
   ```bash
   uv run python -m engine fund-check "<name words>"
   ```
   If `data.needs_choice` is true, show the top candidates (name, plan) and ask which one. Direct plans are listed first. Rerun with the chosen scheme code.
2. Gather what the engine cannot fetch, using WebSearch (Value Research, or the AMC factsheet): expense ratio of the direct plan (percent), AUM in crore, the fund's expense quartile within its category (1 = cheapest quarter, 4 = dearest), and top 5-10 holdings with concentration.
3. For rolling returns and tracking error the engine needs a benchmark. Find a well-known direct Nifty 50 (or matching) index fund via step 1 and pass its scheme code. This is a proxy, so the engine warns about it; say so briefly.
4. Run the full check:
   ```bash
   uv run python -m engine fund-check <scheme_code> --expense-ratio <X> --category-quartile <1-4> --aum-cr <N> --benchmark-code <index_fund_code>
   ```
   Add `--index` if it is an index fund the name does not reveal, or `--sector` for a sector or thematic fund.
5. For an ETF, also get the iNAV from the AMC website (WebSearch or WebFetch) or the broker quote, then:
   ```bash
   uv run python -m engine etf-check <SYMBOL> --inav <iNAV>
   ```
   Without an iNAV the engine decides on traded value only and warns.

## Output
Line 1: the verdict exactly as the engine returns it (Good core fund / Good satellite fund / Better alternatives exist / Insufficient data / Avoid). "Insufficient data" means a benchmark or the plan is missing, not that the fund is bad: say what is missing and how to supply it, plus the fund name and plan.
Then 3-5 plain-English bullets: 3 and 5 year returns vs benchmark, how often it beat the benchmark over 3-year windows, cost (expense ratio and quartile), tracking error for index funds, concentration in top holdings. For an ETF: premium or discount to iNAV and daily traded value.
If the verdict is "Better alternatives exist", name the alternative: the direct plan of the same scheme, or a low-cost direct Nifty 50 index fund. If an ETF is a poor buy, suggest the equivalent index fund instead.
Finish with the data date (`metrics.nav_date`), sources (AMFI, mfapi.in, plus where you got expense ratio and AUM), engine warnings in one line, and: Personal research tool, not SEBI-registered advice.

## Rules
- Always steer to direct plans. Flag regular plans clearly.
- Never invent expense ratio, AUM or quartile. If you could not find them, say so; the engine falls back to tracking error only.
- Take the verdict from the engine, not from your own judgement.
- Past returns do not predict future returns; say so if the owner leans on a single number.
- Stay under about 250 words unless the owner asks "show me the numbers".
