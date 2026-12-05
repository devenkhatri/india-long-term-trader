# India long-term trader

Claude Code skills plus a Python engine for long-term investing in Indian equities and funds. Personal research tool, not SEBI-registered advice.

## Layout
- `engine/` Python package. CLI: `uv run python -m engine <command>`; each command prints one JSON object `{ok, data, sources, warnings}` (errors: `ok: false, error`, exit 1). Register commands with `@cli.command(name)` in `engine/cli.py`.
- `knowledge/rules.md` all thresholds in one yaml block. Read via `engine.rules.get("dotted.key")`; never hard-code thresholds.
- `data/` local state (git-ignored), override with `INVEST_DATA_DIR`. Use `engine.store`.
- `docs/design/` design spec. `tests/` pytest (`uv run pytest -q`; network tests marked `live` are skipped by default).

## Safety rules
- Never place a broker order except through the order-desk skill.
- `order_mode` defaults to `paper`. Orders are delivery (CNC), LIMIT only.
- Approval is the owner's own typed message, as the whole message (`yes, place these`). Claude never types or simulates it. A mode change cancels all approvals. Hooks (gate, write guard, prompt capture) are speed bumps, not a sandbox: see Residual risk in the order-desk skill. Going live (the owner's own steps): `docs/going-live.md`.
- Every recommendation ends with: `Personal research tool, not SEBI-registered advice.`
