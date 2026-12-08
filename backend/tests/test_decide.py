"""Price lookup, distances and the decision, on a small hand-built database. Money is worked out by hand below."""
from datetime import date, timedelta

import httpx
import pytest

from app import db
from app.engine import decide as decide_mod
from app.engine import geo, lookup
from app.language import compose
from app.language.slots import Slots

TODAY = date(2026, 12, 2)
NEAR = {"lat": 26.85, "lon": 80.95}


def price(market, district, d, modal, commodity="Potato", variety="Other", grade="FAQ"):
    return {"date": d.isoformat(), "state": "Uttar Pradesh", "district": district, "market": market,
            "market_id": None, "commodity": commodity, "variety": variety, "grade": grade, "min_price": None,
            "max_price": None, "modal_price": modal, "source": "datagov", "pulled_at": "t"}


@pytest.fixture
def con(tmp_path):
    c = db.connect(tmp_path / "t.db")
    c.executemany("INSERT INTO mandis (name, district, lat, lon, geocode_source) VALUES (?, ?, ?, ?, 'test')", [
        ("Near APMC", "Lucknow", 26.85, 80.95),
        ("Far APMC", "Barabanki", 26.93, 81.20),
        ("Agra APMC", "Agra", 27.18, 78.01),          # ~290 km away: outside the candidate radius
    ])
    db.upsert_prices(c, [
        price("Near APMC", "Lucknow", TODAY - timedelta(days=3), 1000),
        price("Near APMC", "Lucknow", TODAY - timedelta(days=1), 1200, variety="Desi"),
        price("Near APMC", "Lucknow", TODAY - timedelta(days=1), 1300),       # same day: median -> 1250
        price("Far APMC", "Barabanki", TODAY - timedelta(days=10), 9999),     # outside the 7-day window
        price("Far APMC", "Barabanki", TODAY - timedelta(days=2), 1400),
        price("Agra APMC", "Agra", TODAY, 5000),
    ])
    return c


@pytest.fixture
def roads(monkeypatch):
    km = {"Near APMC": 2.0, "Far APMC": 30.0, "Agra APMC": 330.0}
    monkeypatch.setattr(geo, "road_km", lambda con, client, origin, mandis: {m["market"]: (km[m["market"]], "road")
                                                                           for m in mandis})
    return km


def test_latest_price_per_mandi_uses_latest_day_median_and_window(con):
    rows = {r["market"]: r for r in lookup.latest_prices(con, "potato", TODAY)}
    assert rows["Near APMC"]["modal_price"] == 1250 and rows["Near APMC"]["date"] == "2026-12-01"
    assert rows["Far APMC"]["modal_price"] == 1400                      # the 10-day-old 9999 is ignored
    assert lookup.latest_prices(con, "onion", TODAY) == []


def test_the_farmers_own_transport_cost_reprices_every_trip(con, roads):
    """The farmer gives what they pay to the nearest mandi; the page sends it as a multiple of our estimate, and every
    trip (base and per km, every mandi) is costed at that level. Nothing else in the sum changes."""
    s = Slots(crop="potato", quantity=40, unit="qtl", vehicle="tractor_trolley")
    ours = decide_mod.decide(con, s, today=TODAY, origin=NEAR)
    dear = decide_mod.decide(con, s.model_copy(update={"transport_x": 5}), today=TODAY, origin=NEAR)
    by = lambda f: {o["market"]: o for o in f["options"]}
    for m in ("Near APMC", "Far APMC"):
        o, d = by(ours)[m], by(dear)[m]
        assert d["transport"] == pytest.approx(5 * o["transport"]) and d["trips"] == o["trips"]
        assert d["net_total"] == pytest.approx(o["net_total"] - 4 * o["transport"])
    # 30 km against 2: at five times our rate the farther mandi's Rs 100 a quintal no longer pays for the trip
    assert (ours["action"], dear["action"]) == ("move", "sell_here")
    assert (ours["transport_x"], dear["transport_x"]) == (None, 5)
    for lang in compose.LANGS:                       # the answer no longer calls the transport an estimate
        parts = compose.render(dear, lang)["parts"]
        assert "assumed_note_own" in parts and "assumed_note" not in parts, lang
    assert "assumed_note" in compose.render(ours, "hi")["parts"]


def test_moves_when_the_farther_mandi_pays_enough_more(con, roads):
    s = Slots(crop="potato", quantity=40, unit="qtl", vehicle="tractor_trolley")
    f = decide_mod.decide(con, s, today=TODAY, origin=NEAR)
    # Like for like: Near trades "Desi FAQ" (1,200) and "Other FAQ" (1,300); Far reports "Other FAQ", so both are
    # compared on Other FAQ.
    # Near: 52,000 gross - transport 1 x (800 + 30 x 2) = 860 - commission 1,040 - handling 400 = 49,700 (1,242.5/qtl)
    # Far:  56,000 gross - transport 1 x (800 + 30 x 30) = 1,700 - commission 1,120 - handling 400 = 52,780 (1,319.5/qtl)
    assert (f["action"], f["best_mandi"], f["compare_mandi"]) == ("move", "Far APMC", "Near APMC")
    assert (f["gain_per_qtl"], f["gain_total"], f["price_class"]) == (77, 3080, "Other FAQ")
    assert [o["market"] for o in f["options"]] == ["Far APMC", "Near APMC"]  # Agra is beyond the radius
    assert f["price_date"] == date(2026, 11, 30) and f["source"] == "datagov" and f["vehicle_assumed"] is False


def test_sells_at_nearest_when_the_gain_is_below_the_threshold(con, roads):
    db.upsert_prices(con, [price("Far APMC", "Barabanki", TODAY - timedelta(days=2), 1290)])
    f = decide_mod.decide(con, Slots(crop="potato", quantity=40, vehicle="tractor_trolley"), today=TODAY, origin=NEAR)
    # Far now nets 48,468 (1,211.7/qtl), below Near's 1,242.5/qtl on the same class: Near is best, no move
    assert (f["action"], f["best_mandi"], f["gain_per_qtl"]) == ("sell_here", "Near APMC", 0)


def test_remaining_mandis_reprices_saved_plan_without_changing_it(con, roads, tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from app import main
    from app.config import settings

    monkeypatch.setattr(settings, "db_path", tmp_path / "t.db")
    monkeypatch.setattr(main, "today_ist", lambda: TODAY)
    api = TestClient(main.app)
    ask = {"crop": "potato", "unit": "tonne", "quantity": 8, "vehicle": "tractor_trolley", "transport_x": 2}
    original = api.post("/api/ask", json={"slots": ask, "lang": "en", **NEAR}).json()
    opts = original["facts"]["options"]
    assert [(o["market"], o["trips"]) for o in opts] == [("Far APMC", 2), ("Near APMC", 2)]
    path = f"/api/answer/{original['id']}/remaining-mandis"
    # A newer quote is used for the remaining load. Its smaller margin cannot cover the trip to Far.
    db.upsert_prices(con, [price("Near APMC", "Lucknow", TODAY, 1350)])
    monkeypatch.setattr(decide_mod, "outlook_at", lambda *a, **kw: pytest.fail("unexpected hold forecast"))
    response = api.post(path, json={"quantity_qtl": 7.5})
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["quantity_qtl"] == 7.5 and result["today"] == TODAY.isoformat()
    assert result["compared"] == original["facts"]["compared"] and result["variety_found"] is None
    near, far = result["options"]
    assert [near["market"], far["market"]] == ["Near APMC", "Far APMC"]
    assert {near["market"], far["market"]} == result["names_hi"].keys()
    assert near["date"] == TODAY.isoformat() and near["source"] == "datagov" and near["vehicle"] == "tractor_trolley"
    assert (near["trips"], near["gross"], near["transport"], near["commission"], near["handling"], near["net_total"]) == (
        1, 10125, 1720, 202.5, 75, 8127.5)
    assert far["transport"] == 3400 and far["net_total"] == 6815
    # Far still wins the 80-qtl sale: 112,000 gross - 2 trips at 3,400 - 2,240 commission - 800 handling.
    assert result["full_load_mandi"] == {"market": "Far APMC", "date": far["date"], "net_total": 102160}
    assert api.get(f"/api/answer/{original['id']}").json()["facts"] == original["facts"]
    assert con.execute("SELECT count(*) FROM advice_log").fetchone()[0] == 1

    db.upsert_prices(con, [price("Near APMC", "Lucknow", TODAY, 1450)])
    full = api.post(path, json={"quantity_qtl": 80}).json()
    assert full["full_load_mandi"] == {"market": "Near APMC", "date": TODAY.isoformat(), "net_total": 109440}
    assert full["full_load_mandi"]["net_total"] == full["options"][0]["net_total"]

    for qty in (0, -1, 80.01, 1e-320, "Infinity", "NaN"):
        assert api.post(path, json={"quantity_qtl": qty}).status_code == 422
    assert api.post(path, content='{"quantity_qtl":1e309}', headers={"content-type": "application/json"}).status_code == 422
    assert api.post("/api/answer/missing/remaining-mandis", json={"quantity_qtl": 1}).status_code == 404
    con.execute("INSERT INTO advice_log (id, ts, recommendation_json) VALUES (?, ?, ?)",
                ("facts-only", db.now_utc(), '{"facts": {}}'))
    con.commit()
    assert api.post("/api/answer/facts-only/remaining-mandis", json={"quantity_qtl": 1}).status_code == 404
    # Keep anomalous prices visible below ordinary offers, even when they yield a higher net.
    con.execute("UPDATE mandis SET lat=26.90, lon=81.00 WHERE name='Agra APMC'")
    db.upsert_prices(con, [price("Far APMC", "Barabanki", TODAY, 20000), price("Agra APMC", "Agra", TODAY, 1350)])
    result = api.post(path, json={"quantity_qtl": 0.25}).json()
    ordinary, _, flagged = result["options"]
    assert ordinary["market"] == "Near APMC" and not ordinary["unusual_price"]
    assert flagged["market"] == "Far APMC" and flagged["unusual_price"] and flagged["net_total"] > ordinary["net_total"]
    assert result["full_load_mandi"] == full["full_load_mandi"]
    monkeypatch.setattr(lookup, "slip_test", lambda *args: lambda price: True)
    flagged_result = api.post(path, json={"quantity_qtl": 0.001}).json()
    flagged_rows = flagged_result["options"]
    assert len(flagged_rows) == 3 and all(o["unusual_price"] for o in flagged_rows)
    assert flagged_result["full_load_mandi"] is None
    monkeypatch.setattr(main, "today_ist", lambda: TODAY + timedelta(days=30))
    no_prices = api.post(path, json={"quantity_qtl": 1}).json()
    assert no_prices["options"] == [] and no_prices["full_load_mandi"] is None
    monkeypatch.setattr(geo, "locate", lambda *args, **kwargs: None)
    con.execute("INSERT INTO advice_log (id, ts, slots_json, recommendation_json) VALUES (?, ?, ?, ?)",
                ("no-place", db.now_utc(), Slots(**ask).model_dump_json(),
                 '{"answer": {}, "facts": {"qty_qtl": 80, "origin": null}}'))
    con.commit()
    without_place = api.post("/api/answer/no-place/remaining-mandis", json={"quantity_qtl": 1}).json()
    assert without_place["options"] == [] and without_place["reason"] == "no_location"
    assert without_place["full_load_mandi"] is None


def test_full_load_quote_selects_its_own_vehicle_and_can_report_a_loss(con, roads):
    slots = Slots(crop="potato", quantity=5, unit="qtl")
    result = decide_mod.decide(con, slots, today=TODAY, origin=NEAR, mandis_only=True, full_load_qtl=80)
    assert (result["options"][0]["market"], result["options"][0]["vehicle"]) == ("Near APMC", "pickup")
    # One truck to Far costs 2,850 for 80 qtl. Six pickup trips would cost 6,240.
    assert result["full_load_mandi"] == {"market": "Far APMC", "date": "2026-11-30", "net_total": 106110}
    small = slots.model_copy(update={"quantity": 0.1})
    result = decide_mod.decide(con, small, today=TODAY, origin=NEAR, mandis_only=True, full_load_qtl=0.2)
    assert result["full_load_mandi"] == {"market": "Near APMC", "date": "2026-12-01", "net_total": -283.2}


def test_farmer_can_compare_a_load_against_each_mandis_reported_arrivals(con, roads, tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from app import main, market_plan, whatsapp
    from app.config import settings

    con.executemany("INSERT INTO quantities VALUES (?, ?, NULL, 'Potato', ?, 'quintal', 'enam', 't')",
                    [(str(TODAY - timedelta(days=i)), market, qtl) for i in (1, 2, 3)
                     for market, qtl in (("Near APMC", 70), ("Far APMC", 25))])
    con.commit()
    monkeypatch.setattr(settings, "db_path", tmp_path / "t.db")
    monkeypatch.setattr(main, "today_ist", lambda: TODAY)
    monkeypatch.setattr(market_plan, "today_ist", lambda: TODAY)
    api = TestClient(main.app)
    load = {"crop": "potato", "quantity": 4, "unit": "tonne", "vehicle": "tractor_trolley"}
    advice = api.post("/api/ask", json={"slots": load, "lang": "en", **NEAR}).json()
    assert advice["facts"]["qty_qtl"] == 40 and advice["facts"]["best_mandi"] == "Far APMC"
    options = advice["facts"]["options"]
    assert [(o["market"], o["arrivals"]["typical_qtl"], o["arrivals"]["above_typical"]) for o in options] == [
        ("Far APMC", 25, True), ("Near APMC", 70, False)]
    assert api.get(f"/api/answer/{advice['id']}").json()["facts"]["options"] == options
    for lang in compose.LANGS:
        spoken = compose.render(advice["facts"] | {"price_date": date.fromisoformat(advice["facts"]["price_date"])}, lang)
        warning = spoken["part_texts"][spoken["parts"].index("large_load")]
        assert warning in whatsapp.answer_text(advice["id"], {**advice, "answer": spoken}, sms=True)
    smaller = api.post("/api/market-plan", json={**load, "quantity": 2.5, **NEAR}).json()["facts"]
    assert [o["arrivals"]["above_typical"] for o in smaller["options"]] == [False, False]


def test_one_more_trip_when_the_load_outgrows_the_vehicle(con, roads):
    """The answer page's load and vehicle menu: 45 qtl on a 40-qtl trolley is two trips, and the gain shrinks."""
    s = Slots(crop="potato", quantity=45, unit="qtl", vehicle="tractor_trolley")
    f = decide_mod.decide(con, s, today=TODAY, origin=NEAR)
    # Near: 58,500 - 2 x 860 - commission 1,170 - handling 450 = 55,160
    # Far:  63,000 - 2 x 1,700 - commission 1,260 - handling 450 = 57,890: 2,730 more, 61/qtl (40 qtl: 3,080, 77)
    assert {o["market"]: o["trips"] for o in f["options"]} == {"Far APMC": 2, "Near APMC": 2}
    assert (f["action"], f["gain_total"], f["gain_per_qtl"]) == ("move", 2730, 61)
    assert f["fleet"] == {"tractor_trolley": 40, "pickup": 15, "truck": 90}     # the menu's quintals a trip


def test_cheapest_vehicle_is_assumed_and_flagged_when_none_named(con, roads):
    f = decide_mod.decide(con, Slots(crop="potato", quantity=10), today=TODAY, origin=NEAR)
    near = next(o for o in f["options"] if o["market"] == "Near APMC")
    assert near["vehicle"] == "pickup" and near["transport"] == 536           # 500 + 18 x 2, beats tractor 860
    assert f["vehicle_assumed"] and f["assumed"]


def test_no_recent_price_and_msp_only_answers(con, roads):
    f = decide_mod.decide(con, Slots(crop="onion", quantity=10), today=TODAY, origin=NEAR)
    assert f["action"] == "no_price"
    assert "has reported a price for Onion in the last 7 days" in compose.render(f, "en")["text"]
    m = decide_mod.decide(con, Slots(crop="paddy", intent="msp"), today=TODAY)
    assert m["action"] == "msp_only" and "₹2,441" in compose.render(m, "hi")["text"]


def test_road_km_is_cached_and_falls_back_to_a_flagged_estimate(con):
    origin = {"lat": 26.85, "lon": 80.95}
    mandis = [{"market": "Far APMC", "lat": 26.93, "lon": 81.20}]
    ok = httpx.Client(transport=httpx.MockTransport(
        lambda r: httpx.Response(200, json={"code": "Ok", "distances": [[0, 31400.0]]})))
    assert geo.road_km(con, ok, origin, mandis) == {"Far APMC": (31.4, "road")}
    assert geo.road_km(con, None, origin, mandis) == {"Far APMC": (31.4, "road")}      # from the cache

    asked = []
    down = httpx.Client(transport=httpx.MockTransport(lambda r: asked.append(r) or httpx.Response(503)))
    km, how = geo.road_km(con, down, {"lat": 27.0, "lon": 81.0}, mandis)["Far APMC"]
    assert how == "estimate" and km == pytest.approx(geo.haversine_km(27.0, 81.0, 26.93, 81.20) * 1.3)
    assert len(asked) == 1                      # a farmer is waiting: one try, no retries with pauses
    assert geo.locate(con, down, village="Nowhere", district="Lucknow")["how"] == "district-mandis-centre"
    assert len(asked) == 3                      # the village, then the district: one try each, then the fallback


def test_locate_works_offline_from_the_districts_mandis(con):
    where = geo.locate(con, None, district="Bara Banki")               # census spelling, no network
    assert where["how"] == "district-mandis-centre" and (where["lat"], where["lon"]) == (26.93, 81.20)
    assert geo.haversine_km(26.85, 80.95, 26.93, 81.20) == pytest.approx(26.2, abs=0.5)


def test_api_end_to_end_with_rules_parser(con, roads, monkeypatch, tmp_path):
    from fastapi.testclient import TestClient

    from app import main
    from app.config import settings
    from app.language import llm
    monkeypatch.setattr(settings, "db_path", tmp_path / "t.db")
    monkeypatch.setattr(llm, "client", lambda: None)
    monkeypatch.setattr(main, "today_ist", lambda: TODAY)
    api = TestClient(main.app)

    r = api.post("/api/ask", json={"text": "Hamre paas 40 kuntal aloo hai. Aaj bechi ki ruki?", **NEAR}).json()
    assert r["status"] == "ok" and r["slots"]["language"] == "awadhi"
    assert r["facts"]["action"] == "move" and r["answer"]["lang"] == "awadhi"
    assert r["facts"]["best_mandi"] == "Far APMC" and "स्रोत" in r["answer"]["text"]
    saved = api.get(f"/api/answer/{r['id']}").json()
    assert saved["facts"]["gain_total"] == r["facts"]["gain_total"]
    assert saved["model"] == "rules" and saved["channel"] == "web"               # for "How this answer was made"
    bh = api.get(f"/api/answer/{r['id']}?lang=bhojpuri").json()["answer"]          # the dialect switch
    assert bh["lang"] == "bhojpuri" and "बेचीं" in bh["text"] and "30 नवंबर 2026" in bh["text"]

    need = api.post("/api/ask", json={"text": "aloo bechu ya ruku?"}).json()
    assert need["status"] == "need_more" and set(need["missing"]) == {"quantity", "location"}
    districts = need["districts"]
    assert len(districts) == len({d["en"] for d in districts}) == len({d["hi"] for d in districts}) == 75
    assert all(not d["hi"].isascii() for d in districts)


@pytest.mark.parametrize("channel", ["web", "web_voice"])
def test_ask_prompts_for_a_district_when_only_a_town_was_named(con, roads, monkeypatch, tmp_path, channel):
    from fastapi.testclient import TestClient

    from app import main
    from app.config import settings

    monkeypatch.setattr(settings, "db_path", tmp_path / "t.db")
    monkeypatch.setattr(main, "today_ist", lambda: TODAY)
    monkeypatch.setattr(main.llm, "client", lambda: None)
    # Even if the model infers the town's district, the farmer still gets to select it.
    monkeypatch.setattr(main.parse, "parse_query", lambda _: Slots(
        crop="potato", quantity=40, unit="qtl", village="khurjah", district="Bulandshahr"))
    looked_up = []
    monkeypatch.setattr(geo, "nominatim", lambda client, query, **kw: looked_up.append(query))
    api = TestClient(main.app)
    body = {"text": "मेरे पास 40 क्विंटल आलू है, khurjah में, आज बेचूं या रुकूं?", "channel": channel}

    prompt = api.post("/api/ask", json=body).json()
    assert prompt["status"] == "need_more" and prompt["missing"] == ["location"]
    assert len(prompt["districts"]) == 75 and prompt["slots"]["village"] is None
    assert prompt["slots"]["district"] is None and looked_up == []
    assert con.execute("SELECT count(*) FROM advice_log").fetchone()[0] == 0

    # A known district with no coordinates also stays on the form. The device pin can still complete it.
    retry = api.post("/api/ask", json={**body, "slots": {"district": "Bulandshahr"}}).json()
    assert retry["status"] == "need_more" and retry["missing"] == ["location"]
    assert looked_up == ["Bulandshahr, Uttar Pradesh"]
    pinned = api.post("/api/ask", json={**body, **NEAR}).json()
    assert pinned["status"] == "ok" and pinned["facts"]["origin"]["how"] == "device"

    result = api.post("/api/ask", json={**body, "slots": {"district": "Lucknow"}}).json()
    assert result["status"] == "ok" and result["facts"]["origin"]["label"] == "Lucknow"
    assert result["slots"]["village"] is None and result["facts"]["qty_qtl"] == 40

    # A town named with its district keeps the town: it is looked up first, the district is the fallback.
    monkeypatch.setattr(main.parse, "parse_query", lambda _: Slots(
        crop="potato", quantity=40, unit="qtl", village="malihabad", district="Lucknow"))
    looked_up.clear()
    both = api.post("/api/ask", json={"text": "40 क्विंटल आलू, malihabad, lucknow", "channel": channel}).json()
    assert both["status"] == "ok" and both["slots"]["village"] == "malihabad"
    assert looked_up[0] == "malihabad, Lucknow, Uttar Pradesh"


def test_a_link_outlives_a_restart_by_carrying_its_question(con, roads, monkeypatch, tmp_path):
    """Render keeps no disk: a redeploy or a wake-up loses the saved answers, so the link's ?q= rebuilds one."""
    import base64
    import json

    from fastapi.testclient import TestClient

    from app import db, main
    from app.config import settings
    from app.language import llm
    monkeypatch.setattr(settings, "db_path", tmp_path / "t.db")
    monkeypatch.setattr(llm, "client", lambda: None)
    monkeypatch.setattr(main, "today_ist", lambda: TODAY)
    api = TestClient(main.app)

    r = api.post("/api/ask", json={"text": "Hamre paas 40 kuntal aloo hai. Aaj bechi ki ruki?", **NEAR}).json()
    slots, origin, lang = main.from_code(r["q"])
    assert (slots.crop, slots.quantity, lang) == ("potato", 40, "awadhi") and origin["how"] == "device"
    assert (origin["lat"], origin["lon"]) == (round(NEAR["lat"], 3), round(NEAR["lon"], 3))   # ~100 m, not exact

    # the farmer's own transport level rides in the link too; a link sent before it existed (version 1) still reads
    mine, pin, _ = main.from_code(main.ask_code(slots.model_copy(update={"transport_x": 1.402}), origin, "hi"))
    assert mine.transport_x == 1.402 and (pin["lat"], pin["lon"]) == (origin["lat"], origin["lon"])
    v1 = [1, "awadhi", "potato", 40, "qtl", None, None, None, None, None, None, 26.85, 80.95]
    old, pin, lang = main.from_code(base64.urlsafe_b64encode(json.dumps(v1).encode()).decode().rstrip("="))
    got = (old.crop, old.quantity, old.transport_x, lang, pin["lat"], pin["lon"])
    assert got == ("potato", 40, None, "awadhi", 26.85, 80.95)
    assert api.post("/api/ask", json={"slots": {"crop": "potato", "quantity": 40, "transport_x": 50},
                                      **NEAR}).status_code == 422             # 50x our estimate: refused

    db.connect().execute("DELETE FROM advice_log").connection.commit()           # the restart
    assert api.get(f"/api/answer/{r['id']}").status_code == 404                  # an old link without ?q=
    back = api.get(f"/api/answer/{r['id']}?q={r['q']}").json()
    assert back["id"] == r["id"] and back["rebuilt"] is True and back["channel"] == "rebuilt"
    assert back["facts"]["best_mandi"] == r["facts"]["best_mandi"] and back["answer"]["lang"] == "awadhi"
    again = api.get(f"/api/answer/{r['id']}?q={r['q']}").json()                 # saved now: not rebuilt twice
    assert again["ts"] == back["ts"]
    assert db.connect().execute("SELECT count(*) FROM advice_log").fetchone()[0] == 1

    for bad in ("xyz", main.ask_code(main.Slots(crop="potato"), None, "hi"), "W10"):  # junk, no load/place, wrong shape
        assert api.get(f"/api/answer/abcdef123456?q={bad}").status_code == 404
    assert api.get(f"/api/answer/not-an-id?q={r['q']}").status_code == 404      # only our own id shape is rebuilt
    db.connect().execute("INSERT INTO advice_log VALUES ('0123456789ab', '', 'mandi_page', NULL, '{}', ?, 'rules')",
                         ('{"facts": {}}',)).connection.commit()                # a mandi page's row: no answer in it
    assert api.get("/api/answer/0123456789ab").status_code == 404


def test_an_unsure_dialect_gets_hindi_and_is_told_so(con, roads, monkeypatch, tmp_path):
    from fastapi.testclient import TestClient

    from app import main
    from app.config import settings
    from app.language import llm
    monkeypatch.setattr(settings, "db_path", tmp_path / "t.db")
    monkeypatch.setattr(llm, "client", lambda: None)
    monkeypatch.setattr(main, "today_ist", lambda: TODAY)
    api = TestClient(main.app)
    tie = api.post("/api/ask", json={"text": "hamre paas 40 kuntal aloo ba", **NEAR}).json()["answer"]  # 1 Awadhi, 1 Bhojpuri
    assert tie["lang"] == "hi" and tie["dialect_fallback"] and tie["text"].startswith("आपकी बोली")
    plain = api.post("/api/ask", json={"text": "mere paas 40 quintal aloo hai", **NEAR}).json()["answer"]
    assert plain["lang"] == "hi" and not plain["dialect_fallback"]                  # plain Hindi: nothing to say
    picked = api.post("/api/ask", json={"text": "hamre paas 40 kuntal aloo ba", "lang": "hi", **NEAR}).json()["answer"]
    assert not picked["dialect_fallback"]                                            # Hindi chosen, not fallen back to


def test_mandi_geocoded_to_a_same_named_place_elsewhere_is_moved_back(con):
    from app.collectors import geocode
    # 'Muradabad' matched a village near Lucknow; its real district (Sambhal) is ~230 km away
    con.execute("INSERT INTO mandis (name, district, lat, lon, geocode_source) "
                "VALUES ('Muradabad APMC', 'Sambhal', 26.95, 80.20, 'nominatim:town-no-district')")

    def nominatim(request: httpx.Request):
        q = request.url.params["q"]
        if q.startswith("Sambhal district"):
            return httpx.Response(200, json=[{"lat": "28.43", "lon": "78.56"}])
        if q.endswith("district, Uttar Pradesh") and "," not in q.split(" district")[0]:  # other centres: leave be
            return httpx.Response(200, json=[{"lat": "26.9", "lon": "80.9"}])
        return httpx.Response(200, json=[{"lat": "26.95", "lon": "80.20"}])   # town retry finds the wrong place again

    client = httpx.Client(transport=httpx.MockTransport(nominatim))
    assert geocode.fix_far_mandis(con, client, log=lambda *_: None, pause=0) >= 1
    row = con.execute("SELECT lat, lon, geocode_source FROM mandis WHERE name = 'Muradabad APMC'").fetchone()
    assert (row["lat"], row["lon"], row["geocode_source"]) == (28.43, 78.56, "nominatim:district-centre")


def test_a_price_far_out_of_line_is_flagged_and_listed_but_never_recommended(con, roads, monkeypatch):
    con.execute("INSERT INTO mandis (name, district, lat, lon, geocode_source) "
                "VALUES ('Odd APMC', 'Lucknow', 26.80, 80.90, 'test')")
    db.upsert_prices(con, [price("Odd APMC", "Lucknow", TODAY, 2500)])     # ~1.8x the 1,250-1,400 around it
    monkeypatch.setitem(roads, "Odd APMC", 8.0)
    f = decide_mod.decide(con, Slots(crop="potato", quantity=40, vehicle="tractor_trolley"), today=TODAY, origin=NEAR)
    flags = {o["market"]: o["unusual_price"] for o in f["options"]}
    assert flags == {"Odd APMC": True, "Far APMC": False, "Near APMC": False}   # listed, marked to check
    assert (f["action"], f["best_mandi"], f["price_check"]) == ("move", "Far APMC", False)  # but not where we send them


def test_only_far_away_mandis_means_no_price_not_a_long_haul(con, roads):
    con.execute("DELETE FROM prices WHERE market != 'Agra APMC'")    # only Agra (~290 km) has a price
    f = decide_mod.decide(con, Slots(crop="potato", quantity=40), today=TODAY, origin=NEAR)
    assert f["action"] == "no_price" and "options" not in f


def test_a_pricier_variety_filed_under_the_same_commodity_is_not_a_better_offer(con, roads):
    # Far reports only Basmati under the same commodity name; the farmer's nearest mandi trades common grain
    con.execute("DELETE FROM prices WHERE market = 'Far APMC'")
    db.upsert_prices(con, [price("Far APMC", "Barabanki", TODAY - timedelta(days=1), 3300, variety="Basmati")])
    f = decide_mod.decide(con, Slots(crop="potato", quantity=40, vehicle="tractor_trolley"), today=TODAY, origin=NEAR)
    assert (f["action"], f["best_mandi"]) == ("sell_here", "Near APMC")
    assert [o["market"] for o in f["options"]] == ["Near APMC"]      # Far drops out: no like-for-like price


def test_a_district_fallback_point_far_from_its_centre_moves_there_and_its_cached_roads_are_dropped(con):
    from app.collectors import geocode
    # "Raebarelli, Uttar Pradesh" once matched a spot in Lucknow: 66 km from the real district centre
    con.execute("INSERT INTO mandis (name, district, lat, lon, geocode_source) "
                "VALUES ('Raibareilly APMC', 'Raebarelli', 26.77, 80.94, 'nominatim:district-fallback')")
    con.execute("INSERT INTO road_km VALUES ('26.850,80.950', 'Raibareilly APMC', 9.0, 't')")
    centre = lambda r: httpx.Response(200, json=[{"lat": "26.25", "lon": "81.25"}] if "Rae Bareli district" in
                                      r.url.params["q"] else [{"lat": "26.9", "lon": "80.9"}])
    geocode.fix_far_mandis(con, httpx.Client(transport=httpx.MockTransport(centre)), log=lambda *_: None, pause=0)
    row = con.execute("SELECT lat, lon FROM mandis WHERE name = 'Raibareilly APMC'").fetchone()
    assert (row["lat"], row["lon"]) == (26.25, 81.25)
    assert con.execute("SELECT count(*) FROM road_km WHERE market = 'Raibareilly APMC'").fetchone()[0] == 0


def test_mandi_page_plans_a_sale_there_against_what_nearby_mandis_pay(con, roads, monkeypatch, tmp_path):
    from fastapi.testclient import TestClient

    from app import main
    from app.config import settings
    monkeypatch.setattr(settings, "db_path", tmp_path / "t.db")
    monkeypatch.setattr(main, "today_ist", lambda: TODAY)
    api = TestClient(main.app)

    near = api.get("/api/mandi/Near APMC?crop=potato&qty=40").json()
    # same money as test_moves_when_the_farther_mandi_pays_enough_more: Near nets 49,700, Far 52,780 (+77/qtl)
    assert (near["here"]["market"], near["here"]["net_total"]) == ("Near APMC", 49700)
    assert (near["advice"]["action"], near["advice"]["best_mandi"], near["advice"]["gain_per_qtl"]) == ("move", "Far APMC", 77)
    assert (near["plan"]["action"], near["plan"]["best_mandi"]) == ("sell_here", "Near APMC")   # the plan stays here
    assert [p["modal_price"] for p in near["prices"]] == [1200, 1300, 1000]                      # newest day first

    far = api.get("/api/mandi/Far APMC?crop=potato").json()          # compared against Far itself, nothing beats it
    assert (far["advice"]["action"], far["advice"]["compare_mandi"], far["plan"]["best_mandi"]) == ("sell_here", "Far APMC", "Far APMC")
    assert api.get("/api/mandi/Nowhere APMC").status_code == 404


def test_slips_among_the_neighbours_never_become_the_advice(con, monkeypatch):
    # mustard near Lucknow, Dec 2026: three of five nearby mandis carried slips, so their median was itself a slip
    near = [("Far APMC", 18000), ("S1 APMC", 17900), ("S2 APMC", 15000), ("N3 APMC", 8100), ("Near APMC", 7500)]
    far = [("Agra APMC", 8000), ("X1 APMC", 7800), ("X2 APMC", 8200), ("X3 APMC", 7900)]   # elsewhere in UP
    con.executemany("INSERT INTO mandis (name, district, lat, lon, geocode_source) VALUES (?, ?, ?, ?, 'test')", [
        ("S1 APMC", "Lucknow", 26.80, 81.10), ("S2 APMC", "Lucknow", 26.95, 80.80), ("N3 APMC", "Unnao", 26.70, 81.00),
        ("X1 APMC", "Agra", 27.50, 78.50), ("X2 APMC", "Agra", 27.00, 78.20), ("X3 APMC", "Varanasi", 25.30, 83.00)])
    db.upsert_prices(con, [price(m, "x", TODAY - timedelta(days=1), v, commodity="Mustard") for m, v in near + far])
    monkeypatch.setattr(geo, "road_km", lambda con, client, origin, mandis: {
        m["market"]: (geo.haversine_km(origin["lat"], origin["lon"], m["lat"], m["lon"]) * 1.3, "road") for m in mandis})
    f = decide_mod.decide(con, Slots(crop="mustard", quantity=20), today=TODAY, origin=NEAR)
    flagged = {o["market"]: o["unusual_price"] for o in f["options"]}
    # UP's median is 8,100: 18,000 and 17,900 are over twice it; 15,000 then sits 85% above the sound nearby 8,100
    assert flagged == {"Far APMC": True, "S1 APMC": True, "S2 APMC": True, "N3 APMC": False, "Near APMC": False}
    assert f["best_mandi"] in ("N3 APMC", "Near APMC") and not f["price_check"]
    assert not lookup.slip_test(False, [500, 600, 600, 700, 1400])(1400)   # potato, onion: east UP is dearer, fine


def test_dashboard_market_plan_preserves_origin_and_whole_load_costs(con, roads):
    from app.market_plan import MarketRequest, market_plan

    req = MarketRequest(crop="potato", lat=NEAR["lat"], lon=NEAR["lon"])
    nearby = market_plan(con, None, req, TODAY)
    assert nearby["facts"] is None
    assert {r["market"]: r["road_km"] for r in nearby["nearby"]} == {"Near APMC": 2.0, "Far APMC": 30.0}
    assert nearby["nearby"][0]["classes"]["Other|FAQ"] == 1300
    load = req.model_copy(update={"quantity": 40, "unit": "qtl", "vehicle": "tractor_trolley"})
    facts = market_plan(con, None, load, TODAY)["facts"]
    assert facts["best_mandi"] == "Far APMC"
    assert facts["options"][0]["net_total"] == 52780
    # a plan for a load is advice: logged like the mandi page's, with no question words
    assert [tuple(r) for r in con.execute("SELECT channel, farmer_query FROM advice_log")] == [("market_plan", None)]


def test_market_plan_refuses_an_unresolved_start(con):
    from fastapi import HTTPException
    from app.market_plan import MarketRequest, market_plan

    with pytest.raises(HTTPException) as error:
        market_plan(con, None, MarketRequest(crop="potato", district="Unknown place"), TODAY)
    assert error.value.status_code == 422


def test_market_plan_without_a_load_flags_slips_as_the_engine_does(con, monkeypatch):
    # mustard near Lucknow, Dec 2026: with no load the finder lists raw prices, so they carry the engine's flag
    from app.market_plan import MarketRequest, market_plan

    near = [("Far APMC", 18000), ("S1 APMC", 17900), ("S2 APMC", 15000), ("N3 APMC", 8100), ("Near APMC", 7500)]
    far = [("Agra APMC", 8000), ("X1 APMC", 7800), ("X2 APMC", 8200), ("X3 APMC", 7900)]
    con.executemany("INSERT INTO mandis (name, district, lat, lon, geocode_source) VALUES (?, ?, ?, ?, 'test')", [
        ("S1 APMC", "Lucknow", 26.80, 81.10), ("S2 APMC", "Lucknow", 26.95, 80.80), ("N3 APMC", "Unnao", 26.70, 81.00),
        ("X1 APMC", "Agra", 27.50, 78.50), ("X2 APMC", "Agra", 27.00, 78.20), ("X3 APMC", "Varanasi", 25.30, 83.00)])
    db.upsert_prices(con, [price(m, "x", TODAY - timedelta(days=1), v, commodity="Mustard") for m, v in near + far])
    monkeypatch.setattr(geo, "road_km", lambda con, client, origin, mandis: {
        m["market"]: (geo.haversine_km(origin["lat"], origin["lon"], m["lat"], m["lon"]) * 1.3, "road") for m in mandis})
    rows = market_plan(con, None, MarketRequest(crop="mustard", lat=NEAR["lat"], lon=NEAR["lon"]), TODAY)["nearby"]
    assert {r["market"]: r["unusual"] for r in rows} == {
        "Far APMC": True, "S1 APMC": True, "S2 APMC": True, "N3 APMC": False, "Near APMC": False}


def test_a_web_question_with_two_crops_answers_both(con, roads, monkeypatch, tmp_path):
    from fastapi.testclient import TestClient

    from app import main
    from app.config import settings
    monkeypatch.setattr(settings, "db_path", tmp_path / "t.db")
    monkeypatch.setattr(main, "today_ist", lambda: TODAY)
    monkeypatch.setattr(main.llm, "client", lambda: None)
    api = TestClient(main.app)

    r = api.post("/api/ask", json={"text": "40 kuntal aloo aur 30 kuntal dhan", **NEAR}).json()
    assert r["status"] == "ok" and r["facts"]["crop"] == "potato" and r["facts"]["qty_qtl"] == 40
    (other,) = r["also"]
    assert (other["crop"], other["quantity"]) == ("paddy", 30) and other["lead"]
    paddy = api.get(f"/api/answer/{other['id']}", params={"q": other["q"]}).json()
    assert paddy["facts"]["crop"] == "paddy" and paddy["facts"]["qty_qtl"] == 30
    assert api.get(f"/api/answer/{r['id']}").json()["also"] == r["also"]     # kept with the answer

    r = api.post("/api/ask", json={"text": "40 kuntal aloo, aur dhan bhi", **NEAR}).json()
    assert [(a["crop"], a["quantity"], "id" in a) for a in r["also"]] == [("paddy", None, False)]   # asked, not guessed
    assert "also" not in api.post("/api/ask", json={"text": "40 kuntal aloo", **NEAR}).json()
