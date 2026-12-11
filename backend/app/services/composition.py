"""Deterministic composition parsing. Exact-match logic never uses AI."""
import re
from decimal import Decimal

_UNIT_TO_MG = {"mg": Decimal(1), "g": Decimal(1000), "mcg": Decimal("0.001"), "µg": Decimal("0.001"), "ug": Decimal("0.001")}
_PAREN = re.compile(r"\s*\(\s*(\d+(?:\.\d+)?\s*(?:mg|g|mcg|µg|ug|iu|ml|%)?)\s*\)\s*$", re.I)
_PART = re.compile(r"^\s*(?P<name>[A-Za-z][A-Za-z0-9 \-\(\)/]*?)\s+(?P<val>\d+(?:\.\d+)?)\s*(?P<unit>mg|g|mcg|µg|ug|iu|ml|%)?\s*$", re.I)


# Well-known naming differences (USAN/BAN/INN spellings of the same substance). Extend only from a reviewed source.
SYNONYMS = {"acetaminophen": "paracetamol", "albuterol": "salbutamol", "epinephrine": "adrenaline", "norepinephrine": "noradrenaline",
            "amoxycillin": "amoxicillin", "cephalexin": "cefalexin", "furosemide": "frusemide", "rifampin": "rifampicin"}


def canon(name: str) -> str:
    n = name.strip().lower()
    return SYNONYMS.get(n, n)


def parse_composition(text: str) -> list[dict]:
    """'Paracetamol 650 mg + Caffeine 50 mg' -> [{'ingredient','amount_mg','unit'}]. Raises ValueError on bad input."""
    parts = [_PAREN.sub(r" \1", p) for p in re.split(r"\s*\+\s*|\s*;\s*", text or "") if p.strip()]
    if not parts:
        raise ValueError("Composition is empty")
    out = []
    for p in parts:
        m = _PART.match(p)
        if not m:
            raise ValueError(f"Cannot read composition part: '{p.strip()}' (expected e.g. 'Paracetamol 650 mg')")
        unit = (m["unit"] or "mg").lower()
        val = Decimal(m["val"])
        if unit in _UNIT_TO_MG:
            out.append({"ingredient": canon(m["name"]), "amount_mg": (val * _UNIT_TO_MG[unit]).normalize(), "unit": "mg"})
        else:  # IU, ml, % are kept in their own unit and never converted
            out.append({"ingredient": canon(m["name"]), "amount_mg": val.normalize(), "unit": unit})
    return out


def composition_key(ings: list[dict], form: str, route: str, release: str) -> str:
    parts = sorted(f"{i['ingredient']}:{Decimal(i['amount_mg']).normalize():f}{i['unit']}" for i in ings)
    return "|".join(["+".join(parts), form.lower().strip(), route.lower().strip(), release.lower().strip()])
