"""IVR channel (Twilio): signed steps only, a call by voice or keypad, the spoken answer has no digits, an SMS copy."""
import base64
import hashlib
import hmac
import json
import re
import xml.etree.ElementTree as ET

import httpx
import pytest

from app import ivr, main
from app.config import settings
from app.language import compose
from test_decide import con, roads  # noqa: F401  (fixtures)
from test_sms import phone  # noqa: F401  (fixture: the web app with SMS captured, no network)
from test_whatsapp import api  # noqa: F401  (fixture)

TOKEN = "twilio-test-token"
BASE = "https://mandi.example"
FARMER = "+919800000003"
T = compose.templates()["hi"]


@pytest.fixture
def line(phone, monkeypatch):  # noqa: F811
    monkeypatch.setattr(settings, "twilio_auth_token", TOKEN)
    monkeypatch.setattr(settings, "public_base_url", BASE)
    monkeypatch.setattr(settings, "textbee_api_key", "k")
    monkeypatch.setattr(settings, "textbee_device_id", "d")
    return phone


def sign(url, params, token=TOKEN):
    payload = url + "".join(k + params[k] for k in sorted(params))
    return base64.b64encode(hmac.new(token.encode(), payload.encode(), hashlib.sha1).digest()).decode()


def step(api, path, token=TOKEN, **fields):
    """Twilio fetching one step of the call: POST fields, signed over the full public URL."""
    params = {"CallSid": "CA1", "Direction": "outbound-api", "From": "+15550001111", "To": FARMER, **fields}
    r = api.post(path, data=params, headers={"X-Twilio-Signature": sign(BASE + path, params, token)})
    return r if r.status_code != 200 else ET.fromstring(r.text)


def nxt(doc):
    """Where the call goes next: the Gather's action (the Redirect after it is the same URL)."""
    g = doc.find("Gather")
    assert g.get("input") == "dtmf" or doc.find("Redirect").text == g.get("action")
    return g.get("action")


def spoken(doc):
    return " ".join(s.text or "" for s in doc.iter("Say"))


def opening(line, key=None):
    """The language menu, then the welcome in the language the key picks (no key: Hindi)."""
    doc = step(line, "/api/ivr")
    assert doc.find("Gather").get("input") == "dtmf" and spoken(doc).startswith(T["ivr_hello"])
    return step(line, nxt(doc), **({"Digits": key} if key else {}))


def test_only_steps_signed_by_twilio_are_answered(line):
    assert line.post("/api/ivr", data={"CallSid": "CA1"}).status_code == 403                    # unsigned
    assert step(line, "/api/ivr", token="someone-else").status_code == 403
    params = {"CallSid": "CA1", "Digits": "1"}
    sig = sign(BASE + "/api/ivr?step=heard&ask=crop&tries=0", params)
    assert line.post("/api/ivr?step=heard&ask=crop&tries=0&crop=paddy", data=params,           # state tampered with
                     headers={"X-Twilio-Signature": sig}).status_code == 403


def test_a_farmer_speaks_in_awadhi_and_hears_the_answer_without_digits(line):
    doc = opening(line)                                                 # no key: the words decide the dialect
    g = doc.find("Gather")
    assert (g.get("input"), g.get("language")) == ("speech", "hi-IN") and spoken(doc) == T["ivr_welcome"]

    doc = step(line, nxt(doc), SpeechResult="Hamre paas 40 kuntal aloo hai")
    assert spoken(doc) == T["ivr_need_location"] and "language=awadhi" in nxt(doc)

    doc = step(line, nxt(doc), SpeechResult="Lucknow")
    said = spoken(doc)
    assert "मंडी मा" in said and "स्रोत" in said                       # the answer in Awadhi, with its source
    assert not re.search(r"[0-9०-९]", said)                             # numbers and dates spoken as words
    assert T["ivr_sms_sent"] in said and doc.find("Hangup") is not None

    row = main.db.connect().execute("SELECT * FROM advice_log WHERE channel = 'ivr'").fetchone()
    assert json.loads(row["recommendation_json"])["facts"]["best_mandi"] == "Far APMC"   # the same engine
    assert row["farmer_query"] == "Lucknow" and FARMER not in json.dumps(dict(row))     # no number stored
    to, body = line.sms[-1]
    assert to == FARMER and body.endswith(f"/answer/{row['id']}") and re.search(r"\d", body)

    again = step(line, nxt(doc), Digits="1")                            # press 1 to hear it again
    assert spoken(again).startswith(said.split("।")[0])


def test_a_bhojpuri_caller_is_understood_in_one_sentence(line):
    doc = opening(line)
    assert {"बाराबंकी", "कुंटल", "धान"} <= set(doc.find("Gather").get("hints").split(", "))   # words to expect
    doc = step(line, nxt(doc), SpeechResult="हमरा लगे चालीस कुंटल आलू बा, लखनऊ के लगे, बेचीं कि रुकीं")
    assert doc.find("Hangup") is not None                               # nothing asked again: answered
    row = main.db.connect().execute("SELECT slots_json FROM advice_log WHERE channel = 'ivr'").fetchone()
    s = json.loads(row[0])
    assert (s["language"], s["crop"], s["quantity"], s["unit"], s["district"]) ==            ("bhojpuri", "potato", 40, "qtl", "Lucknow")


def test_the_language_key_decides_every_prompt_and_the_answer(line):
    doc = step(line, "/api/ivr")
    tt = compose.templates()
    assert all(tt[lang]["ivr_language"] in spoken(doc) for lang in ("hi", "awadhi", "bhojpuri"))
    assert {s.get("voice") for s in doc.iter("Say")} == {settings.twilio_voice}
    B = tt["bhojpuri"]
    doc = step(line, nxt(doc), Digits="3")                              # 3 = Bhojpuri
    assert spoken(doc) == B["ivr_welcome"]
    doc = step(line, nxt(doc), SpeechResult="मेरे पास चालीस क्विंटल आलू है")    # the recogniser wrote plain Hindi
    assert spoken(doc) == B["ivr_need_location"] and "lang=bhojpuri" in nxt(doc)
    doc = step(line, nxt(doc), Digits="1")                              # 1 = Lucknow
    said = spoken(doc)
    assert "बेचीं" in said and B["ivr_sms_sent"] in said and not re.search(r"[0-9०-९]", said)   # Bhojpuri, in words
    row = main.db.connect().execute("SELECT slots_json FROM advice_log WHERE channel = 'ivr'").fetchone()
    assert json.loads(row[0])["language"] == "bhojpuri"
    assert spoken(step(line, nxt(doc), Digits="1")).startswith(said.split("।")[0])   # heard again, still Bhojpuri


def test_keypad_only_and_silence(line):
    doc = opening(line)
    doc = step(line, nxt(doc))                                          # silence: Twilio follows the Redirect
    assert spoken(doc) == T["ivr_not_heard"] + " " + T["ivr_need_crop"]
    doc = step(line, nxt(doc), Digits="1")                              # 1 = potato
    assert spoken(doc) == T["ivr_need_quantity"] and doc.find("Gather").get("finishOnKey") == "#"
    doc = step(line, nxt(doc), Digits="40")
    assert spoken(doc) == T["ivr_need_location"]
    doc = step(line, nxt(doc), Digits="1")                              # 1 = Lucknow
    assert "बेचें" in spoken(doc) and line.sms[-1][0] == FARMER

    doc = opening(line)
    for _ in range(ivr.TRIES - 1):
        doc = step(line, nxt(doc))
    doc = step(line, nxt(doc))                                          # third silence: goodbye, not a loop
    assert spoken(doc) == T["ivr_give_up"] and doc.find("Hangup") is not None


def test_texting_call_rings_the_farmer_back(line, monkeypatch):
    from test_sms import PHONE, post
    rang = []
    monkeypatch.setattr(ivr, "call", lambda to: rang.append(to) or len(rang) == 1)
    post(line, 1, "Call")
    assert rang == [PHONE] and line.sms == []                           # the call is the reply
    post(line, 2, "कॉल")                                                 # Twilio refused (e.g. an unverified number)
    assert line.sms == [(PHONE, T["ivr_call_failed"])]


def test_the_callback_asks_twilio_to_ring(monkeypatch):
    sent = []

    def twilio(req):
        sent.append(req)
        return httpx.Response(201, json={"sid": "CA1"})
    monkeypatch.setattr(ivr, "make_client", lambda timeout: httpx.Client(transport=httpx.MockTransport(twilio)))
    monkeypatch.setattr(settings, "twilio_account_sid", "AC1")
    monkeypatch.setattr(settings, "twilio_auth_token", TOKEN)
    monkeypatch.setattr(settings, "twilio_from_number", "+15550001111")
    monkeypatch.setattr(settings, "public_base_url", BASE)
    assert ivr.call(FARMER)
    req = sent[0]
    form = dict(httpx.QueryParams(req.content.decode()))
    assert str(req.url) == "https://api.twilio.com/2010-04-01/Accounts/AC1/Calls.json"
    assert form == {"To": FARMER, "From": "+15550001111", "Url": f"{BASE}/api/ivr"}   # Method: the trial refuses it
    assert req.headers["authorization"] == "Basic " + base64.b64encode(f"AC1:{TOKEN}".encode()).decode()

    monkeypatch.setattr(settings, "public_base_url", "")
    monkeypatch.setattr(settings, "frontend_url", "")
    assert not ivr.call(FARMER) and len(sent) == 1                      # nowhere for Twilio to fetch the call from


def test_on_the_trial_the_call_goes_from_the_number_twilio_assigned(monkeypatch):
    forms = []

    def twilio(req):
        forms.append(dict(httpx.QueryParams(req.content.decode())))
        if "From" in forms[-1]:
            return httpx.Response(403, json={"code": 573003, "message": "The 'from' number isn't assigned to this "
                                                                       "verified voice recipient."})
        return httpx.Response(201, json={"sid": "CA1"})
    monkeypatch.setattr(ivr, "make_client", lambda timeout: httpx.Client(transport=httpx.MockTransport(twilio)))
    monkeypatch.setattr(settings, "twilio_account_sid", "AC1")
    monkeypatch.setattr(settings, "twilio_auth_token", TOKEN)
    monkeypatch.setattr(settings, "twilio_from_number", "+15550001111")
    monkeypatch.setattr(settings, "public_base_url", BASE)
    assert ivr.call(FARMER)
    assert forms == [{"To": FARMER, "From": "+15550001111", "Url": f"{BASE}/api/ivr"},
                     {"To": FARMER, "Url": f"{BASE}/api/ivr"}]


def test_a_step_the_trial_proxy_fails_to_sign_is_answered_only_for_a_live_call_of_ours(line, monkeypatch):
    live, ended, asked = "CA" + "1" * 32, "CA" + "2" * 32, []

    def twilio(req):
        asked.append(str(req.url))
        sid = str(req.url).rsplit("/", 1)[1].removesuffix(".json")
        return httpx.Response(200, json={"sid": sid, "status": "in-progress" if sid == live else "completed"})
    monkeypatch.setattr(ivr, "make_client", lambda timeout: httpx.Client(transport=httpx.MockTransport(twilio)))
    monkeypatch.setattr(settings, "twilio_account_sid", "AC1")
    monkeypatch.setattr(ivr, "_live", {})
    unsigned = {"Direction": "outbound-api", "To": FARMER}
    assert line.post("/api/ivr", data={**unsigned, "CallSid": ended}).status_code == 403   # the call is over
    assert line.post("/api/ivr", data={**unsigned, "CallSid": "CA1"}).status_code == 403   # not a call id: not asked
    assert line.post("/api/ivr", data={**unsigned, "CallSid": live}).status_code == 200
    assert line.post("/api/ivr?step=lang", data={**unsigned, "CallSid": live, "Digits": "3"}).status_code == 200
    assert asked == [f"https://api.twilio.com/2010-04-01/Accounts/AC1/Calls/{s}.json" for s in (ended, live)]
