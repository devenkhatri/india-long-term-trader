"""Investor profile: risk band derived from six plain answers."""
import json
from datetime import date

from engine import cli, rules, store

FILE = "profile.json"
REACTIONS = ("sell", "hold", "buy_more")
REQUIRED = ("goal", "horizon_years", "emergency_fund", "fall_30_reaction",
            "tax_slab_pct", "exclusions")


def _validate(a: dict) -> None:
    missing = [k for k in REQUIRED if k not in a]
    if missing:
        raise ValueError(f"missing answers: {missing}")
    if a["fall_30_reaction"] not in REACTIONS:
        raise ValueError(f"fall_30_reaction must be one of {REACTIONS}")
    if not isinstance(a["horizon_years"], (int, float)) or isinstance(a["horizon_years"], bool):
        raise ValueError("horizon_years must be a number")
    if not isinstance(a["exclusions"], list):
        raise ValueError("exclusions must be a list")


def derive_band(answers: dict) -> str:
    _validate(answers)
    horizon = answers["horizon_years"]
    reaction = answers["fall_30_reaction"]
    if horizon < rules.get("profile.conservative_below_years") or reaction == "sell":
        return "Conservative"
    if horizon >= rules.get("profile.growth_from_years") and reaction == "buy_more":
        return "Growth"
    return "Balanced"


def save(answers: dict) -> dict:
    prof = {**answers, "band": derive_band(answers), "saved_at": date.today().isoformat()}
    store.write_json(FILE, prof)
    return prof


def load() -> dict | None:
    prof = store.read_json(FILE)
    if not prof:
        return None
    try:
        saved = date.fromisoformat(prof["saved_at"])
    except (KeyError, ValueError):
        return None
    age_days = (date.today() - saved).days
    if age_days > rules.get("profile.refresh_months") * 30.4375:
        return None
    return prof


def limits(band: str) -> dict:
    return rules.get(f"planner.allocations.{band}")


@cli.command("profile-show")
def _show(argv: list[str]) -> None:
    prof = load()
    if prof is None:
        cli.emit({"profile": None}, warnings=["no saved profile, or it is older than the refresh period"])
        return
    cli.emit({"profile": prof, "limits": limits(prof["band"])})


@cli.command("profile-save")
def _save(argv: list[str]) -> None:
    if len(argv) != 2 or argv[0] != "--json":
        cli.fail("usage: profile-save --json <file>")
    try:
        with open(argv[1], encoding="utf-8") as f:
            answers = json.load(f)
        prof = save(answers)
    except (OSError, ValueError) as e:
        cli.fail(f"could not save profile: {e}")
    cli.emit({"profile": prof, "limits": limits(prof["band"])})
