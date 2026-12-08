"""Outlook and hold/store advice on synthetic history, plus the no-look-ahead guarantee."""
from datetime import date, timedelta

import pytest

from app import db
from app.engine import decide as decide_mod
from app.engine import forecast, geo
from app.language import compose
from app.language.slots import Slots

ON = date(2025, 11, 20)
NEAR = {"lat": 26.85, "lon": 80.95}
# the waiting mechanism under test, pinned so these tests don't move when costs.yaml is recalibrated
WAIT6 = {"min_hold_win_share": 0.6, "hold_horizon_days": 14}


def rows(market, start, end, price_of):
    d, out = start, []
    while d <= end:
        out.append({"date": d.isoformat(), "state": "Uttar Pradesh", "district": "Lucknow", "market": market,
                    "market_id": None, "commodity": "Potato", "variety": "", "grade": "", "min_price": None,
                    "max_price": None, "modal_price": price_of(d), "source": "ceda", "pulled_at": "t"})
        d += timedelta(days=1)
    return out


def doy(d: date) -> int:
    return d.timetuple().tm_yday


@pytest.fixture
def make(tmp_path, monkeypatch):
    monkeypatch.setattr(geo, "road_km", lambda con, client, origin, mandis: {m["market"]: (5.0, "road") for m in mandis})

    count = iter(range(100))

    def build(price_of):
        con = db.connect(tmp_path / f"f{next(count)}.db")   # a counter: object ids can be reused within a test
        con.execute("INSERT INTO mandis (name, district, lat, lon) VALUES ('Near APMC', 'Lucknow', 26.85, 80.95)")
        db.upsert_prices(con, rows("Near APMC", date(2021, 1, 1), date(2025, 12, 31), price_of))
        return con
    return build


def test_waiting_is_advised_only_when_past_seasons_say_it_pays(make):
    rising = make(lambda d: 1000 + 5 * doy(d))        # +70 per fortnight every year
    f = decide_mod.decide(rising, Slots(crop="potato", quantity=40, vehicle="tractor_trolley"), today=ON, origin=NEAR,
                          rule_overrides=WAIT6)
    # store cost for 14 days: rent 30 x 14/30 = 14, in/out 15, weight loss 0.23% of ~2,620 = 6 -> ~35 a quintal;
    # gain = 70 x 0.98 commission - 29 - loss > Rs 20 in every past case
    assert f["action"] == "store" and f["hold_wins"] == 10 and f["hold_days"] == 14
    assert f["p10"] <= f["p50"] <= f["p90"] and f["outlook_pooled"] is False
    text = compose.render(f, "en")["text"]
    assert "cold storage" in text and "10 times in 10" in text and "There isn't enough" not in text

    falling = make(lambda d: 3000 - 5 * doy(d))
    f = decide_mod.decide(falling, Slots(crop="potato", quantity=40, vehicle="tractor_trolley"), today=ON, origin=NEAR,
                          rule_overrides=WAIT6)
    assert f["action"] == "sell_here" and f["hold_wins"] == 0


def test_a_farmer_who_must_sell_today_is_never_told_to_wait(make):
    from app.language import rules_parser
    rising = make(lambda d: 1000 + 5 * doy(d))        # waiting won every past season (the test above: "store")
    for text, days, key in [("40 quintal aloo lucknow aaj hi bechna hai", 0, "deadline_today"),
                            ("मुझे कल तक बेचना है, 40 क्विंटल आलू", 1, "deadline_tomorrow"),
                            ("hamre paas 40 kuntal aloo hai, is hafte bechna hai", 7, "deadline_week")]:
        s = rules_parser.parse(text)
        assert s.sell_within_days == days, text
        f = decide_mod.decide(rising, s.model_copy(update={"vehicle": "tractor_trolley"}), today=ON, origin=NEAR,
                              rule_overrides=WAIT6)
        assert f["action"] == "sell_here" and f["hold_ruled_out"] and f["sell_on"] is None, text
        assert f["hold_wins"] == 10 and f["p10"] is not None            # the outlook and its odds still show
        r = compose.render(f, s.language)
        assert key in r["parts"] and r["parts"].index(key) == 1, text   # right after the advice, it says why
    # "sell today or wait?" asks for the comparison: no deadline, and waiting is still advised when it pays
    for text in ("Hamre paas 40 kuntal aloo hai. Aaj bechi ki ruki?", "आज बेचूँ या रुकूँ, 40 क्विंटल आलू",
                 "40 quintal aloo, cold store me rakhu ya aaj hi bechna hai?"):
        s = rules_parser.parse(text)
        assert s.sell_within_days is None, text
        f = decide_mod.decide(rising, s.model_copy(update={"vehicle": "tractor_trolley"}), today=ON, origin=NEAR,
                              rule_overrides=WAIT6)
        assert f["action"] == "store" and not f.get("hold_ruled_out"), text
    assert rules_parser.parse("kal ka bhav kya tha, 40 quintal aloo").sell_within_days is None   # "kal" alone: none


def test_no_look_ahead_future_prices_cannot_change_a_past_decision(make):
    con = make(lambda d: 1000 + 5 * doy(d))
    s = Slots(crop="potato", quantity=40, vehicle="tractor_trolley")
    before = decide_mod.decide(con, s, today=ON, origin=NEAR)
    # corrupt everything after the decision date, wildly
    con.execute("UPDATE prices SET modal_price = modal_price * 7 WHERE date > ?", (ON.isoformat(),))
    con.commit()
    after = decide_mod.decide(con, s, today=ON, origin=NEAR)
    assert before == after


def test_outlook_pairs_must_finish_by_the_decision_date(make):
    con = make(lambda d: 1000 + 5 * doy(d))
    s = forecast._load(con, "potato", ON, "Near APMC")["Near APMC"]
    r = forecast.changes(s, ON, 14)
    assert len(r) >= forecast.MIN_SAMPLES
    # a spike on the decision day itself may only enter as the END of the pair that starts 14 days earlier
    con.execute("UPDATE prices SET modal_price = 2000 WHERE date = ?", (ON.isoformat(),))
    s2 = forecast._load(con, "potato", ON, "Near APMC")["Near APMC"]
    assert len(forecast.changes(s2, ON, 14)) == len(r)


def test_backtest_credits_the_advice_with_the_realized_gap_over_the_nearest_mandi(tmp_path, monkeypatch):
    from app import backtest
    km = {"Near APMC": 2.0, "Far APMC": 30.0}
    monkeypatch.setattr(geo, "road_km", lambda con, client, origin, mandis: {m["market"]: (km[m["market"]], "road")
                                                                           for m in mandis})
    monkeypatch.setattr(geo, "locate", lambda con, client, village=None, district=None: NEAR)
    con = db.connect(tmp_path / "bt.db")
    con.executemany("INSERT INTO mandis (name, district, lat, lon) VALUES (?, 'Lucknow', ?, ?)",
                    [("Near APMC", 26.85, 80.95), ("Far APMC", 26.93, 81.20)])
    db.upsert_prices(con, rows("Near APMC", date(2021, 1, 1), date(2025, 12, 31), lambda d: 1250))
    db.upsert_prices(con, rows("Far APMC", date(2021, 1, 1), date(2025, 12, 31), lambda d: 1400))
    out = backtest.run(con, None, crops=["potato"], districts=["Lucknow"], start=date(2025, 1, 6),
                       end=date(2025, 1, 27), log=lambda *_: None)
    # flat prices: never worth waiting; Far nets Rs 1,319.5 vs Near Rs 1,193.5 a quintal (worked in test_decide)
    assert len(out) == 4 and {r["action"] for r in out} == {"move"}
    assert {r["gain_per_qtl"] for r in out} == {126.0}
    s = backtest.summarize(out)["overall"]
    assert s["mean_gain_per_qtl"] == 126.0 and s["share_differed_and_won"] == 1.0 and s["mean_gain_per_load"] == 5040

    # the transport stress test: the same decisions valued at dearer trips. 1x reproduces the gain; at k x, each extra
    # km of the longer trip costs (k-1) x the per-km rate per trip, spread over the load (the base charge cancels out)
    from app.engine import takehome
    v = takehome.vehicles()[backtest.VEHICLE]
    trips = takehome.trips_needed(backtest.QTY, v)
    same, dear = backtest.stress(out, (1.0, 2.0))
    assert same["mean_gain_per_qtl"] == 126.0
    assert dear["mean_gain_per_qtl"] == pytest.approx(126.0 - trips * v.per_km_rs * (30 - 2) / backtest.QTY, abs=0.1)


def test_calendar_cells_follow_the_outlook_and_mark_the_sell_window(make):
    con = make(lambda d: 1000 + 5 * doy(d))
    f = decide_mod.decide(con, Slots(crop="potato", quantity=40, vehicle="tractor_trolley"), today=ON, origin=NEAR,
                          rule_overrides=WAIT6)
    cal = f["calendar"]
    assert len(cal["days"]) == 14 and cal["days"][0]["date"] == "2025-11-21"
    assert all(d["p10"] <= d["p50"] <= d["p90"] for d in cal["days"])
    assert cal["days"][-1]["p50"] > cal["days"][0]["p50"]                  # the rising season shows on the grid
    assert cal["sell_window"] == ["2025-12-04"]                            # store: sell on day 14
    assert [r["date"] for r in cal["recent"]][-1] == "2025-11-20" and len(cal["recent"]) == 8

    flat = make(lambda d: 1250)
    f = decide_mod.decide(flat, Slots(crop="potato", quantity=40, vehicle="tractor_trolley"), today=ON, origin=NEAR)
    # 20 Nov 2025 is a Thursday: sell this week means Thursday to Sunday
    assert f["action"] == "sell_here" and f["calendar"]["sell_window"] == [
        "2025-11-20", "2025-11-21", "2025-11-22", "2025-11-23"]


def test_backtest_decision_cannot_see_the_sale_day_price(tmp_path, monkeypatch):
    from app import backtest
    km = {"Near APMC": 2.0, "Far APMC": 30.0}
    monkeypatch.setattr(geo, "road_km", lambda con, client, origin, mandis: {m["market"]: (km[m["market"]], "road")
                                                                           for m in mandis})
    monkeypatch.setattr(geo, "locate", lambda con, client, village=None, district=None: NEAR)
    con = db.connect(tmp_path / "leak.db")
    con.executemany("INSERT INTO mandis (name, district, lat, lon) VALUES (?, 'Lucknow', ?, ?)",
                    [("Near APMC", 26.85, 80.95), ("Far APMC", 26.93, 81.20)])
    sale_day = date(2025, 1, 6)
    db.upsert_prices(con, rows("Near APMC", date(2021, 1, 1), date(2025, 12, 31), lambda d: 1250))
    db.upsert_prices(con, rows("Far APMC", date(2021, 1, 1), date(2025, 12, 31),
                               lambda d: 3000 if d == sale_day else 1250))    # a spike only on the sale day
    out = backtest.run(con, None, crops=["potato"], districts=["Lucknow"], start=sale_day, end=sale_day,
                       log=lambda *_: None)
    # deciding with the day before's prices, the spike is invisible: sell at the nearest, no gain booked
    assert [(r["action"], r["gain_per_qtl"]) for r in out] == [("sell_here", 0.0)]


def test_the_frozen_rule_waits_only_when_nine_in_ten_past_waits_paid(make):
    con = make(lambda d: 1000 + 5 * doy(d))    # prices climb through each year and drop back at New Year
    s = Slots(crop="potato", quantity=40, vehicle="tractor_trolley")
    frozen = decide_mod.decide(con, s, today=ON, origin=NEAR)                 # costs.yaml: 9 in 10, over 30 days
    assert frozen["hold_days"] == 30 and frozen["hold_wins"] == 8
    assert frozen["action"] == "sell_here" and frozen["calendar"]              # 8 in 10: odds shown, not acted on
    autumn = decide_mod.decide(con, s, today=date(2025, 9, 1), origin=NEAR)
    assert (autumn["action"], autumn["hold_wins"], autumn["sell_on"]) == ("store", 10, "2025-10-01")
    assert decide_mod.decide(con, s, today=ON, origin=NEAR, rule_overrides=WAIT6)["action"] == "store"
    assert decide_mod.decide(con, s, today=ON, origin=NEAR)["action"] == "sell_here"   # overrides never leak into the file's rule


def test_a_longer_hold_horizon_is_judged_but_the_calendar_still_shows_fourteen_days(make):
    con = make(lambda d: 1000 + 5 * doy(d))
    f = decide_mod.decide(con, Slots(crop="potato", quantity=40, vehicle="tractor_trolley"), today=ON, origin=NEAR,
                          rule_overrides={"min_hold_win_share": 0.6, "hold_horizon_days": 30})
    assert f["action"] == "store" and f["hold_days"] == 30 and f["sell_on"] == "2025-12-20"
    assert len(f["calendar"]["days"]) == 14 and f["calendar"]["sell_window"] == []   # the sale day is past the grid


def test_backtest_will_not_value_a_sale_at_a_typo_price(tmp_path):
    from app import backtest, db
    from test_dashboard import DAY, row
    con = db.connect(tmp_path / "t.db")
    db.upsert_prices(con, [row(f"M{i} APMC", "Mustard", 6000 + 50 * i) for i in range(5)]
                     + [row("Banthara APMC", "Mustard", 17100)])
    is_typo = lambda price: backtest.typo(con, ["Mustard"], "Other|FAQ", DAY.isoformat(), price)
    assert is_typo(17100) and is_typo(2500) and not is_typo(6300)
    # too few mandis that day for a UP median: nothing is called a typo
    assert not backtest.typo(con, ["Mustard"], "Other|FAQ", "2026-11-30", 17100)
