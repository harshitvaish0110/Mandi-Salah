"""Price alerts: only when asked for (ALERT; STOP deletes), only on Telegram and SMS, only on a newer price day, and only
when the advice turned to sell or the take-home rose enough. The number is sealed; every figure comes from code."""
import re
from datetime import date

import pytest

from app import alerts, whatsapp
from app.config import settings
from app.language import compose
from test_decide import NEAR, con, roads  # noqa: F401  (con and roads are fixtures)
from test_telegram import CHAT, bot, post  # noqa: F401  (bot is a fixture)
from test_whatsapp import PHONE, api, text  # noqa: F401
from test_whatsapp import post as wa_post

R = {"min_rise_rs_per_qtl": 50, "cooldown_days": 3, "max_sms_per_run": 40, "lasts_days": 30}


def facts(action="move", net=1100, day="2026-12-03", **more):
    return {"crop": "potato", "action": action, "best_mandi": "Far APMC", "price_date": day, "source": "datagov",
            "options": [{"market": "Far APMC", "net_per_qtl": net}], **more}


def row(**more):
    return {"id": 1, "channel": "telegram", "crop": "potato", "lang": "hi", "base_rs": 1000, "seen_action": "sell_here",
            "seen_date": date(2026, 12, 2), "last_sent": None, "question": {"slots": {"crop": "potato"}}, **more}


def test_alert_and_stop_words():
    assert alerts.wants("ALERT") == alerts.wants("अलर्ट चालू") == alerts.wants("alert on karo") == "on"
    assert alerts.wants("STOP") == alerts.wants("alert band") == alerts.wants("अलर्ट बंद") == "off"
    assert alerts.wants("केंद्र बंद है") is None                      # a closed centre is not "stop"
    assert alerts.wants("40 quintal aloo lucknow") is None
    assert alerts.wants("mujhe alert chahiye jab bhav badhe to batana") is None   # long: answered as a question


def test_the_number_is_sealed_and_a_new_secret_cannot_read_it(monkeypatch):
    monkeypatch.setattr(settings, "wa_app_secret", "one")
    blob = alerts.seal("+919800000000")
    assert b"9800000000" not in blob and alerts.unseal(blob) == "+919800000000"
    monkeypatch.setattr(settings, "wa_app_secret", "two")
    assert alerts.unseal(blob) is None


def test_only_news_worth_a_message_sends_one():
    today = date(2026, 12, 3)
    assert alerts.worth(facts(net=1100), row(), today, R) == "rise"               # +100 >= 50
    assert alerts.worth(facts(net=1030), row(), today, R) is None                 # +30: not enough
    assert alerts.worth(facts(net=1010), row(seen_action="hold"), today, R) == "sell_now"   # wait turned to sell
    assert alerts.worth(facts(action="hold"), row(), today, R) is None            # still wait: nothing to sell at
    assert alerts.worth(facts(net=1500, price_check=True), row(), today, R) is None   # never on a likely slip
    assert alerts.worth(facts(net=1500, day="2026-12-02"), row(), today, R) is None   # no newer price
    assert alerts.worth(facts(net=1500), row(last_sent=date(2026, 12, 1)), today, R) is None   # once in 3 days
    centre = facts(action="sell_msp", msp_centre={"net_per_qtl": 2400.4})
    assert alerts.take_home(centre) == 2400 and alerts.take_home(facts(action="no_price")) is None


def test_alert_sentences_alike_in_four_languages_with_no_digits_of_their_own():
    t = compose.templates()
    for key in ("alert_hint", "alert_on", "alert_off", "alert_need_question", "alert_not_here", "alert_unavailable",
                "alert_rise", "alert_sell_now", "alert_stop"):
        found = {lang: sorted(re.findall(r"\{(\w+)\}", t[lang][key])) for lang in compose.LANGS}
        assert len({tuple(v) for v in found.values()}) == 1, key
        assert not any(re.search(r"[0-9०-९]", t[lang][key]) for lang in compose.LANGS), key
    head, voice = alerts.headline("rise", facts(net=1100), 1000, "bhojpuri")
    assert "₹1,100" in head and "₹100" in head and "3 दिसंबर 2026" in head
    assert not re.search(r"[0-9०-९]", voice)                                    # the voice reads words


def test_the_evening_check_sends_the_alert_with_the_full_answer_and_moves_the_baseline(monkeypatch):
    monkeypatch.setattr(settings, "wa_app_secret", "s")
    monkeypatch.setattr(settings, "frontend_url", "https://mandi.example")
    record = {"facts": facts(net=1100), "q": "abc", "answer": {"text": "पूरी सलाह", "lang": "hi", "parts": [],
                                                               "part_texts": [], "voice_text": "पूरी सलाह बोलकर"}}
    sent = []
    rows = [row(addr=alerts.seal("tg:7")), row(id=2, addr=alerts.seal("tg:8"), base_rs=1090),   # +10: no alert
            row(id=3, channel="sms", addr=alerts.seal("+919800000000"))]
    updates, stats = alerts.check(rows, lambda s, o: ("id1", record), lambda *a: sent.append(a), date(2026, 12, 3),
                                  {**R, "max_sms_per_run": 0})                  # no SMS left today: held back
    assert stats["checked"] == 3 and stats["sent"] == 1 and len(sent) == 1
    channel, to, body, (voice, lang) = sent[0]
    assert (channel, to, lang) == ("telegram", "tg:7", "hi")
    assert body.startswith("🔔 आलू का भाव बढ़ा") and "पूरी सलाह" in body and "/answer/id1?q=abc" in body
    assert body.endswith(compose.templates()["hi"]["alert_stop"]) and voice.endswith("पूरी सलाह बोलकर")
    seen = {"seen_action": "move", "seen_date": date(2026, 12, 3)}
    assert updates == [(1, {**seen, "base_rs": 1100, "last_sent": date(2026, 12, 3)}), (2, seen), (3, seen)]
    dry = alerts.check(rows, lambda s, o: ("id1", record), lambda *a: sent.append(a), date(2026, 12, 3), R, dry=True)
    assert len(sent) == 1 and len(dry[1]["would_send"]) == 2                    # a dry run sends nothing


@pytest.fixture
def saved(monkeypatch):
    """Alerts on, with the lasting database faked: what subscribe and stop were given."""
    monkeypatch.setattr(settings, "database_url", "postgresql://test")
    got = {"on": [], "off": []}
    monkeypatch.setattr(alerts, "subscribe", lambda ch, addr, slots, origin, f, today:
                        got["on"].append((ch, addr, slots.crop, slots.quantity, f["action"])) or "SAVED")
    monkeypatch.setattr(alerts, "stop", lambda addr: got["off"].append(addr) or 1)
    return got


def test_on_telegram_alert_after_an_answer_saves_it_and_stop_deletes_it(bot, saved):  # noqa: F811
    t = compose.templates()
    post(bot, 1, text="alert")                                                  # nothing asked yet
    assert bot.tg[-1][1] == t["hi"]["alert_need_question"] and saved["on"] == []
    post(bot, 2, text="Hamre paas 40 kuntal aloo hai")
    post(bot, 3, location={"latitude": NEAR["lat"], "longitude": NEAR["lon"]})
    assert bot.tg[-1][1].endswith(t["awadhi"]["alert_hint"])                    # the answer offers it
    post(bot, 4, text="ALERT")
    assert bot.tg[-1][1] == "SAVED" and saved["on"] == [("telegram", f"tg:{CHAT}", "potato", 40, "move")]
    post(bot, 5, text="STOP")
    assert bot.tg[-1][1] == t["awadhi"]["alert_off"] and saved["off"] == [f"tg:{CHAT}"]


def test_whatsapp_points_to_telegram_and_sms(api, saved):  # noqa: F811
    wa_post(api, text(1, "Hamre paas 40 kuntal aloo hai"))
    wa_post(api, {"from": PHONE, "id": "wamid.2", "type": "location",
                  "location": {"latitude": NEAR["lat"], "longitude": NEAR["lon"]}})
    assert not api.sent[-1][1].endswith(compose.templates()["awadhi"]["alert_hint"])   # no offer on WhatsApp
    wa_post(api, text(3, "alert"))
    assert api.sent[-1][1] == compose.templates()["awadhi"]["alert_not_here"] and saved["on"] == []
