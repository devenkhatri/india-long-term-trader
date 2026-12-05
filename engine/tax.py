"""Capital gains tax on listed equity: STCG/LTCG, exemption, cess, FY helper."""
from datetime import date

from engine import rules


def fy_of(d: date) -> str:
    start = d.year if d.month >= 4 else d.year - 1
    return f"{start}-{(start + 1) % 100:02d}"


def gain_tax(buy_date: date, sell_date: date, gain: float, ltcg_used_this_fy: float = 0) -> dict:
    held = (sell_date - buy_date).days
    long_term = held > rules.get("tax.ltcg_holding_days")
    days_to = 0 if long_term else rules.get("tax.ltcg_holding_days") + 1 - held
    if long_term:
        exemption_left = max(0.0, rules.get("tax.ltcg_exemption") - ltcg_used_this_fy)
        taxable = max(0.0, gain - exemption_left)
        rate = rules.get("tax.ltcg_rate")
    else:
        taxable = max(0.0, gain)
        rate = rules.get("tax.stcg_rate")
    tax = taxable * rate * (1 + rules.get("tax.cess"))
    return {"type": "LTCG" if long_term else "STCG", "held_days": held, "gain": gain,
            "taxable": taxable, "tax": tax, "days_to_ltcg": days_to, "fy": fy_of(sell_date)}
