"""Daily platform arrivals from the public e-NAM report, https://enam.gov.in/trading-details."""
import math
import re
from collections import defaultdict
from datetime import date, datetime

from .. import crops, db
from ..engine.units import reported_mass_unit
from .http import request_with_retry


URL = "https://enam.gov.in/Ajax_ctrl/trade_data_list"


def fetch(client, start: date, end: date) -> dict:
    form = {"language": "en", "stateName": "UTTAR PRADESH", "apmcName": "-- Select APMCs --",
            "commodityName": "-- Select Commodity --", "fromDate": start.isoformat(), "toDate": end.isoformat()}
    response = request_with_retry(client, "POST", URL, data=form, timeout=15, max_retries=1,
                                  headers={"X-Requested-With": "XMLHttpRequest", "Referer": "https://enam.gov.in/trading-details"})
    response.raise_for_status()
    return response.json()


def _key(name):
    return " ".join(str(name or "").casefold().split())


def _market(name):
    return _key(name).removesuffix(" apmc")


def _commodity_names():
    labels = defaultdict(set)
    for crop in crops.keys():
        for name in crops.commodities(crop):
            labels[_key(name)].add((crop, name))
    names = {key: next(iter(options))[1] for key, options in labels.items() if len(options) == 1}
    # e-NAM's bare 'Paddy' doesn't distinguish common from basmati. Accept only explicit types.
    names.pop("paddy", None)
    names.update({"paddy(common)": "Paddy", "paddy (common)": "Paddy", "paddy (basmati)": "Paddy(Basmati)"})
    return names


def _reading(row):
    unit = reported_mass_unit(row.get("Commodity_Uom"))
    value = str(row.get("commodity_arrivals")).strip()
    if not unit or not re.fullmatch(r"(?:\d+|\d{1,3}(?:,\d{3})+)(?:\.\d+)?", value):
        return None
    amount = float(value.replace(",", ""))
    return (amount, unit) if math.isfinite(amount) else None


def store(con, report, start: date, end: date) -> int:
    if not isinstance(report, dict) or str(report.get("status")) != "200" or not isinstance(report.get("data"), list):
        raise ValueError("e-NAM did not return a successful trading report")
    markets = defaultdict(list)
    for name, in con.execute("SELECT name FROM mandis"):
        markets[_market(name)].append(name)
    commodities = _commodity_names()
    observations = {}
    for row in report["data"]:
        if not isinstance(row, dict) or _key(row.get("state")) != "uttar pradesh":
            continue
        names = markets.get(_market(row.get("apmc")), [])
        commodity = commodities.get(_key(row.get("commodity")))
        if len(names) != 1 or not commodity:
            continue
        try:
            day = datetime.fromisoformat(row["created_at"]).date()
        except (KeyError, ValueError, TypeError):
            continue
        if not start <= day <= end:
            continue
        key = day.isoformat(), names[0], commodity
        reading = _reading(row)
        # The dashboard gives day totals, not additive lots. An ambiguous total is unusable.
        observations[key] = reading if observations.get(key, reading) == reading else None
    pulled = db.now_utc()
    with con:
        con.executemany("DELETE FROM quantities WHERE date=? AND market=? AND commodity=? AND source='enam'",
                        (k for k, v in observations.items() if v is None))
        rows = [(*k, *v, pulled) for k, v in observations.items() if v is not None]
        con.executemany("INSERT OR REPLACE INTO quantities (date,market,commodity,quantity,unit,source,pulled_at) "
                        "VALUES (?,?,?,?,?,'enam',?)", rows)
    return len(rows)
