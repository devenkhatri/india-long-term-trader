---
name: investor-profile
description: Use when the owner says "update my profile", "set up my profile" or asks about their risk level or risk band, or when another investing skill finds no saved profile or one older than 6 months.
---

# Investor profile

## When to use
- The owner says "update my profile" or asks what their risk level is.
- Another investing skill (stock-check, budget-planner, portfolio-review) finds no saved profile, or one older than 6 months. Run this first, then return to the original request.

## Steps
1. From the project root, check for a saved profile:
   ```bash
   uv run python -m engine profile-show
   ```
   If `data.profile` is present and the owner only asked about their level, skip to step 5 and report it. If it is null, or the owner wants an update, continue.
2. Ask the six questions one at a time, in plain English. Wait for each answer before asking the next. Offer simple choices and accept free text.
   1. Goal: "What is this money for? (retirement, a house, children's education, general wealth, other)" -> `goal` (short text).
   2. Horizon: "How many years before you will need this money?" -> `horizon_years` (number).
   3. Emergency fund: "Do you already have 6 months of expenses set aside separately? (yes/no)" -> `emergency_fund` (true/false).
   4. Fall reaction: "If your investments fell 30%, would you (a) sell to stop the loss, (b) hold and wait, or (c) buy more?" -> `fall_30_reaction`: a = "sell", b = "hold", c = "buy_more".
   5. Tax slab: "Which income tax slab are you in? (0, 5, 10, 15, 20 or 30 percent)" -> `tax_slab_pct` (number).
   6. Exclusions: "Any sectors or stocks you never want to buy? (or none)" -> `exclusions` (list of strings, empty if none).
3. Write the answers to `data/tmp/profile-answers.json` (create `data/tmp/` if missing), with exactly these keys: `goal`, `horizon_years`, `emergency_fund`, `fall_30_reaction`, `tax_slab_pct`, `exclusions`.
4. Save, from the project root:
   ```bash
   uv run python -m engine profile-save --json data/tmp/profile-answers.json
   ```
   If `ok` is false, tell the owner which answer was invalid, re-ask only that question, and save again.
5. Read `data.profile.band` and `data.limits` from the output.

## Output
One line: the band and what it means in practice, using `limits.smallcap_max` and `limits.single_stock_max` as percentages. Example: "You are a Balanced investor: at most 15% in small-caps and at most 15% in any single stock." If the small-cap max is 0, say "no small-caps".

Then a short confirmation: profile saved today, and it will be refreshed in 6 months. No disclaimer is needed, since a profile is not a recommendation.

## Rules
- Ask one question at a time. Never ask all six together.
- Do not guess answers. If an answer is unclear, ask again.
- Never compute the band yourself. Use the band the engine returns.
- Use the limits from the engine output, not numbers from memory.
- Keep it short and plain. No jargon without a one-line explanation.
