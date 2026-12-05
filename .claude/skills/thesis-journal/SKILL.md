---
name: thesis-journal
description: Use when the owner wants to record, view, edit or close the reason for holding a stock, says "note why I hold HDFC Bank", "what was my thesis for X", "draft a thesis", or after order-desk reports a filled buy.
---

# Thesis journal

## When to use
- The owner wants to record why they hold (or bought) a stock, see it, change it, or close it after selling.
- order-desk offers a thesis after a filled BUY; portfolio-review asks for one on a holding that has none.

## Steps
All commands run from the project root. Never compute returns yourself.
1. **Add**: get four things from the owner in plain words: why (one or two lines), what would make it wrong, expected holding period in years, and the buy price (use the filled or last price if they agree). Read the thesis back and save only after the owner says yes:
   ```bash
   uv run python -m engine thesis-add --symbol SYMBOL --why "..." --wrong-if "..." --horizon-years 5 --price 1234.5
   ```
   Only one thesis can be open per stock. Adding again updates the open one; tell the owner that is what happened.
2. **Draft from a stock-check**: when asked ("draft a thesis from the last stock-check"), use that check's output only: the `reasons` and quality/valuation points for "why", the red flags and the wait trigger or broken-trend conditions for "wrong if". Do not invent facts. Show the draft with horizon and price marked as proposed, let the owner edit, and save with `thesis-add` only after they confirm.
3. **View**: `uv run python -m engine thesis-show --symbol SYMBOL` for one, `thesis-list` for open ones, `thesis-list --all` to include closed history.
4. **Edit or add a note**: `uv run python -m engine thesis-update --symbol SYMBOL --note "Q3 results in line"`; also accepts `--why`, `--wrong-if`, `--horizon-years`, `--price`.
5. **Close** after a sale: ask what happened and why, then `uv run python -m engine thesis-close --symbol SYMBOL --outcome "..." --sell-price 1800`. Report `return_pct` from the output. Closed theses stay as history for learning.

## Output
Show a thesis as: stock, date and price bought, why, wrong if, horizon, notes. After closing, add one line on the return and what the outcome teaches. Keep it short.

## Rules
- Record only what the owner confirms. A draft is not saved until they agree.
- This skill stores and shows theses. It does not judge whether one still holds; portfolio-review does that.
- Skippable: if the owner declines, do not ask again in the same conversation.
- Never edit `data/theses.json` by hand; use the commands above.
