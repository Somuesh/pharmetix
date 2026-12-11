"""Deterministic safety rules. The rule data in this prototype is synthetic demo data (see seed.py)."""
from sqlalchemy.orm import Session
from ..models import InteractionRule, Medicine, Customer

SEV = {"Critical": 4, "High": 3, "Moderate": 2, "Info": 1}
NEEDS_REVIEW = {"Critical", "High"}


def check(db: Session, meds: list[Medicine], customer: Customer | None) -> list[dict]:
    rules = db.query(InteractionRule).all()
    ing_of = {m.id: {i.ingredient for i in m.ingredients} for m in meds}
    all_ings = set().union(*ing_of.values()) if meds else set()
    out = []
    for r in rules:
        if r.a in all_ings and r.b in all_ings:
            out.append({"key": f"rule:{r.id}", "type": "interaction", "severity": r.severity, "title": f"{r.a.title()} + {r.b.title()}",
                        "text": r.text, "source": r.source, "version": r.version})
    seen: dict[str, list[str]] = {}
    for m in meds:
        for i in ing_of[m.id]:
            seen.setdefault(i, []).append(m.name)
    for ing, names in seen.items():
        if len(names) > 1:
            out.append({"key": f"dup:{ing}", "type": "duplicate_ingredient", "severity": "Moderate", "title": f"{ing.title()} appears {len(names)}x",
                        "text": f"More than one product contains {ing}: {', '.join(names)}.", "source": "ingredient overlap", "version": "n/a"})
    if customer:
        for al in customer.allergies or []:
            for m in meds:
                if al.lower() in ing_of[m.id] or al.lower() in set((m.therapeutic_class or "").lower().split("-")):
                    out.append({"key": f"alg:{al.lower()}:{m.id}", "type": "allergy", "severity": "Critical", "title": f"Allergy: {al.title()}",
                                "text": f"{customer.name} has a recorded {al} allergy; {m.name} matches.", "source": "patient record", "version": "n/a"})
    return sorted(out, key=lambda a: -SEV[a["severity"]])
