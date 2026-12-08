"""Officials' view of the live feed (data.gov.in), one crop at a time: sales below MSP, low-price hotspots, prices out
of line, and who reported.

A sale below MSP counts only while government buying is open for that crop and district: that is when the farmer
could have sold at MSP instead. It signals possible distress, not proof (quality, FAQ norms and moisture also move the
price), and the page says so. Crops without open buying (or without an MSP) are judged against nearby mandis instead.
"""
from datetime import date, timedelta
from statistics import mean, median

from . import crops as catalogue
from .engine import msp
from .engine.geo import haversine_km
from .engine.lookup import class_slips, slip_test

UNUSUAL = 0.4          # same rule as the farmer answer: more than 40% off nearby mandis' median that day = check it
LOW = 0.2              # 20-40% below nearby mandis, same variety and grade, same day = a low-price hotspot
NEAR_KM = 100          # "nearby" = within 100 km; a statewide median would flag geography (east UP potato is dearer)
MIN_PEERS = 3          # need this many other nearby mandis that day for a median worth comparing against



def build(con, today: date, days: int = 7, crop: str = "paddy") -> dict:
    since = today - timedelta(days=days - 1)
    rows = [dict(r) for r in con.execute(
        "SELECT p.date, p.market, p.district, p.commodity, p.variety, p.grade, p.modal_price, m.lat, m.lon "
        "FROM prices p LEFT JOIN mandis m ON m.name = p.market "
        "WHERE p.source = 'datagov' AND p.date BETWEEN ? AND ? AND p.modal_price > 0",
        (since.isoformat(), today.isoformat()))]
    for r in rows:
        r["crop"] = catalogue.owner(r["commodity"], r["variety"])   # the crop each row counts as (data/crops.yaml)
    mine = [r for r in rows if r["crop"] == crop]

    # 1. MSP. While buying is open, only sales that could have gone to MSP count, and each one below it is listed.
    #    Closed (or no dates announced): just the context line, since the farmer had no MSP sale to choose.
    st0 = msp.msp_status(crop, today)
    summary = {"has_msp": st0["has_msp"], "msp": st0.get("msp_rs_per_qtl"), "season": st0.get("season"),
               "note": st0.get("note") or st0.get("procurement_note", ""), "buying_open": False,
               "sales": len({(r["date"], r["market"], r["variety"], r["grade"]) for r in mine}),
               "median_price": round(median(r["modal_price"] for r in mine)) if mine else None}
    below = []
    if st0["has_msp"]:
        judged = [(r, msp.msp_status(crop, date.fromisoformat(r["date"]), catalogue.variety_of(crop, r["variety"]),
                                     r["district"])) for r in mine]
        open_ = [(r, st) for r, st in judged if st["procurement_open"]]
        basis = open_ or judged
        for r, st in basis:
            gap = st["msp_rs_per_qtl"] - r["modal_price"]
            if gap > 0:
                below.append({"crop": crop, "market": r["market"], "district": r["district"], "date": r["date"],
                              "variety": r["variety"], "modal_price": r["modal_price"], "msp": st["msp_rs_per_qtl"],
                              "gap": round(gap), "pct_below": round(100 * gap / st["msp_rs_per_qtl"], 1),
                              "buying_until": st["window"]["end"] if st["procurement_open"] else None})
        below.sort(key=lambda b: -b["gap"])
        summary.update(buying_open=bool(open_),
                       sales=len({(r["date"], r["market"], r["variety"], r["grade"]) for r, _ in basis}),
                       below=len(below), mandis_below=len({b["market"] for b in below}),
                       median_gap=round(median(b["gap"] for b in below)) if below else 0)
        if not open_:
            below = []          # counted for context, not listed as distress

    # 2. against nearby mandis the same day, like for like (same commodity, variety and grade)
    by_day: dict[tuple, list] = {}
    for r in mine:
        if r["lat"] is not None:
            by_day.setdefault((r["date"], r["commodity"], r["variety"], r["grade"]), []).append(r)
    week: dict[tuple, list] = {}             # the class's prices across UP over these days, for the slip test
    for r in mine:
        week.setdefault((r["commodity"], r["variety"], r["grade"]), []).append(r["modal_price"])
    low, unusual = [], []
    for (d, commodity, variety, grade), group in by_day.items():
        up = week[(commodity, variety, grade)]
        slip = slip_test(st0.get("has_msp", False), up)
        for g in group:
            # an entry slip is a price to check whatever its neighbours say (they can carry slips too, or few may
            # have reported that day): it is judged against UP's median for the week
            if slip(g["modal_price"]):
                peers, scope = up, "up"
            else:
                peers, scope = [x["modal_price"] for x in group if x["market"] != g["market"]
                                and haversine_km(g["lat"], g["lon"], x["lat"], x["lon"]) <= NEAR_KM], "nearby"
                if len(peers) < MIN_PEERS:
                    continue
            mid = median(peers)
            ratio = g["modal_price"] / mid
            item = {"commodity": commodity, "variety": variety, "market": g["market"], "district": g["district"],
                    "date": d, "modal_price": g["modal_price"], "nearby_median": round(mid), "peers": len(peers),
                    "ratio": round(ratio, 2), "scope": scope}
            if scope == "up" or abs(ratio - 1) > UNUSUAL:
                unusual.append(item)
            elif ratio <= 1 - LOW:
                low.append(item | {"gap": round(mid - g["modal_price"]), "pct_below": round(100 * (1 - ratio), 1)})
    unusual.sort(key=lambda u: -abs(u["ratio"] - 1))
    low.sort(key=lambda u: -u["gap"])

    # 3. reporting: how many mandis sent prices each day, and for each crop. A day with no rows at all means our
    #    daily pull didn't run (a collected day always has hundreds of UP rows), so it is shown as not collected.
    reporting = []
    for i in range(days):
        d = (since + timedelta(days=i)).isoformat()
        day_rows = [r for r in rows if r["date"] == d]
        reporting.append({"date": d, "collected": bool(day_rows), "mandis": len({r["market"] for r in day_rows}),
                          "rows": len(day_rows),
                          "crops": {c: len({r["market"] for r in day_rows if r["crop"] == c})
                                    for c in catalogue.keys()}})

    # 4. the map: every mandi that reported this crop, with its latest price (median of that day's rows), marked with
    #    its worst shortfall and any odd price
    points: dict[str, dict] = {}
    latest_day: dict[str, list] = {}
    for r in mine:
        if r["lat"] is None:
            continue
        points.setdefault(r["market"], {"market": r["market"], "district": r["district"], "lat": r["lat"],
                                            "lon": r["lon"], "below_gap": None, "low_gap": None, "unusual": False})
        d0 = latest_day.setdefault(r["market"], [r["date"], [], {}])
        if r["date"] > d0[0]:
            d0[:] = [r["date"], [], {}]
        if r["date"] == d0[0]:
            d0[1].append(r["modal_price"])
            cls = f"{r['variety'] or ''}|{r['grade'] or ''}"
            d0[2].setdefault(cls, []).append(r["modal_price"])
    for market, (d0, vals, classes) in latest_day.items():
        points[market].update(date=d0, price=round(median(vals)),
                              classes={cls: median(prices) for cls, prices in classes.items()})
    # each point's latest classes against every point's: the engine's slip test, for the farmers' mandi finder
    # (the map's own "price to check" mark stays the list's, above)
    slip = class_slips(st0.get("has_msp", False), list(points.values()))
    for p in points.values():
        p["slip"] = any(slip(c, v) for c, v in p.get("classes", {}).items())
    for key, items in (("below_gap", below), ("low_gap", low)):
        for b in items:
            if b["market"] in points:
                points[b["market"]][key] = max(points[b["market"]][key] or 0, b["gap"])
    for u in unusual:
        if u["market"] in points:
            points[u["market"]]["unusual"] = True

    latest = max((r["date"] for r in rows), default=None)
    return {"crop": crop, "crops": catalogue.keys(), "today": today.isoformat(), "since": since.isoformat(), "days": days,
            "latest_price_date": latest, "source": "Agmarknet via data.gov.in", "msp": summary, "below_msp": below,
            "low": low, "unusual": unusual, "reporting": reporting,
            "map": sorted(points.values(), key=lambda m: m["market"])}


# Arrival volumes: no free live source publishes them (data.gov.in's feeds are prices only; Agmarknet's arrival
# reports sit behind a captcha), so arrival surges come from CEDA's history (2019 to Oct 2025) and are shown as
# history. CEDA's unit is unverified, so everything is relative: "x a typical week" for that crop or mandi.
ARRIVAL_CROPS = (("potato", ("Potato",)), ("paddy", ("Paddy", "Paddy(Common)")))
SURGE = 1.5        # a week running at least 1.5x a typical week counts as the surge season
HOT = 2.0          # a mandi whose next four weeks usually run at least 2x its own typical week


def _week(d: str) -> tuple[int, int]:
    y, w, _ = date.fromisoformat(d).isocalendar()
    return y, min(w, 52)


def _profile(weekly: dict[tuple[int, int], float], last: tuple[int, int]) -> dict[int, float]:
    """Median across years of each week-of-year's volume. A year counts for a week only if the history covers it."""
    years = sorted({y for y, _ in weekly})
    if not years:
        return {}
    out = {}
    for w in range(1, 53):
        vals = [weekly.get((y, w), 0.0) for y in years if (y, w) <= last]
        out[w] = median(vals) if vals else 0.0
    return out


def arrivals(con, today: date) -> dict:
    this_week = min(today.isocalendar()[1], 52)
    upcoming = [((this_week - 1 + i) % 52) + 1 for i in range(4)]
    result = {}
    for crop, names in ARRIVAL_CROPS:
        # This historical series uses CEDA's original scale. Other feeds can cover the same market-day in other units.
        rows = con.execute(f"SELECT date, market, quantity FROM quantities WHERE source = 'ceda' AND commodity IN "
                           f"({','.join('?' * len(names))}) AND quantity > 0", list(names)).fetchall()
        if not rows:
            continue
        total: dict[tuple[int, int], float] = {}
        by_mandi: dict[str, dict[tuple[int, int], float]] = {}
        for d, market, q in rows:
            k = _week(d)
            total[k] = total.get(k, 0.0) + q
            by_mandi.setdefault(market, {})
            by_mandi[market][k] = by_mandi[market].get(k, 0.0) + q
        last_date = max(r[0] for r in rows)
        last = _week(last_date)
        prof = _profile(total, last)
        typical = median([v for v in prof.values() if v > 0]) or 1.0
        rel = {w: prof[w] / typical for w in prof}
        hot = []
        for market, weekly in by_mandi.items():
            p = _profile(weekly, last)
            nonzero = [v for v in p.values() if v > 0]
            if len(nonzero) < 20:          # too thin a history to call a season
                continue
            ratio = mean(p[w] for w in upcoming) / median(nonzero)
            if ratio >= HOT:
                hot.append({"market": market, "ratio": round(ratio, 1)})
        result[crop] = {
            "weeks": [{"week": w, "rel": round(rel[w], 2)} for w in range(1, 53)],
            "this_week": this_week,
            "next4_rel": round(mean(rel[w] for w in upcoming), 2),
            "surge_weeks": [w for w in range(1, 53) if rel[w] >= SURGE],
            "history": [min(r[0] for r in rows), last_date],
            "mandis": len(by_mandi),
            "hot_mandis": sorted(hot, key=lambda h: -h["ratio"])[:10],
        }
    return result
