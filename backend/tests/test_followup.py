"""Follow-ups: a change of one thing is decided again; a question about the answer gets the answer's own checked parts
(the LLM only picks the topic); nothing fits: say so and give the helpline."""
import json
from datetime import date

import pytest
from fastapi.testclient import TestClient

from app import main
from app.config import settings
from app.engine import msp
from app.language import compose, followup, llm, rules_parser
from app.language.slots import Slots
from test_decide import NEAR, TODAY, con, roads  # noqa: F401  (con and roads are fixtures)
from test_whatsapp import PHONE, api, post, text  # noqa: F401  (api is a fixture)

PADDY = {"action": "move", "crop": "paddy", "best_mandi": "Bareilly APMC", "compare_mandi": "Puranpur APMC",
         "gain_per_qtl": 450, "gain_total": 17997, "hold_days": 30, "p10": 3641, "p90": 3892, "hold_cost": 37,
         "hold_wins": 2, "source": "datagov", "price_date": date(2026, 12, 7), "assumed": True,
         "msp": msp.msp_status("paddy", date(2026, 12, 8), district="Pilibhit")}
POTATO = {**PADDY, "crop": "potato", "msp": msp.msp_status("potato", date(2026, 12, 8))}


@pytest.mark.parametrize("said, topic", [
    ("कौन से कागज़ लगेंगे?", "how_to_sell_at_centre"), ("paisa kitne din me aayega", "how_to_sell_at_centre"),
    ("nami kitni honi chahiye", "quality_rules"), ("धान सूखल चाहीं का?", "quality_rules"),
    ("kab tak kharid chalegi", "msp_and_dates"), ("एमएसपी कितना है", "msp_and_dates"),
    ("kray kendra kahan hai", "nearest_centre"), ("bhav kahan se aaya", "data_source"),
    ("इहे मंडी काहे?", "why_this_mandi"), ("bhav badhega kya", "price_outlook"),
    ("koi yojana hai?", "schemes"), ("kal barish hogi?", "none"),
])
def test_the_rules_pick_a_topic_when_the_llm_cannot(said, topic):
    assert followup.rules_topic(said) == topic


def test_the_llm_only_picks_a_topic_and_never_writes_the_reply(monkeypatch):
    monkeypatch.setattr(llm, "structured", lambda *a: {"topic": "quality_rules"})
    assert followup.classify("nami?", "paddy") == ("quality_rules", "llm")
    monkeypatch.setattr(llm, "structured", lambda *a: {"topic": "write your own answer"})   # off the list: rules
    assert followup.classify("nami kitni?", "paddy") == ("quality_rules", "rules")
    monkeypatch.setattr(llm, "structured", lambda *a: None)                                  # LLM down: rules
    assert followup.classify("kal barish hogi?", "paddy") == ("none", "rules")


def test_the_reply_is_the_answers_own_parts_filled_by_code():
    for lang in compose.LANGS:
        q = followup.reply(PADDY, "quality_rules", lang)
        assert q["parts"] == ["msp_quality", "msp_allowance"] and "17" in q["text"] and "₹20" in q["text"]
        assert lang == "en" or not compose._DIGIT.search(q["voice_text"])  # spoken: numbers as words
        how = followup.reply(PADDY, "how_to_sell_at_centre", lang)
        assert how["parts"] == ["msp_centre_how", "msp_centre_needs"] and "1800-1800-150" in how["text"] and "48" in how["text"]
        assert ("khatauni" if lang == "en" else "खतौनी") in how["text"]                       # the documents, from msp.yaml
        assert followup.reply(PADDY, "why_this_mandi", lang)["parts"] == ["action_move"]
        assert followup.reply(PADDY, "price_outlook", lang)["parts"] == ["outlook"]
        assert followup.reply(PADDY, "msp_and_dates", lang)["parts"] == ["msp_open"]
    # potato has no MSP and no purchase centre: a moisture question has no checked answer, so it says so
    none = followup.reply(POTATO, "quality_rules", "en")
    assert none["topic"] == "none" and none["parts"] == ["followup_unknown"] and "1800-1800-150" in none["text"]
    assert followup.reply(POTATO, "schemes", "hi")["parts"] == ["msp_none", "scheme_potato_support"]


def test_a_change_is_only_what_differs_and_never_the_mandi_just_advised():
    old = Slots(crop="paddy", quantity=40, unit="qtl", district="Pilibhit", language="bhojpuri")
    assert followup.changes(old, Slots(quantity=60, unit="qtl")) == ["quantity"]
    assert followup.changes(old, Slots(crop="wheat")) == ["crop"]
    assert followup.changes(old, Slots(crop="paddy", district="Pilibhit")) == []          # repeated, not changed
    assert followup.changes(old, Slots(district="Bareilly"), PADDY) == []                  # "बरेली ही काहे?"
    assert followup.changes(old, Slots(village="बरेली"), PADDY) == []
    assert followup.changes(old, Slots(district="Lucknow"), PADDY) == ["district"]
    # "jau" is barley, except after a verb: "ruk jau?" asks whether to wait (the follow-up check's first run)
    assert rules_parser.parse("ek mahina ruk jau to fayda hoga?").crop is None
    assert rules_parser.parse("10 quintal jau hai agra me").crop == "barley"
    # gpt-oss wrote the word "null" as the village of "Will it rain tomorrow?": that is no place, and no change
    assert followup.changes(old, Slots(village="null", district="None")) == []


def test_the_web_follow_up_decides_again_or_answers_from_the_answer(con, roads, monkeypatch, tmp_path):  # noqa: F811
    monkeypatch.setattr(settings, "db_path", tmp_path / "t.db")
    monkeypatch.setattr(llm, "client", lambda: None)
    monkeypatch.setattr(main, "today_ist", lambda: TODAY)
    api = TestClient(main.app)
    r = api.post("/api/ask", json={"text": "Hamre paas 40 kuntal aloo hai. Aaj bechi ki ruki?", **NEAR}).json()

    more = api.post("/api/followup", json={"id": r["id"], "q": r["q"], "text": "50 kuntal ho to?"}).json()
    assert more["kind"] == "answer" and more["changed"] == ["quantity"] and more["id"] != r["id"]
    again = api.get(f"/api/answer/{more['id']}").json()
    assert again["slots"]["quantity"] == 50 and again["channel"] == "web_followup"
    assert again["answer"]["lang"] == "awadhi"                                   # the farmer's dialect carries on

    why = api.post("/api/followup", json={"id": r["id"], "q": r["q"], "text": "ई मंडी काहे?", "lang": "en"}).json()
    assert why["kind"] == "topic" and why["topic"] == "why_this_mandi" and why["by"] == "rules"
    assert why["parts"] == ["action_move"] and why["lang"] == "en" and "Far" in why["text"]

    rain = api.post("/api/followup", json={"id": r["id"], "q": r["q"], "text": "kal barish hogi?"}).json()
    assert rain["topic"] == "none" and "1800-1800-150" in rain["text"]
    assert api.post("/api/followup", json={"id": "abcdef123456", "text": "kyon?"}).status_code == 404


def test_weather_followup_reads_the_forecast_saved_with_the_answer(monkeypatch):
    saved = {"facts": {**PADDY, "action": "hold", "price_date": "2026-12-07",
                       "hold_weather": {"source": "Open-Meteo", "status": "rain", "effect": "conditional",
                                        "risk_date": "2026-12-09", "to_date": "2026-12-10"}},
             "slots": {"crop": "paddy"}, "answer": {"lang": "en"}}
    monkeypatch.setattr(main, "get_answer", lambda *a, **kw: saved)
    monkeypatch.setattr(llm, "client", lambda: None)
    reply = TestClient(main.app).post("/api/followup", json={"id": "test", "text": "what about rain?"}).json()
    assert reply["kind"] == "topic" and reply["topic"] == "hold_weather"
    assert "9 Dec 2026" in reply["text"] and "only if" in reply["text"]


def test_in_chat_a_question_about_the_answer_gets_its_checked_part(api):  # noqa: F811
    post(api, text(1, "Hamre paas 40 kuntal aloo hai"))
    post(api, {"from": PHONE, "id": "wamid.2", "type": "location",
               "location": {"latitude": NEAR["lat"], "longitude": NEAR["lon"]}})
    facts = json.loads(main.db.connect().execute("SELECT recommendation_json FROM advice_log").fetchone()[0])["facts"]
    facts["price_date"] = date.fromisoformat(facts["price_date"])
    answer_voice, pins = api.voices[-1][1], len(api.pins)
    assert "स्रोत" in answer_voice                                             # the answer went out spoken too
    post(api, text(3, "ई मंडी मा बेचै की सलाह काहे दिहेव?"))
    why = followup.reply(facts, "why_this_mandi", "awadhi")
    assert api.sent[-1][1] == why["text"]
    assert api.voices[-1] == (PHONE, why["voice_text"]) != (PHONE, answer_voice)   # the follow-up spoken, not the answer
    assert len(api.pins) == pins                                               # and no second pin of the same mandi
    post(api, text(40, "बरखा होत है, ई मंडी मा बेचै की सलाह काहे दिहेव?"))     # a rain word, but this answer has no forecast
    assert api.sent[-1][1] == why["text"]
    post(api, text(4, "kal mausam kaisa rahega bataiye zara"))                 # fits no topic: says so, gives the helpline
    assert api.sent[-1][1] == followup.reply(facts, "none", "awadhi")["text"]
    assert api.voices[-1][1] == followup.reply(facts, "none", "awadhi")["voice_text"]
    post(api, text(5, "50 kuntal ho to?"))                                     # a change: the full answer again
    assert "स्रोत" in api.sent[-1][1] and api.sent[-1][1].count("/answer/") == 1
    post(api, text(6, "hamre paas 50 kuntal aloo hai, ka kari bechi ki na"))   # the question asked again: answered
    assert "स्रोत" in api.sent[-1][1] and api.sent[-1][1].count("/answer/") == 1
