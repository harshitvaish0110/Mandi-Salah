"""Unit conversions. Prices are always Rs per quintal internally; 1 quintal = 100 kg."""
KG_PER_QUINTAL = 100.0
KG_PER_TONNE = 1000.0
DEFAULT_BAG_KG = 50.0  # a potato bori is commonly 50 kg; ASSUMPTION, the farmer can state his bag size

UNIT_ALIASES = {
    "quintal": "qtl", "quintals": "qtl", "qtl": "qtl", "kuntal": "qtl", "kwintal": "qtl",
    "क्विंटल": "qtl", "क्विन्टल": "qtl", "कुंतल": "qtl", "कुन्तल": "qtl", "कुंटल": "qtl", "कुन्टल": "qtl",
    "kg": "kg", "kilo": "kg", "kilogram": "kg", "किलो": "kg",
    "tonne": "tonne", "ton": "tonne", "tonnes": "tonne", "टन": "tonne",
    "bag": "bag", "bags": "bag", "bori": "bag", "bora": "bag", "बोरी": "bag", "बोरा": "bag",
}

_REPORTED_MASS_UNITS = {
    "quintal": "quintal", "quintals": "quintal", "qtl": "quintal", "qtls": "quintal",
    "kg": "kg", "kilogram": "kg", "kilograms": "kg",
    "mt": "tonne", "tonne": "tonne", "tonnes": "tonne", "metric ton": "tonne", "metric tons": "tonne",
    "metric tonne": "tonne", "metric tonnes": "tonne",
}


def reported_mass_unit(label: object) -> str | None:
    """Market reports must specify a mass unit. A package count does not establish its weight."""
    return _REPORTED_MASS_UNITS.get(" ".join(label.lower().split())) if isinstance(label, str) else None


def canonical_unit(unit: str) -> str:
    try:
        return UNIT_ALIASES[unit.strip().lower()]
    except KeyError:
        raise ValueError(f"unknown unit: {unit!r}") from None


def to_quintals(qty: float, unit: str, bag_kg: float = DEFAULT_BAG_KG) -> float:
    u = canonical_unit(unit)
    if qty < 0:
        raise ValueError("quantity can't be negative")
    kg = {"qtl": qty * KG_PER_QUINTAL, "kg": qty, "tonne": qty * KG_PER_TONNE, "bag": qty * bag_kg}[u]
    return kg / KG_PER_QUINTAL


def tonnes_to_quintals(t: float) -> float:
    return t * KG_PER_TONNE / KG_PER_QUINTAL


def rs_per_qtl_to_rs_per_kg(p: float) -> float:
    return p / KG_PER_QUINTAL
