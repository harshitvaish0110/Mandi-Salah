"""Compare a farmer's load with recent, reported daily crop arrivals at each candidate mandi."""
from collections import defaultdict
from datetime import date, timedelta
from math import isfinite
from statistics import median

from .. import crops
from . import units

WINDOW_DAYS = 14
MIN_DAYS = 3
MAX_AGE_DAYS = 7

_SOURCES = {"agmarknet": "Agmarknet", "ceda": "CEDA Agri Market Data", "datagov": "data.gov.in",
            "enam": "e-NAM", "upkrishivipran": "UP Krishi Vipran"}
_PRODUCTS = {
    "upkrishivipran.white_potato": ("potato", "white", {"en": "White potato", "hi": "सफेद आलू"}),
    "upkrishivipran.red_onion": ("onion", "red", {"en": "Red onion", "hi": "लाल प्याज"}),
    "upkrishivipran.common_paddy": ("paddy", "common", {"en": "Common paddy", "hi": "सामान्य धान"}),
}


def compare(con, crop: str, markets, today: date, qty_qtl: float, variety: str | None = None) -> dict:
    results = dict.fromkeys(markets)
    # Arrival rows have no variety. A feed commodity shared by two crops cannot establish either crop's total.
    shared = {name for key, spec in crops.all_crops().items() if key != crop for name in spec["commodities"]}
    names = [name for name in crops.commodities(crop) if name not in shared]
    if not results or not names:
        return results
    dates = [(today - timedelta(days=i)).isoformat() for i in range(WINDOW_DAYS)]
    # Discrete dates let SQLite use all three leading columns of the quantities primary key.
    rows = con.execute(
        f"SELECT market, date, quantity, unit, source FROM quantities WHERE date IN ({','.join('?' * len(dates))}) "
        f"AND market IN ({','.join('?' * len(results))}) AND commodity IN ({','.join('?' * len(names))})",
        [*dates, *results, *names],
    )
    reports = defaultdict(lambda: defaultdict(set))
    for market, day, value, unit, source in rows:
        mass = units.reported_mass_unit(unit)
        product = _PRODUCTS.get(source)
        if product and (crop != product[0] or variety and variety != product[1]):
            continue
        if not mass or (source not in _SOURCES and not product) or not isinstance(value, (int, float)) or not isfinite(value) or value < 0:
            continue
        qtl = units.to_quintals(value, mass)
        if isfinite(qtl):
            reports[market, source][day].add(qtl)

    for (market, source), by_day in sorted(reports.items()):
        # Spelling aliases can duplicate a day's total. A disagreement has no safe sum.
        daily = {day: next(iter(amounts)) for day, amounts in by_day.items() if len(amounts) == 1}
        if len(daily) < MIN_DAYS:
            continue
        last = max(daily)
        if last < dates[MAX_AGE_DAYS]:
            continue
        # Platform arrivals and whole-market arrivals can cover different lots. Choose one series by coverage.
        previous = results[market]
        if previous and (len(daily), last) <= (previous["days"], previous["last_date"]):
            continue
        typical = median(daily.values())
        results[market] = {"typical_qtl": typical, "days": len(daily), "first_date": min(daily),
                           "last_date": last, "source": _SOURCES[source.split(".")[0]],
                           "above_typical": qty_qtl > typical}
        if source in _PRODUCTS:
            results[market]["reported_product"] = _PRODUCTS[source][2]
    return results
