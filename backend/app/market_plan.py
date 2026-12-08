"""A structured market comparison. Reuse the selling engine without an AI question; a plan for a load is logged
like the mandi page's (channel market_plan), and prices without a load carry the engine's out-of-line flag."""
import json
import uuid
from datetime import date
from statistics import median
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from . import crops, db
from .collectors.http import make_client
from .engine import geo, lookup, msp
from .engine.decide import decide, MAX_CANDIDATES, RADIUS_KM, UNUSUAL, today_ist
from .language import compose, rules_parser
from .language.slots import Slots


router = APIRouter()


class MarketRequest(BaseModel):
    crop: str
    district: str = Field(default="", max_length=100)
    village: str = Field(default="", max_length=100)
    lat: float | None = Field(default=None, ge=-90, le=90)
    lon: float | None = Field(default=None, ge=-180, le=180)
    quantity: float | None = Field(default=None, gt=0, le=10000)
    unit: Literal["qtl", "kg", "tonne", "bag"] = "qtl"
    variety: str | None = None
    vehicle: Literal["pickup", "truck", "tractor_trolley"] | None = None
    transport_x: float | None = Field(default=None, ge=0.1, le=10)
    storage_exposure: Literal["exposed", "covered"] | None = None


def market_plan(con, client, req: MarketRequest, today: date):
    if req.crop not in crops.keys() or (req.variety and req.variety not in crops.varieties(req.crop)):
        raise HTTPException(422, "Unknown crop or variety")
    if (req.lat is None) != (req.lon is None):
        raise HTTPException(422, "Both coordinates are needed")
    district = req.district.strip()
    if district:
        district = rules_parser.parse(district).district or district
    if req.lat is not None:
        origin = {"lat": req.lat, "lon": req.lon, "label": "GPS", "how": "device"}
    else:
        origin = geo.locate(con, client, req.village.strip() or None, district or None)
    if not origin:
        raise HTTPException(422, "Starting place could not be located")

    facts = None
    nearby = []
    if req.quantity is not None:
        slots = Slots(**req.model_dump(exclude={"lat", "lon", "district"}), district=district or None)
        facts = decide(con, slots, today=today, origin=origin, client=client, check_weather=True)
        record = json.loads(json.dumps({"facts": facts}, default=str, ensure_ascii=False))
        con.execute("INSERT INTO advice_log VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (uuid.uuid4().hex[:12], db.now_utc(), "market_plan", None, slots.model_dump_json(),
                     json.dumps(record, ensure_ascii=False), "rules"))
        con.commit()
        # The calendar has its own UI. Send only fields needed to render market choices.
        facts.pop("calendar", None)
        markets = [o["market"] for o in facts.get("options", [])]
    else:
        prices = lookup.latest_prices(con, req.crop, today)
        labels = crops.variety_labels(req.crop, req.variety)
        choices = []
        for p in prices:
            distance = geo.haversine_km(origin["lat"], origin["lon"], p["lat"], p["lon"])
            classes = {k: v for k, v in p["classes"].items() if not labels or k.partition("|")[0] in labels}
            if distance <= RADIUS_KM and classes and (not req.variety or labels):
                choices.append((distance, p["market"], p, classes))
        candidates = sorted(choices, key=lambda item: item[:2])[:MAX_CANDIDATES]
        roads = geo.road_km(con, client, origin, [item[2] for item in candidates])
        for _, market, p, classes in candidates:
            km, how = roads[market]
            nearby.append({**{k: p[k] for k in ("market", "date", "district", "lat", "lon")},
                           "price": median(classes.values()) if req.variety else p["modal_price"], "classes": classes, "road_km": km, "distance_how": how})
        # the engine's two checks, as decide() runs them: a gross slip against UP's median for the class, then
        # more than 40% off the median of the sound nearby prices (with at least 3 of them)
        slip = lookup.class_slips(msp.msp_status(req.crop, today, req.variety, district or None).get("has_msp", False),
                                  prices)
        for n in nearby:
            n["unusual"] = any(slip(c, v) for c, v in n["classes"].items())
        sound = [n["price"] for n in nearby if not n["unusual"]]
        mid = median(sound) if sound else 0
        for n in nearby:
            n["unusual"] = n["unusual"] or (len(sound) >= 3 and abs(n["price"] / mid - 1) > UNUSUAL)
        markets = [p["market"] for p in nearby]
    return {"crop": req.crop, "today": today, "origin": origin, "facts": facts, "nearby": nearby,
            "names_hi": {market: compose.mandi_name(market, "hi") for market in markets}}


@router.post("/api/market-plan")
def nearby_markets(body: MarketRequest):
    con = db.connect()
    try:
        with make_client(12) as client:
            return market_plan(con, client, body, today_ist())
    finally:
        con.close()
