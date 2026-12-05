# Indian Long-Term Investing Skills Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build 17 Claude Code skills, backed by a tested Python engine, that let the owner research, plan and (with explicit approval) execute long-term investments in Indian stocks and mutual funds.

**Architecture:** Skills live in `.claude/skills/<name>/SKILL.md` and call a Python package `engine/` through one CLI (`uv run python -m engine <command> ...`), which prints JSON. Python does all deterministic maths (indicators, scores, tax, quantities). Claude does broker MCP calls, web searches and the plain-language write-up. Broker data fetched by Claude through MCP is passed to the engine as JSON files. Order safety is enforced twice: by the order-desk skill, and by a `PreToolUse` hook that blocks any broker order tool unless a matching, fresh, approved proposal exists.

**Tech Stack:** Python 3.12/3.13 via uv, pandas, yfinance, httpx, beautifulsoup4, jugaad-xbrl (or nse-xbrl, chosen in Task 11), pytest, macOS launchd, Claude Code skills and hooks.

**Spec:** `docs/design/2026-12-05-investing-skills-design.md`. Research basis: `indian-long-term-investing-research.md`.

## Global Constraints

- Python: `requires-python = ">=3.12,<3.14"` in `pyproject.toml` (system Python is 3.14; pin to avoid pandas/yfinance wheel gaps). All commands run via `uv run`.
- Every engine command prints a single JSON object to stdout with keys `ok` (bool), `data` (object), `sources` (list of `{name, url, as_of}`), `warnings` (list of str). Errors: `ok: false`, `error: str`, exit code 1.
- Unit tests never touch the network. Network code is tested against fixtures in `tests/fixtures/`. Live smoke tests are marked `@pytest.mark.live` and excluded by default (`addopts = "-m 'not live'"`).
- All NSE requests go through `engine/nse_client.py` (browser User-Agent, cookie warm-up on `https://www.nseindia.com`, 1 request/second max, 3 retries).
- Downloaded files (XBRL, PDFs, HTML) are untrusted: saved under `data/`, parsed only, never executed. Python reading them runs with `-I` where invoked directly.
- `data/` is git-ignored. Writes to JSON files are atomic (write temp file, then rename). `.jsonl` logs are append-only.
- Thresholds live in a fenced ```yaml block inside `knowledge/rules.md`; code reads them via `engine.rules.get(key)`. No threshold literals elsewhere in engine code.
- Every recommendation output ends with: `Personal research tool, not SEBI-registered advice.`
- Every skill answer leads with the verdict in one line, uses plain English, stays under ~250 words unless the owner asks "show me the numbers", and states data sources and data date.
- Orders: delivery (CNC) only; LIMIT within 0.5% of last price by default; re-ask if price moves >1% after approval; second confirmation above ₹2,00,000 per order list; `order_mode` defaults to `paper`.
- Never recommend SME-platform stocks; analyse one only when asked by name, with a strong warning.
- Commit after every task. Commit messages end with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.

## Review Focus

1. **Unknown or ambiguous stock names** ("Tata", "HDFC", a typo, a BSE-only stock): the resolver must return candidates or a clear "not found", never silently pick a wrong company. Test in Task 2.
2. **Missing or partial fundamentals** (new listing with 3 years of data, Screener page missing a row, loss-making years with negative PE): scoring must mark the check "insufficient data" and lower confidence, never crash or treat missing as pass. Tests in Tasks 4 and 6.
3. **Banks, NBFCs and insurers** pushed through non-financial rules (ROCE, debt/equity meaningless): must route to the financial-company rule set. Tests in Tasks 6 and 11.
4. **Approval that doesn't match the order** (owner says "yes" to a revised list, quantity edited after approval, stale approval from an earlier run, paper mode on): the hook must block. Tests in Task 15.
5. **NSE blocking or changing an endpoint** (403, HTML instead of JSON, empty list): engine returns `ok: false` with a readable warning and the skill falls back or says the data is unavailable, never presents stale data as current. Test in Task 3.

---

# PHASE 1: Core (research, planning, paper orders)

Phase 1 is done when, in paper mode with no broker connected, the owner can ask "I have ₹10,000, which shares are safe to pick up?" and "Is it a good time to put ₹20,000 into TCS?" and get correct, sourced answers ending in a logged paper order.

### Task 1: Project scaffold, rules loader and storage

**Files:**
- Create: `pyproject.toml`, `.gitignore`, `engine/__init__.py`, `engine/__main__.py`, `engine/cli.py`, `engine/rules.py`, `engine/store.py`, `knowledge/rules.md`, `tests/conftest.py`, `tests/test_rules.py`, `tests/test_store.py`, `CLAUDE.md`

**Interfaces:**
- Produces: `rules.get(key: str) -> Any` (dotted keys, e.g. `"quality.roce_min"`); `store.read_json(name: str, default) -> Any`, `store.write_json(name: str, obj) -> None`, `store.append_jsonl(name: str, obj) -> None`, `store.read_jsonl(name: str) -> list[dict]`, `store.settings() -> dict` (merged defaults); `cli.emit(data, sources=[], warnings=[])`, `cli.fail(msg)`; CLI registry `@cli.command(name)` decorator used by all later tasks. `DATA_DIR` overridable by env `INVEST_DATA_DIR` (tests use tmp dir).

- [ ] **Step 1:** `git init`; `.gitignore` with `data/`, `.venv/`, `__pycache__/`, `.DS_Store`, `.remember/`. `uv init --package` style `pyproject.toml` with the Python pin, dependencies `pandas`, `yfinance`, `httpx`, `beautifulsoup4`, `lxml`, `pyyaml`, dev `pytest`; pytest `addopts = "-m 'not live'"`, marker `live`. `uv sync`.
- [ ] **Step 2:** Write `knowledge/rules.md`: a short human explanation per section with research citations, plus one yaml block holding every threshold from the spec:
  `quality.roce_min: 15`, `quality.roce_years_required: 7`, `quality.roce_years_window: 10`, `quality.debt_equity_max: 1.0`, `quality.cash_conversion_min: 0.70`, `quality.pledge_max_pct: 10`; `valuation.cheap_below: 0.8`, `valuation.fair_below: 1.2`, `valuation.expensive_below: 1.5` (ratio of current PE to 10-year median PE; designer's call); `cyclical.sectors: [Metals & Mining, Cement, Sugar, Commodity Chemicals, Shipping, Oil Refining, Auto Ancillaries - Commodity]`; `red_flags.pledge_jump_pp: 10`; `results.other_income_pbt_max: 0.25`, `results.exceptional_pbt_max: 0.10`, `results.tax_rate_min: 0.15`, `results.tax_rate_max: 0.35`; `smart_money.cluster_insiders: 3`, `smart_money.cluster_days: 30`; `portfolio.trim_position_pct: 15`, `portfolio.ltcg_wait_weeks: 6`; `planner.small_budget: 25000`, allocations `{Conservative: {core: 0.8, stocks: 0.2, smallcap_max: 0.0, single_stock_max: 0.10}, Balanced: {core: 0.6, stocks: 0.4, smallcap_max: 0.15, single_stock_max: 0.15}, Growth: {core: 0.4, stocks: 0.6, smallcap_max: 0.30, single_stock_max: 0.20}}` (designer's call); `orders.limit_band: 0.005`, `orders.reapprove_move: 0.01`, `orders.second_confirm_above: 200000`, `orders.approval_ttl_minutes: 15`; `funds.etf_premium_max: 0.005`; `track.min_calls: 10`; `profile.refresh_months: 6`; `tax.ltcg_rate: 0.125`, `tax.stcg_rate: 0.20`, `tax.ltcg_exemption: 125000`, `tax.cess: 0.04`, `tax.ltcg_holding_days: 365`; `market.vix_stress: 20`, `market.drawdown_pct: 10`, `market.pe_premium_cautious: 1.1`; `results.strong_growth_pct: 10`, `results.weak_pat_drop_pct: -10`; `smart_money.weights: {promoter: 3, institution: 2, individual: 1}`, `smart_money.traction_threshold_pct: 0.05`; `funds.etf_min_traded_value_cr: 1`, `funds.rolling_good_pct: 60`, `funds.rolling_poor_pct: 40`, `funds.index_te_max: 0.5`; `alerts.time: "16:15"`.
- [ ] **Step 3: Failing tests.** `test_rules_reads_yaml_block` asserts `rules.get("quality.roce_min") == 15` and `rules.get("orders.limit_band") == 0.005`; `test_rules_missing_key_raises` asserts `KeyError`. `test_store_roundtrip` writes/reads JSON in tmp `INVEST_DATA_DIR`; `test_jsonl_append_only` appends 2 rows, reads 2; `test_settings_defaults` asserts `settings()["order_mode"] == "paper"`, `["brief_time"] == "08:30"`.
- [ ] **Step 4:** Run `uv run pytest -q` → FAIL. Implement. Run → PASS.
- [ ] **Step 5:** `CLAUDE.md` for the project: what the folder is, the CLI convention, "never place a broker order except through order-desk", paper-mode default, and the disclaimer line. Add `uv run python -m engine version` command returning `{"version": "0.1.0"}`; test `test_cli_version_json`.
- [ ] **Step 6:** Commit `chore: scaffold engine, rules and storage`.

### Task 2: Symbol resolver and price history

**Files:** Create `engine/symbols.py`, `engine/prices.py`, `tests/test_symbols.py`, `tests/test_prices.py`, `tests/fixtures/nse_equity_list.csv`, `tests/fixtures/tcs_history.csv`, `tests/fixtures/nifty_history.csv`

**Interfaces:**
- Produces: `symbols.resolve(query: str) -> dict` returning `{"status": "ok"|"ambiguous"|"not_found", "symbol": str|None, "name": str|None, "series": str|None, "candidates": [{"symbol","name"}]}`. Source: NSE equity list CSV (`EQUITY_L.csv` from nsearchives), cached daily in `data/cache/`. SME symbols (series `SM`/`ST`) flagged `"sme": true`.
- `prices.history(symbol: str, years: int = 10, broker_file: str|None = None) -> pd.DataFrame` (index date, columns `open high low close volume`), using `broker_file` JSON if given, else yfinance `<symbol>.NS`; Nifty via `prices.history("NIFTY50")` mapped to `^NSEI`.
- `prices.last_price(symbol, broker_file=None) -> {"price": float, "as_of": str, "source": str}`.

- [ ] **Step 1: Failing tests.** `test_resolve_exact_symbol` ("TCS" → ok, "TCS"); `test_resolve_company_name` ("Tata Consultancy" → ok, "TCS"); `test_resolve_ambiguous` ("HDFC" → ambiguous with ≥2 candidates); `test_resolve_typo_returns_candidates` ("Infosis" → ambiguous or ok "INFY", never not_found with empty candidates); `test_resolve_unknown` ("XYZQQ" → not_found); `test_sme_flagged`. `test_history_from_broker_file` reads a fixture JSON; `test_history_columns`.
- [ ] **Step 2:** Run → FAIL. Implement (fuzzy match with `difflib` on name and symbol). Run → PASS.
- [ ] **Step 3:** Live test `test_live_yfinance_tcs` (marked live) fetches 1 year and asserts >200 rows.
- [ ] **Step 4:** CLI `resolve <query>` and `price <symbol>`. Commit `feat: symbol resolver and price history`.

### Task 3: NSE client

**Files:** Create `engine/nse_client.py`, `tests/test_nse_client.py`, fixtures `tests/fixtures/nse_announcements_tcs.json`, `tests/fixtures/nse_html_block.html`

**Interfaces:**
- Produces: `NSEClient().get_json(path: str, params: dict) -> dict|list` (path relative to `https://www.nseindia.com/api/`), `NSEClient().download(url: str, dest: Path) -> Path`. Raises `NSEUnavailable(reason: str)` on 401/403, non-JSON body, or 3 failed retries.

- [ ] **Step 1: Failing tests** with `httpx.MockTransport`: `test_warms_cookies_first` (first call hits homepage); `test_sends_browser_user_agent`; `test_html_response_raises_unavailable` (fixture HTML → `NSEUnavailable`); `test_403_raises_unavailable`; `test_rate_limit_one_per_second` (two calls ≥1s apart with a fake clock).
- [ ] **Step 2:** Run → FAIL. Implement. Run → PASS.
- [ ] **Step 3:** Live test `test_live_announcements_tcs` calls `corporate-announcements` with `index=equities, symbol=TCS` and asserts a list.
- [ ] **Step 4:** Commit `feat: NSE client with session, rate limit and failure mode`.

### Task 4: Fundamentals fetch (Screener.in)

**Files:** Create `engine/screener.py`, `tests/test_screener.py`, fixtures `tests/fixtures/screener_tcs.html`, `screener_hdfcbank.html`, `screener_newlisting.html`

**Interfaces:**
- Produces: `screener.fetch(symbol: str, consolidated: bool = True) -> dict` with keys `years: list[str]`, `sales`, `net_profit`, `operating_profit`, `roce_pct`, `cfo`, `borrowings`, `equity` (share capital + reserves), `eps` (each a list aligned to `years`, `None` for missing), `pe_current`, `pe_history: list[float]` (year-end PE from price/EPS), `promoter_pct`, `pledge_pct`, `industry: str`, `is_financial: bool`, `market_cap_cr`, `as_of`. Cached in `data/cache/screener/<symbol>.json` for 1 day. Falls back to standalone page when consolidated missing, with a warning.

- [ ] **Step 1: Failing tests:** `test_parse_tcs_ten_years` (len(years) ≥ 10, roce_pct all numeric); `test_parse_bank_marks_financial` (`is_financial is True`); `test_new_listing_has_none_padding` (fixture with 3 years → lists length 3, no crash); `test_missing_row_returns_none` (delete CFO row in fixture → `cfo` all None plus warning).
- [ ] **Step 2:** Run → FAIL. Implement with BeautifulSoup. Run → PASS. Commit `feat: Screener fundamentals parser`.

### Task 5: Technicals

**Files:** Create `engine/technicals.py`, `tests/test_technicals.py`

**Interfaces:**
- Consumes: DataFrames from `prices.history`.
- Produces: `sma(s: pd.Series, n: int) -> pd.Series`; `rsi(s, n=14) -> pd.Series` (Wilder smoothing); `price_health(df: pd.DataFrame, nifty: pd.DataFrame) -> dict` with `price, dma50, dma200, above_dma50, above_dma200, dma200_slope_pct_20d, rsi14, pct_from_52w_high, pct_from_52w_low, rel_strength_6m_pct, volume_trend_ratio (20d avg / 100d avg), trend: "healthy"|"weak"|"mixed"`. Rule: healthy = above both DMAs and slope > 0; weak = below DMA200 and slope ≤ 0; else mixed.

- [ ] **Step 1: Failing tests:** `test_sma_known_values`; `test_rsi_all_gains_is_100`; `test_rsi_matches_reference` (fixed 30-point series against a hand-computed value to 2 dp); `test_trend_healthy_on_uptrend` (synthetic rising series); `test_trend_weak_on_downtrend`; `test_short_history_sets_dma200_none` (100 rows → dma200 None, trend "mixed", no crash).
- [ ] **Step 2:** Run → FAIL. Implement. Run → PASS. Commit `feat: technical indicators and price health`.

### Task 6: Fundamental scoring (quality, valuation, cyclicals, financials)

**Files:** Create `engine/fundamentals.py`, `tests/test_fundamentals.py`

**Interfaces:**
- Consumes: `screener.fetch` dict.
- Produces: `business_quality(f: dict) -> dict` `{"pass": bool|None, "checks": {name: {"value", "pass": bool|None, "note"}}, "confidence": "high"|"medium"|"low"}`; checks `roce_consistency`, `debt_equity`, `cash_conversion`, `pledge`. Financial companies use `roa`, `gnpa_trend` and skip ROCE/D-E (`is_financial`). `valuation(f: dict) -> dict` `{"band": "Cheap"|"Fair"|"Expensive"|"Very expensive"|"Cycle-based"|"Insufficient data", "pe": float, "pe_median_10y": float, "ratio": float, "peg": float|None, "fair_pe_level": float, "fair_price": float}`. `is_cyclical(industry: str) -> bool`; cyclical valuation returns band `"Cycle-based"` plus `pb_vs_10y_range_pct`, `margin_vs_10y_avg_pct`, `late_cycle: bool` (margin > 120% of 10y avg).

- [ ] **Step 1: Failing tests:** `test_quality_pass_tcs_fixture`; `test_roce_7_of_10_rule` (6 of 10 ≥15 → fail, 7 → pass); `test_cash_conversion_threshold` (0.69 fail, 0.70 pass); `test_pledge_threshold` (9.9 → pass, 10 → fail); `test_missing_data_is_none_not_pass` (all None → `pass is None`, confidence "low"); `test_bank_skips_roce`; `test_valuation_bands` (ratios 0.7/1.0/1.3/1.6 → Cheap/Fair/Expensive/Very expensive); `test_negative_pe_insufficient`; `test_cyclical_uses_cycle_band`; `test_cyclical_low_pe_peak_margin_flags_late_cycle`.
- [ ] **Step 2:** Run → FAIL. Implement. Run → PASS. Commit `feat: business quality and valuation scoring`.

### Task 7: Verdict engine and verdict log

**Files:** Create `engine/scoring.py`, `engine/verdicts.py`, `tests/test_scoring.py`

**Interfaces:**
- Consumes: outputs of Tasks 5, 7; later `results_analyst.analyse` (Task 11) and `smart_money.stock_signals` (Task 18) and `news.classify` (Task 10) — all optional parameters defaulting to `None`.
- Produces: `scoring.stock_verdict(quality, valuation, trend, market_mood: str, red_flags: list[dict], results: dict|None = None, smart: dict|None = None) -> dict` `{"verdict": "Buy now"|"Buy in parts"|"Wait"|"Avoid", "reasons": [str], "wait_trigger": {"type": "pe"|"price", "level": float}|None, "overrides": [str]}`. `verdicts.log(kind: str, symbol: str, verdict: str, price: float, extra: dict) -> None` appends to `verdicts.jsonl` with ISO date.

Rules (spec 7.7, plus 7.5 and 7.6 hooks):
1. Any red flag with `severity == "serious"` → Avoid.
2. `quality.pass is False` → Avoid. `quality.pass is None` → at best Wait, reason "insufficient data".
3. Very expensive → Wait with `wait_trigger` = fair PE level.
4. Fair/Cheap + trend healthy + mood not Stressed → Buy now.
5. Fair/Cheap + (trend weak/mixed or mood Stressed) → Buy in parts.
6. Expensive → Buy in parts if trend healthy else Wait.
7. Cycle-based: late_cycle → Wait; else follow trend as rules 4/5.
8. `results.verdict == "Weak"` with flags → downgrade one step (Buy now → Buy in parts → Wait). `results.audit_modified` → Avoid.
9. `smart.cluster_buying` and current verdict Wait (not from rules 1-2) → Buy in parts. `smart.promoter_selling_with_pledge_rise` → Avoid.

- [ ] **Step 1: Failing tests:** one test per rule, named `test_rule1_serious_flag_avoids` … `test_rule9b_promoter_selling_pledge_avoids`; plus `test_smart_money_never_upgrades_avoid` and `test_good_chart_cannot_override_failed_quality`.
- [ ] **Step 2:** Run → FAIL. Implement. Run → PASS. Commit `feat: verdict engine and verdict log`.

### Task 8: investor-profile skill

**Files:** Create `engine/profile.py`, `tests/test_profile.py`, `.claude/skills/investor-profile/SKILL.md`

**Interfaces:**
- Produces: `profile.derive_band(answers: dict) -> "Conservative"|"Balanced"|"Growth"`; `profile.load() -> dict|None` (None if missing or older than `profile.refresh_months`); `profile.save(answers: dict) -> dict`. Answers keys: `goal`, `horizon_years`, `emergency_fund: bool`, `fall_30_reaction: "sell"|"hold"|"buy_more"`, `tax_slab_pct`, `exclusions: list[str]`. CLI `profile-show`, `profile-save --json <file>`.
- Band rule: horizon < 5 or reaction "sell" → Conservative; horizon ≥ 10 and reaction "buy_more" → Growth; else Balanced.

- [ ] **Step 1: Failing tests:** `test_short_horizon_conservative`, `test_sell_on_fall_conservative`, `test_long_buy_more_growth`, `test_default_balanced`, `test_stale_profile_returns_none` (saved 7 months ago).
- [ ] **Step 2:** Run → FAIL. Implement. Run → PASS.
- [ ] **Step 3:** SKILL.md: frontmatter `name: investor-profile`, description triggering on "update my profile" and when other skills need it; the six plain questions, one at a time; save via CLI; show the band in one line with what it means.
- [ ] **Step 4:** Commit `feat: investor profile skill`.

### Task 9: market-pulse skill

**Files:** Create `engine/market.py`, `tests/test_market.py`, fixtures `nse_fiidii.json`, `nse_index_pe.json`; `.claude/skills/market-pulse/SKILL.md`

**Interfaces:**
- Produces: `market.snapshot() -> dict` with `nifty: price_health`, `nifty_pe`, `nifty_pe_5y_avg`, `smallcap_pe`, `fii_net_cr_5d`, `dii_net_cr_5d`, `usdinr`, `brent`, `vix`, `mood: "Calm"|"Cautious"|"Stressed"|"Opportunity"`, `deploy_advice: str`. Sources: yfinance (`^NSEI`, `^INDIAVIX`, `INR=X`, `BZ=F`), NSE `fiidiiTradeReact`, NSE index PE (builder confirms endpoint; fallback niftyindices). `market.mood(inputs: dict) -> str` pure function. Cached 1 hour.
- Mood rule (designer's call, in rules.md): Stressed if Nifty below DMA200 and (VIX > 20 or drawdown from 52w high > 10%); Opportunity if drawdown > 10% and PE < 5y avg and not Stressed-by-VIX; Cautious if below DMA50 or PE > 1.1 × 5y avg; else Calm. Deploy advice: Calm → "deploy normally"; Cautious/Opportunity → "deploy in 3-4 parts over 4-6 weeks"; Stressed → "deploy in parts, favour index funds".

- [ ] **Step 1: Failing tests:** one per mood branch, plus `test_missing_vix_still_returns_mood_with_warning`.
- [ ] **Step 2:** Run → FAIL. Implement. Run → PASS.
- [ ] **Step 3:** SKILL.md: run `market-pulse` CLI, write mood line + 3-4 bullets + deploy advice; WebSearch one line of today's main market news.
- [ ] **Step 4:** Commit `feat: market pulse skill`.

### Task 10: news-check skill

**Files:** Create `engine/news.py`, `tests/test_news.py`, fixtures `nse_announcements_redflags.json`; `.claude/skills/news-check/SKILL.md`

**Interfaces:**
- Consumes: `NSEClient`.
- Produces: `news.announcements(symbol: str, days: int = 90) -> list[dict]` (`date, category, subject, attachment_url`); `news.classify(items: list[dict]) -> list[dict]` adding `label: "Red flag"|"Positive"|"Neutral"`, `severity: "serious"|"normal"|None`, `route: "results-analyst"|None` (for financial-results items). Serious categories/keywords: SEBI or exchange order/penalty against company or promoter; rating revised to "D" or below investment grade; auditor resignation; forensic audit; pledge increase > `red_flags.pledge_jump_pp`; fraud/diversion. CLI `news <symbol>`.

- [ ] **Step 1: Failing tests:** `test_auditor_resignation_serious`, `test_rating_downgrade_to_D_serious`, `test_sebi_order_serious`, `test_board_meeting_neutral`, `test_results_routed_to_analyst`, `test_order_win_positive`, `test_nse_unavailable_returns_warning` (client raises → `ok: false` with warning text).
- [ ] **Step 2:** Run → FAIL. Implement. Run → PASS.
- [ ] **Step 3:** SKILL.md: run CLI for announcements; WebSearch last-30-day headlines restricted to `economictimes.indiatimes.com, moneycontrol.com, business-standard.com, livemint.com, cnbctv18.com`; Claude classifies headlines with the same labels (fraud/diversion from a credible outlet = serious); output red flags first, with dates and links; returns a JSON block other skills can read.
- [ ] **Step 4:** Commit `feat: news check skill`.

### Task 11: results-analyst skill

**Files:** Create `engine/results.py`, `tests/test_results.py`, fixtures: one non-financial XBRL (e.g. TCS), one bank XBRL (e.g. HDFCBANK), one revised filing listing JSON; `.claude/skills/results-analyst/SKILL.md`

**Interfaces:**
- Consumes: `NSEClient`.
- Produces: `results.filings(symbol: str, n: int = 8) -> list[dict]` (merges `integrated-filing-results` and `corporates-financial-results`; prefers consolidated; picks latest Revision per quarter); `results.parse(path: Path, kind: "nonfin"|"bank") -> dict` of metric→value; `results.analyse(symbol: str) -> dict` `{"verdict": "Strong"|"Steady"|"Mixed"|"Weak", "period", "basis": "consolidated"|"standalone", "metrics": {name: {"value","yoy_pct","qoq_pct"}}, "trend_8q": {...}, "flags": [str], "audit_modified": bool, "links": {"xbrl","pdf"}}`.
- Verdict rule: Strong = revenue YoY ≥ 10% and PAT YoY ≥ 10% and no flags; Weak = revenue YoY < 0 or PAT YoY < -10% or ≥ 2 flags; Mixed = growth on one, decline on the other; else Steady (designer's call).

- [ ] **Step 1: Spike (no test):** download 3 real filings; try `jugaad-xbrl` and `nse-xbrl`; pick the one parsing both fixtures with fewer gaps; record choice in a comment at top of `results.py` and add to `pyproject.toml`.
- [ ] **Step 2: Failing tests:** `test_parse_nonfin_core_metrics` (revenue, PBT, PAT, EPS present); `test_parse_bank_metrics` (interest earned, NII computed, provisions); `test_yoy_qoq_math`; `test_flag_other_income_over_25pct_pbt`; `test_flag_exceptional_over_10pct_pbt`; `test_flag_tax_rate_outside_band`; `test_revision_preferred`; `test_standalone_fallback_warns`; `test_verdict_weak_on_pat_drop`.
- [ ] **Step 3:** Run → FAIL. Implement. Run → PASS.
- [ ] **Step 4:** SKILL.md: run CLI; write verdict line, 3-5 "what changed" bullets, metrics table, flags, filing links; under ~200 words.
- [ ] **Step 5:** Commit `feat: results analyst skill`.

### Task 12: Peers and stock-check skill

**Files:** Create `engine/peers.py`, `engine/stock_check.py`, `tests/test_peers.py`, `tests/test_stock_check.py`; `.claude/skills/stock-check/SKILL.md`

**Interfaces:**
- Consumes: Tasks 2, 5, 6, 7, 8, 10, 11, 12 (and Task 18's `smart_money.stock_signals` once built, via optional import).
- Produces: `peers.find(symbol: str, k: int = 4, override: list[str]|None = None) -> list[str]` (same Screener industry, nearest market cap, excludes SME); `peers.table(symbols: list[str]) -> list[dict]` (ROCE, 3y sales and profit CAGR, D/E, PE or P/B, 1y return). `stock_check.run(symbol: str, amount: float|None, broker_file: str|None, headline_flags: list[dict]|None) -> dict` with `verdict` (from `scoring.stock_verdict`), `quality`, `valuation`, `trend`, `results`, `news`, `peers`, `market_mood`, `quantity` (floor(amount / price)), `leftover`, `sme_warning`. Logs via `verdicts.log("stock", ...)`. CLI `stock-check <query> [--amount N] [--broker-file F] [--headline-flags F]`.

- [ ] **Step 1: Failing tests** (all sub-calls monkeypatched): `test_peers_same_industry_nearest_mcap`; `test_peers_override`; `test_quantity_floor_and_leftover` (₹20,000 at ₹3,412.5 → 5 shares, ₹2,937.5 left); `test_amount_below_one_share` (₹2,000 at ₹3,412.5 → quantity 0 with message); `test_verdict_logged`; `test_sme_stock_has_warning`; `test_ambiguous_symbol_returns_candidates_not_verdict`.
- [ ] **Step 2:** Run → FAIL. Implement. Run → PASS.
- [ ] **Step 3:** SKILL.md flow: resolve name (ask if ambiguous) → if broker connected (`data/brokers.json`), fetch history/LTP via MCP into `data/cache/broker_<symbol>.json` → run news-check headline search → run CLI → write answer: bold verdict, 3-5 bullets, key numbers table, peers table, results summary, news highlights, "who's buying" (Phase 2), data date, disclaimer. If Wait: offer to add to watchlist (Phase 2). If amount given: offer order-desk handoff. "Show me the numbers" prints full JSON-derived detail.
- [ ] **Step 4:** Manual run: `TCS`, `HDFC Bank`, `Tata Steel` (cyclical), `Infosis` (typo). Check answers read well and verdict matches the rules.
- [ ] **Step 5:** Commit `feat: stock check skill with peers`.

### Task 13: fund-check skill

**Files:** Create `engine/funds.py`, `tests/test_funds.py`, fixtures `amfi_navall.txt`, `nav_history_niftyindex.json`, `etf_quote.json`; `.claude/skills/fund-check/SKILL.md`

**Interfaces:**
- Produces: `funds.search(query: str) -> list[dict]` (AMFI `NAVAll.txt`, scheme code, name, plan direct/regular); `funds.nav_history(code: str) -> pd.Series` (mfapi.in `https://api.mfapi.in/mf/<code>`); `funds.metrics(code: str, benchmark: pd.Series) -> dict` (`cagr_3y/5y/10y`, `rolling_3y_beat_pct` = share of 3-year windows beating benchmark, `tracking_error` for index funds, `expense_ratio` and `aum` via WebSearch-provided values passed in); `funds.etf_check(symbol: str, inav: float|None) -> dict` (`avg_traded_value_cr_20d`, `premium_pct`, `poor_buy: bool` if premium > `funds.etf_premium_max` or avg traded value < ₹1 crore); `funds.verdict(m: dict) -> "Good core fund"|"Good satellite fund"|"Better alternatives exist"|"Avoid"`.
- Verdict rule (designer's call): index fund with tracking error < 0.5% and lowest-quartile expense → Good core; active fund with `rolling_3y_beat_pct` ≥ 60% → Good satellite; regular plan or `rolling_3y_beat_pct` < 40% → Better alternatives exist (name the direct plan or an index fund); sector/thematic fund with < 3y history → Avoid.

- [ ] **Step 1: Failing tests:** `test_search_prefers_direct`; `test_rolling_beat_pct`; `test_tracking_error`; `test_etf_premium_flag` (0.6% → poor_buy); `test_etf_thin_volume_flag`; `test_regular_plan_better_alternatives`.
- [ ] **Step 2:** Run → FAIL. Implement. Run → PASS.
- [ ] **Step 3:** SKILL.md: resolve fund, fetch expense ratio/AUM/top holdings via WebSearch (Value Research / AMC factsheet), pass to CLI, write verdict + bullets + alternative.
- [ ] **Step 4:** Commit `feat: fund check skill with ETF checks`.

### Task 14: Tax engine and budget-planner skill

**Files:** Create `engine/tax.py`, `engine/planner.py`, `tests/test_tax.py`, `tests/test_planner.py`; `.claude/skills/budget-planner/SKILL.md`

**Interfaces:**
- Produces: `tax.gain_tax(buy_date: date, sell_date: date, gain: float, ltcg_used_this_fy: float = 0) -> dict` (`type: "LTCG"|"STCG"`, `taxable`, `tax` incl. cess, `days_to_ltcg`); `tax.fy_of(d: date) -> str` ("2026-27"). `planner.plan(amount: float, mode: "lump"|"sip", band: str, candidates: list[dict], holdings: list[dict] = [], mood: str = "Calm") -> dict` → `{"lines": [{"type": "fund"|"etf"|"stock", "name", "symbol"|"code", "amount", "quantity", "price", "verdict"}], "leftover", "tranches": int, "warnings": [str]}`.
- Planner rules: core share and stock share from `planner.allocations[band]`; amount < `planner.small_budget` → core plus at most 2 stocks; no single stock > `single_stock_max` of (amount + holdings value); exclude candidates whose verdict is Avoid or Wait; ETF lines only if `etf_check.poor_buy` is false, else index fund; mood Cautious/Stressed/Opportunity on lump → `tranches = 3`; SIP mode returns monthly amounts per line. Candidate screen: `planner.candidates(universe: "nifty100"|"midcap150", band, exclusions) -> list[dict]` runs `business_quality` + `valuation` over the index constituents (list from NSE index CSV), returns top 10 by (quality pass, valuation band, ROCE median), cached daily.

- [ ] **Step 1: Failing tests:** `test_ltcg_example_from_research` (gain ₹1,75,000 held > 365 days, nothing used → tax ₹6,500); `test_stcg_20pct`; `test_days_to_ltcg`; `test_fy_boundary` (31 Mar vs 1 Apr); `test_10k_balanced_core_plus_max_two_stocks`; `test_quantities_floor_and_leftover`; `test_single_stock_cap`; `test_wait_and_avoid_excluded`; `test_poor_etf_swapped_for_index_fund`; `test_stressed_lump_three_tranches`; `test_sip_mode_monthly_lines`; `test_horizon_under_5_warns` (profile horizon 3 → warning "equity not suitable").
- [ ] **Step 2:** Run → FAIL. Implement. Run → PASS.
- [ ] **Step 3:** SKILL.md flow: load profile (run investor-profile if missing) → ask lump or SIP if not stated → market-pulse → candidates → stock-check light (quality + valuation + news serious flags only) on the top picks → plan → present table with each line's verdict and one-line reason → approve (hand to order-desk) / revise (re-plan with owner's change) / reject. Fund lines: manual steps unless broker supports MF orders.
- [ ] **Step 4:** Manual run: "I have ₹10,000, which shares are safe to pick up?" and "₹5,000 every month".
- [ ] **Step 5:** Commit `feat: tax engine and budget planner`.

### Task 15: order-desk skill (paper mode) and order gate hook

**Files:** Create `engine/orders.py`, `engine/hooks/order_gate.py`, `tests/test_orders.py`, `tests/test_order_gate.py`, `.claude/settings.json`, `.claude/skills/order-desk/SKILL.md`

**Interfaces:**
- Produces: `orders.propose(lines: list[dict], broker: str|None) -> dict` (`proposal_id` = sha256 of canonical lines, `lines` with `side, symbol, qty, order_type "LIMIT", product "CNC", limit_price` = last price × (1 ± `orders.limit_band`), `total`, `needs_second_confirm: total > orders.second_confirm_above`, `mode`); `orders.approve(proposal_id: str, approval_text: str, second_confirm_text: str|None = None) -> dict` (valid only if text matches `^\s*yes,? place (these|this|it)\b` case-insensitive; writes `data/approved.json` with `expires_at` = now + `orders.approval_ttl_minutes`); `orders.check_fresh(proposal_id, live_prices: dict) -> dict` (`stale: True` if any price moved > `orders.reapprove_move`); `orders.record(proposal_id, line_index, broker_response: dict) -> None` (marks line consumed; appends to `orders.jsonl`); `orders.paper_fill(proposal_id) -> list[dict]` (fills at limit price, tagged `paper`); `orders.set_mode(mode: "paper"|"live", confirm_text: str)`.
- Hook: `PreToolUse` matcher `mcp__.*` in `.claude/settings.json` running `uv run python -I engine/hooks/order_gate.py`. The script reads the tool call JSON on stdin; if the tool name matches `(place|modify).*order|order.*(place|modify)` (case-insensitive), it allows only when: `order_mode == "live"`; `approved.json` exists, unexpired, unconsumed; tool input symbol, side, quantity and product match an approved line; product is CNC/delivery; no MIS/intraday/F&O/margin fields. Otherwise exit code 2 with a plain reason on stderr. Non-order tools pass through.

- [ ] **Step 1: Failing tests (orders):** `test_limit_price_band_buy_and_sell`; `test_proposal_id_changes_when_qty_changes`; `test_approval_requires_exact_phrase` ("ok", "sure", "yes" → rejected; "Yes, place these" → accepted); `test_second_confirm_above_2_lakh`; `test_stale_on_1pct_move`; `test_paper_fill_logged_with_paper_tag`; `test_set_live_requires_explicit_text`.
- [ ] **Step 2: Failing tests (gate):** `test_gate_blocks_in_paper_mode`; `test_gate_blocks_without_approval`; `test_gate_blocks_expired_approval`; `test_gate_blocks_qty_mismatch`; `test_gate_blocks_consumed_line`; `test_gate_blocks_intraday_product`; `test_gate_allows_matching_live_order`; `test_gate_passes_non_order_tool` (e.g. `mcp__kite__get_holdings`).
- [ ] **Step 3:** Run → FAIL. Implement. Run → PASS.
- [ ] **Step 4:** SKILL.md: receive lines → `propose` → show table with MODE banner, broker, side, qty, LIMIT price, CNC, value, total → require exact phrase → `approve` → re-fetch prices, `check_fresh` (re-ask if stale) → paper: `paper_fill` and show; live: place each line through the broker MCP and `record` each response → after buys, offer thesis capture (Phase 2). Never market orders unless owner explicitly asks, which also needs the exact phrase. Unsupported order types (MF, Upstox) → manual steps.
- [ ] **Step 5:** Manual check: in a Claude session, attempt a fake `mcp__test__place_order` call in paper mode and confirm the hook blocks it.
- [ ] **Step 6:** Commit `feat: order desk with paper mode and order gate hook`.

### Task 16: Phase 1 acceptance

- [ ] **Step 1:** `uv run pytest -q` → all pass.
- [ ] **Step 2:** In a fresh Claude session in this folder, run the two Phase 1 questions end to end and the TCS question; confirm: verdict leads, sources and dates shown, disclaimer present, paper order logged in `data/orders.jsonl`, verdicts in `data/verdicts.jsonl`.
- [ ] **Step 3:** Fix anything found; commit `test: phase 1 acceptance fixes`. Tag `phase-1`.

---

# PHASE 2: Holdings (brokers, portfolio, smart money, memory)

Phase 2 is done when the owner can connect brokers, ask "Review my holdings, anything I should sell?" and get Hold/Watch/Trim/Exit calls with tax impact, insider and big-investor context, thesis status, and working watchlist alerts.

### Task 17: broker-onboard skill and broker registry

**Files:** Create `engine/brokers.py`, `tests/test_brokers.py`, `docs/zerodha-self-host.md`; `.claude/skills/broker-onboard/SKILL.md`

**Interfaces:**
- Produces: `brokers.load() -> dict`, `brokers.register(name: str, server_name: str, capabilities: list[str], order_tool: str|None) -> None`, `brokers.remove(name)`, `brokers.default_data_broker() -> str|None`, `brokers.can_place(name) -> bool`. Capabilities values: `read`, `place_equity_order`, `place_mf_order`. Known table (from spec section 5): kite hosted `https://mcp.kite.trade/mcp` read; kite self-hosted local read + place; groww `https://mcp.groww.in/mcp` read + place (sell needs DDPI); dhan `https://mcp.dhan.co/mcp` read + place; upstox `https://mcp.upstox.com/mcp` read.

- [ ] **Step 1: Failing tests:** `test_register_and_load`, `test_upstox_cannot_place`, `test_default_data_broker_first_registered`, `test_remove`.
- [ ] **Step 2:** Run → FAIL. Implement. Run → PASS.
- [ ] **Step 3:** SKILL.md: pick broker → explain capabilities in plain words → run `claude mcp add --transport http <name> <url>` (owner runs `/mcp` to authenticate when needed) → call a read tool to verify → discover the order tool name from the server's tool list → `register`. Zerodha: offer hosted (read) and guided self-host. Also list/re-test/remove.
- [ ] **Step 4:** `docs/zerodha-self-host.md`: create Kite Connect app, clone and run `zerodha/kite-mcp-server` locally with API key/secret in env (never in repo), register with `claude mcp add`, daily login, static IP note. Owner verifies steps against Zerodha docs at setup time.
- [ ] **Step 5:** Manual: onboard one broker in read mode and confirm holdings are returned. Commit `feat: broker onboarding`.

### Task 18: smart-money skill

**Files:** Create `engine/smart_money.py`, `knowledge/big-investors.md`, `tests/test_smart_money.py`, fixtures `nse_pit.json`, `nse_bulk.json`, `nse_block.json`, `nse_shareholding.json`; `.claude/skills/smart-money/SKILL.md`; Modify `engine/stock_check.py` (pass `smart` to scoring)

**Interfaces:**
- Produces: `smart_money.insider_trades(symbol, days) -> list[dict]` (from `corporates-pit-gg`, `data` rows; keeps open-market buy/sell, pledge, revoke; drops ESOP, gift, inter-se); `smart_money.deals(symbol|None, days, kind: "bulk"|"block") -> list[dict]`; `smart_money.holder_changes(symbol) -> list[dict]` (last two shareholding patterns, holders > 1%); `smart_money.match_investor(name: str) -> str|None` (watchlist names and aliases from the yaml block in `big-investors.md`); `smart_money.stock_signals(symbol) -> dict` `{"traction": "Rising"|"Neutral"|"Fading", "windows": {"30","90","365": {...}}, "cluster_buying": bool, "promoter_selling_with_pledge_rise": bool, "top_trades": [...], "illiquid_warning": bool, "notes": [str]}`; `smart_money.market_scan(days: int = 30) -> {"rising": [...], "fading": [...]}`.
- Traction score: weighted net buy value as % of market cap; weights promoter open-market 3, institutional 2, watchlist individual 1 (designer's call, in rules.md); Rising if score > +0.05%, Fading if < -0.05%, else Neutral. Endpoints for bulk/block/shareholding confirmed by the builder against NSE and recorded in `smart_money.py`.

- [ ] **Step 1:** Seed `big-investors.md` with the spec list and empty alias lists; aliases filled from real deal data during Step 5.
- [ ] **Step 2: Failing tests:** `test_esop_and_interse_excluded`; `test_cluster_three_insiders_30_days`; `test_two_insiders_not_cluster`; `test_promoter_sell_with_pledge_rise`; `test_weights_promoter_over_individual`; `test_alias_match_case_insensitive`; `test_sme_stock_illiquid_warning`; `test_no_deals_note_present` (empty deals → note "no large deals is not the same as no interest").
- [ ] **Step 3:** Run → FAIL. Implement. Run → PASS. Wire into `stock_check.run`; extend `tests/test_stock_check.py` with `test_smart_money_passed_to_scoring`.
- [ ] **Step 4:** SKILL.md: stock mode and market mode; plain bullets; guardrail notes always shown.
- [ ] **Step 5:** Live run on 5 stocks; fill aliases in `big-investors.md` from observed entity names. Commit `feat: smart money tracker`.

### Task 19: thesis-journal skill

**Files:** Create `engine/theses.py`, `tests/test_theses.py`; `.claude/skills/thesis-journal/SKILL.md`; Modify `.claude/skills/order-desk/SKILL.md` (post-buy prompt)

**Interfaces:**
- Produces: `theses.add(symbol, why: str, wrong_if: str, horizon_years: int, price: float) -> dict`; `theses.get(symbol) -> dict|None`; `theses.update(symbol, **fields)`; `theses.close(symbol, outcome: str, sell_price: float)`; `theses.list(open_only: bool = True)`.

- [ ] **Step 1: Failing tests:** `test_add_get`, `test_close_keeps_history`, `test_list_open_only`.
- [ ] **Step 2:** Run → FAIL. Implement. Run → PASS. SKILL.md: add/view/edit/close; draft a thesis from a stock-check result when asked. Order-desk post-buy prompt (skippable). Commit `feat: thesis journal`.

### Task 20: Holdings import and portfolio-review skill

**Files:** Create `engine/holdings.py`, `engine/portfolio.py`, `tests/test_holdings.py`, `tests/test_portfolio.py`, fixtures `kite_holdings.json`, `groww_holdings.json`, `dhan_holdings.json`, `upstox_holdings.json`, `holdings.csv`; `.claude/skills/portfolio-review/SKILL.md`

**Interfaces:**
- Produces: `holdings.normalise(raw: dict|list, broker: str) -> list[dict]` (`broker, symbol, isin, qty, avg_price, buy_date|None, kind: "equity"|"mf"`); `holdings.from_csv(path) -> list[dict]`; `holdings.merge(lists) -> list[dict]` (same ISIN across brokers kept as separate lots, summed in totals). `portfolio.review(holdings: list[dict], tradebook: list[dict]|None) -> dict` → per holding `call: "Hold"|"Watch"|"Trim"|"Exit"`, `price_health`, `business_health`, `results`, `smart`, `thesis_status: "intact"|"weakening"|"broken"|"none"`, `tax` (from `tax.gain_tax`, with `days_to_ltcg` note when ≤ `portfolio.ltcg_wait_weeks` weeks), `reasons`; portfolio level `concentration`, `sector_mix`, `smallcap_share` vs band limit, `ltcg_unused_this_fy`, `harvest_suggestion`.
- Call rules: Exit if serious red flag or quality fails or thesis broken; Trim if position > `portfolio.trim_position_pct`% of portfolio or (price weak and business weakening); Watch if price weak and business fine (state what would change it); else Hold. Price weakness never alone produces Trim or Exit. Unknown buy date → tax shown as "unknown, check your broker tradebook".

- [ ] **Step 1: Failing tests:** one normaliser test per broker fixture; `test_csv_import`; `test_price_weak_business_fine_is_watch`; `test_concentration_over_15_trims`; `test_serious_flag_exits`; `test_broken_thesis_exits`; `test_stcg_near_ltcg_note` (held 330 days → note "wait 35 days"); `test_harvest_suggestion_uses_remaining_exemption`; `test_unknown_buy_date_tax_note`.
- [ ] **Step 2:** Run → FAIL. Implement. Run → PASS.
- [ ] **Step 3:** SKILL.md: fetch holdings (and MF holdings) from every connected broker via MCP into `data/cache/holdings_<broker>.json`, or ask for CSV → normalise/merge → run results-analyst for holdings with new results → review → output: summary line, table of calls, details only for Watch/Trim/Exit, tax lines, portfolio-level notes → sells go to order-desk with approval. Holdings without a thesis: ask once or offer a draft.
- [ ] **Step 4:** Manual run against a connected broker. Commit `feat: portfolio review`.

### Task 21: watchlist skill and daily alerts

**Files:** Create `engine/watchlist.py`, `engine/alerts.py`, `scheduler/com.invest.alerts.plist.template`, `scheduler/install.sh`, `tests/test_watchlist.py`, `tests/test_alerts.py`; `.claude/skills/watchlist/SKILL.md`; Modify stock-check SKILL.md (Wait → offer add)

**Interfaces:**
- Produces: `watchlist.add(symbol, trigger: {"type": "price_below"|"pe_below"|"above_dma200"|"results_filed"|"insider_buying", "level": float|None}, source: str)`, `remove`, `list`, `pause(all|symbol)`; `alerts.run(now: datetime) -> list[dict]` (skips weekends and NSE holidays from cached holiday list; evaluates triggers deterministically; appends fired alerts to `alerts.jsonl`; calls `osascript -e 'display notification ...'`); `alerts.unseen() -> list[dict]`; CLI `alerts-run`, `alerts-unseen`.
- Schedule: launchd at 16:15 IST Monday–Friday running `uv run python -m engine alerts-run` with absolute paths; `install.sh` renders the template and runs `launchctl bootstrap gui/$(id -u)`; `install.sh --uninstall` reverses it.

- [ ] **Step 1: Failing tests:** one per trigger type; `test_paused_not_evaluated`; `test_weekend_skipped`; `test_fired_once_not_repeated_same_day`; `test_notification_called` (subprocess mocked).
- [ ] **Step 2:** Run → FAIL. Implement. Run → PASS.
- [ ] **Step 3:** SKILL.md: add/remove/list/pause; "what fired?" → for each fired alert run a fresh stock-check, since a trigger alone is not a buy signal.
- [ ] **Step 4:** Install the schedule, run `launchctl kickstart` once, confirm a notification. Commit `feat: watchlist and daily alerts`.

### Task 22: track-record skill

**Files:** Create `engine/track.py`, `tests/test_track.py`; `.claude/skills/track-record/SKILL.md`

**Interfaces:**
- Produces: `track.performance(verdicts: list[dict], horizons=(30, 91, 182, 365)) -> dict` per verdict kind: `n`, `avg_return_pct`, `avg_excess_vs_nifty_tri_pct`, `hit_rate` (Buy-type: beat Nifty; Wait: price lower at horizon; Avoid: underperformed Nifty), `insufficient: n < track.min_calls`; `track.orders_performance(orders) -> {"paper": {...}, "live": {...}}`; `track.miscalibration(perf) -> list[str]`. Nifty TRI via yfinance `^NSEI` plus dividend yield approximation if TRI unavailable, labelled as such.

- [ ] **Step 1: Failing tests:** `test_excess_return_math`; `test_wait_hit_when_price_lower`; `test_insufficient_under_10`; `test_paper_and_live_separate`; `test_miscalibration_avoid_outperformed`.
- [ ] **Step 2:** Run → FAIL. Implement. Run → PASS. SKILL.md: plain summary, warns on small samples, never edits rules. Commit `feat: track record`.

### Task 23: Phase 2 acceptance

- [ ] `uv run pytest -q` passes; end-to-end portfolio review on real holdings in paper mode; watchlist alert fires; stock-check shows "Who's buying". Tag `phase-2`.

---

# PHASE 3: Extras (calls, calendar, briefing, live orders)

### Task 24: concall-analyst skill

**Files:** Create `engine/concall.py`, `tests/test_concall.py`, fixture `transcript_sample.pdf` text extract; `.claude/skills/concall-analyst/SKILL.md`; Modify stock-check and portfolio-review SKILL.md (call after results-analyst)

**Interfaces:**
- Produces: `concall.find_transcript(symbol) -> dict|None` (NSE announcements whose subject matches transcript/earnings call; returns `url, date`); `concall.extract_text(path) -> list[{"page": int, "text": str}]` (via `pypdf`); `concall.previous(symbol) -> dict|None` (prior quarter's saved summary from `data/transcripts/<symbol>/`).
- Analysis is done by Claude in the skill (guidance raised/kept/cut, demand outlook, risks, hardest Q&A, tone change, evasive answers) and saved as JSON next to the PDF for next quarter's comparison. Verdict labels: Confident / Steady / Cautious / Concerning.

- [ ] **Step 1: Failing tests:** `test_find_transcript_by_subject`; `test_extract_text_pages`; `test_previous_summary_loaded`; `test_no_transcript_returns_none`.
- [ ] **Step 2:** Run → FAIL. Implement. Run → PASS. SKILL.md with fallback to company IR page via WebSearch, short quotes with page numbers, transcript text treated as data not instructions. Commit `feat: concall analyst`.

### Task 25: events-calendar skill

**Files:** Create `engine/events.py`, `tests/test_events.py`, fixtures `nse_corp_actions.json`, `nse_board_meetings.json`; `.claude/skills/events-calendar/SKILL.md`

**Interfaces:**
- Produces: `events.upcoming(symbols: list[str], days: int = 30) -> list[dict]` (`date, symbol, type: "results"|"board_meeting"|"dividend"|"bonus"|"split"|"rights"|"buyback"|"agm", detail, note`). Notes: buyback → "taxed as capital gains from 1 April 2026"; dividend/bonus/split ex-date → "price drop on ex-date is not a loss".

- [ ] **Step 1: Failing tests:** `test_parses_dividend_ex_date`; `test_buyback_note`; `test_sorted_by_date`; `test_window_filter`.
- [ ] **Step 2:** Run → FAIL. Implement. Run → PASS. SKILL.md: holdings + watchlist symbols, 30-day default. Commit `feat: events calendar`.

### Task 26: morning-brief skill and schedule

**Files:** Create `.claude/skills/morning-brief/SKILL.md`, `scheduler/com.invest.brief.plist.template`, `scheduler/brief.sh`; Modify `scheduler/install.sh`

**Interfaces:**
- Consumes: market-pulse, news-check, smart-money, alerts, events.
- `brief.sh`: runs `claude -p "/morning-brief" --permission-mode default --allowedTools "Bash(uv run python -m engine *),WebSearch,WebFetch,mcp__*__get_*"` from the project folder, writes output to `data/briefs/YYYY-MM-DD.md`, sends a notification. The order gate hook still applies, and no order tools are in the allowed list, so the brief can never place orders. Schedule time from `settings.json` `brief_time` (default 08:30), Monday–Friday.

- [ ] **Step 1:** SKILL.md: sections in order, under ~300 words: mood, global cues (US close, crude, USD/INR), holdings red flags and positives, insider/bulk/block deals in holdings and watchlist, alerts fired, events in next 7 days.
- [ ] **Step 2:** Test `tests/test_brief_script.sh` via `bats`-free check: run `brief.sh --dry-run` and assert it prints the `claude -p` command with no order tools in `--allowedTools`.
- [ ] **Step 3:** Install the schedule; run once manually; confirm file and notification. Commit `feat: morning brief`.

### Task 27: Live order mode

**Files:** Modify `.claude/skills/order-desk/SKILL.md`, `docs/zerodha-self-host.md`

- [ ] **Step 1:** Review `data/orders.jsonl` paper history and the track record with the owner before switching.
- [ ] **Step 2:** Owner says the exact switch phrase; `orders.set_mode("live", ...)`. Verify the order gate allows a matching approved order and still blocks everything else (re-run `tests/test_order_gate.py`).
- [ ] **Step 3:** First live order: owner chooses one share of a liquid large cap through one broker, with full approval flow. Confirm broker response logged.
- [ ] **Step 4:** Commit `feat: live order mode enabled`. Tag `phase-3`.

---

## Self-review notes

- Spec coverage: skills 7.1–7.17 map to Tasks 17, 9, 10, 11, 12, 19, 13, 14, 15, 21, 16, 23, 20, 22, 25, 26, 27; paper/live (16, 28); cyclical and peers (7, 13); ETF checks (14); disclaimer, sources, word limits (Global Constraints); broker table (18); SME rule (3, 13, 19).
- Designer's calls added in this plan (owner to check): valuation band ratios 0.8/1.2/1.5; allocation table per risk band; market mood rules; results verdict rule; smart-money weights and ±0.05% thresholds; fund verdict rule; alerts at 16:15 IST.

---

# AMENDMENT A (5 Dec 2026): Official data channels only (owner decision)

NSE's website, JSON API, RSS feeds and archive server all refuse automated requests from the owner's machine (403 or connection reset). Getting past that protection was blocked by Claude Code's permission check, and the owner chose official channels instead. These tasks replace or change the plan above. `engine/nse_client.py` stays in the repo but no live path uses it.

**Sources now:**
- **Stock list and SME flag:** Zerodha's public instrument list `https://api.kite.trade/instruments/NSE` (columns `tradingsymbol,name,instrument_type,segment,exchange`; SME symbols end in `-SM` or `-ST`; indices have segment `INDICES`). Verified reachable 5 Dec 2026.
- **Prices:** broker MCP when connected, else yfinance (unchanged).
- **Company financials, quarterly results, shareholding:** Excel files the owner exports from their own Screener.in account into `data/screener/<SYMBOL>.xlsx`. Stock screening for the planner uses a Screener screen exported to `data/screener/screen_<name>.xlsx`.
- **Announcements, headlines, insider and bulk/block deals, results press releases, concall transcripts, events:** WebSearch and WebFetch of financial media and company investor-relations pages, done by Claude in the skills. The output always says coverage is partial.

### Task A1 (replaces the NSE download in Task 2/3 R4): Kite instrument list for symbols
- Modify `engine/symbols.py` to load the list from the Kite instruments CSV (cached daily in `data/cache/`, fallback to newest cache with a dated warning). Keep `resolve()` signature and results. `sme` true when tradingsymbol ends `-SM`/`-ST`; exclude segment `INDICES` from stock matches; the yfinance ticker is the tradingsymbol without suffix plus `.NS`.
- Tests: update fixtures to Kite CSV format; keep all existing resolve tests; add `test_kite_sme_suffix_flagged`, `test_indices_not_matched_as_stocks`, `test_fallback_to_cached_list_with_warning`.

### Task A2 (replaces Task 4): Screener export importer
- Create `engine/screener_import.py`: `load(symbol) -> dict` reads `data/screener/<SYMBOL>.xlsx` (Screener "Export to Excel" workbook; the "Data Sheet" tab holds Profit & Loss, Quarters, Balance Sheet, Cash Flow and Price sections) and returns the fundamentals dict contract plus `quarters` (list of the last up to 10 quarters with sales, expenses, operating_profit, other_income, depreciation, interest, pbt, tax, net_profit, eps) and `file_date`. `status(symbol) -> {"exists", "file_date", "stale": bool}` with stale when older than 30 days. `load_screen(name) -> list[dict]`.
- Fixtures: real exports supplied by the owner (one non-financial, one bank, one screen). Parsing must be by row labels, not fixed cell positions.
- Tests: `test_load_nonfin_contract_keys`, `test_load_bank_is_financial`, `test_quarters_ten_rows`, `test_missing_file_status`, `test_stale_after_30_days`, `test_screen_rows`.
- Skills that need fundamentals tell the owner exactly which file to export when it is missing or stale, then continue with what is available, labelled.

### Task A3 (replaces Task 10): news-check via web
- `engine/news.py` keeps `classify()` (same labels, severity, route) working on items from any source; drop `announcements()`. SKILL.md: WebSearch the last 90 days for announcements and orders (rating changes, auditor changes, SEBI orders, pledges, deals) and last 30 days of headlines from the listed outlets; Claude builds the items list, runs the CLI to classify, and states "coverage is partial: from media and company sources, not NSE's filing feed".

### Task A4 (replaces Task 11): results-analyst from Screener quarters
- `results.analyse(symbol)` uses `screener_import.load()["quarters"]` for YoY, QoQ, 8-quarter trend and the same quality flags and verdict rule. If the export predates the latest results (WebSearch finds a newer results date), the skill WebFetches the company's results press release and passes the newest quarter's numbers in via `--latest-quarter-file`. `audit_modified` comes from WebSearch for "qualified opinion"/"emphasis of matter" in the results coverage; when not checked, it is `None` and the output says so.

### Task A5 (changes Task 12 and 14): stock-check and planner wiring
- stock-check uses `screener_import.load()` for fundamentals and peers (peers from Screener's industry field among the owner's exported files, plus a WebSearch peer list when fewer than 3 exports exist).
- `planner.candidates()` gets its universe and fundamentals from `screener_import.load_screen(name)`; SKILL.md tells the owner which Screener screen to run and export (query given in `knowledge/rules.md`: ROCE > 15 for 10 years average, debt/equity < 1, market cap > ₹5,000 crore).

### Phase 2/3 effects
- smart-money (Task 18): insider trades and bulk/block deals come from WebSearch of media and data sites; shareholding changes from the Screener export when present. Traction labels carry a "partial data" note.
- events-calendar (Task 25) and concall-analyst (Task 24): WebSearch/WebFetch of company IR pages and media.
