"""MSP and government buying: purchase windows by division, the purchase centre against the mandi, and what the
answer says in every language. Money is worked out by hand below; the MSP and allowance come from the rules file."""
import re
from datetime import date, timedelta

from app import db, whatsapp
from app.engine import decide as decide_mod
from app.engine import geo, msp, rules, takehome
from app.engine.places import DIVISIONS
from app.language import compose
from app.language.slots import Slots

from test_decide import NEAR, TODAY, con, price, roads  # noqa: F401  (fixtures)

PADDY = "Paddy(Common)"
CFG = rules.load("msp")
ALLOWANCE = CFG["crops"]["paddy"].get("allowance_rs_per_qtl", 0)
MSP_PADDY = CFG["crops"]["paddy"]["msp"]["common"]


def paddy(con, near, far, d=TODAY - timedelta(days=1)):
    db.upsert_prices(con, [price("Near APMC", "Lucknow", d, near, PADDY, "Common"),
                           price("Far APMC", "Barabanki", d, far, PADDY, "Common")])


def test_every_up_district_has_a_paddy_purchase_window():
    for div, districts in DIVISIONS.items():
        for d in districts:
            assert msp.msp_status("paddy", TODAY, district=d)["window"], (div, d)
    # spellings from the price feed and the census map to the same district
    assert msp.msp_status("paddy", TODAY, district="Khiri (Lakhimpur)")["window"] == \
        msp.msp_status("paddy", TODAY, district="Lakhimpur Kheri")["window"]


def test_purchase_centre_beats_a_mandi_below_msp(con, roads, monkeypatch):
    monkeypatch.setattr(msp, "nearest_centre", lambda crop, lat, lon: None)   # no centre on the list near: stand-in
    paddy(con, 2100, 2150)
    f = decide_mod.decide(con, Slots(crop="paddy", quantity=40, vehicle="tractor_trolley"), today=TODAY, origin=NEAR)
    # Far nets 86,000 - 1,700 - 1,720 - 400 = 82,180 (2,054.5/qtl) and beats Near (2,026.5) by 28: the mandi pick.
    # Centre: MSP + allowance - the trip to the nearest mandi, 860 / 40 = 21.5 a quintal.
    c = f["msp_centre"]
    want = MSP_PADDY + ALLOWANCE - 21.5 - 2054.5
    assert f["action"] == "sell_msp" and f["best_mandi"] == "Far APMC" and c["mandi_net_per_qtl"] == round(2054.5)
    assert c["gain_per_qtl"] == round(want) and c["gain_total"] == round(want * 40) and c["km_from"] == "Near APMC"
    assert f["msp_gap"] == MSP_PADDY - 2150
    for lang in compose.LANGS:
        r = compose.render(f, lang)
        assert r["parts"][0] == "action_sell_msp" and [k for k in r["parts"] if k.startswith("msp_")] == \
            ["msp_quality", "msp_allowance", "msp_centre_how"], lang
        assert f"₹{compose.format_inr(round(want))}" in r["text"], lang
        if lang != "en":
            assert not re.search(r"[0-9०-९]", compose.render(f, lang, voice=True)["voice_text"]), lang


def test_a_centre_that_beats_waiting_sells_this_week_not_on_the_wait_date(con, roads, monkeypatch):
    monkeypatch.setattr(msp, "nearest_centre", lambda crop, lat, lon: None)
    wait = {"sell_on": (TODAY + timedelta(days=30)).isoformat(), "hold_median_gain": 10,
            "calendar": {"sell_window": []}}                  # waiting had won (30 days, beyond the calendar)
    monkeypatch.setattr(decide_mod, "outlook_at", lambda *a: ("hold", wait))
    paddy(con, 2100, 2150)
    f = decide_mod.decide(con, Slots(crop="paddy", quantity=40, vehicle="tractor_trolley"), today=TODAY, origin=NEAR)
    assert f["action"] == "sell_msp" and f["sell_on"] is None
    assert f["calendar"]["sell_window"] == decide_mod.this_week(TODAY) and f["calendar"]["sell_window"][0] ==         TODAY.isoformat()


def test_the_trip_is_to_the_nearest_purchase_centre_on_the_state_list(con, roads, monkeypatch):
    centres = {"paddy": [
        {"name": "Far Centre", "agency": "PCF", "block": "B", "place": "P", "location": "village", "address": "A",
         "lat": 27.30, "lon": 80.95},
        {"name": "Close Centre", "agency": "FCS", "block": "B", "place": "P", "location": "mandi", "address": "A",
         "lat": 26.90, "lon": 80.95}]}
    monkeypatch.setattr(msp, "_centres", lambda: centres)
    paddy(con, 2100, 2150)
    f = decide_mod.decide(con, Slots(crop="paddy", quantity=40, vehicle="tractor_trolley"), today=TODAY, origin=NEAR)
    c = f["msp_centre"]
    km = geo.haversine_km(NEAR["lat"], NEAR["lon"], 26.90, 80.95) * geo.ROAD_FACTOR     # ~7.2 km by road (estimate)
    fleet = takehome.vehicles()
    transport = takehome.transport_cost(40, fleet["tractor_trolley"], km) / 40
    assert c["centre"]["name"] == "Close Centre" and c["km"] == round(km) and c["km_from"] is None
    assert c["net_per_qtl"] == round(MSP_PADDY + ALLOWANCE - transport) and f["action"] == "sell_msp"
    r = compose.render(f, "hi")
    assert r["parts"][r["parts"].index("msp_centre_near"):][:2] == ["msp_centre_near", "msp_quality"]
    assert "Close Centre" in r["text"] and f"लगभग {round(km)} किलोमीटर" in r["text"]
    sms = whatsapp.answer_text("id", {"facts": f, "answer": r}, sms=True)    # SMS: the centre stays, the extras go
    assert "Close Centre" in sms and "नमी" not in sms and "उतराई" not in sms and "1800-1800-150" in sms
    # none within reach: the nearest mandi stands in
    assert msp.nearest_centre("paddy", 30.0, 78.0) is None and msp.nearest_centre("onion", 26.9, 80.95) is None


def test_mandi_above_msp_keeps_the_mandi_and_says_by_how_much(con, roads):
    paddy(con, MSP_PADDY + 300, MSP_PADDY + 320)
    f = decide_mod.decide(con, Slots(crop="paddy", quantity=40, vehicle="tractor_trolley"), today=TODAY, origin=NEAR)
    assert f["action"] in ("move", "sell_here") and f["msp_centre"]["gain_per_qtl"] < 0 and f["msp_gap"] == 0
    assert "msp_mandi_better" in compose.render(f, "hi")["parts"]


def test_no_centre_comparison_once_buying_has_closed_or_in_the_backtest(con, roads):
    after = date(2027, 3, 15)
    db.upsert_prices(con, [price("Near APMC", "Lucknow", after - timedelta(days=1), 2000, PADDY, "Common")])
    f = decide_mod.decide(con, Slots(crop="paddy", quantity=40, vehicle="tractor_trolley"), today=after, origin=NEAR)
    assert f["msp"]["status"] == "over" and f["msp_centre"] is None and f["action"] != "sell_msp"
    assert "msp_closed" in compose.render(f, "hi")["parts"]
    paddy(con, 2100, 2150)
    f = decide_mod.decide(con, Slots(crop="paddy", quantity=40, vehicle="tractor_trolley"), today=TODAY, origin=NEAR,
                          weigh_msp=False)
    assert f["msp_centre"] is None and f["action"] == "move"


def test_price_support_crop_below_msp_says_how_the_government_buys_it(con, roads):
    m = msp.msp_status("mustard", TODAY)["msp_rs_per_qtl"]
    db.upsert_prices(con, [price("Near APMC", "Lucknow", TODAY - timedelta(days=1), m - 500, "Mustard", "Other")])
    f = decide_mod.decide(con, Slots(crop="mustard", quantity=20, vehicle="tractor_trolley"), today=TODAY, origin=NEAR)
    assert f["msp"]["buying"] == "pss" and f["msp_gap"] == 500 and f["msp_centre"] is None
    parts = compose.render(f, "bhojpuri")["parts"]
    assert "msp_pss" in parts and "msp_below" in parts


def test_new_msp_sentences_keep_placeholders_alike_and_carry_no_digits():
    t = compose.templates()
    keys = [k for k in t["hi"] if k.startswith(("msp_", "scheme_")) or k == "action_sell_msp"]
    assert {"action_sell_msp", "msp_centre_how", "msp_centre_close", "msp_mandi_better", "msp_pss", "msp_below"} <= set(keys)
    for key in keys:
        found = {lang: sorted(re.findall(r"\{(\w+)\}", t[lang][key])) for lang in compose.LANGS}
        assert len({tuple(v) for v in found.values()}) == 1, key
        assert not any(re.search(r"[0-9०-९]", t[lang][key]) for lang in compose.LANGS), key


def test_helpline_is_read_out_digit_by_digit():
    assert compose.format_value("helpline", "1800-1800-150", "hi", voice=True).startswith("एक आठ शून्य शून्य")
    assert compose.format_value("helpline", "1800-1800-150", "hi", voice=False) == "1800-1800-150"


def test_centre_pages_keep_the_place_and_never_the_in_charges_details():
    import base64
    from app.collectors import centres
    row = lambda *c: "<tr>" + "".join(f"<td>{x}</td>" for x in c) + "</tr>"
    page = (row(*range(1, 16))                                                    # the column-number row
            + row(1, "FCS", "बी0 पेक्स केंद्र अ", "क्रय केंद्र", "तहसील", "ग्रामीण", "ब्लॉक", "RAM LAL", "सचिव", "मंडी परिसर के भीतर",
                  "गाँव", "9876543210", "26.47960", "81.57298", "पता")
            + row(2, "PCF", "केंद्र ब", "क्रय केंद्र", "", "", "", "X", "", "", "", "9000000000", "0", "0", ""))  # no coordinates
    rows = centres.parse_centres(page, "paddy")
    assert [r["name"] for r in rows] == ["बी॰ पेक्स केंद्र अ"] and rows[0]["lat"] == 26.4796
    assert "RAM LAL" not in str(rows) and "9876543210" not in str(rows) and set(rows[0]) == set(centres.FIELDS)
    link = lambda code: f'href="CenterCountReport_Center.aspx?Dcode={base64.b64encode(code.encode()).decode()}"'
    listing = link("0_15_1_1_751_0_E") + link("0_15_1_0_751_0_E") + link("0_15_1_0_751_0_F") + link("01_15_3_0_143_0_E")
    assert centres.district_codes(listing) == ["0_15_1_0_751_0_E", "01_15_3_0_143_0_E"]
