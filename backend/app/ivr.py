"""IVR channel (Twilio): a callback to a basic phone. The farmer speaks (Twilio's hi-IN speech-to-text) or presses keys,
the same engine answers, Twilio's Hindi voice reads the answer with numbers as words, and a copy goes by SMS.
The call opens with a language menu (1 Hindi, 2 Awadhi, 3 Bhojpuri): the key picks the language of every prompt
and of the answer, whatever the speech recogniser makes of the caller's words. No key: Hindi prompts, and the
answer in the dialect the words show.

A call starts when the farmer texts "call" to the SMS number, or from the command line for the demo:
    python -m app.ivr call +91XXXXXXXXXX
What has been heard so far rides in each step's URL (Twilio signs it), so nothing about the call is stored; the
caller's number is used only to send the SMS copy.
"""
import base64
import hashlib
import hmac
import json
import re
import sys
import time
from urllib.parse import urlencode
from xml.sax.saxutils import escape

import httpx

from .collectors.http import make_client, redact
from .config import settings
from .language import compose, parse
from .language.numbers import to_ascii_digits
from .language.rules_parser import CROPS as CROP_WORDS, DISTRICTS as DISTRICT_WORDS, _words_to_digits
from .language.slots import Slots
from .whatsapp import FIELDS, answer_text, merge, note

PATH = "/api/ivr"
LANGS = {"1": "hi", "2": "awadhi", "3": "bhojpuri"}                 # the opening menu
CROPS = {"1": "potato", "2": "paddy", "3": "wheat", "4": "mustard", "5": "onion"}
DISTRICTS = {"1": "Lucknow", "2": "Barabanki", "3": "Sitapur", "4": "Unnao", "5": "Hardoi", "6": "Rae Bareli",
             "7": "Ayodhya", "8": "Sultanpur", "9": "Lakhimpur Kheri"}            # the keypad menu in ivr_need_location
CALL_WORDS = {"call", "phone", "कॉल", "फोन", "फ़ोन"}
KEEP = (*FIELDS, "language", "intent", "parser")    # the slots carried from step to step
TRIES = 3                                            # asking for the same thing this often, then goodbye
# words the phone recogniser should expect (Gather hints): our crops, units and districts, so a Bhojpuri caller's
# place and crop come through even when the rest of the sentence is heard as Hindi
HINTS = ", ".join(w for words in (*CROP_WORDS.values(), *DISTRICT_WORDS.values(), ["क्विंटल", "कुंटल", "बोरी", "बोरा"])
                  for w in words if not w.isascii())


def signature_ok(url: str, params: dict, header: str | None, token: str) -> bool:
    """X-Twilio-Signature = base64(HMAC-SHA1(auth token, the full URL + each POST field's name and value, by name))."""
    if not (token and header):
        return False
    payload = url + "".join(k + params[k] for k in sorted(params))
    expected = base64.b64encode(hmac.new(token.encode(), payload.encode(), hashlib.sha1).digest()).decode()
    return hmac.compare_digest(expected.encode(), header.encode())


_live: dict[str, float] = {}   # CallSid -> when Twilio's API last showed it live on our account


def live_call(call_sid: str) -> bool:
    """The fallback check when the signature fails: Twilio's 2026 trial fetches our TwiML through its own proxy, and on
    the first real trial call (5 Dec) its request didn't pass signature_ok. So the CallSid must be a call that is live
    on our own account right now, asked once per call. Nobody else can make one, and no secret goes in a URL or log."""
    sid, token = settings.twilio_account_sid, settings.twilio_auth_token
    if not (sid and token and re.fullmatch(r"CA[0-9a-f]{32}", call_sid or "")):
        return False
    if time.time() - _live.get(call_sid, 0) < 600:
        return True
    try:
        with make_client(4) as c:
            r = c.get(f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Calls/{call_sid}.json", auth=(sid, token))
    except httpx.HTTPError:
        return False
    if r.status_code != 200 or r.json().get("status") not in ("queued", "ringing", "in-progress"):
        return False
    _live.update({k: t for k, t in _live.items() if time.time() - t < 600} | {call_sid: time.time()})
    return True


def public_url(path: str) -> str:
    return (settings.public_base_url or settings.frontend_url).rstrip("/") + path


def _twiml(*verbs: str) -> str:
    return '<?xml version="1.0" encoding="UTF-8"?><Response>' + "".join(verbs) + "</Response>"


def _say(text: str) -> str:
    # a Hindi voice reads Awadhi and Bhojpuri too: no service offers a voice of their own
    return f'<Say voice="{settings.twilio_voice}" language="hi-IN">{escape(text)}</Say>' if text else ""


def _url(**q) -> str:
    return escape(f"{PATH}?{urlencode({k: v for k, v in q.items() if v is not None})}")


def _ask(prompt: str, slots: Slots, ask: str, tries: int, lang: str | None) -> str:
    """Listen for an answer. With nothing heard Twilio moves on to the Redirect: the same step, with nothing in it."""
    state = {k: v for k in KEEP if (v := getattr(slots, k)) is not None}
    url = _url(**state, step="heard", ask=ask, tries=tries, lang=lang)
    how = ('input="speech"' if ask == "all" else 'input="speech dtmf" finishOnKey="#"' if ask == "quantity"
           else 'input="speech dtmf" numDigits="1"')
    return (f'<Gather {how} language="hi-IN" hints="{HINTS}" speechTimeout="auto" timeout="6" action="{url}" '
            f'method="POST">'
            f'{_say(prompt)}</Gather><Redirect method="POST">{url}</Redirect>')


def _close(advice_id: str, voice_text: str, extra: str, lang: str | None) -> str:
    t = compose.templates()[lang or "hi"]
    again = _url(step="again", id=advice_id, lang=lang)
    return _twiml(_say(voice_text), _say(extra),
                  f'<Gather input="dtmf" numDigits="1" timeout="5" action="{again}" method="POST">'
                  f'{_say(t["ivr_repeat"])}</Gather>', _say(t["ivr_bye"]), "<Hangup/>")


def _heard(ask: str, said: str, keys: str) -> Slots:
    """What this step's speech or keys add."""
    if not said:
        qty = ask == "quantity" and keys.isdigit() and int(keys) > 0
        return Slots(crop=CROPS.get(keys) if ask == "crop" else None, quantity=float(keys) if qty else None,
                     unit="qtl" if qty else None, district=DISTRICTS.get(keys) if ask == "location" else None)
    new = parse.parse_query(said)
    if ask == "quantity" and new.quantity is None:                 # a bare "चालीस": quintals
        if n := re.search(r"\d+(?:\.\d+)?", _words_to_digits(to_ascii_digits(said))):
            new.quantity, new.unit = float(n.group()), "qtl"
    if ask == "location" and not (new.village or new.district):
        new.village = said[:80]                                    # a place the parser lacks: geocoding decides
    return new


def handle(con, params: dict, query: dict, advise, send_sms) -> str:
    """One step of the call, as TwiML. params: Twilio's POST fields; query: this step's URL query.
    advise(slots, origin, query) -> (advice_id, record), as the web app's; send_sms(to, body) sends the copy."""
    tt = compose.templates()
    step, keys = query.get("step", "start"), (params.get("Digits") or "").strip()
    if step == "start":
        menu = " ".join(tt[lang]["ivr_language"] for lang in LANGS.values())
        url = _url(step="lang")
        return _twiml(f'<Gather input="dtmf" numDigits="1" timeout="5" action="{url}" method="POST">'
                      f'{_say(tt["hi"]["ivr_hello"] + " " + menu)}</Gather><Redirect method="POST">{url}</Redirect>')
    lang = LANGS.get(keys) if step == "lang" else query.get("lang") if query.get("lang") in LANGS.values() else None
    t = tt[lang or "hi"]
    if step == "lang":
        return _twiml(_ask(t["ivr_welcome"], Slots(), "all", 0, lang))
    if step == "again":
        row = con.execute("SELECT recommendation_json FROM advice_log WHERE id = ?", (query.get("id"),)).fetchone()
        if keys == "1" and row:
            return _close(query["id"], json.loads(row[0])["answer"]["voice_text"], "", lang)
        return _twiml(_say(t["ivr_bye"]), "<Hangup/>")

    slots = Slots(**{k: v for k, v in query.items() if k in KEEP})
    ask, tries = query.get("ask", "all"), int(query.get("tries", 0))
    said = (params.get("SpeechResult") or "").strip()
    new = _heard(ask, said, keys)
    heard = any(getattr(new, k) is not None for k in FIELDS) or new.intent != "advice"
    if heard:
        slots = merge(slots, new)
    if lang:                                    # the key the caller pressed outranks what the recogniser heard
        slots.language = lang

    if missing := slots.missing():
        nxt = missing[0]
        tries = tries + 1 if (nxt == ask or not heard) else 0
        if tries >= TRIES:
            return _twiml(_say(t["ivr_give_up"]), "<Hangup/>")
        return _twiml(_ask(("" if heard else t["ivr_not_heard"] + " ") + t[f"ivr_need_{nxt}"], slots, nxt, tries,
                           lang))

    advice_id, record = advise(slots, None, said or None)
    ans = record["answer"]
    if record["facts"]["action"] == "no_location":       # the place wasn't found: say so, and ask for it again
        tries = tries + 1 if ask == "location" else 0
        if tries >= TRIES:
            return _twiml(_say(t["ivr_give_up"]), "<Hangup/>")
        slots = slots.model_copy(update={"village": None, "district": None})
        return _twiml(_ask(ans["voice_text"] + " " + t["ivr_need_location"], slots, "location", tries, lang))

    # an outbound callback rings the farmer, who is "To"; a call they make to us would have them as "From"
    farmer = params.get("To") if params.get("Direction", "").startswith("outbound") else params.get("From")
    copy = bool(farmer and settings.textbee_api_key and settings.textbee_device_id)
    if copy:
        send_sms(farmer, answer_text(advice_id, record, sms=True))
    return _close(advice_id, ans["voice_text"], t["ivr_sms_sent"] if copy else "", lang)


def sorry() -> str:
    return _twiml(_say(compose.templates()["hi"]["wa_error"]), "<Hangup/>")


def wants_call(msg: dict) -> bool:
    return msg.get("type") == "text" and msg["text"]["body"].strip().strip("!.।").lower() in CALL_WORDS


def call(to: str) -> bool:
    """Ring the farmer back (Twilio REST API); Twilio then fetches each step of the call from PUBLIC_BASE_URL/api/ivr.
    Twilio's trial rings only verified numbers and starts with an English notice."""
    sid, token = settings.twilio_account_sid, settings.twilio_auth_token
    if not (sid and token and settings.twilio_from_number and public_url("").startswith("https://")):
        note("call not placed: TWILIO_* or PUBLIC_BASE_URL not set", True, "ivr")
        return False
    try:
        with make_client(20) as c:      # no retries: a retried create could ring the farmer twice
            # no Method: POST is Twilio's default, and the trial refuses the parameter (400 "limited parameter access")
            url, data = f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Calls.json", \
                {"To": to, "From": settings.twilio_from_number, "Url": public_url(PATH)}
            r = c.post(url, auth=(sid, token), data=data)
            if r.status_code == 403 and "573003" in r.text:
                # the trial gives each verified number its own trial number; without From, Twilio uses it.
                # Safe to repeat: a refused create rang nobody
                r = c.post(url, auth=(sid, token), data={k: v for k, v in data.items() if k != "From"})
    except httpx.HTTPError as e:
        note(f"call failed: {type(e).__name__}", True, "ivr")
        return False
    if r.status_code >= 400:
        note(f"call failed: HTTP {r.status_code} {redact(r.text[:300])}", True, "ivr")
        return False
    note("call placed", channel="ivr")
    return True


if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[1] != "call":
        sys.exit("usage: python -m app.ivr call +91XXXXXXXXXX")
    print("call placed" if call(sys.argv[2]) else "call not placed: see the log line above")
