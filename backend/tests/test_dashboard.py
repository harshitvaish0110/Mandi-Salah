from datetime import date

from app import dashboard, db

DAY = date(2026, 12, 1)   # paddy buying is open in Lucknow (1 Nov 2026 - 28 Feb 2027); wheat buying is closed


def row(market, commodity, modal, d=DAY, district="Lucknow", variety="Other"):
    return {"date": d.isoformat(), "state": "Uttar Pradesh", "district": district, "market": market, "market_id": None,
            "commodity": commodity, "variety": variety, "grade": "FAQ", "min_price": None, "max_price": None,
            "modal_price": modal, "source": "datagov", "pulled_at": "t"}


def test_below_msp_only_while_buying_is_open_slips_judged_by_neighbours_and_missed_days_marked(tmp_path):
    con = db.connect(tmp_path / "d.db")
    con.executemany("INSERT INTO mandis (name, district, lat, lon) VALUES (?, 'Lucknow', ?, ?)", [
        ("A APMC", 26.85, 80.95), ("B APMC", 26.90, 81.00), ("C APMC", 26.80, 80.90), ("D APMC", 26.95, 81.10),
        ("Far APMC", 25.30, 83.00)])                                  # ~260 km away: not a neighbour
    db.upsert_prices(con, [
        row("A APMC", "Paddy(Common)", 2000),     # 441 below the 2,441 MSP while buying is open
        row("B APMC", "Paddy(Common)", 2500),
        row("C APMC", "Paddy(Common)", 2450),
        row("D APMC", "Paddy(Common)", 4900),     # twice its neighbours: likely an entry slip
        row("Far APMC", "Paddy(Common)", 2300),
        row("A APMC", "Wheat", 2400),             # below the 2,610 MSP, but wheat buying is closed: not counted
    ])
    d = dashboard.build(con, DAY, days=2)

    assert [(b["market"], b["gap"]) for b in d["below_msp"]] == [("A APMC", 441), ("Far APMC", 141)]
    assert {k: d["msp"][k] for k in ("buying_open", "sales", "below", "mandis_below", "median_gap")} == {
        "buying_open": True, "sales": 5, "below": 2, "mandis_below": 2, "median_gap": 291}
    assert [(u["market"], u["ratio"]) for u in d["unusual"]] == [("D APMC", 2.0)]   # 4,900 / median(2,000, 2,500, 2,450) = 2,450
    assert [(r["date"], r["collected"], r["mandis"]) for r in d["reporting"]] == [
        ("2026-11-30", False, 0), ("2026-12-01", True, 5)]

    pts = {m["market"]: m for m in d["map"]}
    assert set(pts) == {"A APMC", "B APMC", "C APMC", "D APMC", "Far APMC"}   # paddy mandis only
    assert d["reporting"][1]["crops"]["wheat"] == 1
    assert (pts["A APMC"]["below_gap"], pts["D APMC"]["unusual"], pts["B APMC"]["below_gap"]) == (441, True, None)


def test_wheat_with_buying_closed_is_context_only_and_low_prices_are_judged_like_for_like(tmp_path):
    con = db.connect(tmp_path / "w.db")
    con.executemany("INSERT INTO mandis (name, district, lat, lon) VALUES (?, 'Lucknow', ?, ?)", [
        ("A APMC", 26.85, 80.95), ("B APMC", 26.90, 81.00), ("C APMC", 26.80, 80.90), ("D APMC", 26.95, 81.10)])
    db.upsert_prices(con, [row("A APMC", "Wheat", 2400), row("B APMC", "Wheat", 2500), row("C APMC", "Wheat", 2700),
                           row("A APMC", "Potato", 700), row("B APMC", "Potato", 1000), row("C APMC", "Potato", 1050),
                           row("D APMC", "Potato", 980),
                           row("D APMC", "Potato", 2600, variety="Chipsona")])   # another variety: not a peer
    w = dashboard.build(con, DAY, days=1, crop="wheat")
    assert w["below_msp"] == [] and w["msp"]["buying_open"] is False    # no purchase dates: nothing listed as distress
    assert (w["msp"]["msp"], w["msp"]["below"], w["msp"]["sales"], w["msp"]["median_price"]) == (2610, 2, 3, 2500)
    assert {m["market"] for m in w["map"]} == {"A APMC", "B APMC", "C APMC"}

    p = dashboard.build(con, DAY, days=1, crop="potato")
    assert p["msp"]["has_msp"] is False and p["below_msp"] == []
    assert [(x["market"], x["gap"], x["pct_below"]) for x in p["low"]] == [("A APMC", 300, 30.0)]   # 700 vs 1,000
    assert p["unusual"] == []                       # the Chipsona 2,600 has no like-for-like peers
    assert {m["market"]: m["low_gap"] for m in p["map"]}["A APMC"] == 300


def test_arrival_season_and_mandis_that_usually_surge_now(tmp_path):
    con = db.connect(tmp_path / "a.db")
    rows = []
    for year in (2021, 2022, 2023):
        for week in range(1, 53):
            monday = date.fromisocalendar(year, week, 1).isoformat()
            rows.append((monday, "Surge APMC", None, "Potato", 50.0 if 48 <= week <= 51 else 10.0, "t", "ceda", "t"))
    rows.append(("2026-11-23", "Surge APMC", None, "Potato", 9000, "quintal", "enam", "t"))
    con.executemany("INSERT INTO quantities VALUES (?, ?, ?, ?, ?, ?, ?, ?)", rows)
    a = dashboard.arrivals(con, date(2026, 11, 23))["potato"]          # ISO week 48
    assert a["this_week"] == 48 and a["surge_weeks"] == [48, 49, 50, 51]
    assert a["next4_rel"] == 5.0 and a["hot_mandis"] == [{"market": "Surge APMC", "ratio": 5.0}]
    assert a["history"][-1] == date.fromisocalendar(2023, 52, 1).isoformat()
    assert "paddy" not in dashboard.arrivals(con, date(2026, 11, 23))   # no paddy history: no panel, no guess


def test_a_gross_slip_is_flagged_even_with_no_neighbours_reporting_that_day(tmp_path):
    con = db.connect(tmp_path / "s.db")
    con.executemany("INSERT INTO mandis (name, district, lat, lon) VALUES (?, 'Lucknow', ?, ?)", [
        ("A APMC", 26.85, 80.95), ("B APMC", 26.90, 81.00), ("C APMC", 26.80, 80.90), ("D APMC", 26.95, 81.10),
        ("E APMC", 27.00, 81.20)])
    before = date(2026, 11, 30)
    for crop in ("Mustard", "Potato"):
        db.upsert_prices(con, [row(m, crop, v, d=before) for m, v in (("A APMC", 8000), ("B APMC", 8200),
                                                                     ("C APMC", 7900), ("D APMC", 8100))]
                         + [row("E APMC", crop, 18000)])          # alone on its day: no neighbours to compare with
    m = dashboard.build(con, DAY, days=2, crop="mustard")
    # over twice the week's UP median (8,100) for mustard, a crop with an MSP
    assert [(u["market"], u["scope"], u["nearby_median"], u["ratio"]) for u in m["unusual"]] == [
        ("E APMC", "up", 8100, 2.22)]
    assert dashboard.build(con, DAY, days=2, crop="potato")["unusual"] == []   # potato prices differ by region
