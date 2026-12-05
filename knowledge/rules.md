# Investing rules and thresholds

All numbers the engine uses live in the single yaml block at the bottom. Code reads them with `engine.rules.get("dotted.key")`. Change a number here and every command follows. Sections below explain why each group exists. Background and citations are in `indian-long-term-investing-research.md` and `docs/design/2026-12-05-investing-skills-design.md`.

## Quality
Long-term compounders earn high returns on capital year after year without leaning on debt. The ROCE test asks for at least 15% in 7 of the last 10 years, the pattern popularised by Indian quality-investing screens (Marcellus "consistent compounders", Screener community filters). Debt/equity at or below 1.0, and cash conversion (operating cash flow / PAT) of at least 70%, catch profits that are not turning into cash. Promoter pledging above 10% of holding is treated as a governance risk. Banks, NBFCs and insurers use a separate rule set.

## Valuation
Valuation is the ratio of current PE to the stock's own 10-year median PE. Below 0.8 is cheap, below 1.2 fair, below 1.5 expensive, above that very expensive. These bands are the designer's call, not a published standard.

## Cyclicals
Earnings of commodity-linked sectors peak and trough, so a low PE at the peak is misleading. Stocks in the listed sectors get a cyclical warning.

## Red flags and results quality
A jump in promoter pledge of 10 percentage points or more is flagged. In quarterly results, other income above 25% of PBT, exceptional items above 10% of PBT, or an effective tax rate outside 15-35% means the headline profit is lower quality. Profit growth more than 20 points ahead of revenue growth for 2 quarters running, or finance cost growing more than 20 points faster than revenue, is also flagged. Growth of 10% or more is strong; a PAT drop of 10% or more is weak.

## Smart money
Insider buying by 3 or more people within 30 days counts as a cluster. Promoter buys weigh 3, institutions 2, individuals 1. Traction means a holding change of at least 0.05 (5 percent of the holding base as a fraction).

## Portfolio
Trim when one position exceeds 15% of the portfolio. Wait up to 6 weeks to cross the 1-year mark when that turns short-term gains into long-term gains.

## Planner
Budgets under Rs 25,000 use the small-budget path. Allocations split money between a core index/fund sleeve and direct stocks by risk profile, with caps on small-caps and on any single stock. The splits are the designer's call.

## Orders
Delivery (CNC) only, LIMIT orders within 0.5% of last price. Re-ask if price moves more than 1% after approval. Order lists above Rs 2,00,000 need a second confirmation. Approvals expire after 15 minutes.

## Funds
ETFs trading more than 0.5% away from NAV are flagged, and ETFs with daily traded value under Rs 1 crore are illiquid. A fund is good if it beat its benchmark in 60% or more of rolling periods and poor below 40%. Index funds with tracking error above 0.5 are flagged.

## Track record, profile, alerts
At least 10 closed calls before a hit rate is shown. The risk profile is refreshed every 6 months. Daily alert check runs at 16:15 IST (after market close).

## Tax (India, post July 2024)
LTCG 12.5% above an Rs 1,25,000 yearly exemption, STCG 20%, plus 4% cess. Long-term means more than 365 days for listed equity.

## Market mood
Stressed: Nifty below its 200-day average and (India VIX above 20 or more than 10% below the 52-week high). Opportunity: more than 10% below the high, Nifty PE under its 5-year average, and not stressed by VIX; this is checked before the drawdown-only Stressed case, otherwise Opportunity could never fire. Cautious: below the 50-day average or PE above 1.1 times its 5-year average. Otherwise Calm. PE inputs are optional; without them the PE parts are skipped.
Cautious when India VIX is above 20, Nifty is more than 10% below its high, or Nifty PE is more than 1.1 times its median.

```yaml
screener:
  stale_days: 30
quality:
  roce_min: 15
  roce_years_required: 7
  roce_years_window: 10
  debt_equity_max: 1.0
  cash_conversion_min: 0.70
  pledge_max_pct: 10
  cash_conversion_years: 5
  cash_conversion_min_years: 3
  bank_roa_min: 1.0
  nbfc_roa_min: 1.5
  bank_roa_years: 5
  gnpa_lookback_years: 3
valuation:
  cheap_below: 0.8
  fair_below: 1.2
  expensive_below: 1.5
  pe_history_years: 10
  pe_history_min: 3
  peg_years: 5
cyclical:
  late_cycle_margin_ratio: 1.2
  margin_years: 10
  pb_late_cycle_pct: 80
  # NSE-style sector names, matched case-insensitively for equality.
  sectors:
    - Metals & Mining
    - Cement
    - Sugar
    - Commodity Chemicals
    - Shipping
    - Oil Refining
    - Auto Ancillaries - Commodity
  # yfinance industry/sector strings that must match exactly (case-insensitive).
  industry_exact:
    - Chemicals
  # Word-prefix keywords matched case-insensitively against the yfinance industry, sector and the
  # Screener company name (e.g. "refin" matches "Oil & Gas Refining & Marketing").
  industry_keywords:
    - steel
    - iron
    - zinc
    - aluminium
    - aluminum
    - copper
    - metals
    - mining
    - coal
    - cement
    - building materials
    - sugar
    - chini
    - refin
    - oil & gas
    - chemicals - commodity
    - commodity chem
    - shipping
    - marine
    - paper
    - fertil
    - agricultural inputs
financial:
  # Matched against the yfinance industry. Insurers are checked first, then banks; anything else is an NBFC type.
  industry_keywords:
    - bank
    - credit
    - capital markets
    - insurance
    - financial
    - asset management
    - mortgage
  bank_keywords:
    - bank
  insurer_keywords:
    - insurance
red_flags:
  pledge_jump_pp: 10
results:
  other_income_pbt_max: 0.25
  exceptional_pbt_max: 0.10
  tax_rate_min: 0.15
  tax_rate_max: 0.35
  strong_growth_pct: 10
  weak_pat_drop_pct: -10
  margin_gap_pp: 20
smart_money:
  cluster_insiders: 3
  cluster_days: 30
  weights:
    promoter: 3
    institution: 2
    individual: 1
  traction_threshold_pct: 0.05
  illiquid_cap_cr: 500
portfolio:
  trim_position_pct: 15
  ltcg_wait_weeks: 6
  smallcap_below_cr: 20000
  trim_fraction_weakening: 0.5
planner:
  small_budget: 25000
  small_budget_max_stocks: 2
  max_stocks: 4
  tranches_when_not_calm: 3
  allocations:
    Conservative:
      core: 0.8
      stocks: 0.2
      smallcap_max: 0.0
      single_stock_max: 0.10
    Balanced:
      core: 0.6
      stocks: 0.4
      smallcap_max: 0.15
      single_stock_max: 0.15
    Growth:
      core: 0.4
      stocks: 0.6
      smallcap_max: 0.30
      single_stock_max: 0.20
orders:
  limit_band: 0.005
  reapprove_move: 0.01
  second_confirm_above: 200000
  approval_ttl_minutes: 15
  # Read-only broker tool names (regexes on the snake_case tool name). Any other tool of a broker MCP server is
  # treated as order-capable. Names containing a write verb anywhere never pass (WRITE_VERBS in the gate). On ANY server, a write verb plus an order noun is order-capable. Keep equal to READ_TOOL_PATTERNS in
  # engine/hooks/order_gate.py (a test checks). Add one-off tools under `read_tools` in data/brokers.json.
  read_tool_patterns:
    - '^get_'
    - '^list_'
    - '^fetch_'
    - '^search_'
    - '^view_'
    - '^quote$'
    - '^ltp$'
    - '^ohlc$'
    - '^historical_data$'
    - '^holdings$'
    - '^positions$'
    - '^margins$'
    - '^profile$'
    - '^instruments$'
    - '^search_instruments$'
    - '^login$'
    - '^session_status$'
funds:
  etf_premium_max: 0.005
  nav_stale_days: 30
  etf_min_traded_value_cr: 1
  rolling_good_pct: 60
  rolling_poor_pct: 40
  index_te_max: 0.5
track:
  min_calls: 10
  nifty_div_yield_pct: 1.3
profile:
  refresh_months: 6
  conservative_below_years: 5
  growth_from_years: 10
tax:
  ltcg_rate: 0.125
  stcg_rate: 0.20
  ltcg_exemption: 125000
  cess: 0.04
  ltcg_holding_days: 365
market:
  vix_stress: 20
  drawdown_pct: 10
  pe_premium_cautious: 1.1
  cache_minutes: 60
  deploy_advice:
    Calm: "deploy normally"
    Cautious: "deploy in 3-4 parts over 4-6 weeks"
    Opportunity: "deploy in 3-4 parts over 4-6 weeks"
    Stressed: "deploy in parts, favour index funds"
    Unknown: "market data unavailable: deploy in parts, favour index funds"
news:
  # Regexes, matched case-insensitively against title + summary. Edit freely.
  # Inside a pattern, (?-i:...) makes that part case-sensitive (used for rating grades).
  serious_patterns:
    - '\b(sebi|nse|bse|exchanges?)\b.{0,80}\b(orders?|penalt\w+|penalis\w+|penaliz\w+|bans?|banned|bars?|barred|debar\w*|fines?|fined|prohibit\w*)\b'
    - '\b(orders?|penalt\w+|bans?|ban on|debar\w*)\b.{0,40}\b(by|from) (sebi|nse|bse)\b'
    - '\b(bars?|barred)\b.{0,40}\bby (sebi|nse|bse)\b'
    - '\bpromoters?\b.{0,60}\b(debarred|banned|barred)\b'
    - '(?-i:\bED\b).{0,50}\b(raid\w*|search\w*|arrest\w*|attach\w*|probe\w*|case|summon\w*|money|laundering|fraud|chargesheet)\b'
    - '\b(raid\w*|search\w*|arrest\w*|attach\w*|probe|case)\b.{0,30}\b(?-i:ED)\b'
    - '\benforcement directorate\b.{0,50}\b(raid\w*|search\w*|arrest\w*|attach\w*|probe\w*|case|summon\w*|money|fraud|chargesheet)\b'
    - '\b(sfio|serious fraud investigation office)\b.{0,60}\b(probe\w*|investigat\w*|inquir\w*|ordered?|case|raid\w*|inspection)\b|\b(probe|investigation|inquiry)\b.{0,40}\b(sfio|serious fraud investigation office)\b'
    - '\bcbi\b.{0,60}\b(cases?|fir|raid\w*|probe\w*|investigat\w*|arrest\w*|charge\w*|search\w*)\b|\b(cases?|fir|raid\w*|probe|investigation|arrest\w*)\b.{0,40}\bcbi\b'
    - '\bmoney[- ]laundering\b'
    - '\baccounting irregularit\w*'
    - '\brating\b.{0,40}\b(suspend\w*|withdrawn|withdraws?)\b|\b(suspends?|suspended|withdrew|withdraws?)\b.{0,30}\brating\b'
    - '\b(downgrad\w*|cut|lowered|revised|slashed)\b.{0,80}?\b(to|at)\s+(?:\w+\s+)?(?-i:BB\+|BB-|BB|B\+|B-|B|CCC[+-]?|CC|C|D)(?![A-Za-z0-9+-])'
    - '\b(junk|non[- ]investment[- ]grade|below investment grade)\b'
    - '\b(defaults? on|defaulted on|loan default|payment default|bond default|debt default)\b'
    - '\bauditors?\b.{0,50}\b(resign\w*|quits?|steps? down)\b'
    - '\bresignation\b.{0,30}\bauditors?\b'
    - '\bforensic (audit|investigation|probe)\b'
    - '(?<!anti-)(?<!anti )\bfraud\w*'
    - '\b(fund|funds)\b.{0,15}\bdiver\w+|\bdiver\w+ (of|in) (the )?(company )?funds?\b|\bdivert\w*\b.{0,30}\bfunds?\b|\bsiphon\w*|\bforg(ed|ery|eries)\b'
  # A phrase here cancels a serious match only when it directly precedes it: within negation_window_words words,
  # same clause, and no comma/semicolon/colon/"but" between. Never add outcome words ("in favour of", "quashed"):
  # they hide upheld actions. Bias is toward false positives.
  # Clauses are split on ; . but while however although.
  negation_window_words: 3
  clause_split: '(?:;|\.(?=\s|$)|\bbut\b|\bwhile\b|\bhowever\b|\balthough\b)'
  not_serious_patterns:
    - '\bno (pledge|fraud|irregularit\w*|penalty|order)\b'
    - '\bpledge\w*\b.{0,30}\b(releas\w+|reduc\w+|revok\w+|fell|falls|declin\w+|lower)\b'
    - '\b(upgrad\w+|upgrades)\b.{0,30}\brating\b|\brating\b.{0,30}\bupgrad\w+'
  # Pledge increase: serious only when the stated rise exceeds red_flags.pledge_jump_pp.
  pledge_patterns:
    - '\bpledg\w*\b.{0,80}?\b(?:by|of|up|jump\w*(?: by)?)\s+(\d+(?:\.\d+)?)\s*(?:%|per ?cent|pp|percentage points?)'
  pledge_increase_words: '\b(increas\w+|rise|rises|rose|jump\w*|hike\w*|up|surge\w*|higher)\b'
  red_flag_patterns:
    - '\bdowngrad\w*'
    - '\bshow[- ]cause\b'
    - '\bsebi\b.{0,40}\b(probe|investigation|notice|inquiry)\b'
    - '\b(cfo|ceo|md|chairman|director)\b.{0,30}\bresign\w*'
    - '\b(insolvency|nclt)\b'
  positive_patterns:
    - '\b(bags?|wins?|won|secures?|secured|receives?|lands?|clinches)\b.{0,50}\b(orders?|contracts?)\b'
    - '\border (win|inflow|book)\b'
    - '\bupgrad\w+\b.{0,30}\brating\b|\brating\b.{0,30}\bupgrad\w+'
    - '\bbuy-?back\b'
    - '\b(capacity expansion|expands? capacity|expanding capacity|capacity addition)\b'
  results_patterns:
    - '\bfinancial results?\b'
    - '\b(quarterly|annual|half[- ]yearly) results?\b'
    - '\bq[1-4]\b.{0,12}\bresults?\b'
    - '\bresults? for (the )?(quarter|year|half)\b'
alerts:
  time: "16:15"
universe:
  stale_days: 200
```
