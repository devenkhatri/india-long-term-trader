# Task 24 report: concall-analyst
- engine/concall.py: save_transcript, extract_text (pypdf), previous, save_summary (validation), transcript_path; CLI concall-save/-text/-summary-save/-previous (registered in cli.py).
- .claude/skills/concall-analyst/SKILL.md (web sources, R25); stock-check and portfolio-review call it optionally after results-analyst.
- Tests: tests/test_concall.py, 8 tests; RED captured (collection error, module missing) before implementation. Full suite 581 passed.
- Judgment calls: quarter label is calendar quarter reported (default = quarter before call date); `quarter`/`date` optional args added to save_transcript; previous() = latest earlier quarter with a summary; text input may be plain text or file path.
- Concern: pypdf extraction quality on real transcripts not tested live.
