# Design: Indian Long-Term Investing Skills for Claude Code
*Date: 5 December 2026 | Status: Draft for approval | Based on: `indian-long-term-investing-research.md`*

## 1. Intent

A set of Claude Code skills that let one person (the owner) research, plan and execute long-term investments in Indian stocks and mutual funds by asking plain-language questions in their own terminal, such as:

- "I have ₹10,000 to invest, which shares are safe to pick up?"
- "Is it a good time to put ₹20,000 into TCS?"
- "Review my holdings. Anything I should sell?"
- "How is the market today?"

The skills do all data fetching, fundamental checks, technical analysis and news scanning internally. The owner sees a clear verdict, a short plain-English reason, and (where relevant) an exact order plan they can approve, revise or reject.

**Why:** the research showed that most retail losses in India come from avoidable mistakes: chasing tips, ignoring governance, overpaying, trading F&O, and selling in panic. The skills encode the research's discipline so every decision passes through the same checklist.

## 2. Goals

1. Give clear, decisive answers: a verdict, not a lecture.
2. Cover both stocks and mutual funds.
3. Use the owner's broker through MCP when connected, for live prices, holdings and order placement.
4. Fall back to free public data when no broker is connected, so every skill still works.
5. Place real buy/sell orders only after explicit owner approval, every time.
6. Check NSE corporate announcements and Indian news headlines for every stock analysed.
7. Make tax impact visible before any sell.

## 3. Non-goals

- Serving anyone other than the owner. No multi-user accounts, clients or fees.
- Intraday trading, F&O, options, short selling, margin or leverage.
- SME-platform IPOs or SME stocks as recommendations.
- Fully automated trading. Nothing executes without approval.
- Price targets or return guarantees.

## 4. Anti-goals (failure even if it "works")

- Placing an order the owner didn't explicitly approve in the current conversation.
- Recommending a stock with an active serious red flag (SEBI order, default rating, auditor resignation) because its chart looks good.
- Hiding uncertainty. If data is missing or stale, the answer says so.
- Encouraging frequent churning. Sell suggestions must show tax cost and need a business or risk reason, not just a price dip.
- Jargon-heavy output the owner can't act on.

## 5. Constraints

- **Runtime:** Claude Code on the owner's Mac (darwin, zsh). Skills live in this project folder; the owner runs `claude` from here.
- **Regulatory:** personal use only. Every recommendation output ends with one line: "Personal research tool, not SEBI-registered advice."
- **Broker realities (researched Dec 2026):**

| Broker | MCP endpoint | Read data | Place equity orders | Notes |
|---|---|---|---|---|
| Zerodha | `https://mcp.kite.trade/mcp` (hosted) | Yes, incl. MF holdings | **No** on hosted | Self-hosting `zerodha/kite-mcp-server` with own Kite Connect API key enables `place_order`; SEBI API rules may require a whitelisted static IP |
| Groww | `https://mcp.groww.in/mcp` | Yes | Yes | Sell orders need DDPI authorisation |
| Dhan | `https://mcp.dhan.co/mcp` | Yes | Yes, with per-order confirmation | Live quotes may be paid |
| Upstox | `https://mcp.upstox.com/mcp` | Yes | **No** (read-only) | Re-auth daily |
| Angel One | none official | Community servers only | — | Not supported in v1 |

- **Mutual fund orders:** not available via Kite Connect; likely limited elsewhere. When the connected broker can't place a fund order, the skill gives exact manual steps instead.
- **Third-party multi-broker MCPs** (TurtleStack, etc.) are out of scope for v1: they require handing broker credentials to unvetted code.

## 6. Architecture

```
india-long-term-trader/
├── .claude/skills/
│   ├── broker-onboard/SKILL.md
│   ├── investor-profile/SKILL.md
│   ├── market-pulse/SKILL.md
│   ├── news-check/SKILL.md
│   ├── results-analyst/SKILL.md
│   ├── smart-money/SKILL.md
│   ├── stock-check/SKILL.md
│   ├── fund-check/SKILL.md
│   ├── budget-planner/SKILL.md
│   ├── portfolio-review/SKILL.md
│   ├── order-desk/SKILL.md
│   ├── track-record/SKILL.md
│   ├── thesis-journal/SKILL.md
│   ├── watchlist/SKILL.md
│   ├── concall-analyst/SKILL.md
│   ├── events-calendar/SKILL.md
│   └── morning-brief/SKILL.md
├── engine/                 # shared Python, called by skills via Bash
│   ├── data_sources.py     # broker-or-fallback data access
│   ├── fundamentals.py     # ROCE, debt, cash conversion, PE history
│   ├── technicals.py       # DMA, RSI, drawdown, relative strength
│   ├── news.py             # NSE announcements + headline fetch
│   ├── results.py          # NSE XBRL fetch, parse, QoQ/YoY compare
│   ├── smart_money.py      # PIT insider trades, bulk/block deals, holder changes
│   ├── funds.py            # MF NAV, rolling returns, expense ratio
│   ├── scoring.py          # verdict rules
│   ├── planner.py          # budget -> quantities
│   ├── tax.py              # LTCG/STCG, holding-period math
│   ├── peers.py            # peer selection and comparison table
│   ├── verdicts.py         # verdict logging and performance scoring
│   ├── alerts.py           # watchlist trigger checks, macOS notifications
│   └── events.py           # corporate actions and results calendar
├── scheduler/              # launchd plists for daily alert check and morning brief
├── data/                   # owner-specific, git-ignored
│   ├── profile.json
│   ├── brokers.json
│   ├── orders.jsonl        # append-only log of every order event
│   ├── settings.json       # order mode (paper/live), order caps, schedule times
│   ├── verdicts.jsonl      # every verdict issued, with price and date
│   ├── theses.json         # why each holding was bought, plus review notes
│   ├── watchlist.json      # stocks/funds with triggers
│   ├── briefs/             # saved morning briefs
│   └── xbrl/               # cached NSE result files
├── knowledge/
│   ├── rules.md            # thresholds + research citations, single source of truth
│   └── big-investors.md    # editable watchlist of investors and their entity names
└── indian-long-term-investing-research.md
```

**Division of labour:** Python computes numbers deterministically and returns JSON. Claude reads the JSON, applies judgment on news and context, and writes the plain-language answer. Thresholds live in `knowledge/rules.md` and `scoring.py` so they can be tuned in one place.

**Data source priority:**
1. Connected broker MCP (prices, OHLC history, holdings, MF holdings).
2. Yahoo Finance via `yfinance` (`.NS` tickers) for prices/history and basic financials.
3. Screener.in public company pages for 10-year ROCE, cash flow, debt, promoter holding and pledge.
4. NSE website JSON endpoints for corporate announcements, shareholding and index PE.
5. AMFI NAV file and public fund pages for mutual funds.
6. WebSearch for headlines and anything else.

Every output states which sources were used and the data date.

## 7. The Skills

### 7.1 broker-onboard
- Asks which broker. Explains in plain words what that broker's MCP can and can't do (table above).
- Runs `claude mcp add` with the right endpoint, walks the owner through login/OAuth, then calls a read tool (profile or holdings) to verify.
- For Zerodha order placement: offers an optional guided self-host path (own Kite Connect key, local server), clearly flagged as more setup.
- Writes `data/brokers.json`: broker name, MCP server name, capabilities (`read`, `place_equity_order`, `place_mf_order`), date verified.
- Can list, re-test or remove connected brokers.
- **Owner's accounts (confirmed):** Zerodha, Groww, Dhan and Upstox. All four are supported in v1.
- **Zerodha (owner decision):** onboarding includes a guided setup of the self-hosted `zerodha/kite-mcp-server` with the owner's Kite Connect API key, so approved orders can be placed. Steps: create a Kite Connect app, install and run the server locally, register it in Claude Code, handle the daily login, and check static-IP requirements. The hosted read-only endpoint stays available as a fallback.
- **Multiple brokers:** `brokers.json` stores a default data broker and marks which brokers can place orders. When holdings span brokers, portfolio-review merges them and labels each holding with its broker.

### 7.2 investor-profile
- Called automatically by other skills when `profile.json` is missing or older than 6 months.
- Captures in 5-6 plain questions: goal, time horizon, emergency fund in place (yes/no), reaction to a 30% fall, tax slab, sectors/stocks to exclude.
- Derives a risk band: Conservative / Balanced / Growth, which sets max small-cap share, max single-stock share and equity-vs-fund mix.
- Owner can say "update my profile" anytime.

### 7.3 market-pulse
- Nifty 50 level, trend vs 50/200-day averages, distance from 52-week high.
- Nifty PE vs its 5-year average; Smallcap 250 PE.
- Latest FII/DII flow direction, USD/INR, Brent crude, India VIX.
- Output: one-line mood (**Calm / Cautious / Stressed / Opportunity**), 3-4 bullets on why, and what it means for buying today (e.g. "deploy in parts over 4-6 weeks").
- Used as context by stock-check, budget-planner and portfolio-review.

### 7.4 news-check (shared)
- **NSE corporate announcements, last 90 days:** results, board meetings, credit ratings, acquisitions/deals, pledge changes, auditor changes, SEBI/exchange orders, insider trades.
- **Indian headlines, last 30 days:** Economic Times, Moneycontrol, Business Standard, Mint, CNBC-TV18 via WebSearch.
- Classifies each item as **Red flag / Positive / Neutral**, with date and link.
- **Serious red flags** (auto-override to Avoid/Exit): SEBI or exchange enforcement order against company or promoters; credit rating cut to D or below investment grade; auditor resignation; forensic audit announced; promoter pledge jump >10 percentage points in a quarter; fund-diversion or fraud allegation from a credible outlet.

### 7.5 results-analyst (shared, also callable directly)
Acts as an equity analyst reading the company's own quarterly filing. Called inside stock-check and portfolio-review, and directly by the owner ("What changed in Infosys results?").

**Source (XBRL straight from NSE, researched Dec 2026):**
- **Filing list:** `https://www.nseindia.com/api/integrated-filing-results` (Integrated Filing, April 2025 onwards; fields include `qe_Date`, `consolidated`, `broadcast_Date`, `xbrl`, `type_Sub` Original/Revision). Older quarters come from `https://www.nseindia.com/api/corporates-financial-results` (`index=equities`, `symbol`, `period=Quarterly`).
- **Files:** `https://nsearchives.nseindia.com/corporate/xbrl/<file>.xml`.
- **Parsing:** use a maintained parser such as `jugaad-xbrl` (covers Ind AS, NBFC, Banking and insurance formats) or `nse-xbrl`; builder picks after testing on real filings. Raw XML fallback for missing fields.
- Needs a browser-like session with cookies, same as news-check. Downloaded XML is cached under `data/xbrl/` and treated as untrusted data.
- Prefers **consolidated** results; falls back to standalone and says so. Uses the latest **Revision** if one exists.

**What it compares:** latest quarter vs same quarter last year (YoY) and vs previous quarter (QoQ). Pulls 8 quarters where available to show the trend.

**Metrics:**
- **Non-financial companies:** revenue from operations, total expenses, EBITDA and EBITDA margin, depreciation, finance cost, other income, exceptional items, profit before tax, tax rate, net profit, EPS.
- **Banks and NBFCs:** interest earned, interest expended, net interest income, provisions and contingencies, operating profit, net profit, gross and net NPA % where filed, capital adequacy where filed.

**Quality-of-earnings checks (flagged in output):**
- Other income above 25% of profit before tax.
- Exceptional or one-off items above 10% of profit before tax.
- Tax rate outside 15-35% without explanation.
- Profit growth far ahead of revenue growth for 2+ quarters (margin story to verify).
- Finance cost rising faster than revenue (debt pressure).
- Results filed late, revised filings, or an auditor's modified opinion or emphasis of matter in the filing.
- Banks: rising GNPA or provisions growing faster than loans.

**Output (plain English, under ~200 words):**
1. One-line verdict: **Strong / Steady / Mixed / Weak** quarter.
2. "What changed" in 3-5 bullets, e.g. "Revenue up 12% YoY but margin fell 2 points because raw material costs rose."
3. Small table: key metrics with YoY and QoQ change.
4. Quality flags, if any.
5. Filing date, period, consolidated or standalone, link to the XBRL and PDF.

**How it feeds other skills:**
- **stock-check:** a Weak quarter with quality flags downgrades Buy now to Buy in parts or Wait. A modified audit opinion counts as a serious red flag.
- **portfolio-review:** runs for any holding with results filed since the last review and lists what changed.
- **news-check:** when a "Financial Results" announcement appears, hands off to results-analyst instead of summarising the PDF.

### 7.6 smart-money (shared, also callable directly)
Tracks who is buying and selling. Called inside stock-check and portfolio-review, and directly by the owner in two modes:
- **Stock mode:** "Who is buying or selling Tata Motors?"
- **Market mode:** "Which stocks are insiders and big investors buying this month?" Returns ranked lists of stocks gaining and losing traction.

**Sources (NSE website JSON, same browser-like session as news-check):**
- **Insider trades under SEBI PIT rules:** NSE endpoint `corporates-pit-gg` (rows under `data`; the older `corporates-pit` returns empty). Covers promoters, promoter group, directors and key managerial staff: buys, sells, pledges, revocations.
- **Bulk deals:** single-client trades above 0.5% of a company's shares in a day.
- **Block deals:** large trades done in the exchange's block-deal window.
- **Quarterly shareholding pattern:** holders above 1%, to catch big investors who build positions without triggering bulk deals.
- Exact NSE endpoints for bulk/block deals and shareholding are left to the builder to confirm.

**Big-investor watchlist** in `knowledge/big-investors.md`, editable by the owner. Seed list: Ashish Kacholia, Vijay Kedia, Mukul Agrawal, Radhakishan Damani, Dolly Khanna, Sunil Singhania / Abakkus, Porinju Veliyath, plus any mutual fund, insurer or foreign fund name. Matching handles name variants and family or company entities (exact entity names to be verified from NSE deal data during build), recorded in the same file.

**Signals computed for a stock over 30, 90 and 365 days:**
- **Promoter/insider net buying or selling** in rupees and % of company, counting open-market trades only (not ESOP allotments, gifts or inter-se transfers between promoters).
- **Cluster buying:** 3 or more different insiders buying within 30 days (strong positive).
- **Promoter selling while pledges rise** (strong negative).
- **Big-investor and fund activity:** net bulk/block deal buying or selling by watchlist names and institutions.
- **Holding changes** from the last two shareholding patterns.

**Traction score per stock:** **Rising / Neutral / Fading**, based on the net direction and size of the signals above, weighted so that promoter open-market buying counts most, institutional buying next, and individual big-investor bulk deals least.

**Guardrails (from the research):**
- Smart-money activity is supporting evidence, never the reason to buy. It cannot turn Avoid into Buy.
- Big-investor buying in SME or very small, illiquid stocks gets a warning. Bulk-deal activity was the cover used in the 2026 pump-and-dump cases.
- Bulk and block deals only show large single-day trades, so the absence of deals doesn't mean the absence of interest. The output says so.
- Big investors also sell without a bulk deal, so a past purchase shown here may already have been sold.

**Output:** traction label, 3-5 plain bullets ("Promoter bought ₹42 crore in the open market in November"), a small table of the largest trades with dates, and data dates.

**How it feeds other skills:**
- **stock-check:** shown as a "Who's buying" section. Promoter cluster buying can upgrade Wait to Buy in parts when business and valuation already pass. Promoter selling with rising pledges counts as a serious red flag.
- **portfolio-review:** flags holdings where promoters or funds have turned net sellers.
- **budget-planner:** uses traction as a tie-breaker between equally good candidates.

### 7.7 stock-check
Input: a stock name and optionally an amount. Six internal checks:

1. **Business quality:** ROCE ≥15% in at least 7 of last 10 years; debt/equity <1 (banks/NBFCs use ROA, GNPA instead); 5-year cumulative operating cash flow ≥70% of net profit; promoter pledge <10%; no qualified audit opinion.
2. **Valuation:** current PE vs own 5- and 10-year median; PEG using 3-year EPS growth. Bands: Cheap / Fair / Expensive / Very expensive.
3. **Technicals (timing only):** price vs 50- and 200-day averages, 200-DMA slope, RSI(14), % from 52-week high/low, 6-month return vs Nifty, volume trend.
4. **Latest results:** from results-analyst (verdict, what changed, quality flags).
5. **Who's buying:** from smart-money (traction label and key trades).
6. **News:** from news-check, plus market-pulse context.

**Cyclical stocks (rule):** sectors listed as cyclical in `knowledge/rules.md` (metals, cement, sugar, commodity chemicals, auto ancillaries tied to commodity cycles, shipping, oil refining and similar) skip the PE-based valuation bands. They use price-to-book vs its 10-year range, margin vs its 10-year average (peak margins mean late in the cycle), and the sector's commodity price trend. Output states "cyclical stock: valued on cycle position, not PE". Very low PE with peak margins is read as a warning, not as cheap.

**Peer comparison:** picks the 3-4 closest listed peers (same industry classification, nearest market cap; owner can override). Shows a small table of ROCE, 3-year revenue and profit growth, debt/equity, PE (or P/B for banks and cyclicals) and 1-year return. The verdict notes when a peer looks clearly better on quality and price.

**Verdict logic:**
- Serious red flag or failed business quality → **Avoid**.
- Good business, Very expensive → **Wait** (state the PE or price level that would make it Fair).
- Good business, Fair/Cheap, healthy trend → **Buy now**.
- Good business, Fair/Cheap, weak trend or Stressed market → **Buy in parts** (e.g. 3 tranches over 6 weeks).
- Good business, Expensive → **Buy in parts** if trend healthy, else **Wait**.

Output: verdict in bold, 3-5 plain bullets, key numbers in a small table, news highlights, data date, disclaimer. If an amount was given, shows quantity at current price and offers to hand off to order-desk.
- Every verdict is logged to `data/verdicts.jsonl` for track-record. A Wait verdict offers to add the stock to the watchlist with its trigger.

### 7.8 fund-check
- Category, expense ratio (direct plan), AUM, 3/5/10-year returns vs benchmark, 3-year rolling-return consistency, tracking error for index funds, top holdings concentration.
- Verdict: **Good core fund / Good satellite fund / Better alternatives exist / Avoid**, with the alternative named.
- Always recommends direct plans; flags regular plans.
- **ETF checks:** average daily traded value, bid-ask spread, and the gap between market price and indicative NAV (iNAV). Flags an ETF as a poor buy when it trades above 0.5% premium to NAV or has thin volume, and suggests the equivalent index fund instead. Budget-planner uses this before recommending any ETF.

### 7.9 budget-planner
Input: an amount, optionally a horizon or preference. Asks whether it is a **one-time lump sum** or a **monthly SIP** (owner decision: support both).
- **Lump sum:** plan as below; in a Cautious or Stressed market, suggest splitting into 3-4 tranches.
- **Monthly SIP:** recommend a fund SIP split (core index fund plus optional satellite fund) and, if desired, a monthly stock-accumulation list with quantities per month. Fund SIPs are set up through manual steps in the broker app unless the broker MCP supports them.
- Loads profile; checks emergency fund question; warns if horizon <5 years (suggests not using equity).
- Allocation by risk band, e.g. Balanced: 60% index fund/ETF core, 40% in 2-4 quality large/mid caps.
- **Small-budget rule:** below ₹25,000, prefer index fund/ETF plus at most 1-2 stocks, so no position is too small to matter.
- Candidate stocks come from a quality screen across Nifty 100 / Nifty Midcap 150 using stock-check's business-quality and valuation rules, filtered by profile exclusions and current holdings (avoid over-concentration).
- Converts to exact share quantities at live prices, shows leftover cash, and labels each line with its stock-check verdict.
- Offers: approve → order-desk; revise → re-plan with the owner's change; reject → stop.

### 7.10 portfolio-review
- Reads holdings (equity + MF) via broker MCP. Without a broker, asks the owner to paste holdings or a CSV export.
- Runs results-analyst for each holding with results filed since the last review.
- Runs smart-money for each holding; flags promoters or funds turning net sellers.
- Checks each holding against its recorded thesis from thesis-journal and states whether the thesis still holds, is weakening, or is broken. A broken thesis supports Trim or Exit; a price fall with an intact thesis supports Hold or Watch.
- Per holding: **price health** (below 200-DMA, 200-DMA slope, drawdown from high, 6-month relative strength vs Nifty) and **business health** (business-quality recheck + news-check).
- Calls: **Hold** (both healthy), **Watch** (price weak, business fine; states what would change the call), **Trim** (position >15% of portfolio, or both scores deteriorating), **Exit** (serious red flag or business quality failed).
- Every Trim/Exit shows: holding period, gain/loss, tax due under STCG/LTCG, and a note if waiting ≤6 weeks turns STCG into LTCG.
- Portfolio-level: concentration by stock and sector, small-cap share vs profile limit, unused LTCG exemption for the financial year (tax-harvesting suggestion).

### 7.11 order-desk (shared approval and execution)
- Receives an order list from stock-check, budget-planner or portfolio-review.
- Re-fetches live prices, then shows a final table: stock, BUY/SELL, quantity, order type (LIMIT, default within 0.5% of last price), product = CNC/delivery, approximate value, total.
- Requires the owner to type an explicit confirmation (e.g. "yes, place these"). Anything else is treated as revise or cancel.
- Asks which broker account to use when more than one can place orders, defaulting to the broker that holds the stock for sells.
- Places orders through the broker MCP one by one, reports each result, logs every event to `data/orders.jsonl` (proposal, approval text, broker response).
- If the broker can't place orders (or it's a fund order), outputs exact manual steps for the broker app instead.

**Paper and live modes:** `data/settings.json` holds `order_mode`, which is **paper by default**. In paper mode the full flow runs (approval table, confirmation, logging) but nothing is sent to the broker; simulated fills use the live price at approval time and are tagged `paper` in `orders.jsonl`. The owner switches to live by saying so explicitly; the skill confirms the switch and shows the mode on every order table.

**After a buy:** prompts the owner for a one-line thesis and hands it to thesis-journal (skippable).

**Hard safety rules (in the skill and enforced by checks before each MCP call):**
- No approval → no order. Approval is valid only for the exact list shown, only in the current conversation.
- Any change in quantity, price (>1% move) or list after approval → re-ask.
- Only CNC/delivery. Never MIS/intraday, F&O, margin, or market orders unless the owner explicitly asks for a market order.
- Never initiates a sell unprompted; sells come only from portfolio-review or an explicit owner request.
- Per-session cap: refuse a single order list above a configurable limit (default ₹2,00,000) without a second confirmation.

### 7.12 track-record
- Reads `data/verdicts.jsonl` (stock-check, fund-check, portfolio-review calls, with price and date) and `orders.jsonl`.
- Reports, for each verdict type, the average return at 1, 3, 6 and 12 months versus the Nifty 50 TRI over the same period, and the hit rate.
- Also reports paper-trade and live-trade performance separately.
- Plain output: "Buy now calls beat the Nifty by 3.1 points over 6 months across 14 calls. Wait calls: the stocks fell a further 4% on average, so waiting helped."
- Flags thresholds that look miscalibrated (e.g. Avoid calls that went on to outperform) for the owner to review. It never changes rules on its own.
- Warns when there are too few calls (under 10 of a type) to draw conclusions.

### 7.13 thesis-journal
- Records for each holding: why it was bought (one or two lines), what would make it wrong, expected holding period, date and price.
- Captured from order-desk after a buy, or by the owner anytime ("note why I hold HDFC Bank").
- For holdings bought outside the skills, portfolio-review asks once for a thesis or offers to draft one from the stock-check result.
- The owner can view, edit or close a thesis; closed theses (after selling) are kept with the outcome for learning.

### 7.14 watchlist
- Stores stocks and funds with triggers: price at or below a level, PE at or below a level, price back above the 200-day average, results filed, insider buying detected.
- Wait verdicts add themselves (with the owner's consent) with the trigger that stock-check stated.
- **Daily check:** a macOS launchd job runs `engine/alerts.py` once each trading day after market close. It uses deterministic checks only (no Claude call), and sends a macOS notification and writes `data/alerts.jsonl` when a trigger fires.
- When the owner next opens Claude, "what fired?" runs a fresh stock-check on each triggered stock, because a hit trigger alone is not a buy signal.
- Owner commands: add, remove, list, change trigger, pause alerts.

### 7.15 concall-analyst
- Reads the latest earnings-call transcript. Source: transcripts filed by the company as NSE corporate announcements (PDF), else the company's investor-relations page via WebSearch. Audio-only calls are skipped with a note.
- Extracts: revenue, margin and capex guidance and whether it was raised, kept or cut; demand outlook; key risks management mentioned; answers to the hardest analyst questions; any change in tone versus the previous call.
- Flags evasive or inconsistent answers and guidance cut without explanation.
- Output: verdict **Confident / Steady / Cautious / Concerning**, 4-6 plain bullets, quotes kept short with page references.
- Called by stock-check (after results-analyst) and portfolio-review when a new transcript exists; also callable directly.
- Transcript PDFs are downloaded into `data/transcripts/` and treated as untrusted content.

### 7.16 events-calendar
- For holdings and watchlist stocks: upcoming board meetings and results dates, dividend record and ex-dates, bonus, split, rights and buyback dates, AGMs.
- Source: NSE corporate actions and board meeting endpoints (builder to confirm exact endpoints), with announcements as backup.
- Notes tax and action points: buybacks are taxed as capital gains from 1 April 2026; ex-date price drops after dividends or bonus are not losses.
- Output: a dated list for the next 30 days (owner can ask for 90).
- Feeds morning-brief and portfolio-review.

### 7.17 morning-brief
- Combines in under ~300 words: market-pulse mood; overnight global cues (US markets, crude, USD/INR); news-check red flags and positives for holdings; insider and bulk/block deals in holdings and watchlist; watchlist alerts fired; events in the next 7 days.
- Runs on demand ("morning brief"). Optional schedule: a launchd job runs Claude Code headless (`claude -p`) at a time set in `settings.json` (default 8:30 IST on trading days), saves to `data/briefs/YYYY-MM-DD.md` and sends a notification. The scheduled run is read-only and can never place orders.

## 8. Output style (all skills)
- Lead with the verdict or answer in one line.
- Plain English, no unexplained jargon; numbers in small tables.
- Under ~250 words unless the owner asks for detail ("show me the numbers" expands the full analysis).
- Always states data sources and data date.
- Ends with the disclaimer line.

## 9. Decisions made by the designer (owner to check)
1. Skills live in this project folder, not user-wide.
2. Python engine with `yfinance`, `pandas`, `requests`, `httpx`; a local virtualenv.
3. Verdict labels and all numeric thresholds in sections 7.4-7.17 are my defaults, adjustable in `knowledge/rules.md`.
4. Limit orders by default; ₹2 lakh per-list cap.
5. Angel One and third-party multi-broker MCPs are out of v1. Zerodha, Groww, Dhan and Upstox are in.
6. SME stocks are never recommended, only analysed if the owner asks about one by name, with a strong warning.
7. Profile refresh every 6 months.
8. Order desk starts in **paper mode**; switching to live needs an explicit request.
9. Daily alerts and the morning brief run locally through macOS launchd, not a cloud service. Scheduled jobs are read-only.
10. ETF premium threshold 0.5%; cyclical sector list and peer rules live in `knowledge/rules.md`.

## 10. Left to the builder
- Exact NSE endpoint handling (session, cookies, headers) and Screener.in parsing.
- Caching strategy (e.g. fundamentals cached daily, prices not cached).
- Exact wording of each SKILL.md and its trigger description.
- Test approach: unit tests for `engine/` maths (indicators, tax, quantity math) with fixed sample data; manual end-to-end runs for skills.

## 11. Open questions for the owner
None outstanding. Calls made by the designer are listed in section 9.
