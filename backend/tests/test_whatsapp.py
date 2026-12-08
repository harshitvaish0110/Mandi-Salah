"""WhatsApp channel: Meta's webhook check, signed POSTs only, a conversation in pieces, one reply per message."""
import hashlib
import hmac
import json

import pytest
from fastapi.testclient import TestClient

from app import main, telegram, whatsapp
from app.config import settings
from app.language import compose, llm, stt, tts
from test_decide import NEAR, TODAY, con, roads  # noqa: F401  (con and roads are fixtures)

SECRET = "test-app-secret"
PHONE = "919800000001"


def test_storage_exposure_belongs_to_one_lot_and_can_be_corrected():
    from app.language import followup, rules_parser

    old = rules_parser.parse("My paddy is exposed")
    new = rules_parser.parse("It is under cover")
    assert followup.changes(old, new) == ["storage_exposure"]
    assert whatsapp.merge(old, new).storage_exposure == "covered"
    assert whatsapp.merge(old, rules_parser.parse("40 quintals")).storage_exposure == "exposed"
    assert whatsapp.merge(old, rules_parser.parse("potato")).storage_exposure is None


@pytest.fixture
def api(con, roads, monkeypatch, tmp_path):  # noqa: F811
    monkeypatch.setattr(settings, "db_path", tmp_path / "t.db")
    monkeypatch.setattr(settings, "wa_app_secret", SECRET)
    monkeypatch.setattr(settings, "wa_verify_token", "my-verify-word")
    monkeypatch.setattr(settings, "frontend_url", "https://mandi.example/")
    monkeypatch.setattr(llm, "client", lambda: None)
    monkeypatch.setattr(main, "today_ist", lambda: TODAY)
    client = TestClient(main.app)
    client.sent = []
    monkeypatch.setattr(whatsapp, "send_text", lambda to, body: client.sent.append((to, body)))
    client.pins = []                                   # map pins, WhatsApp and Telegram alike
    monkeypatch.setattr(whatsapp, "send_location", lambda to, pin: client.pins.append((to, pin)))
    monkeypatch.setattr(telegram, "send_venue", lambda to, pin: client.pins.append((to, pin)))
    # voice notes without the network: a note's "audio" is its id, and heard[id] is what Whisper makes of it
    client.heard = {}
    monkeypatch.setattr(whatsapp, "fetch_media", lambda media_id: media_id.encode())
    monkeypatch.setattr(telegram, "fetch_voice", lambda file_id: file_id.encode())
    monkeypatch.setattr(stt, "transcribe", lambda audio, filename="voice.ogg": client.heard.get(audio.decode()))
    # spoken replies without the network: the "audio" is the text it would speak
    client.voices = []
    monkeypatch.setattr(settings, "voice_replies", True)
    monkeypatch.setattr(tts, "synthesize", lambda text, lang="hi": text.encode())
    monkeypatch.setattr(tts, "as_ogg", lambda mp3: None)
    for channel in (whatsapp, telegram):
        monkeypatch.setattr(channel, "send_voice", lambda to, audio, ogg=False: client.voices.append((to, audio.decode())))
    return client


def post(api, *msgs, secret=SECRET):
    body = json.dumps({"object": "whatsapp_business_account", "entry": [{"id": "waba", "changes": [
        {"field": "messages", "value": {"messaging_product": "whatsapp", "messages": list(msgs)}}]}]}).encode()
    sig = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return api.post("/api/whatsapp/webhook", content=body,
                    headers={"X-Hub-Signature-256": sig, "Content-Type": "application/json"})


def text(i, body):
    return {"from": PHONE, "id": f"wamid.{i}", "timestamp": "1", "type": "text", "text": {"body": body}}


def test_webhook_check_and_signatures(api):
    ok = api.get("/api/whatsapp/webhook", params={"hub.mode": "subscribe", "hub.verify_token": "my-verify-word",
                                                  "hub.challenge": "1158201444"})
    assert ok.status_code == 200 and ok.text == "1158201444"
    assert api.get("/api/whatsapp/webhook", params={"hub.mode": "subscribe", "hub.verify_token": "guess",
                                                    "hub.challenge": "1"}).status_code == 403
    assert api.post("/api/whatsapp/webhook", json={"entry": []}).status_code == 403          # unsigned
    assert post(api, text(1, "hi"), secret="someone-else").status_code == 403                # signed with another key
    assert api.sent == []


def test_a_farmer_answers_in_pieces_and_gets_the_answer_in_their_dialect(api):
    t = compose.templates()
    post(api, text(1, "hi"))
    assert api.sent[-1] == (PHONE, t["hi"]["wa_welcome"])

    post(api, text(2, "Hamre paas 40 kuntal aloo hai"))                # Awadhi; crop and quantity, no place
    assert api.sent[-1][1] == t["awadhi"]["wa_need_location"]
    post(api, text(3, "Namaste!"))                                      # a greeting isn't taken for a village
    assert api.sent[-1][1] == t["awadhi"]["wa_welcome"]

    post(api, {"from": PHONE, "id": "wamid.4", "type": "location",
               "location": {"latitude": NEAR["lat"], "longitude": NEAR["lon"]}})
    body = api.sent[-1][1]
    assert "मंडी मा" in body and "स्रोत" in body                       # still Awadhi, with source and date
    con = main.db.connect()
    row = con.execute("SELECT * FROM advice_log WHERE channel = 'whatsapp'").fetchone()
    assert body.endswith(f"https://mandi.example/answer/{row['id']}?q={json.loads(row['recommendation_json'])['q']}")
    facts = json.loads(row["recommendation_json"])["facts"]
    assert (facts["action"], facts["best_mandi"]) == ("move", "Far APMC")      # same engine as the web app

    n = len(api.sent)
    post(api, {"from": PHONE, "id": "wamid.4", "type": "location",            # Meta re-delivers: no second reply
               "location": {"latitude": NEAR["lat"], "longitude": NEAR["lon"]}})
    post(api, {"from": PHONE, "id": "wamid.5", "type": "audio", "audio": {"id": "media", "voice": True}})
    assert len(api.sent) == n + 1 and api.sent[-1][1] == t["awadhi"]["wa_voice_failed"]   # not heard: again, or type

    said = "हमरा लगे पचीस कुंटल आलू बा, लखनऊ"
    api.heard["media2"] = said                                          # a Bhojpuri voice note, heard
    post(api, {"from": PHONE, "id": "wamid.6", "type": "audio", "audio": {"id": "media2", "voice": True}})
    body = api.sent[-1][1]
    assert body.startswith(f"🎤 “{said}”\n→ आलू · 25 क्विंटल · लखनऊ\n\n")   # heard, and what was understood
    assert "बेचीं" in body                                              # then the answer, in Bhojpuri
    row = con.execute("SELECT * FROM advice_log WHERE channel = 'whatsapp_voice'").fetchone()
    assert row["farmer_query"] == said and json.loads(row["slots_json"])["quantity"] == 25

    stored = " ".join(" ".join(map(str, r)) for tbl in ("wa_sessions", "advice_log")
                      for r in con.execute(f"SELECT * FROM {tbl}"))
    assert PHONE not in stored                                            # the number is never kept


def test_a_failed_delivery_is_logged_with_its_reason(api, caplog):
    status = {"id": "wamid.out", "status": "failed", "recipient_id": PHONE,
              "errors": [{"code": 131030, "title": "Recipient phone number not in allowed list"}]}
    body = json.dumps({"entry": [{"changes": [{"value": {"statuses": [status]}}]}]}).encode()
    sig = "sha256=" + hmac.new(SECRET.encode(), body, hashlib.sha256).hexdigest()
    api.post("/api/whatsapp/webhook", content=body, headers={"X-Hub-Signature-256": sig})
    assert "131030" in caplog.text and "not in allowed list" in caplog.text
    assert PHONE not in caplog.text and api.sent == []                 # no reply to a receipt, no number logged
    recent = api.get("/api/whatsapp/recent").json()
    assert "131030" in recent[-1]["event"] and PHONE not in str(recent)


def test_two_crops_in_one_message_each_get_an_answer(api):
    """"40 kuntal aloo aur 30 kuntal dhan": both crops answered, each with its own link; a crop named without a load
    is asked for, never guessed; a follow-up then concerns the crop just answered, not the old list again."""
    t = compose.templates()
    pin = {"latitude": NEAR["lat"], "longitude": NEAR["lon"]}
    post(api, text(1, "40 kuntal aloo aur 30 kuntal dhan"))
    assert api.sent[-1][1] == t["hi"]["wa_need_location"]              # the place first; both crops wait for it
    post(api, {"from": PHONE, "id": "wamid.2", "type": "location", "location": pin})
    body = api.sent[-1][1]
    con = main.db.connect()
    rows = con.execute("SELECT id, slots_json FROM advice_log ORDER BY rowid").fetchall()
    assert [(json.loads(r["slots_json"])["crop"], json.loads(r["slots_json"])["quantity"]) for r in rows] == [
        ("potato", 40), ("paddy", 30)]
    first, second = body.split("\n\n———\n\n")                    # one answer after the other
    assert f"/answer/{rows[0]['id']}?" in first and "प्रति क्विंटल" in first
    assert "धान" in second or "1800-1800-150" in second                # the test data has no paddy prices: says so

    post(api, text(3, "aloo 40 kuntal aur tamatar bhi hai"))            # tomato with no load of its own
    body = api.sent[-1][1]
    assert body.count("https://mandi.example/answer/") == 1
    assert body.endswith(t["hi"]["also_need_qty"].format(crops="टमाटर", crop="टमाटर"))
    n = con.execute("SELECT count(*) FROM advice_log").fetchone()[0]
    post(api, text(4, "60 kuntal ho to?"))                              # about the potato just answered
    assert con.execute("SELECT count(*) FROM advice_log").fetchone()[0] - n in (1, 2)
    assert "टमाटर" not in api.sent[-1][1].split("———")[0] and "———" not in api.sent[-1][1]
