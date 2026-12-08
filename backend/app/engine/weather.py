"""A short forecast for harvested produce at the farmer's approximate location."""
import math
from collections import OrderedDict
from datetime import date, timedelta
from threading import Lock
from time import monotonic

import httpx


_URL = "https://api.open-meteo.com/v1/forecast"
_DAYS = 3
# A product threshold for exposure to rain, not an official severe-weather category.
RAIN_MM = 10
_cache: OrderedDict = OrderedDict()
_lock = Lock()


def _assessment(data, days):
    if not isinstance(data, dict):
        return {"status": "unavailable"}
    daily, units = data.get("daily"), data.get("daily_units")
    if not isinstance(daily, dict) or not isinstance(units, dict) or units.get("precipitation_sum") != "mm":
        return {"status": "unavailable"}
    amounts = daily.get("precipitation_sum")
    if (daily.get("time") != days or not isinstance(amounts, list) or len(amounts) != len(days)
            or not all(type(n) in (float, int) and 0 <= n and math.isfinite(n) for n in amounts)):
        return {"status": "unavailable"}
    for day, mm in zip(days, amounts):
        if mm >= RAIN_MM:
            return {"status": "rain", "risk_date": day, "rain_mm": mm}
    return {"status": "clear"}


def forecast(client: httpx.Client | None, origin: dict | None, today: date) -> dict:
    days = [(today + timedelta(days=i)).isoformat() for i in range(_DAYS)]
    basis = {"source": "Open-Meteo", "from_date": days[0], "to_date": days[-1]}
    lat, lon = (origin or {}).get("lat"), (origin or {}).get("lon")
    if (client is None or type(lat) not in (int, float) or type(lon) not in (int, float)
            or not -90 <= lat <= 90 or not -180 <= lon <= 180):
        return {**basis, "status": "unavailable"}
    # Neighbouring farms share a grid cell. The provider doesn't need the farmer's precise pin.
    lat, lon = round(lat, 1), round(lon, 1)
    key = (lat, lon, today)
    with _lock:
        cached = _cache.get(key)
        if cached and monotonic() < cached[0]:
            _cache.move_to_end(key)
            return {**basis, **cached[1]}

    try:
        resp = client.get(_URL, params={"latitude": lat, "longitude": lon, "daily": "precipitation_sum",
                                        "forecast_days": _DAYS, "timezone": "Asia/Kolkata"}, timeout=2)
        resp.raise_for_status()
        result = _assessment(resp.json(), days)
    except (httpx.HTTPError, ValueError, OverflowError):
        result = {"status": "unavailable"}

    with _lock:
        ttl = 60 if result["status"] == "unavailable" else 3600
        _cache[key] = (monotonic() + ttl, result)
        _cache.move_to_end(key)
        if len(_cache) > 256:
            _cache.popitem(last=False)
    return {**basis, **result}
