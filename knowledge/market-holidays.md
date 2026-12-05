# NSE trading holidays (weekday closures, equity segment)

NSE's holiday API is blocked, so this list is kept by hand and read by `engine/alerts.py`.
Never add a date that is not verified from an official or widely matching source.

- 2026: verified 2026-12-05 against BSE (bseindia.com/static/markets/marketinfo/listholi) and StockGro/Tick2Trade lists (16 weekday holidays). Weekend holidays are omitted (already skipped).
- 2027: NSE had not published its circular as of 2026-12-05 (normally issued in December); unofficial lists disagree. Left empty on purpose. Add dates once NSE publishes. Until then the daily job simply runs on a holiday and finds no new prices.

```yaml
holidays:
  "2026":
    - 2026-01-15
    - 2026-01-26
    - 2026-03-03
    - 2026-03-26
    - 2026-03-31
    - 2026-04-03
    - 2026-04-14
    - 2026-05-01
    - 2026-05-28
    - 2026-06-26
    - 2026-09-14
    - 2026-10-02
    - 2026-10-20
    - 2026-11-10
    - 2026-11-24
    - 2026-12-25
  "2027": []
```
