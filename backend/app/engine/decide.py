"""Slots -> the facts an answer is built from. Every number in an answer comes from here, never from the LLM.

Steps: locate the farmer -> each nearby mandi's latest price -> road km -> net take-home for the load -> rank.
"Move" only when the best mandi beats the nearest by at least the configured gain; otherwise sell at the nearest.
Then: would waiting HORIZON days beat selling now? (forecast.py, from past price moves at this mandi and season.)
Then, while the government buys this crop at MSP in the farmer's district: would its purchase centre pay more?
"""
import math
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from statistics import median

from .. import crops
from . import arrivals, forecast, geo, lookup, msp, rules, takehome, units, weather

IST = timezone(timedelta(hours=5, minutes=30))
RADIUS_KM = 100        # straight line; farther mandis are rarely worth the trip
MAX_CANDIDATES = 8     # caps OSRM work per answer
UNUSUAL = 0.4          # a price more than 40% off the nearby median gets flagged for checking


def today_ist() -> date:
    return datetime.now(IST).date()


def decide(con, slots, *, today: date, origin: dict | None = None, client=None, rule_overrides: dict | None = None,
           baseline: str | None = None, weigh_msp: bool = True, check_weather: bool = False,
           mandis_only: bool = False, full_load_qtl: float | None = None) -> dict:
    """slots must have crop and quantity. origin: {lat, lon, label, how}, else located from village/district.
    rule_overrides: trial values for the `decision` rules, used only by the backtest's calibration.
    baseline: the mandi every other is compared against (default: the nearest one), e.g. the mandi an official opened.
    weigh_msp: compare a government purchase centre at MSP too (the backtest turns it off: its evidence is mandi
    against mandi, and the purchase windows in the rules are this season's only)."""
    if slots.intent == "msp" and slots.quantity is None:   # MSP alone; with a load, the full answer weighs MSP too
        return msp_only(con, slots, today, origin, client)
    qty = units.to_quintals(slots.quantity, slots.unit or "qtl")
    origin = origin or geo.locate(con, client, village=slots.village, district=slots.district)
    district = slots.district
    base = {"crop": slots.crop, "qty_qtl": qty, "origin": origin, "today": today.isoformat(),
            "window_days": lookup.WINDOW_DAYS}
    if not origin:
        return {**base, "action": "no_location", "msp": msp.msp_status(slots.crop, today, slots.variety, district)}

    prices = lookup.latest_prices(con, slots.crop, today)
    for p in prices:
        p["straight_km"] = geo.haversine_km(origin["lat"], origin["lon"], p["lat"], p["lon"])
    prices.sort(key=lambda p: p["straight_km"])
    # nothing within reach is "no recent price near you", never a far-off mandi the farmer would not drive to
    in_reach = [p for p in prices if p["straight_km"] <= RADIUS_KM]
    # The farmer's variety: compared on it where mandis within reach report it. Where none does (or the feed never
    # names it, like Chipsona), the usual class is compared and the answer says so: no variety price is guessed.
    wanted = crops.variety_labels(slots.crop, slots.variety)
    of_variety = lambda c: c.partition("|")[0] in wanted
    with_variety = [p for p in in_reach if any(map(of_variety, p["classes"]))] if wanted else []
    cands = (with_variety or in_reach)[:MAX_CANDIDATES]
    district = district or (cands[0]["district"] if cands else None)
    msp_info = msp.msp_status(slots.crop, today, slots.variety, district)
    if not cands:
        return {**base, "action": "no_price", "msp": msp_info}

    km = geo.road_km(con, client, origin, cands)
    # Like for like: judge every mandi on one variety-and-grade class, the one the farmer's nearest mandi trades
    # (of its classes, the one most nearby mandis also report). A mandi whose "Paddy(Common)" rows are Basmati is
    # not a better offer for common paddy, so a mandi without that class drops out of the comparison.
    nearest_p = next((p for p in cands if p["market"] == baseline), None) or min(cands, key=lambda p: km[p["market"]][0])
    reach = lambda c: sum(c in p["classes"] for p in cands)
    allowed = of_variety if with_variety else (lambda c: True)
    cls = max((c for c in nearest_p["classes"] if allowed(c)), key=lambda c: (reach(c), nearest_p["class_rows"][c], c))
    cands = [{**p, "modal_price": p["classes"][cls], "price_class": lookup.class_label(cls), "cls": cls}
             for p in cands if cls in p["classes"]]
    fleet, ch = fleet_for(slots), takehome.charges()

    def quote(price, quantity, dist):
        v = fleet[slots.vehicle] if slots.vehicle else min(
            fleet.values(), key=lambda v: takehome.transport_cost(quantity, v, dist))
        return {**takehome.net_take_home(price, quantity, v, dist, ch), "vehicle": v.key}

    volumes = arrivals.compare(con, slots.crop, [p["market"] for p in cands], today, qty, slots.variety)
    options = []
    for p in cands:
        dist, how = km[p["market"]]
        options.append({**p, **quote(p["modal_price"], qty, dist),
                        "distance_how": how, "arrivals": volumes[p["market"]]})
    # Agmarknet has occasional entry slips (e.g. common paddy at 1.7x its neighbours). Flag, don't drop: it's real data.
    # Gross slips first (against UP's median), so slips among the neighbours can't skew the nearby median.
    slip = lookup.slip_test(msp_info.get("has_msp", False), [p["classes"][cls] for p in prices if cls in p["classes"]])
    sound = [o["modal_price"] for o in options if not slip(o["modal_price"])]
    mid = median(sound) if sound else 0
    for o in options:
        o["unusual_price"] = slip(o["modal_price"]) or (len(sound) >= 3 and abs(o["modal_price"] / mid - 1) > UNUSUAL)
    ranked = takehome.rank(options)
    variety = variety_facts(slots, cls, bool(with_variety), in_reach)
    if mandis_only:
        best_full = None
        for o in options:
            if o["unusual_price"]:
                continue
            net = o["net_total"]
            if full_load_qtl is not None and full_load_qtl != qty:
                net = quote(o["modal_price"], full_load_qtl, o["road_km"])["net_total"]
            if math.isfinite(net) and (best_full is None or net > best_full["net_total"]):
                best_full = {"market": o["market"], "date": o["date"], "net_total": net}
        return {**base, **variety, "options": sorted(ranked, key=lambda o: o["unusual_price"]),
                "full_load_mandi": best_full}
    nearest = next((o for o in options if o["market"] == baseline), None) or min(options, key=lambda o: o["road_km"])
    # never send a farmer on a trip on a price that looks like a slip: a flagged mandi stays in the table, marked
    # "check this price", but is never the recommendation (the nearest mandi stays the baseline either way)
    best = next(o for o in ranked if not o["unusual_price"] or o is nearest)
    gain_q = best["net_per_qtl"] - nearest["net_per_qtl"]
    rule = {**rules.load("costs")["decision"], **(rule_overrides or {})}
    min_gain = rule["min_move_gain_rs_per_qtl"]
    move = best is not nearest and gain_q >= min_gain
    sell_at = best if move else nearest
    sale_action = "move" if move else "sell_here"
    action, outlook = outlook_at(con, slots, sell_at, today, rule, sale_action)
    centre = msp_centre(msp_info, sell_at, nearest, qty, fleet, outlook, action, origin, slots) if weigh_msp else None
    centre_margin = rules.load("costs")["msp_centre"]["min_gain_rs_per_qtl"]
    if centre and centre["gain_per_qtl"] >= centre_margin:
        action = "sell_msp"
    elif check_weather and action in ("hold", "store"):
        local = weather.forecast(client, origin, today)
        effect = "none"
        if local["status"] == "rain":
            effect = {"exposed": "sell", "covered": "protected", None: "conditional"}[slots.storage_exposure]
            if effect == "sell":
                action = sale_action
                if centre:
                    # Compare the centre again without crediting the now-infeasible hold gain.
                    centre = msp_centre(msp_info, sell_at, nearest, qty, fleet, outlook, action, origin, slots)
                    if centre["gain_per_qtl"] >= centre_margin:
                        action = "sell_msp"
        outlook["hold_weather"] = {**local, "effect": effect}
    if action not in ("hold", "store") and outlook.get("sell_on"):
        outlook["sell_on"] = None
        if outlook.get("calendar"):
            outlook["calendar"]["sell_window"] = this_week(today)
    gap = msp_info["msp_rs_per_qtl"] - sell_at["modal_price"] if msp_info.get("has_msp") else 0

    return {
        **base,
        **outlook,
        "action": action,
        "best_mandi": sell_at["market"],
        "compare_mandi": nearest["market"],
        "gain_per_qtl": round(gain_q) if move else 0,
        "gain_total": round(best["net_total"] - nearest["net_total"]) if move else 0,
        "msp": msp_info,
        "msp_centre": centre,                      # the purchase centre at MSP against the mandi sale, while buying is open
        "centre_near": centre and near(centre["centre"], centre["km"]),
        "msp_gap": round(gap) if gap > 0 else 0,   # how far the mandi price sits below MSP
        "source": sell_at["source"],
        "price_date": date.fromisoformat(sell_at["date"]),
        "assumed": any(o["assumed"] for o in options) or not slots.vehicle,
        "vehicle_assumed": not slots.vehicle,
        "transport_x": slots.transport_x,          # set: transport is the farmer's own figure, not our estimate
        "sell_within_days": slots.sell_within_days,   # the farmer must sell within this many days: no wait beyond it
        "distance_estimated": any(o["distance_how"] == "estimate" for o in options),
        "price_check": sell_at["unusual_price"],   # the recommended mandi's price looks out of line: verify first
        "price_class": sell_at["price_class"],     # the variety and grade every mandi was compared on
        **variety,
        "options": ranked,
        "fleet": {k: v.capacity_qtl for k, v in fleet.items()},   # quintals a trip, for the page's vehicle menu
    }


def fleet_for(slots) -> dict[str, takehome.Vehicle]:
    """The vehicles and their trip costs; with the farmer's own transport cost, every trip (base and per km) is
    scaled to match it."""
    fleet = takehome.vehicles()
    if x := slots.transport_x:
        fleet = {k: replace(v, base_trip_rs=v.base_trip_rs * x, per_km_rs=v.per_km_rs * x, assumption=False)
                 for k, v in fleet.items()}
    return fleet


def near(spot: dict | None, km: float) -> dict | None:
    """The purchase centre an answer names (and the chat channels send as a map pin)."""
    return spot and {**{k: spot[k] for k in ("name", "agency", "block", "place", "location", "address", "lat", "lon")},
                     "km": round(km)}


def msp_only(con, slots, today: date, origin: dict | None, client) -> dict:
    """A question about MSP alone. The farmer's place (said, or a shared location) picks their district's purchase
    window and the nearest centre; without one the answer says the dates go by district and asks for it."""
    if not origin and (slots.village or slots.district):
        origin = geo.locate(con, client, village=slots.village, district=slots.district)
    district = slots.district or (geo.district_at(con, origin) if origin else None)
    st = msp.msp_status(slots.crop, today, slots.variety, district)
    spot = msp.nearest_centre(slots.crop, origin["lat"], origin["lon"]) if (
        origin and st.get("procurement_open") and st.get("buying") == "centres") else None
    return {"crop": slots.crop, "action": "msp_only", "today": today.isoformat(), "origin": origin, "msp": st,
            "centre_near": near(spot, spot["road_km"]) if spot else None}


def msp_centre(msp_info: dict, sell_at: dict, nearest: dict, qty: float, fleet: dict, outlook: dict,
               action: str, origin: dict, slots) -> dict | None:
    """Selling at a government purchase centre at MSP against the mandi sale advised, per quintal and for the load.
    Only while UP's agencies are buying in the farmer's district. A centre takes no commission and the state pays an
    allowance on top of MSP. The trip is to the nearest centre on the state's list (road km estimated from the
    straight line); with none within reach, the trip to the nearest mandi stands in. A hold or store answer is
    credited with its median gain from waiting."""
    if not (msp_info.get("procurement_open") and msp_info.get("buying") == "centres"):
        return None
    spot = msp.nearest_centre(slots.crop, origin["lat"], origin["lon"])
    if spot:
        km = spot["road_km"]
        v = fleet[slots.vehicle] if slots.vehicle else min(fleet.values(), key=lambda v: takehome.transport_cost(qty, v, km))
        where = {k: spot[k] for k in ("name", "agency", "block", "place", "location", "address", "lat", "lon")}
    else:
        km, v, where = nearest["road_km"], fleet[nearest["vehicle"]], None
    transport_total = takehome.transport_cost(qty, v, km)
    transport = transport_total / qty
    allowance = msp_info.get("allowance_rs_per_qtl") or 0
    net = msp_info["msp_rs_per_qtl"] + allowance - transport
    mandi_net = sell_at["net_per_qtl"] + (outlook.get("hold_median_gain", 0) if action in ("hold", "store") else 0)
    return {"msp": msp_info["msp_rs_per_qtl"], "allowance": allowance, "transport_per_qtl": round(transport),
            "transport_total": transport_total, "net_total": net * qty, "road_km": km,
            "km": round(km), "km_from": None if spot else nearest["market"], "centre": where, "vehicle": v.key,
            "net_per_qtl": round(net), "mandi": sell_at["market"], "mandi_price": sell_at["modal_price"],
            "mandi_net_per_qtl": round(mandi_net), "gain_per_qtl": round(net - mandi_net),
            "gain_total": round((net - mandi_net) * qty), "assumed": True}


def variety_facts(slots, cls: str, found: bool, in_reach: list[dict]) -> dict:
    """What the answer says about varieties: the class compared (in words), whether the farmer's own variety could be
    compared, and which varieties mandis within reach do report (for "name your variety")."""
    crop = slots.crop
    variety = slots.variety if slots.variety in crops.varieties(crop) else None
    label = cls.partition("|")[0]
    counts: dict[str, int] = {}
    for p in in_reach:
        for v in {crops.variety_of(crop, c.partition("|")[0]) for c in p["classes"]} - {None, crops.variety_of(crop, label)}:
            counts[v] = counts.get(v, 0) + 1
    return {
        "variety": variety,
        "variety_found": found if variety else None,
        "compared": {lang: crops.class_name(crop, cls, lang) for lang in ("en", "hi")},
        "compared_variety": {lang: crops.label_name(crop, label, lang) for lang in ("en", "hi")},
        "nearby_varieties": sorted(counts, key=lambda v: (-counts[v], v))[:3],
    }


def outlook_at(con, slots, sell_at: dict, today: date, rule: dict, action: str = "sell_here") -> tuple[str, dict]:
    """Wait or sell now, judged at the mandi the load is sold at, from how its price moved at this time of year
    before. Returns the action (unchanged, or hold/store when waiting has paid often enough) and the outlook."""
    min_gain = rule["min_move_gain_rs_per_qtl"]
    # potato storage is a decision over weeks to months, so the waiting horizon is a calibrated rule, not fixed
    hold_days = int(rule.get("hold_horizon_days", forecast.HORIZON))
    hist = forecast.history(con, slots.crop, slots.variety, sell_at["market"], today, hold_days)
    out = forecast.outlook(con, slots.crop, slots.variety, sell_at["market"], today, horizon=hold_days, hist=hist)
    if not out:
        return action, {}
    econ = forecast.hold_economics(out, sell_at["modal_price"], slots.crop)
    outlook = {"hold_days": out["horizon"], "p10": round(econ["p10"]), "p50": round(econ["p50"]),
               "p90": round(econ["p90"]), "hold_cost": round(econ["hold_cost"]),
               "hold_wins": round(10 * econ["p_win"]), "hold_loses_pct": round(100 * (1 - econ["p_win"])),
               "hold_median_gain": round(econ["median_gain"]), "outlook_samples": out["n"],
               "outlook_pooled": out["pooled"]}
    if econ["p_win"] >= rule["min_hold_win_share"] and econ["median_gain"] >= min_gain:
        if getattr(slots, "sell_within_days", None) is not None and slots.sell_within_days < out["horizon"]:
            outlook["hold_ruled_out"] = True     # waiting would pay, but not within the farmer's own deadline
        else:
            action = econ["mode"]
    # the calendar runs on the same history when its horizon matches (it does with today's rules)
    outlook["calendar"] = calendar(con, slots, sell_at, today, action, out["horizon"],
                                   hist if hold_days == forecast.HORIZON else None)
    outlook["sell_on"] = (today + timedelta(days=out["horizon"])).isoformat() if action in ("hold", "store") else None
    return action, outlook


def this_week(today: date) -> list[str]:
    """The days to sell when selling now: today through the coming Sunday."""
    return [(today + timedelta(days=i)).isoformat() for i in range(7 - today.weekday())]


def calendar(con, slots, sell_at: dict, today: date, action: str, hold_days: int, hist=None) -> dict | None:
    """Cells for the outlook calendar: actual prices for the past week, likely prices for the next 14 days
    (P10/P50/P90 applied to the latest price), and the days to sell on (none on the grid when the advised sale
    day lies beyond it; the answer then names the date)."""
    steps = forecast.path(con, slots.crop, slots.variety, sell_at["market"], today, forecast.HORIZON, hist=hist)
    if not steps:
        return None
    anchor = sell_at["modal_price"]
    names = lookup.commodity_names(slots.crop)
    # the actual-price cells show the class the anchor price is (same variety and grade), so the two line up
    label, _, grade = sell_at.get("cls", "|").partition("|")
    past = con.execute(f"SELECT date, modal_price FROM prices WHERE market = ? AND commodity IN "
                       f"({','.join('?' * len(names))}) AND date BETWEEN ? AND ? AND modal_price > 0 "
                       f"AND COALESCE(variety, '') = ? AND COALESCE(grade, '') = ?",
                       [sell_at["market"], *names, (today - timedelta(days=7)).isoformat(), today.isoformat(),
                        label, grade])
    recent: dict[str, list[float]] = {}
    for r in past:
        recent.setdefault(r["date"], []).append(r["modal_price"])
    if action in ("hold", "store"):
        window = [(today + timedelta(days=hold_days)).isoformat()] if hold_days <= forecast.HORIZON else []
    else:
        window = this_week(today)
    return {
        "market": sell_at["market"], "anchor_price": anchor, "anchor_date": sell_at["date"],
        "recent": [{"date": d, "price": round(median(v))} for d, v in sorted(recent.items())],
        "days": [{"date": (today + timedelta(days=s["h"])).isoformat(), "p10": round(anchor * math.exp(s["q10"])),
                  "p50": round(anchor * math.exp(s["q50"])), "p90": round(anchor * math.exp(s["q90"])),
                  "samples": s["n"]} for s in steps],
        "sell_window": window,
    }
