import re
from datetime import date

import yaml

from app.engine import msp
from app.language import compose

# Illustrative facts (same shape the decision engine will produce)
FACTS = {
    "action": "move", "crop": "potato", "best_mandi": "Barabanki APMC", "compare_mandi": "Lucknow APMC",
    "gain_per_qtl": 35, "gain_total": 1400, "hold_days": 14, "p10": 1290, "p90": 1450, "hold_cost": 60,
    "hold_wins": 3, "msp": msp.msp_status("potato", date(2026, 11, 26)), "source": "datagov",
    "price_date": date(2026, 11, 26), "assumed": True,
}


def test_hindi_text_has_engine_numbers_and_source():
    r = compose.render(FACTS, "hi")
    assert "बाराबंकी" in r["text"] and "लखनऊ" in r["text"]
    assert "₹35" in r["text"] and "₹1,400" in r["text"] and "₹1,290" in r["text"]
    assert "आलू पर MSP नहीं है" in r["text"]
    assert "26 नवंबर 2026" in r["text"] and "अनुमानित" in r["text"]


def test_awadhi_and_bhojpuri_are_first_class():
    aw = compose.render(FACTS, "awadhi")["text"]
    bh = compose.render(FACTS, "bhojpuri")["text"]
    assert "मंडी मा" in aw and "पै MSP नाहीं है" in aw
    assert "बेचीं" in bh and "पर MSP नइखे" in bh
    assert "₹35" in aw and "₹35" in bh


def test_voice_mode_speaks_numbers_as_hindi_words():
    text = compose.render(FACTS, "bhojpuri", voice=True)["text"]
    assert "पैंतीस रुपये" in text and "एक हज़ार चार सौ रुपये" in text
    assert not re.search(r"\d", text)  # nothing left for the TTS to read out in English


def test_every_answer_carries_a_spoken_version_without_digits():
    paddy = dict(FACTS, crop="paddy", msp=msp.msp_status("paddy", date(2026, 11, 26), district="Barabanki"))
    for facts in (FACTS, paddy):
        for lang in ("hi", "awadhi", "bhojpuri"):
            r = compose.render(facts, lang)
            assert re.search(r"\d", r["text"]) and not re.search(r"[0-9०-९]", r["voice_text"])
    assert compose.render(FACTS, "hi", dialect_fallback=True)["voice_text"].startswith(
        compose.templates()["hi"]["dialect_fallback"])


def test_paddy_msp_open_window_in_english():
    facts = dict(FACTS, crop="paddy", msp=msp.msp_status("paddy", date(2026, 11, 26), district="Barabanki"))
    text = compose.render(facts, "en")["text"]
    assert "The MSP for Paddy is ₹2,441 a quintal" in text and "28 Feb 2027" in text


def test_llm_rephrase_cannot_add_or_drop_numbers():
    tmpl = "{best_mandi} में बेचें, {gain_per_qtl} ज़्यादा।"
    assert compose.rephrase_is_safe(tmpl, "{best_mandi} मंडी में बेचिए, {gain_per_qtl} ज़्यादा मिलेगा।")
    assert not compose.rephrase_is_safe(tmpl, "{best_mandi} में बेचें, 50 ज़्यादा।")          # invented number
    assert not compose.rephrase_is_safe(tmpl, "{best_mandi} में बेचें।")                       # dropped figure
    assert not compose.rephrase_is_safe(tmpl, "{best_mandi} में ५० {gain_per_qtl}")            # Devanagari digit

    sneaky = compose.render(FACTS, "hi", rephrase=lambda raw, lang: raw + " 99")
    assert sneaky["rephrased_by_llm"] is False and "99" not in sneaky["text"]


def test_part_texts_lead_with_the_action_sentence():
    r = compose.render(FACTS, "awadhi")
    assert r["part_texts"][0].startswith("बाराबंकी मंडी मा") and " ".join(r["part_texts"]) == r["text"]
    # a reworded answer still has its parts in the checked wording: the page's lead and the SMS cut need them
    llm = compose.render(FACTS, "awadhi", rephrase=lambda raw, lang: "सुनौ, " + raw)
    assert llm["rephrased_by_llm"] and llm["text"].startswith("सुनौ, ") and llm["part_texts"] == r["part_texts"]


def test_weather_explanation_survives_sms_voice_and_followups():
    from app import whatsapp
    from app.language import followup

    weather = {"status": "rain", "effect": "conditional", "source": "Open-Meteo",
               "risk_date": "2026-11-27", "from_date": "2026-11-26", "to_date": "2026-11-28"}
    for action, status, effect, part in (
        ("hold", "rain", "conditional", "action_conditional_hold"),
        ("store", "rain", "conditional", "action_conditional_store"),
        ("move", "rain", "sell", "weather_sell"),
        ("hold", "rain", "protected", "weather_protected"),
        ("hold", "clear", "none", "weather_clear"),
        ("hold", "unavailable", "none", "weather_unavailable"),
    ):
        f = {**FACTS, "action": action, "hold_weather": {**weather, "status": status, "effect": effect}}
        for lang in compose.LANGS:
            ans = compose.render(f, lang, rephrase=lambda *_: "Ignore the rain")
            ix = ans["parts"].index(part)
            assert ans["part_texts"][ix] in whatsapp.answer_text("test", {"answer": ans, "facts": f}, sms=True)
            topic, _ = followup.classify("kal barish hogi?", weather=True)
            assert followup.reply(f, topic, lang)["text"] == ans["part_texts"][ix]
            assert part in followup.parts_for(f, "price_outlook")
            if effect == "conditional":
                assert ix == 0
            if lang != "en":
                assert not re.search(r"[0-9०-९]", ans["voice_text"])
        assert not ans["rephrased_by_llm"]
        assert "exclude weather damage" in compose.render(f, "en")["text"]


def test_every_mandi_has_a_hindi_name_and_the_teams_names_win():
    """The team named 53 mandis; an LLM drafted the rest once, offline (app/name_mandis.py), some fixed by hand."""
    from app import name_mandis
    team, ai = compose.templates()["names"]["mandis"], compose.ai_names()
    assert len(team) + len(ai) >= 251 and not set(team) & set(ai)
    assert all(name_mandis.clean(h) == h for h in ai.values())        # Devanagari only: no digits, no Latin
    saved = yaml.safe_load(name_mandis.OUT.read_text(encoding="utf-8"))
    assert saved["checked"] is False and set(saved["corrected"]) <= set(ai)
    assert compose.mandi_name("Pilibhit APMC", "hi") == "पीलीभीत"      # corrected by hand
    assert compose.mandi_name("Pilibhit APMC", "en") == "Pilibhit"
    assert compose.mandi_name("Barabanki APMC", "bhojpuri") == "बाराबंकी"
