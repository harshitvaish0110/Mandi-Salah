"""WhatsApp channel (Meta Cloud API): the webhook's messages in, the web app's advice out, by text.

A farmer can answer in pieces ("40 kuntal aloo hai", then "Barabanki"): what they said is remembered for 30 minutes.
The phone number is never stored. Sessions are keyed by an HMAC of it, and it is used only to send the reply.
"""
import hashlib
import hmac
import json
import logging

import httpx
import psycopg
from collections import deque
from datetime import datetime, timedelta, timezone

from . import alerts, complaint, crops as catalogue, db
from .collectors.http import make_client, redact, request_with_retry
from .config import settings
from .language import compose, followup, parse, rules_parser
from .language.slots import Slots

log = logging.getLogger(__name__)
RECENT: deque = deque(maxlen=30)   # last WhatsApp and SMS events, for GET /api/channels/recent; never numbers or text
SESSION = timedelta(minutes=30)
FIELDS = ("crop", "variety", "quantity", "unit", "village", "district", "vehicle", "sell_within_days", "storage_exposure")
# ponytail: a word list, so "hi" isn't taken for a village name; the Claude parser makes it moot once the key is in
GREETINGS = {"hi", "hello", "hey", "namaste", "namaskar", "ok", "okay", "thanks", "नमस्ते", "नमस्कार", "प्रणाम",
             "राम", "धन्यवाद", "ठीक"}


def signature_ok(raw: bytes, header: str | None, secret: str) -> bool:
    """Meta signs every POST: X-Hub-Signature-256 = 'sha256=' + HMAC-SHA256(app secret, raw body)."""
    if not (secret and header):
        return False
    expected = "sha256=" + hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected.encode(), header.encode())


def messages(payload: dict, kind: str = "messages") -> list[dict]:
    """The incoming messages in a webhook payload, or with kind="statuses" the receipts for what we sent."""
    return [m for e in payload.get("entry") or [] for c in e.get("changes") or []
            for m in (c.get("value") or {}).get(kind) or []]


def note(event: str, failed: bool = False, channel: str = "whatsapp") -> None:
    RECENT.append({"t": db.now_utc(), "channel": channel, "event": event})
    (log.warning if failed else log.info)("%s %s", channel, event)


def log_statuses(payload: dict) -> None:
    """Meta accepts a send at once and reports delivery later; a failure only shows up here, with its reason."""
    for st in messages(payload, "statuses"):
        if st.get("status") == "failed":
            note(f"delivery failed: {[(e.get('code'), e.get('title'), (e.get('error_data') or {}).get('details')) for e in st.get('errors') or []]}", True)
        else:
            note(f"reply {st.get('status')}")


def _who(wa_id: str) -> str:
    return hmac.new(settings.wa_app_secret.encode(), wa_id.encode(), hashlib.sha256).hexdigest()


def _load(con, who: str) -> tuple[Slots, dict | None]:
    row = con.execute("SELECT * FROM wa_sessions WHERE who = ?", (who,)).fetchone()
    if not row or datetime.fromisoformat(row["updated"]) < datetime.now(timezone.utc) - SESSION:
        return Slots(), None
    origin = None if row["lat"] is None else {"lat": row["lat"], "lon": row["lon"], "label": "shared location",
                                              "how": "whatsapp"}
    return Slots(**json.loads(row["slots_json"])), origin


def _save(con, who: str, slots: Slots, origin: dict | None) -> None:
    con.execute("INSERT OR REPLACE INTO wa_sessions VALUES (?, ?, ?, ?, ?)",
                (who, slots.model_dump_json(), origin and origin["lat"], origin and origin["lon"], db.now_utc()))
    con.commit()


def merge(old: Slots, new: Slots) -> Slots:
    """What the farmer says now adds to, or corrects, what they said before."""
    out = old.model_copy(update={k: v for k in FIELDS if (v := getattr(new, k)) is not None})
    if new.crop and new.crop != old.crop and new.variety is None:
        out.variety = None                       # a new crop: the old crop's variety doesn't carry over
    if new.crop and old.crop and new.crop != old.crop and new.storage_exposure is None:
        out.storage_exposure = None  # cover describes one lot
    # other crops named with this one wait while a place or load is asked for; naming a crop again replaces them
    out.also = new.also if new.crop else old.also
    if new.language != "hi":      # a bare "Barabanki" reads as Hindi; keep the dialect already heard
        out.language = new.language
    if new.intent != "advice":
        out.intent = new.intent
    if new.parser == "llm":
        out.parser = "llm"
    return Slots(**out.model_dump())             # maps a variety said before the crop was known


UNITS = {"hi": {"qtl": "क्विंटल", "kg": "किलो", "tonne": "टन", "bag": "बोरी"},
         "en": {"qtl": "quintal", "kg": "kg", "tonne": "tonne", "bag": "bags"}}


def understood(slots: Slots, origin: dict | None) -> str:
    """What was understood ("धान · 25 क्विंटल · सीतापुर"), shown under a voice note's transcript, so a misheard
    number or place is plain to see before the farmer relies on the answer."""
    script = "en" if slots.language == "en" else "hi"
    qty = f"{slots.quantity:g} {UNITS[script][slots.unit]}" if slots.quantity is not None and slots.unit else None
    crop = slots.crop and " ".join(x for x in (
        slots.variety and catalogue.variety_name(slots.crop, slots.variety, script), catalogue.name(slots.crop, script)) if x)
    district = slots.district and (slots.district if script == "en" else next(
        (w for w in rules_parser.DISTRICTS.get(slots.district, []) if not w.isascii()), slots.district))
    place = slots.village or district or (origin or {}).get("label")
    return " · ".join(p for p in (crop, qty, place) if p)


# a message naming a complaint goes to complaint.py (the offices and helplines that handle it), not to the advice
COMPLAINT_WORDS = ["शिकायत", "सिकायत", "shikayat", "shikayet", "sikayat", "complaint", "complain"]


def reply(con, msg: dict, advise, sms: bool = False) -> str:
    """The reply to one incoming message. advise(slots, origin, query) -> (advice_id, record), as the web app's.
    sms: the same conversation by SMS, where a location can only be typed, not shared.
    msg["heard"]: a voice note's transcript (the message arrives as text): the reply starts with it."""
    return reply_with_pin(con, msg, advise, sms)[0]


def reply_with_pin(con, msg: dict, advise, sms: bool = False) -> tuple[str, dict | None, tuple[str, str] | None]:
    """The reply, where it sends the farmer (pin_for) for WhatsApp and Telegram to send as a map pin after the
    text, and the same answer to speak (voice_text, language) when it is an answer, else None."""
    body, slots, origin, record = _reply(con, msg, advise, sms)
    if heard := msg.get("heard"):
        got = understood(slots, origin)
        body = f"🎤 “{heard}”" + (f"\n→ {got}" if got else "") + f"\n\n{body}"
    spoken = record and (record["answer"]["voice_text"], record["answer"]["lang"])
    return body, record and pin_for(record), spoken or None


def pin_for(record: dict) -> dict | None:
    """The map pin (lat, lon, name, address): the purchase centre the answer names, else the mandi it says to sell at
    today. None for a wait or store answer, a follow-up that doesn't name the centre (the mandi's pin went with the
    answer), and a mandi placed only at its district's centre (a wrong pin)."""
    facts, answer = record["facts"], record["answer"]
    spot = facts.get("centre_near")
    if spot and "msp_centre_near" in answer["parts"]:
        return {"lat": spot["lat"], "lon": spot["lon"], "name": spot["name"],
                "address": ", ".join(x for x in (spot["address"], spot["block"]) if x) or spot["place"]}
    if record.get("followup") or facts.get("action") not in ("move", "sell_here"):
        return None
    m = next((o for o in facts.get("options") or [] if o["market"] == facts.get("best_mandi")), None)
    if not m or "district" in (m.get("geocode_source") or ""):
        return None
    lang = answer["lang"]
    return {"lat": m["lat"], "lon": m["lon"], "address": f"{m['district']}, Uttar Pradesh",
            "name": f"{compose.mandi_name(m['market'], lang)} {'mandi' if lang == 'en' else 'मंडी'}"}


def _reply(con, msg: dict, advise, sms: bool) -> tuple[str, Slots, dict | None, dict | None]:
    who = _who(msg["from"])
    slots, origin = _load(con, who)
    text, heard = None, False
    if msg.get("type") == "location":
        loc = msg["location"]
        origin = {"lat": loc["latitude"], "lon": loc["longitude"], "label": loc.get("name") or "shared location",
                  "how": "whatsapp"}
        slots, heard = slots.model_copy(update={"village": None, "district": None}), True
    elif msg.get("type") == "text":
        text = msg["text"]["body"].strip()
        if rules_parser._has(text.lower(), COMPLAINT_WORDS):   # a complaint: who handles it, never advice
            from .engine.decide import today_ist
            lang = "en" if rules_parser.detect_language(text) == "en" else "hi"
            return complaint.text(complaint.answer(text, lang, _channel(msg, sms), today_ist())), slots, origin, None
        if want := alerts.wants(text):                         # ALERT / STOP: price alerts (alerts.py)
            return _alert(msg, slots, origin, want, sms, advise), slots, origin, None
        new = parse.parse_query(text)
        heard = any(getattr(new, k) is not None for k in FIELDS) or new.intent != "advice"
        words = set(text.lower().translate({ord(c): " " for c in ",.!?।"}).split())   # "namaste!" is a greeting
        if not _missing(slots, origin) and not words & GREETINGS and (out := _about_answer(slots, origin, new, text, advise)):
            _save(con, who, slots, origin)
            return out[0], slots, origin, out[1]
        # an MSP-only answer with no place asks for the district, so a bare village answers that too
        asked = slots.quantity is not None or (slots.intent == "msp" and not (slots.village or slots.district))
        if (not heard and slots.crop and asked and not origin
                and not words & GREETINGS and len(words) <= 4):
            new.village, heard = text[:80], True       # answering "which village?" with a name the parser lacks
        if new.village or new.district:
            origin = None                              # a typed place replaces a shared location
        slots = merge(slots, new)
    say = compose.templates()[slots.language]
    if msg.get("type") in ("audio", "voice"):        # a voice note that couldn't be heard (it arrives as text if it was)
        return say["wa_voice_failed"], slots, origin, None
    if not heard:
        _save(con, who, slots, origin)
        return say["wa_welcome"], slots, origin, None

    if missing := _missing(slots, origin):
        _save(con, who, slots, origin)
        return (" ".join(say["sms_need_location" if sms and m == "location" else f"wa_need_{m}"] for m in missing),
                slots, origin, None)

    advice_id, record = advise(slots, origin, text)
    facts = record["facts"]
    body = answer_text(advice_id, record, sms)
    if facts["action"] == "no_location":               # the reply asks for the place again; forget the bad one
        slots, origin = slots.model_copy(update={"village": None, "district": None}), None
    elif slots.also:                                   # the other crops of the question, each answered in turn
        body += also_text(also_answers(slots, origin, lambda one: advise(one, origin, None)), slots.language, sms)
        slots = slots.model_copy(update={"also": []})  # answered: a follow-up ("60 quintal ho to?") is about this crop
    if slots.quantity is not None and alerts.offered(_channel(msg, sms), facts):
        body += "\n\n" + compose.templates()[record["answer"]["lang"]]["alert_hint"]
    _save(con, who, slots, origin)
    return body, slots, origin, record


def _channel(msg: dict, sms: bool) -> str:
    return "sms" if sms else "telegram" if msg["from"].startswith("tg:") else "whatsapp"


def _alert(msg: dict, slots: Slots, origin: dict | None, want: str, sms: bool, advise) -> str:
    """ALERT after an answer saves its question for the evening price checks; STOP deletes every alert of this chat
    or phone. The question is worked out again for today's take-home, the alert's starting point."""
    say, channel = compose.templates()[slots.language], _channel(msg, sms)
    if channel not in alerts.CHANNELS:
        return say["alert_not_here"]
    if not alerts.enabled():
        return say["alert_unavailable"]
    try:
        if want == "off":
            alerts.stop(msg["from"])
            return say["alert_off"]
        if slots.quantity is None or _missing(slots, origin):
            return say["alert_need_question"]
        from .engine.decide import today_ist
        facts = advise(slots, origin, None, "alert")[1]["facts"]   # "alert": not counted as a farmer's question
        return alerts.subscribe(channel, msg["from"], slots, origin, facts, today_ist())
    except psycopg.Error as e:
        note(f"alert not saved: {type(e).__name__}", True, channel)
        return say["alert_unavailable"]


def also_answers(slots: Slots, origin: dict | None, advise) -> list[tuple]:
    """The other crops of a question that names several (Slots.also), as (load, advice_id, record): each with what it
    needs (its own load; an MSP question needs none) is answered by advise(slots); one without gets (load, None,
    None), so the farmer is asked for its load, never guessed for."""
    out = []
    for a in slots.also:
        one = slots.model_copy(update={**a.model_dump(), "also": [], "storage_exposure": None})
        out.append((a, *advise(one)) if not _missing(one, origin) else (a, None, None))
    return out


def also_text(items: list[tuple], lang: str, sms: bool = False) -> str:
    """The other crops' answers after the first, and a line asking for the load of any that had none."""
    out = "".join(f"\n\n———\n\n{answer_text(i, r, sms)}" for _, i, r in items if r)
    if wait := [a.crop for a, _, r in items if not r]:
        names = [catalogue.name(c, "en" if lang == "en" else "hi") for c in wait]
        out += "\n\n" + compose.templates()[lang]["also_need_qty"].format(crops=", ".join(names), crop=names[0])
    return out


def _missing(slots: Slots, origin: dict | None) -> list[str]:
    return [m for m in slots.missing() if not (m == "location" and origin)]


def _about_answer(slots: Slots, origin: dict | None, new: Slots, text: str, advise) -> tuple[str, dict | None] | None:
    """A question about the answer just given ("nami kitni?", "kaun se kagaz?"): the answer's own checked parts
    (language/followup.py), worked out again from the same question. None: not such a question; the usual path runs.
    A text that fits no topic stays on the usual path when it is short (maybe a village name the parser lacks) or
    names a crop, load or place (the question asked again)."""
    changed, record = followup.changes(slots, new), None
    if not set(changed) <= {"district", "village"}:
        return None
    if changed:                  # naming the mandi just advised asks about it ("बरेली ही काहे?"): check the answer
        record = advise(slots, origin, text)[1]
        if followup.changes(slots, new, record["facts"]):
            return None
    topic, _ = followup.classify(text, slots.crop, weather=True)
    if topic == "none" and (len(text.split()) <= 4 or any(getattr(new, k) is not None for k in followup.CHANGES)):
        return None
    record = record or advise(slots, origin, text)[1]
    if topic == "hold_weather" and not record["facts"].get("hold_weather"):
        topic = followup.classify(text, slots.crop)[0]     # no weather in this answer: a rain word asks something else
    r = followup.reply(record["facts"], topic, new.language if new.language != "hi" else slots.language)
    # the reply's own parts and spoken version: a voice note of it, and a map pin only if it names the centre (pin_for)
    return r["text"], {**record, "followup": True, "answer": {**record["answer"], "parts": r["parts"],
                                                             "voice_text": r["voice_text"], "lang": r["lang"]}}


def answer_text(advice_id: str, record: dict, sms: bool = False) -> str:
    """The answer as a message, with the link to its page. Also the IVR's SMS copy after the call."""
    ans, facts = record["answer"], record["facts"]
    body = ans["text"]
    if sms and ans["part_texts"]:
        # each SMS part holds ~67 Devanagari characters: drop the "name your variety" hint, and for a move or sell
        # answer the outlook sentence (the link has the calendar); a hold or store answer keeps it, its odds are the reason.
        # The purchase centre's quality limits and allowance are on the link too (the allowance is in the gain already).
        drop = ("variety_hint", "msp_quality", "msp_allowance") + (
            ("outlook",) if facts["action"] in ("move", "sell_here", "sell_msp") else ())
        body = " ".join(t for k, t in zip(ans["parts"], ans["part_texts"]) if not k.startswith(drop))
    if settings.frontend_url and facts["action"] not in compose.NO_ANSWER:
        say = compose.templates()[ans["lang"]]
        q = f"?q={record['q']}" if record.get("q") else ""    # the question itself, so the link outlives a restart
        body += f"\n\n{say['wa_details']} {settings.frontend_url.rstrip('/')}/answer/{advice_id}{q}"
    return body


def fetch_media(media_id: str) -> bytes | None:
    """A voice note's audio: Meta turns the media id into a short-lived URL, fetched with the same token."""
    if not settings.wa_access_token:
        return None
    auth = {"Authorization": f"Bearer {settings.wa_access_token}"}
    try:
        with make_client(20) as c:
            r = request_with_retry(c, "GET", f"https://graph.facebook.com/{settings.wa_graph_version}/{media_id}",
                                   max_retries=1, headers=auth)
            if r.status_code < 400:
                r = request_with_retry(c, "GET", r.json()["url"], max_retries=1, headers=auth)
    except (httpx.HTTPError, KeyError, ValueError) as e:
        note(f"voice note not fetched: {type(e).__name__}", True)
        return None
    if r.status_code >= 400:
        note(f"voice note not fetched: HTTP {r.status_code} {redact(r.text[:200])}", True)
        return None
    return r.content


def send_text(to: str, body: str) -> None:
    """POST /{phone-number-id}/messages. Free-form text works inside 24 h of the farmer's last message."""
    _send(to, {"type": "text", "text": {"preview_url": True, "body": body}}, "reply")


def send_voice(to: str, audio: bytes, ogg: bool = False) -> None:
    """Upload the audio to Meta, then send it. OGG/Opus goes as a voice note (the round bubble, "voice": true);
    MP3 shows as a playable audio file."""
    if not (settings.wa_access_token and settings.wa_phone_number_id):
        return
    base = f"https://graph.facebook.com/{settings.wa_graph_version}/{settings.wa_phone_number_id}"
    auth = {"Authorization": f"Bearer {settings.wa_access_token}"}
    mime = "audio/ogg" if ogg else "audio/mpeg"
    with make_client(30) as c:
        r = request_with_retry(c, "POST", f"{base}/media", max_retries=1, headers=auth,
                               data={"messaging_product": "whatsapp", "type": mime},
                               files={"file": ("answer.ogg" if ogg else "answer.mp3", audio, mime)})
    if r.status_code >= 400 or not r.json().get("id"):
        note(f"voice upload failed: HTTP {r.status_code} {redact(r.text[:200])}", True)
        return
    media = {"id": r.json()["id"]}
    # ponytail: if this API version refuses the voice flag, the same OGG goes once more without it
    if not (ogg and _send(to, {"type": "audio", "audio": {**media, "voice": True}}, "voice note")):
        _send(to, {"type": "audio", "audio": media}, "voice note")


def send_location(to: str, pin: dict) -> None:
    """The centre or mandi as a location message: tapping it opens the map with directions."""
    _send(to, {"type": "location", "location": {"latitude": pin["lat"], "longitude": pin["lon"], "name": pin["name"],
                                                "address": pin["address"]}}, "map pin")


def _send(to: str, message: dict, what: str) -> bool:
    if not (settings.wa_access_token and settings.wa_phone_number_id):
        note(f"{what} not sent: WA_ACCESS_TOKEN or WA_PHONE_NUMBER_ID not set", True)
        return False
    url = f"https://graph.facebook.com/{settings.wa_graph_version}/{settings.wa_phone_number_id}/messages"
    with make_client(15) as c:
        r = request_with_retry(c, "POST", url, max_retries=2,
                               headers={"Authorization": f"Bearer {settings.wa_access_token}"},
                               json={"messaging_product": "whatsapp", "recipient_type": "individual", "to": to, **message})
    if r.status_code >= 400:
        note(f"{what} send failed: HTTP {r.status_code} {redact(r.text[:300])}", True)
        return False
    note(f"{what} accepted by Meta")
    return True
