import re
from datetime import date

from fastapi.testclient import TestClient

from app import complaint, main
from app.config import settings
from app.language import llm


def test_every_route_names_a_sourced_contact_for_every_place():
    d = complaint.data()
    for cid, c in d["contacts"].items():
        assert c["source"] and c["date"] and isinstance(c["assumption"], bool) and c["name"]["en"] and c["name"]["hi"], cid
        assert c.get("phone") is None or re.fullmatch(r"[\d-]{4,13}", c["phone"]), cid
    for k, p in d["problems"].items():
        assert set(p["route"]) == set(complaint.PLACES), k
        assert all(cid in d["contacts"] for r in p["route"].values() for cid in r), k
        assert p["label"]["en"] and p["label"]["hi"] and p["keep"]["en"] and p["keep"]["hi"], k
    # the purchase-centre line is the same number the MSP answers give
    from app.engine import rules
    assert d["contacts"]["fcs"]["phone"] == rules.load("msp")["up_centres"]["helpline"]


def test_backup_rules_pick_the_problem_and_the_place():
    r = complaint.pick_rules
    assert r("सीतापुर क्रय केंद्र पर 10 दिन से धान का पैसा नहीं मिला") == ("late_payment", "centre")
    assert r("barabanki mandi me vyapari ne kam tol kiya") == ("short_weighing", "mandi")
    assert r("kray kendra band tha, wapas bhej diya") == ("centre_closed", "centre")
    assert r("आढ़ती ने कमीशन के नाम पर ज़्यादा पैसा काट लिया") == ("mandi_fee", "mandi")
    assert r("kuch samajh nahi aa raha") == ("other", "unknown")


def test_the_llm_only_picks_from_the_lists_and_code_names_the_offices(monkeypatch):
    monkeypatch.setattr(llm, "structured", lambda system, user, schema: {"problem": "late_payment", "place": "centre"})
    u = complaint.understand("सीतापुर में धान बेचा, भुगतान नहीं आया")
    assert (u["problem"], u["place"], u["district"]) == ("late_payment", "centre", "Sitapur") and u["by"] != "rules"
    r = complaint.reply(u, "hi")
    assert [c["id"] for c in r["contacts"]] == ["fcs", "dfmo", "cm"]
    assert r["contacts"][1]["name"] == "ज़िला खाद्य विपणन अधिकारी, सीतापुर"
    assert r["contacts"][0]["phone"] == "1800-1800-150" and r["contacts"][2]["phone"] == "1076"
    msg = complaint.text(r)
    assert "1800-1800-150" in msg and "jansunwai.up.nic.in" in msg and "सीतापुर" in msg
    # an answer outside the lists is ignored: the rules decide
    monkeypatch.setattr(llm, "structured", lambda system, user, schema: {"problem": "write a letter", "place": "centre"})
    assert complaint.understand("mandi me kam tol")["by"] == "rules"
    monkeypatch.setattr(llm, "structured", lambda system, user, schema: None)
    u = complaint.understand("mandi me kam tol")
    assert (u["problem"], u["place"], u["by"]) == ("short_weighing", "mandi", "rules")
    r = complaint.reply(u, "en")
    assert [c["id"] for c in r["contacts"]] == ["mandi_samiti", "legal_metrology", "nch", "cm"]
    assert r["contacts"][2]["phone"] == "1915"


def test_the_endpoint_counts_without_keeping_the_words(monkeypatch):
    monkeypatch.setattr(llm, "client", lambda: None)
    saved = []
    monkeypatch.setattr(settings, "database_url", "postgresql://test")

    class Con:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def execute(self, sql, params=()): saved.append(params)
    monkeypatch.setattr(complaint.pg, "connect", lambda: Con())
    api = TestClient(main.app)
    words = "लखनऊ मंडी में आढ़ती ने 15 दिन से पैसा नहीं दिया, मेरा नाम रामू है"
    r = api.post("/api/complaint", json={"text": words, "lang": "hi"}).json()
    assert r["problem"] == "late_payment" and r["place"] == "mandi" and r["district"] == "Lucknow" and r["counted"]
    assert saved[-1][1:] == ("late_payment", "mandi", "Lucknow", "web")
    assert "रामू" not in str(saved) and words not in str(saved)
    assert isinstance(saved[-1][0], date)

    monkeypatch.setattr(settings, "database_url", "")
    r = api.post("/api/complaint", json={"text": "mandi me kam tol", "lang": "en"}).json()
    assert r["counted"] is False and r["label"] == "Weighed short"
    assert api.get("/api/complaints/summary").json() is None
    assert api.post("/api/complaint", json={"text": "x"}).status_code == 422
    # picked by code from a failed slip check: no words, the same lists, a real district or none
    r = api.post("/api/complaint", json={"problem": "mandi_fee", "place": "mandi", "district": "Bara Banki", "lang": "en",
                                         "channel": "slip"}).json()
    assert (r["problem"], r["place"], r["district"], r["by"]) == ("mandi_fee", "mandi", "Barabanki", "slip")
    assert r["contacts"][0]["id"] == "mandi_samiti"
    assert api.post("/api/complaint", json={"problem": "anything"}).status_code == 422
    assert api.post("/api/complaint", json={"problem": "other", "place": "moon"}).status_code == 422
    assert complaint.given("other", "mandi", "not a place")["district"] is None


def test_a_chat_message_naming_a_complaint_gets_the_offices_not_advice(monkeypatch, tmp_path):
    from app import db, whatsapp
    monkeypatch.setattr(llm, "client", lambda: None)
    monkeypatch.setattr(settings, "db_path", tmp_path / "t.db")
    monkeypatch.setattr(settings, "database_url", "")
    con = db.connect()

    def never(*a):
        raise AssertionError("a complaint must not be advised on")
    msg = {"from": "tg:42", "id": "tg:1", "type": "text", "text": {"body": "शिकायत: सीतापुर क्रय केंद्र पर धान का भुगतान नहीं मिला"}}
    out = whatsapp.reply(con, msg, never)
    assert out.startswith("शिकायत: भुगतान नहीं मिला · क्रय केंद्र पर · सीतापुर")
    assert "1800-1800-150" in out and "1076" in out
    msg["text"]["body"] = "complaint: weighed short at Barabanki mandi"
    assert "0522-2628063" in whatsapp.reply(con, msg, never, sms=True)   # Legal Metrology, by rules too


def test_quality_and_registration_problems_carry_the_rule_that_settles_them(monkeypatch):
    monkeypatch.setattr(llm, "structured", lambda system, user, schema: None)      # the backup rules
    u = complaint.understand("सीतापुर क्रय केंद्र पर नमी ज़्यादा बताकर धान लौटा दिया")
    assert (u["problem"], u["place"], u["district"], u["crop"]) == ("quality_cut", "centre", "Sitapur", "paddy")
    r = complaint.reply(u, "hi")
    assert [c["id"] for c in r["contacts"]] == ["fcs", "dfmo", "cm"]
    assert "नमी 17% तक" in r["note"]["text"] and "DFPD" in r["note"]["source"]       # the limit, from msp.yaml
    assert complaint.pick_rules("kendra pe nami jyada bata ke mana kar diya")[0] == "quality_cut"   # not "closed"
    r = complaint.reply(complaint.understand("nami bata ke wapas kar diya"), "en")    # no crop named: every limit
    assert "Paddy 17%" in r["note"]["text"] and "Maize 14%" in r["note"]["text"]
    u = complaint.understand("token nahi mila, panjikaran me dikkat")
    r = complaint.reply(u, "hi")
    assert u["problem"] == "token_issue" and r["note"]["link"].startswith("https://eproc.up.gov.in/")
    assert "eproc.up.gov.in" in complaint.text(r)


def test_every_reply_carries_what_the_application_asks_and_sourced_hours():
    for k in complaint.data()["problems"]:
        for lang in ("hi", "en"):
            r = complaint.reply({"problem": k, "place": "mandi", "district": None, "crop": None, "by": "rules"}, lang)
            assert r["ask"] and all("{district}" not in c["name"] for c in r["contacts"]), (k, lang)
    r = complaint.reply({"problem": "short_weighing", "place": "mandi", "district": None, "crop": None, "by": "rules"}, "en")
    nch = next(c for c in r["contacts"] if c["id"] == "nch")
    assert nch["hours"] == "8 am to 8 pm" and "8 am to 8 pm" in nch["source"]          # only hours a source states
    assert next(c for c in r["contacts"] if c["id"] == "cm")["hours"] is None
    r = complaint.reply({"problem": "late_payment", "place": "centre", "district": None, "crop": None, "by": "rules"}, "hi")
    assert next(c for c in r["contacts"] if c["id"] == "dfmo")["template"] == "ज़िला खाद्य विपणन अधिकारी, {district}"
