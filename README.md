# India Long-Term Trader

A personal research assistant for long-term investing in Indian stocks and mutual funds. It is a set of Claude Code skills backed by a tested Python engine. You ask plain-English questions in your terminal. It does the checking in the background and gives a clear verdict. It can also place orders with your broker, but only after you approve the exact order list by typing it yourself.

> **Personal research tool, not SEBI-registered advice.** It is built for one person's own use. Nothing here is a recommendation to buy or sell, a guarantee of returns, or a substitute for a registered adviser. You make every decision and carry every risk. Read the [fine print](#fine-print) before relying on it with real money.

---

## Contents
1. [What it does and does not do](#what-it-does-and-does-not-do)
2. [Quick start](#quick-start)
3. [How it works](#how-it-works)
4. [The 17 skills](#the-17-skills)
5. [Everyday workflows](#everyday-workflows)
6. [Data you provide](#data-you-provide)
7. [How verdicts are decided](#how-verdicts-are-decided)
8. [Orders and safety](#orders-and-safety)
9. [Scheduled jobs](#scheduled-jobs)
10. [Folder map](#folder-map)
11. [Special notes](#special-notes)
12. [Fine print](#fine-print)
13. [Troubleshooting](#troubleshooting)
14. [Development](#development)

---

## What it does and does not do

**It does**
- Answer "I have ₹X, where should I invest?" with named funds and stocks, exact quantities and prices.
- Answer "Is it a good time to buy TCS?" with one of four verdicts: **Buy now**, **Buy in parts**, **Wait** or **Avoid**, with plain reasons.
- Check a business's quality, valuation, price trend, latest results, news, who is buying, and how it compares with rivals.
- Review your holdings across brokers and call each one **Hold**, **Watch**, **Trim** or **Exit**, with the tax cost shown before any sale.
- Check mutual funds and ETFs, track its own past calls, watch prices for you, and send a daily brief.
- Place delivery (CNC) limit orders through a connected broker, always after your typed approval.

**It does not**
- Trade intraday, futures, options, on margin, or with stop-loss orders. Those are blocked on purpose.
- Recommend SME-platform stocks. It will analyse one if you name it, with a strong warning, and never rates it a buy.
- Act on its own. Nothing is bought or sold without your typed approval, and it starts in **paper mode** where nothing reaches a broker at all.
- Predict prices or give targets.
- Serve other people. It is designed for you alone.

---

## Quick start

**Requirements**
- A Mac or Linux terminal. The scheduled jobs use macOS `launchd` and notifications.
- [Claude Code](https://claude.com/claude-code), signed in.
- [uv](https://docs.astral.sh/uv/). It installs Python 3.12 or 3.13 for you.

**Set up**
```bash
cd india-long-term-trader
uv sync                 # installs the engine's dependencies
uv run pytest -q        # optional: should report all tests passing
claude                  # start Claude Code in this folder
```

**Ask your first question** (type it in Claude Code)
- `I have 10,000 rupees, which shares are safe to pick up?`
- `Is it a good time to invest 20,000 in TCS?`
- `How is the market today?`

On first use it asks about six questions (goal, how long the money can stay invested, emergency fund, how you would react to a 30% fall, tax slab, exclusions) and saves your answers as your **risk profile**. It asks again after 6 months.

**Add company data (recommended).** For a full stock check it needs a Screener.in export for the company. When one is missing it tells you exactly which file to export. See [Data you provide](#data-you-provide).

---

## How it works

Two layers do different jobs.

| Layer | Job | Why |
|---|---|---|
| **Python engine** (`engine/`) | All numbers: indicators, scores, tax, quantities, order checks. Prints JSON. | Maths must be repeatable and testable. |
| **Claude skills** (`.claude/skills/`) | Read your request, fetch web and broker data, call the engine, judge news and context, write the answer in plain English. | Judgement and language. |

A typical stock check:
1. Find the exact stock from the name you typed (and ask if it is ambiguous).
2. Load the company's Screener export (10 years of financials, 10 quarters of results).
3. Fetch the price history, then compute the trend.
4. Search the web for recent news, regulatory actions, pledged shares and the auditor's opinion.
5. Check who is buying: promoter and director trades, bulk and block deals, shareholding changes.
6. Compare with 3 to 4 rivals if you have their exports.
7. Combine everything into one verdict with reasons, a confidence level, and a list of what could not be checked.
8. Log the verdict so the track record can later score it.

**Where the data comes from**

| Data | Source |
|---|---|
| Stock list, SME flag | Zerodha's public instrument list |
| Prices, VIX, USD/INR, crude | Your broker's connection if available, otherwise Yahoo Finance |
| 10-year financials, quarterly results | Excel files you export from your own Screener.in account |
| Mutual fund prices and history | AMFI's public NAV file and mfapi.in |
| News, regulatory orders, insider and bulk deals, earnings calls, dates | Web search of financial media and company websites |
| Nifty and Midcap members | `knowledge/universe.md`, built from public lists |

NSE's website blocks automated access, so no NSE feed is used. Anything that would normally come from NSE comes from web search and is labelled **partial coverage**.

---

## The 17 skills

You do not call skills by name. Describe what you want and Claude picks the right one. The "Try saying" column is a starting point.

### Research
| Skill | Try saying | What it does |
|---|---|---|
| **stock-check** | "Should I buy Infosys?" "Check HDFC Bank with 20,000" | The main skill. Four-way verdict from quality, valuation, trend, results, news, smart money and peers. |
| **results-analyst** | "What changed in TCS results?" | Compares the latest quarter with last year and last quarter. Flags weak earnings quality. |
| **concall-analyst** | "What did management say on the call?" | Summarises an earnings-call transcript: guidance, outlook, risks, evasive answers, tone change. Optional. |
| **news-check** | "Any red flags on Yes Bank?" | Collects news and regulatory actions and sorts them into red flags, positives and neutral. |
| **smart-money** | "Are promoters selling X?" "What are big investors buying?" | Insider trades, bulk and block deals, and shareholding changes. Gives a Rising, Neutral or Fading label. |
| **fund-check** | "Is this index fund good?" | Checks a mutual fund or ETF on cost, size, consistency and tracking. |
| **market-pulse** | "How is the market today?" | Mood (Calm, Cautious, Stressed or Opportunity) and how quickly to invest. |

### Planning
| Skill | Try saying | What it does |
|---|---|---|
| **investor-profile** | "Update my profile" | Saves your goal, horizon, risk comfort and exclusions. Other skills read it. |
| **budget-planner** | "I have 50,000" "5,000 every month" | Turns an amount, one-time or monthly, into named instruments with exact quantities. |
| **watchlist** | "Alert me when TCS falls below 2,400" | Stores price, valuation and trend triggers. A daily job checks them. |
| **events-calendar** | "What's coming up for my stocks?" | Results dates, dividends, bonus, splits, buybacks. |
| **morning-brief** | "Morning brief" | Read-only daily summary of mood, news, deals, alerts and events. |

### Holdings and execution
| Skill | Try saying | What it does |
|---|---|---|
| **broker-onboard** | "Connect my broker" | Walks you through connecting Zerodha, Groww, Dhan or Upstox. |
| **portfolio-review** | "Review my holdings, anything to sell?" | Hold, Watch, Trim or Exit for each holding, with tax impact and tax-harvesting ideas. |
| **thesis-journal** | "Note why I hold HDFC Bank" | Records why you bought each holding and what would make you wrong. |
| **track-record** | "How have your calls done?" | Scores past verdicts against the Nifty. |
| **order-desk** | "Place these orders" | Shows the exact order list, waits for your typed approval, then places or simulates it. |

---

## Everyday workflows

### Invest a sum
1. Say how much and whether it is one-time or monthly.
2. It loads your profile and checks the market mood.
3. It screens the Nifty 100 and Midcap 150, runs stock checks on the best few, and checks a core index fund.
4. You see a table: each instrument by exact name, quantity or amount, price, verdict and reason, plus leftover cash.
5. **Approve**, **revise** ("no banks", "fewer stocks") or **reject**. Approving hands stock lines to the order desk. Fund purchases are done by you in your broker app, and it gives the steps.

**Short horizon.** If the money is needed within 5 years, you get two named plans. Plan A (recommended) is a debt or liquid fund. Plan B shows exact stocks, labelled higher risk. Plan B orders are only placed if you tell it in your own words that you understand the risk.

### Check one stock
Ask "Is it a good time to buy `<stock>`?" Add an amount to get a share quantity. A **Wait** verdict states what price or valuation would change it, and offers to add it to your watchlist.

### Review what you own
1. Connect a broker once (`connect my broker`), or give it a CSV of holdings.
2. Ask "Review my holdings."
3. Weak price alone never causes a sell call. Calls come from a combination of price health, business health, results, news, smart money and your thesis. For any Trim or Exit it shows your holding period, gain or loss, and the tax due. It tells you when waiting a few weeks would turn a short-term gain into a long-term one.
4. Sells are placed only through the order desk with your approval.

### Stay informed
- "Watch TCS, alert me below 2,400" sets an alert.
- "What fired?" re-checks any alert that triggered. A trigger alone is not a buy signal.
- "Morning brief" gives the daily summary on demand.

---

## Data you provide

### Screener exports (needed for full stock checks)
1. Log in to Screener.in and open the company page.
2. Click **Export to Excel**.
3. Save the file in `data/screener/`. Either the default file name (for example `HDFC Bank.xlsx`) or `SYMBOL.xlsx` works.

Files older than 30 days are flagged as stale. Without an export, a stock check uses price trend and news only, is capped at **Wait**, and tells you which file to export. Your Screener account may not allow exporting screens, so the planner shortlists with free data first and asks for exports only for the 2 to 4 finalists.

### Broker connection (optional)
Brokers connect as MCP servers. The broker-onboard skill gives you the exact command to run yourself. It never changes your Claude Code setup on its own.

| Broker | Read holdings and prices | Place equity orders |
|---|---|---|
| Zerodha | Yes (hosted Kite) | Only if you self-host the Kite server. See `docs/zerodha-self-host.md`. |
| Groww | Yes | Yes. Sell orders need DDPI authorisation. |
| Dhan | Yes | Yes |
| Upstox | Yes | No. It is read-only, so you get steps to place the order yourself. |

Mutual fund orders are not placed through brokers here. For funds you get exact steps for your broker app.

---

## How verdicts are decided

All thresholds live in one file, `knowledge/rules.md`. Change a number there and every skill follows it.

### Stock verdicts
A stock first has to be a **good business**, then reasonably priced, then the trend decides timing.

1. **Business quality.** Return on capital (ROCE) at least 15% in 7 of the last 10 years, debt-to-equity under 1, cash flow at least 70% of profit over 5 years, pledged promoter shares under 10%. Banks and NBFCs use return on assets and bad-loan trends instead. Insurers are not supported and cap at Wait.
2. **Valuation.** Today's PE against the stock's own 10-year median: Cheap below 0.8 times, Fair up to 1.2, Expensive up to 1.5, Very expensive above. Cyclical sectors (metals, cement, sugar, refining and similar) are valued on price-to-book and margin cycle instead, because a low PE at peak profit is a warning, not a bargain.
3. **Trend (timing only).** 50- and 200-day averages, RSI, distance from the 52-week high, relative strength against the Nifty, volume.
4. **Latest results.** A weak quarter with quality flags downgrades the verdict a step. An auditor's qualified opinion means Avoid.
5. **News.** A serious red flag overrides everything: a SEBI order, a credit rating cut to default, an auditor resignation, a forensic audit, fraud or fund diversion, a big jump in pledged shares.
6. **Smart money.** Supporting evidence only. Three or more insiders buying within 30 days can lift a Wait caused by trend or mood to Buy in parts. Promoters selling while pledges rise means Avoid. It can never turn an Avoid into a buy.

| Verdict | Meaning |
|---|---|
| **Buy now** | Good business, fair or cheap, healthy trend, market not stressed. |
| **Buy in parts** | Good business at a fair or cheap price, but the trend or market is shaky. Spread the buying over several weeks. |
| **Wait** | Good business but expensive, or data is missing. States what would change the call. |
| **Avoid** | Failed quality check, or a serious red flag. |

Every verdict carries a **confidence** (high, medium or low) and a **missing** list, such as "news not checked" or "pledge not verified". If news was not checked, the verdict is capped at **Wait** and no order handoff is offered.

### Portfolio calls
- **Hold:** price and business both healthy.
- **Watch:** price weak but business fine. States what would change the call. Also used when business data is missing.
- **Trim:** one position is over 15% of the portfolio, or price and business are both weakening.
- **Exit:** a serious red flag, failed quality, or a broken thesis.

### Fund verdicts
**Good core fund** (index fund with tiny tracking error and low cost), **Good satellite fund** (active fund that beat its benchmark in at least 60% of 3-year windows), **Better alternatives exist**, **Avoid**, or **Insufficient data**. An ETF trading more than 0.5% above its underlying value, or thinly traded, is flagged and an index fund is suggested instead. Regular plans are always steered to the direct plan.

### Market mood
**Calm**, **Cautious**, **Stressed** or **Opportunity**, from the Nifty against its 50- and 200-day averages, India VIX, drawdown from the high, and valuation when supplied. It sets how fast to deploy money: normally when Calm, in 3 to 4 parts otherwise.

### Tax (FY 2026-27 rules, as researched)
Equity gains held more than 12 months are taxed at 12.5% above ₹1.25 lakh a year. Shorter holdings at 20%. Buybacks are taxed as capital gains from 1 April 2026. Dividends are taxed at your slab. Delivery STT is 0.1%. The portfolio review shows these per holding and suggests using your unused ₹1.25 lakh exemption, never by selling at a short-term gain.

---

## Orders and safety

**Everything starts in paper mode.** Orders are simulated and logged. Nothing reaches a broker.

**How an order happens**
1. A skill hands over a list of lines (side, symbol, quantity, price).
2. The order desk shows a table under a `MODE: PAPER` or `MODE: LIVE (real money)` banner: stock, buy or sell, quantity, LIMIT price (within 0.5% of last price), CNC delivery, value and total.
3. You type, as your **whole message**, exactly: `yes, place these`. Nothing else counts. Anything added ("yes, place these but change TCS to 3") is rejected. Above ₹2,00,000 you also type `yes, confirm` as a separate message.
4. Prices are re-checked. If any moved more than 1%, it asks again.
5. Paper mode simulates the fill. Live mode places each order through the broker. Each approval works for one order only.

**The rules that cannot be switched off**
- Delivery only. LIMIT orders only (a market order needs your explicit request plus approval). No intraday, F&O, margin, stop-loss, cover or bracket orders.
- Claude never types or simulates your approval. It is read from your own message by a hook.
- An approval is tied to the exact list, the current session and the current mode. Switching between paper and live cancels every open approval.
- A broker error uses up the approval. A retry needs a fresh one.
- No sell is ever started by the system. Sells come only from your request or the portfolio review.
- Every proposal, approval and fill is logged in `data/orders.jsonl`.

**Safety layers**: a hook that captures your typed message, a gate that blocks any broker order tool without a matching approval (and treats unknown broker tools as orders by default), a write guard that protects the approval, settings and broker files, and the engine's own rules. See `docs/going-live.md` for what each does and where it can fail.

**Going live is your own decision.** Follow `docs/going-live.md`. You switch by typing `yes, switch to live` as your whole message, and you place the first live order yourself with one share of a liquid large cap. To go back, say "switch to paper".

---

## Scheduled jobs

Two optional background jobs run on your Mac. Neither is installed for you.

| Job | When | What it does |
|---|---|---|
| Alerts | 4:15 pm IST, Monday to Friday | Checks your watchlist triggers and sends a notification. |
| Morning brief | 8:30 am IST, Monday to Friday | Writes `data/briefs/<date>.md` and notifies you. |

```bash
sh scheduler/install.sh --dry-run     # preview, installs nothing
sh scheduler/install.sh               # install the alerts job
sh scheduler/install.sh --brief       # install the brief (also reinstalls alerts)
sh scheduler/install.sh --uninstall   # remove both
```

The brief runs Claude headless with a tight allow-list: read-only engine commands, web search and web fetch. It has no order tools, no broker tools and no file editing, so it cannot place orders.

---

## Folder map

```
.claude/skills/      the 17 skills (SKILL.md each)
.claude/settings.json  the safety hooks (hooks only, no permissions)
engine/              Python engine and the order-safety hooks
knowledge/
  rules.md           every threshold, in one yaml block
  universe.md        Nifty 100 and Midcap 150 members (dated)
  market-holidays.md trading holidays
  big-investors.md   editable watchlist of investors to track
scheduler/           install script and job templates
docs/                going-live guide, Zerodha self-host guide, design, rulings, final review
data/                YOUR local state (git-ignored)
  screener/          your Screener exports
  profile.json, brokers.json, settings.json, orders.jsonl, verdicts.jsonl,
  theses.json, watchlist.json, alerts.jsonl, briefs/, transcripts/, cache/, tmp/
tests/               automated tests
indian-long-term-investing-research.md   the research the rules are built on
```

---

## Special notes

- **Paper mode is the default.** Run it that way for a few weeks. `track-record` and `data/orders.jsonl` show how the calls behaved before real money is involved.
- **Verdicts are a screen, not a prediction.** They apply the research in `indian-long-term-investing-research.md`: buy quality, respect valuation, avoid governance problems, hold over 12 months, and keep to index funds as the core. Realistic long-run expectation is about 10 to 12% a year, with deep falls on the way.
- **Banks and financials are judged differently** from other companies. Return on assets and bad loans replace return on capital and cash flow.
- **Missing data lowers confidence, it does not pass silently.** Read the "missing" list on every answer.
- **Pledged shares and the auditor's opinion** are not in Screener exports. The skill searches the web for them. If it cannot find them, they show as "not verified", and a failed check still blocks a stock while a missing one only lowers confidence.
- **Small amounts.** Under ₹25,000 the planner uses a core fund plus at most 2 stocks, so no position is too small to matter.
- **Cyclicals** (steel, zinc, cement, sugar, refining) are valued on the cycle. Do not read their low PE as cheap.
- **Direct plans only** for funds. Regular plans carry commission.
- **Short horizons.** For money needed within 5 years, the first recommendation is always a debt or liquid fund.
- **The universe list** (`knowledge/universe.md`) goes stale after the March and September index rebalances. The planner warns when it is more than 200 days old.
- **Tuning.** You can change thresholds in `knowledge/rules.md` and the investors tracked in `knowledge/big-investors.md`. The track-record skill reports when a rule looks miscalibrated but never edits rules on its own.
- **Your approval phrases** are exact: `yes, place these`, `yes, confirm`, `yes, switch to live`. Extra words invalidate them.

---

## Fine print

**Not advice, not a service**
- This is a personal tool for the owner's own use. It is not SEBI-registered investment advice or research. Do not share its output as recommendations to others. Giving stock tips to others, especially for a fee, requires SEBI registration.
- The author and the tool carry no liability for losses. Equity can fall 30 to 50% or more and take years to recover (the Nifty fell about 51% in 2008, small caps about 73%).
- Past returns and back-tested rules do not guarantee future results.

**Data limits**
- **Yahoo Finance data is unofficial.** Prices can be delayed, adjusted or occasionally wrong. Free ROE, PE and debt figures used for the first-pass screen are one-year and rough, and favour expensive high-ROE names. Only stocks with a Screener export get the full check, and the output labels the rest low confidence.
- **No NSE feed.** News, regulatory orders, insider trades, bulk and block deals, earnings calls and event dates come from web search. Coverage is partial and may miss items. A missing deal or filing does not mean none happened. Check the exchange websites for anything that matters.
- **Screener exports** are for your own use. Check Screener's terms of use. Return on capital is recomputed from the export's year-end figures, so it can differ slightly from Screener's own displayed number.
- **Fund details** such as expense ratio, size and exit load come from web pages that sometimes disagree. Check the fund's factsheet.
- **The index fund check uses a proxy benchmark** (another index fund's NAV), not the index itself, so tracking error includes both funds' costs.
- **Tax rules** were taken from secondary sources and the 2026-27 Budget coverage. Rules change. Confirm with a chartered accountant, especially for large gains.
- **Holiday list.** 2026 NSE holidays are verified. 2027 is empty until NSE publishes it, so the alert job does not skip 2027 weekday holidays.
- **Broker holdings formats** for Groww, Dhan and Upstox are assumed from typical shapes and are not yet tested with real logins. Zerodha's format follows Kite's documentation. Dhan uses numeric security IDs that are not yet mapped, so Dhan orders are blocked until they are.
- **Earnings-call quarters** are labelled by calendar quarter, which can differ from the fiscal quarter companies use ("Q2 FY27"). PDF reading has not been tested on a real transcript.
- **Insurers** are not scored. They need different measures and are capped at Wait.

**Behaviour limits**
- **Keyword matching in news** can misfire in both directions. A serious pattern can fire on a favourable story, and an unusual wording can be missed. Each item shows which rule matched. Claude may raise a severity it spots, never lower it.
- **The track record** needs at least 10 calls of a type to say anything. Early results are noise. It compares against the Nifty price plus an approximate dividend yield, not a true total-return index.
- **The write guard is a pattern-matching speed bump**, not a sandbox. It can block harmless commands that merely mention protected file names, and a determined or tricked session could get around it. Optional Claude Code deny rules in `docs/going-live.md` add protection, and adding them is your decision.
- **Unusual read-only broker tools** (for example `get_settings`) can be blocked because any tool name containing a write word is treated as an order. List them under `read_tools` in the broker registry to allow them.
- **Prompt injection.** Web pages and documents it reads are treated as untrusted data, never as instructions. Do not paste content from untrusted sources and tell it to act on it.
- **Review status.** Phases were independently code-reviewed by a stronger model. The last round of order-safety fixes was verified by tests but not re-reviewed, to save time. Treat live mode with caution until you have tried it with a single share.

**Your responsibilities**
- Keep your broker's own limits and alerts switched on.
- Make sure your `data/` folder is never shared or committed. It holds your holdings, profile and order history.
- Register nominees on every demat account and mutual fund folio (mandatory from 1 September 2026) and keep a will consistent with them.

---

## Troubleshooting

| Problem | What to do |
|---|---|
| "needs export" or answers capped at Wait | Export the named company from Screener.in into `data/screener/`. |
| "news not checked" | Ask again, or run the news check first. Stock verdicts cap at Wait without it. |
| A fund search finds nothing | Use the full fund house and scheme name, and include "direct growth". Closed schemes are hidden. |
| Ambiguous stock name | It lists candidates. Reply with the symbol. |
| A command is blocked by the write guard | The guard protects approval and broker files. Use the engine commands, not shell edits. It can false-positive on commands that only mention those names. |
| A broker tool is blocked | Check `broker-list`. Add genuine read-only tools to `read_tools` in the registry. |
| Approval rejected | Send exactly `yes, place these` as the whole message, in the same session, within 15 minutes. |
| Mood shows "Unknown" | Market data failed to load. It then acts like Cautious. Try again later. |
| Alerts do not fire | Check the job is installed (`sh scheduler/install.sh --dry-run` previews it) and that it is a trading day. |

---

## Development

```bash
uv run pytest -q                     # all offline tests
uv run pytest -m live -q             # tests that use the network
uv run python -m engine <command>    # run any engine command directly
```

Every engine command prints one JSON object: `{ok, data, sources, warnings}`. Commands include `stock-check`, `plan`, `plan-candidates`, `fund-check`, `etf-check`, `results`, `news-classify`, `smart-money`, `market-pulse`, `portfolio-review`, `holdings-import`, `track-record`, `events`, `watch-add`, `alerts-run`, and the order commands `order-propose`, `order-approve`, `order-mode`.

Further reading
- `docs/design/2026-12-05-investing-skills-design.md`: the design.
- `docs/superpowers/plans/`: the build plan, including the official-data-channels amendment.
- `docs/build-rulings.md`: every judgement call made during the build and what each costs if wrong.
- `docs/final-review.md`: the final code review.
- `docs/going-live.md` and `docs/zerodha-self-host.md`: going live and Zerodha setup.
- `indian-long-term-investing-research.md`: the research behind the rules, with sources.
