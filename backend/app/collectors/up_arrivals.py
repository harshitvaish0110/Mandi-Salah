"""Daily arrivals from the UP Agricultural Marketing Directorate's public centre report."""
import math
import re
from datetime import date, timedelta

from .. import db
from .http import request_with_retry

URL = "https://www.upkrishivipran.in/Default.aspx/GetHomeCenterBhavDetails"
CENTRES = {
    "ct_Barabanki": ("Barabanki APMC", "Barabanki"),
    "ct_Lucknow": ("Lucknow APMC", "Lucknow"),
    "ct_Safdarganj": ("Safdarganj APMC", "Barabanki"),
}
SOURCE = "upkrishivipran"
# The portal lists individual products. Keep specific colours/types in distinct series.
PRODUCTS = {
    "01": {"धान कॉमन": ("Paddy", SOURCE + ".common_paddy")},
    "05": {
        "आलू (सफेद)": ("Potato", SOURCE + ".white_potato"),
        "प्याज (लाल)": ("Onion", SOURCE + ".red_onion"),
        "लहसुन": ("Garlic", SOURCE),
        "अदरक": ("Ginger(Green)", SOURCE),
        "हरी (मिर्च)": ("Green Chilli", SOURCE),
    },
}


def fetch(client, day: date, centre: str, group: str) -> list:
    # The portal's Default.js displays aavakRate beneath "आवक (कुंतल में)" for this endpoint.
    response = request_with_retry(client, "POST", URL, max_retries=1, timeout=12,
                                  json={"BhavDate": day.strftime("%d/%m/%Y"), "CentreCode": centre,
                                        "SpeciesGroupCode": group})
    response.raise_for_status()
    data = response.json()
    if not isinstance(data, dict) or not isinstance(data.get("d"), list):
        raise ValueError("UP Krishi Vipran returned an invalid centre report")
    return data["d"]


def _readings(rows, centre, group):
    readings = {}
    for row in rows:
        if not isinstance(row, dict) or row.get("UID") != centre or row.get("MainProductCode") != group:
            raise ValueError("UP Krishi Vipran report did not match the requested centre and crop group")
        product = PRODUCTS[group].get(str(row.get("ProductName") or "").strip())
        if product is None:
            continue
        raw = str(row.get("aavakRate", "")).strip()
        value = float(raw) if re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", raw) else None
        if value is not None and not math.isfinite(value):
            value = None
        # The same product twice can be a repeated report. A conflict cannot establish its arrival total.
        readings[product] = value if readings.get(product, value) == value else None
    return {product: value for product, value in readings.items() if value is not None}


def refresh(con, client, end: date, *, days: int | None = None) -> int:
    """Backfill seven days per new centre/group, then refresh yesterday, today and short gaps."""
    if days is not None and not 1 <= days <= 14:
        raise ValueError("UP arrival refresh must cover 1 to 14 days")
    centres = {centre: market for centre, (market, district) in CENTRES.items()
               if con.execute("SELECT 1 FROM mandis WHERE name=? AND district=?", (market, district)).fetchone()}
    if not centres:
        return 0
    reports = []
    for centre, market in centres.items():
        for group, products in PRODUCTS.items():
            window = days
            if window is None:
                # Limit the search to relevant recent dates even with several years in the DB.
                previous = con.execute(
                    f"SELECT max(date) FROM quantities WHERE date BETWEEN ? AND ? AND market=? AND "
                    f"(commodity,source) IN ({','.join('(?,?)' for _ in products)})",
                    [(end - timedelta(days=6)).isoformat(), end.isoformat(), market,
                     *(part for pair in products.values() for part in pair)],
                ).fetchone()[0]
                window = max(2, (end - date.fromisoformat(previous)).days + 1) if previous else 7
            for offset in range(window):
                day = end - timedelta(days=offset)
                readings = _readings(fetch(client, day, centre, group), centre, group)
                reports.append((day.isoformat(), market, products.values(), readings))

    # A failed fetch keeps previously verified dates intact. A successful correction replaces that report.
    pulled_at = db.now_utc()
    count = 0
    with con:
        for day, market, products, readings in reports:
            con.executemany("DELETE FROM quantities WHERE date=? AND market=? AND commodity=? AND source=?",
                            [(day, market, commodity, source) for commodity, source in products])
            con.executemany("INSERT INTO quantities (date,market,commodity,quantity,unit,source,pulled_at) "
                            "VALUES (?,?,?,?,'quintal',?,?)",
                            [(day, market, commodity, value, source, pulled_at)
                             for (commodity, source), value in readings.items()])
            count += len(readings)
    return count
