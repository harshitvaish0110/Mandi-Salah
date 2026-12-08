"""HTTP API. One endpoint does the whole job: the farmer's words in, advice out, and every answer logged.

Run: uvicorn app.main:app --reload   (from backend/)
"""
import asyncio
import base64
import hmac
import json
import logging
import math
import os
import re
import threading
import time
import uuid
from contextlib import asynccontextmanager, closing
from datetime import date, timedelta

import anyio
import httpx
from fastapi import BackgroundTasks, FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, PlainTextResponse, Response
from pydantic import BaseModel, Field, ValidationError

from . import account, alerts, brief, complaint, crops, dash_ask, dashboard, db, ivr, notice, pg, questions, schemes, slip, sms, telegram, whatsapp
from .market_plan import router as market_plan_router
from .scheme_discovery import router as scheme_discovery_router
from .crop_updates import router as crop_updates_router
from .collectors.http import make_client
from .config import BACKEND, settings
from .engine import geo, lookup, places, rules
from .engine import combine
from .engine.decide import decide, fleet_for, outlook_at, today_ist
from .language import compose, followup, llm, parse, rules_parser, stt, tts
from .language.slots import Slots



async def keep_awake(url: str, every: float = 600) -> None:
    """Render's free plan sleeps after 15 idle minutes and takes about a minute to wake, longer than Twilio (15 s) or
    TextBee (30 s) wait, and a sleep also clears the saved answers. GitHub's scheduled pings (keep-awake.yml) ran only
    1-3 times a day, so the service pings its own public address every 10 minutes: that goes through Render's front
    door, which is what counts as traffic. 750 free hours a month cover one service around the clock."""
    async with httpx.AsyncClient(timeout=60) as client:
        while True:
            await asyncio.sleep(every)
            try:
                await client.head(f"{url.rstrip('/')}/api/health")
            except httpx.HTTPError as e:
                log.warning("keep-awake ping failed: %s", type(e).__name__)


@asynccontextmanager
async def lifespan(_app):
    # At most 4 requests compute at once; the rest wait their turn. Each one in flight holds 20-50 MB of pandas
    # frames, and Render's free plan has 512 MB and a tenth of a CPU, so 40 parallel threads (the default) only risk
    # a restart. Measured in Docker at 512 MB: see CLAUDE.md. async routes (health, the webhook's 200) skip the queue.
    anyio.to_thread.current_default_thread_limiter().total_tokens = 4
    # on Render only, so a laptop run never steals the bot's webhook
    if settings.telegram_bot_token and os.environ.get("RENDER_EXTERNAL_URL"):
        await anyio.to_thread.run_sync(telegram.set_webhook, os.environ["RENDER_EXTERNAL_URL"])
    awake = asyncio.create_task(keep_awake(os.environ["RENDER_EXTERNAL_URL"])) if os.environ.get("RENDER_EXTERNAL_URL") else None
    if alerts.enabled() and os.environ.get("RENDER_EXTERNAL_URL"):   # Render only: a laptop run sends nothing
        threading.Thread(target=alert_check, daemon=True).start()
    yield
    if awake:
        awake.cancel()


app = FastAPI(title="Mandi Salah API", lifespan=lifespan)
app.include_router(crop_updates_router)
app.include_router(scheme_discovery_router)
app.include_router(market_plan_router)
log = logging.getLogger(__name__)
# our INFO lines (WhatsApp in/out, never phone numbers) next to uvicorn's in the Render log
logging.basicConfig(level=logging.INFO, format="%(levelname)s:     %(name)s: %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)   # its INFO lines print full URLs; Telegram's holds the bot token


class AskIn(BaseModel):
    text: str | None = None      # the farmer's words: typed, or from speech-to-text
    slots: dict | None = None    # fields from the web form; they override what was parsed from text
    lat: float | None = None     # device location, if the farmer shared it
    lon: float | None = None
    lang: str | None = None      # force the answer language: hi | awadhi | bhojpuri | en
    channel: str = "web"


DISTRICT_OPTIONS = [{"en": name, "hi": brief.district_name(name, "hi")}
                    for districts in places.DIVISIONS.values() for name in districts]
_DISTRICT_NAMES = {places.district_key(d["en"]): d["en"] for d in DISTRICT_OPTIONS}


def need_more(slots: Slots, missing: list[str]) -> dict:
    return {"status": "need_more", "missing": missing, "slots": slots.model_dump(),
            "districts": DISTRICT_OPTIONS if "location" in missing else []}


@app.api_route("/api/health", methods=["GET", "HEAD"])   # HEAD for uptime pingers
async def health():                                     # async: answers even while the compute queue is full
    latest = db.connect().execute("SELECT max(date) FROM prices WHERE source = 'datagov'").fetchone()[0]
    return {"ok": True, "latest_price_date": latest, "llm": llm.model_name() if llm.client() else "rules",
            "llm_error": llm.last_error, "stt_error": stt.last_error, "vision_error": slip.last_error,
            "voice_replies": settings.voice_replies, "tts_error": tts.last_error, "alerts": alerts.enabled()}


@app.post("/api/ask")
def ask(body: AskIn):
    if not (body.text or body.slots):
        raise HTTPException(422, "send text or slots")
    slots = parse.parse_query(body.text) if body.text else Slots()
    if body.slots:
        try:
            slots = Slots(**{**slots.model_dump(), **body.slots})
        except ValidationError as e:
            raise HTTPException(422, str(e))
    web_question = bool(body.text) and body.channel in ("web", "web_voice")
    if web_question:
        district = _DISTRICT_NAMES.get(places.district_key(slots.district or ""))
        picked = (body.slots or {}).get("district")
        named = bool(district and rules_parser.names(body.text, district))
        slots.district = district if district and (picked or named) else None
        if not named:  # a town without its district: the farmer picks the district, and it is located from that
            slots.village = None
    origin = ({"lat": body.lat, "lon": body.lon, "label": "your location", "how": "device"}
              if body.lat is not None and body.lon is not None else None)
    missing = [m for m in slots.missing() if not (m == "location" and origin)]
    if missing:
        return need_more(slots, missing)

    con = db.connect()
    if web_question and not origin and slots.quantity is not None:
        with make_client(20) as client:
            origin = geo.locate(con, client, slots.village, slots.district)
        if origin is None:
            return need_more(slots, ["location"])
    # other crops in the same question: each with a load gets its own answer and link; one without is listed, and
    # the page asks for its load (fields only, so the LLM doesn't reword them: Groq's free quota)
    extra = whatsapp.also_answers(slots, origin, lambda one: advise(
        con, one, origin, channel=body.channel, query=None, lang=body.lang))
    also = [{**a.model_dump(), **({"id": i, "q": r["q"], "action": r["facts"]["action"],
                                   "lead": (r["answer"].get("part_texts") or [r["answer"]["text"]])[0]} if r else {})}
            for a, i, r in extra]
    advice_id, record = advise(con, slots, origin, channel=body.channel, query=body.text, lang=body.lang, also=also,
                               also_facts=[r["facts"] for _, _, r in extra if r])
    return {"status": "ok", "id": advice_id, "slots": slots.model_dump(), **record, "names_hi": names_hi(record)}


def advise(con, slots: Slots, origin: dict | None, *, channel: str, query: str | None, lang: str | None = None,
           advice_id: str | None = None, also: list[dict] | None = None, also_facts: list[dict] | None = None):
    """Decide, word the answer, log it. Shared by the web app and WhatsApp. advice_id: rebuild a lost answer under
    its old id (see get_answer). also, also_facts: the other crops of the question, their answers and facts, for
    the best way to sell all of them together (engine/combine.py)."""
    with make_client(20) as client:
        facts = decide(con, slots, today=today_ist(), origin=origin, client=client, check_weather=True)
    # dialect words heard, yet the answer settled on Hindi (too few, or both dialects alike): the answer says so
    unsure = not lang and slots.language == "hi" and bool(query) and any(rules_parser.dialect_scores(query).values())
    answer = compose.render(facts, lang or slots.language, rephrase=parse.claude_rephrase if query and llm.client() else None,
                            dialect_fallback=unsure)
    record = json.loads(json.dumps({"facts": facts, "answer": answer}, default=str, ensure_ascii=False))
    record["q"] = ask_code(slots, origin, answer["lang"])
    if advice_id:
        record["rebuilt"] = True
    if also:
        record["also"] = also                          # the other crops of the question, each with its own answer
        if together := combine.plan([record["facts"], *(also_facts or [])], fleet_for(slots), slots.vehicle):
            record["combined"] = together              # every crop together: each alone, the total, the best plan
    advice_id = advice_id or uuid.uuid4().hex[:12]
    con.execute("INSERT OR IGNORE INTO advice_log VALUES (?, ?, ?, ?, ?, ?, ?)",
                (advice_id, db.now_utc(), channel, query, slots.model_dump_json(), json.dumps(record, ensure_ascii=False),
                 llm.model_name() if slots.parser == "llm" else "rules"))
    con.commit()
    questions.count(slots, facts, channel, today_ist())     # the officials' count: never the words or who asked
    return advice_id, record


@app.get("/api/whatsapp/webhook")
def wa_verify(mode: str = Query("", alias="hub.mode"), token: str = Query("", alias="hub.verify_token"),
              challenge: str = Query("", alias="hub.challenge")):
    """Meta's check when the callback URL is saved: echo the challenge if the verify token matches WA_VERIFY_TOKEN."""
    if mode == "subscribe" and settings.wa_verify_token and hmac.compare_digest(token.encode(),
                                                                                settings.wa_verify_token.encode()):
        return PlainTextResponse(challenge)
    raise HTTPException(403, "verify token mismatch")


@app.post("/api/whatsapp/webhook")
async def wa_webhook(request: Request, tasks: BackgroundTasks):
    """Acknowledge at once and reply afterwards: Meta re-delivers a message if the 200 is slow."""
    raw = await request.body()
    if not whatsapp.signature_ok(raw, request.headers.get("x-hub-signature-256"), settings.wa_app_secret):
        raise HTTPException(403, "bad signature")
    payload = json.loads(raw)
    whatsapp.log_statuses(payload)
    for m in whatsapp.messages(payload):
        whatsapp.note(f"{m.get('type')} message in")
        tasks.add_task(wa_reply, m)
    return {"ok": True}


@app.post("/api/sms/webhook")
async def sms_webhook(request: Request, tasks: BackgroundTasks):
    """TextBee posts each SMS the gateway phone receives; acknowledge at once, reply by SMS afterwards."""
    raw = await request.body()
    if not sms.signature_ok(raw, request.headers.get("x-textbee-signature"), settings.textbee_webhook_secret):
        raise HTTPException(403, "bad signature")
    if m := sms.message(json.loads(raw)):
        whatsapp.note("text message in", channel="sms")
        tasks.add_task(wa_reply, m, "sms")
    return {"ok": True}


@app.post("/api/ivr")
async def ivr_webhook(request: Request, tasks: BackgroundTasks):
    """Twilio fetches each step of a call here. What was heard so far is in the query string, which Twilio signs."""
    params = {k: str(v) for k, v in (await request.form()).items()}
    url = ivr.public_url(request.url.path + (f"?{request.url.query}" if request.url.query else ""))
    header = request.headers.get("x-twilio-signature")
    if not (ivr.signature_ok(url, params, header, settings.twilio_auth_token)
            or await anyio.to_thread.run_sync(ivr.live_call, params.get("CallSid", ""))):
        log.warning("ivr step refused: signature header %s, user agent %s, account matches %s", bool(header),
                    request.headers.get("user-agent", "")[:40], params.get("AccountSid") == settings.twilio_account_sid)
        raise HTTPException(403, "bad signature")
    xml = await anyio.to_thread.run_sync(ivr_step, params, dict(request.query_params), tasks)
    return Response(xml, media_type="application/xml")


def ivr_step(params: dict, query: dict, tasks: BackgroundTasks) -> str:
    con = db.connect()
    try:
        return ivr.handle(con, params, query, lambda s, o, q: advise(con, s, o, channel="ivr", query=q),
                          lambda to, body: tasks.add_task(sms.send_sms, to, body))
    except Exception as e:                      # never leave the farmer in silence: say sorry and hang up
        log.exception("ivr step failed")
        whatsapp.note(f"step failed: {type(e).__name__}", True, "ivr")
        return ivr.sorry()


@app.post("/api/telegram/webhook")
async def tg_webhook(request: Request, tasks: BackgroundTasks):
    """Telegram posts each message to the bot here, with the secret set by telegram.set_webhook."""
    if not telegram.secret_ok(request.headers.get("x-telegram-bot-api-secret-token")):
        raise HTTPException(403, "bad secret")
    if m := telegram.message(await request.json()):
        whatsapp.note(f"{m['type']} message in", channel="telegram")
        tasks.add_task(wa_reply, m, "telegram")
    return {"ok": True}


@app.get("/api/channels/recent")
@app.get("/api/whatsapp/recent")
def wa_recent():
    """The last WhatsApp and SMS events since the service started, for debugging without the Render log."""
    return list(whatsapp.RECENT)


def wa_reply(m: dict, channel: str = "whatsapp") -> None:
    con = db.connect()
    first = con.execute("INSERT OR IGNORE INTO wa_seen VALUES (?, ?)", (m["id"], db.now_utc())).rowcount
    con.commit()
    if not first:
        return                                         # a re-delivery: answered already
    if channel == "sms" and ivr.wants_call(m):         # "call": ring the farmer back on their basic phone
        if not ivr.call(m["from"]):
            sms.send_sms(m["from"], compose.templates()["hi"]["ivr_call_failed"])
        return
    heard, pin, spoken = None, None, None
    try:
        if m.get("type") == "audio":            # a voice note: what Whisper hears is answered as if it were typed
            fetch = telegram.fetch_voice if channel == "telegram" else whatsapp.fetch_media
            if (audio := fetch(m["audio"]["id"])) and (heard := stt.transcribe(audio)):
                m = {**m, "type": "text", "text": {"body": heard}, "heard": heard}
        logged_as = f"{channel}_voice" if heard else channel
        body, pin, spoken = whatsapp.reply_with_pin(
            con, m, lambda s, o, q, as_=None: advise(con, s, o, channel=as_ or logged_as, query=q), sms=channel == "sms")
    except Exception as e:
        log.exception("%s reply failed", channel)
        whatsapp.note(f"reply failed: {type(e).__name__}", True, channel)
        body = compose.templates()["hi"]["wa_error"]
    {"sms": sms.send_sms, "telegram": telegram.send_text}.get(channel, whatsapp.send_text)(m["from"], body)
    if pin and channel != "sms":                       # the centre or mandi to go to, as a map pin (SMS: text only)
        (telegram.send_venue if channel == "telegram" else whatsapp.send_location)(m["from"], pin)
    if spoken and channel != "sms":                    # the answer again as a voice note, after the text
        send_voice_note(channel, m["from"], spoken)


def send_voice_note(channel: str, to: str, spoken: tuple[str, str]) -> None:
    """spoken: (voice_text, language), sent as a voice note on WhatsApp or Telegram after its text."""
    if not settings.voice_replies:
        whatsapp.note("voice note skipped: VOICE_REPLIES is off", channel=channel)
    elif not (mp3 := tts.synthesize(*spoken)):
        whatsapp.note(f"voice note not made: {tts.last_error}", True, channel)
    else:
        try:
            ogg = tts.as_ogg(mp3)                      # the voice-note format, when ffmpeg is there (the Docker image)
            (telegram.send_voice if channel == "telegram" else whatsapp.send_voice)(to, ogg or mp3, bool(ogg))
        except Exception as e:                         # the text is out already; only the voice note is lost
            whatsapp.note(f"voice note failed: {type(e).__name__}", True, channel)


def alert_send(channel: str, to: str, body: str, spoken: tuple[str, str]) -> None:
    """One price alert: by SMS, or on Telegram as text and then a voice note."""
    if channel == "sms":
        sms.send_sms(to, body)
    else:
        telegram.send_text(to, body)
        send_voice_note(channel, to, spoken)


def alert_check(wait: float = 60, force: bool = False, dry: bool = False) -> dict:
    """The evening price alerts (alerts.py), once per price day: each new snapshot redeploys the service, so this runs
    in the background a minute after start (Postgres records the day, so other restarts skip it)."""
    time.sleep(wait)
    try:
        con = db.connect()
        latest = con.execute("SELECT max(date) FROM prices WHERE source = 'datagov'").fetchone()[0]
        if not latest:
            return {"skipped": "no prices"}
        stats = alerts.run(lambda s, o: advise(con, s, o, channel="alert", query=None), alert_send, today_ist(),
                           date.fromisoformat(latest), force=force, dry=dry)
        said = stats.get("skipped") or f"checked {stats['checked']}, sent {stats['sent']}, failed {stats['failed']}"
        whatsapp.note(f"price alerts: {said}", bool(stats.get("failed")), "alerts")
        return stats
    except Exception as e:
        log.exception("price alerts failed")
        whatsapp.note(f"price alerts failed: {type(e).__name__}", True, "alerts")
        return {"failed": type(e).__name__}


# Render's free plan keeps no disk: every redeploy (each evening's prices) and every wake-up from sleep starts from
# the snapshot, and the answers saved since are gone. So each answer's link also carries the question itself (?q=),
# and a link whose answer is gone is worked out again, under the same id, with the latest prices; the page says so.
ASK_CODE_FIELDS = ("crop", "quantity", "unit", "district", "village", "variety", "vehicle", "intent", "sell_within_days")
# The pin follows the slots, so older links must use their original field list.
ASK_CODE_EXTRA = {1: (), 2: ("transport_x",), 3: ("transport_x", "storage_exposure")}


def ask_code(slots: Slots, origin: dict | None, lang: str) -> str:
    """The question packed for a link, short enough for an SMS (~50 characters for "40 qtl potato, Lucknow"): the
    usually empty fields come last and are dropped. A shared location goes in rounded to ~100 m."""
    pin = origin if origin and origin.get("how") in ("device", "whatsapp") else None
    version = 3 if slots.storage_exposure else 2
    fields = ASK_CODE_FIELDS + ASK_CODE_EXTRA[version]
    values = [getattr(slots, f) for f in fields]
    values = [None if (f, v) == ("intent", "advice") else int(v) if isinstance(v, float) and v.is_integer() else v
              for f, v in zip(fields, values)]
    row = [version, lang, *values, round(pin["lat"], 3) if pin else None, round(pin["lon"], 3) if pin else None]
    while row[-1] is None:
        row.pop()
    return base64.urlsafe_b64encode(json.dumps(row, ensure_ascii=False, separators=(",", ":")).encode()).rstrip(b"=").decode()


def from_code(code: str) -> tuple[Slots, dict | None, str]:
    """ask_code backwards. Anything malformed raises ValueError (pydantic checks every slot)."""
    if len(code) > 800:
        raise ValueError("too long")
    row = json.loads(base64.urlsafe_b64decode(code + "=" * (-len(code) % 4)))
    if not isinstance(row, list) or not row or type(row[0]) is not int or row[0] not in ASK_CODE_EXTRA:
        raise ValueError("not an ask code")
    fields = ASK_CODE_FIELDS + ASK_CODE_EXTRA[row[0]]
    full = len(fields) + 4
    if not 2 <= len(row) <= full:
        raise ValueError("not an ask code")
    _, lang, *rest = row + [None] * (full - len(row))
    *values, lat, lon = rest
    if lang not in compose.LANGS:
        raise ValueError("language")
    slots = Slots(**{f: v for f, v in zip(fields, values) if v is not None}, language=lang)
    origin = None
    if lat is not None or lon is not None:
        lat, lon = float(lat), float(lon)
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            raise ValueError("place")
        origin = {"lat": lat, "lon": lon, "label": "shared location", "how": "device"}
    return slots, origin, lang


@app.get("/api/answer/{advice_id}")
def get_answer(advice_id: str, lang: str | None = None, q: str | None = Query(None, max_length=800)):
    """lang re-renders the saved answer in another language from the same facts (the dialect switch). q: the question
    from the link, to rebuild an answer lost with a restart."""
    con = db.connect()
    row = con.execute("SELECT * FROM advice_log WHERE id = ?", (advice_id,)).fetchone()
    if not row and q and re.fullmatch(r"[0-9a-f]{12}", advice_id):
        try:
            slots, origin, was = from_code(q)
        except (ValueError, TypeError):
            raise HTTPException(404, "no such answer")
        if [m for m in slots.missing() if not (m == "location" and origin)]:
            raise HTTPException(404, "no such answer")
        advise(con, slots, origin, channel="rebuilt", query=None, lang=was, advice_id=advice_id)
        row = con.execute("SELECT * FROM advice_log WHERE id = ?", (advice_id,)).fetchone()
    if not row:
        raise HTTPException(404, "no such answer")
    rec = json.loads(row["recommendation_json"])
    if "answer" not in rec:                              # a mandi page's log row: facts only, no answer to show
        raise HTTPException(404, "no such answer")
    facts = saved_facts(rec)
    if lang and lang in compose.LANGS and lang != rec["answer"]["lang"]:
        rec["answer"] = compose.render(facts, lang)
    elif "voice_text" not in rec["answer"]:              # logged before answers carried a spoken version
        rec["answer"]["voice_text"] = compose.render(facts, rec["answer"]["lang"])["voice_text"]
    return {"id": row["id"], "ts": row["ts"], "channel": row["channel"], "query": row["farmer_query"],
            "model": row["model_version"],             # what read the words: the LLM's name, or "rules"
            "slots": json.loads(row["slots_json"]), **rec, "names_hi": names_hi(rec)}


class RemainingLoad(BaseModel):
    quantity_qtl: float = Field(strict=True)


@app.post("/api/answer/{advice_id}/remaining-mandis")
def remaining_mandis(advice_id: str, body: RemainingLoad):
    # A JSON exponent can overflow to infinity; keep non-finite inputs out of JSON error payloads too.
    if not math.isfinite(body.quantity_qtl) or body.quantity_qtl <= 0:
        raise HTTPException(422, "Remaining quantity must be positive and finite")
    with closing(db.connect()) as con:
        row = con.execute("SELECT slots_json, recommendation_json FROM advice_log WHERE id = ?", (advice_id,)).fetchone()
        rec = json.loads(row["recommendation_json"]) if row else {}
        if "answer" not in rec:
            raise HTTPException(404, "no such answer")
        original = rec["facts"]
        if not original.get("qty_qtl") or body.quantity_qtl > original["qty_qtl"]:
            raise HTTPException(422, "Remaining quantity exceeds the load in this selling plan")
        slots = Slots.model_validate_json(row["slots_json"])
        slots = slots.model_copy(update={"unit": "qtl", "quantity": body.quantity_qtl})
        today = today_ist()
        with make_client(12) as client:
            facts = decide(con, slots, today=today, origin=original.get("origin"), client=client,
                           mandis_only=True, full_load_qtl=original["qty_qtl"])
        options = facts.get("options", [])
        if any(not o["trips"] or not math.isfinite(o["net_per_qtl"]) for o in options):
            raise HTTPException(422, "Remaining quantity is outside the range of the cost calculation")
        result = {"quantity_qtl": body.quantity_qtl, "today": today, "options": options,
                  "full_load_mandi": facts.get("full_load_mandi"),
                  "names_hi": names_hi({"facts": facts}), "compared": facts.get("compared"),
                  "variety_found": facts.get("variety_found")}
        if facts.get("action") == "no_location":
            result["reason"] = "no_location"
        return result


def saved_facts(rec: dict) -> dict:
    facts = dict(rec["facts"])
    if facts.get("price_date"):
        facts["price_date"] = date.fromisoformat(facts["price_date"])
    return facts


class FollowIn(BaseModel):
    id: str
    text: str = Field(min_length=1, max_length=300)
    q: str | None = Field(None, max_length=800)   # the answer's link code, in case the answer went with a restart
    lang: str | None = None                        # the language the page shows the answer in


@app.post("/api/followup")
def ask_followup(body: FollowIn):
    """A question after an answer (language/followup.py). A change of one thing ("50 quintal ho to?") is decided
    again and returns the new answer's id; a question about the answer gets the answer's own checked parts."""
    saved = get_answer(body.id, q=body.q)
    old, new = Slots(**saved["slots"]), parse.parse_query(body.text)
    lang = new.language if new.language != "hi" else body.lang if body.lang in compose.LANGS else saved["answer"]["lang"]
    if changed := followup.changes(old, new, saved["facts"]):
        new = new.model_copy(update={k: None for k in followup.CHANGES if k not in changed})   # only what changed
        slots = whatsapp.merge(old, new)
        origin = None if new.village or new.district or not saved.get("q") else from_code(saved["q"])[1]
        if [m for m in slots.missing() if not (m == "location" and origin)]:
            raise HTTPException(422, "the follow-up left the question incomplete")
        advice_id, record = advise(db.connect(), slots, origin, channel="web_followup", query=body.text, lang=lang)
        return {"kind": "answer", "id": advice_id, "q": record["q"], "changed": changed}
    topic, by = followup.classify(body.text, old.crop, weather=bool(saved["facts"].get("hold_weather")))
    return {"kind": "topic", "by": by, "model": llm.model_name() if by == "llm" else "rules",
            **followup.reply(saved_facts(saved), topic, lang)}


def names_hi(rec: dict) -> dict[str, str]:
    """Devanagari names for every mandi on the page (an answer record), for the Hindi interface."""
    facts, both = rec["facts"], rec.get("combined") or {}
    markets = {o["market"] for o in facts.get("options") or []} | {facts.get("best_mandi"), facts.get("compare_mandi")} | {
        r["place"] for p in ("plan", "alone") for r in (both.get(p) or {}).get("rows", []) if r["kind"] == "mandi"}
    return {m: compose.mandi_name(m, "hi") for m in markets if m}


def known_crop(crop: str) -> str:
    if crop not in crops.keys():
        raise HTTPException(404, "unknown crop")
    return crop


@app.get("/api/crops")
def crop_list(response: Response):
    """The crop catalogue for the web app: names and varieties (data/crops.yaml)."""
    response.headers["Cache-Control"] = "public, max-age=300"
    return crops.public()


@app.get("/api/mandi/{market}")
def mandi_view(market: str, crop: str = "paddy", qty: float = Query(40, gt=0, le=5000)):
    """One mandi, opened from the officials' map: its prices this fortnight, this week's flags, and the plan for a
    farmer's load sold here (take-home, outlook) against what nearby mandis would pay after transport."""
    known_crop(crop)
    con = db.connect()
    m = con.execute("SELECT name, district, lat, lon FROM mandis WHERE name = ?", (market,)).fetchone()
    if not m or m["lat"] is None:
        raise HTTPException(404, "no such mandi")
    today = today_ist()
    names = lookup.commodity_names(crop)
    only, labels = crops.label_filter(crop)
    prices = [dict(r) for r in con.execute(
        f"SELECT date, variety, grade, min_price, max_price, modal_price FROM prices WHERE market = ? AND commodity IN "
        f"({','.join('?' * len(names))}) AND date >= ? AND modal_price > 0{only} ORDER BY date DESC, variety, grade",
        [market, *names, (today - timedelta(days=13)).isoformat(), *labels])]
    week = dashboard.build(con, today, 7, crop)
    flags = {k: [x for x in week[k] if x["market"] == market] for k in ("below_msp", "low", "unusual")}

    slots = Slots(crop=crop, quantity=qty, unit="qtl", district=m["district"])
    origin = {"lat": m["lat"], "lon": m["lon"], "label": market, "how": "mandi"}
    # no live OSRM call here (it can take 20 s and more): road km comes from the cache that `collectors.run roads`
    # fills, else the flagged straight-line estimate
    advice = decide(con, slots, today=today, origin=origin, client=None, baseline=market)
    here = next((o for o in advice.get("options") or [] if o["market"] == market), None)
    plan = advice
    if here and advice["best_mandi"] != market:
        # another mandi pays more; the plan for selling here still needs the outlook at this mandi
        action, outlook = outlook_at(con, slots, here, today, rules.load("costs")["decision"])
        plan = {"today": advice["today"], "action": action, "best_mandi": market, **outlook}
    record = json.loads(json.dumps({"facts": advice}, default=str, ensure_ascii=False))
    con.execute("INSERT INTO advice_log VALUES (?, ?, ?, ?, ?, ?, ?)",
                (uuid.uuid4().hex[:12], db.now_utc(), "mandi_page", None, slots.model_dump_json(),
                 json.dumps(record, ensure_ascii=False), "rules"))
    con.commit()
    shown = {market} | {o["market"] for o in advice.get("options") or []}
    return {"mandi": dict(m), "crop": crop, "qty_qtl": qty, "today": today.isoformat(), "prices": prices,
            "flags": flags, "here": here, "advice": advice, "plan": plan if here else None,
            "msp": advice.get("msp"), "names_hi": {x: compose.mandi_name(x, "hi") for x in shown}}


@app.get("/api/evidence")
def evidence():
    path = settings.data_dir / "evidence.json"
    if not path.exists():
        raise HTTPException(404, "backtest not run yet: python -m app.backtest")
    report = json.loads(path.read_text(encoding="utf-8"))
    rows = sorted(report.get("decisions", []), key=lambda r: r["date"])
    # the histogram needs every gain where the advice differed; the table only a recent sample
    report["all_gains_when_differed"] = [r["gain_per_qtl"] for r in rows if r["action"] != "sell_here"]
    report["decisions"] = rows[-40:]
    for key in ("language_eval", "followup_eval", "ml_compare"):
        if (path := settings.data_dir / f"{key}.json").exists():
            report[key] = json.loads(path.read_text(encoding="utf-8"))
    return report


@app.get("/api/dashboard")
def dashboard_view(days: int = 7, crop: str = "paddy"):
    known_crop(crop)
    con = db.connect()
    d = dashboard.build(con, today_ist(), max(1, min(days, 31)), crop)
    d["arrivals"] = dashboard.arrivals(con, today_ist())
    hot = [h for a in d["arrivals"].values() for h in a["hot_mandis"]]
    d["names_hi"] = {r["market"]: compose.mandi_name(r["market"], "hi") for r in d["below_msp"] + d["low"] + d["unusual"] + d["map"] + hot}
    return d


class SlipIn(BaseModel):
    image: str | None = Field(None, max_length=6_000_000)   # the photo as a data URL; the page shrinks it first
    fields: dict | None = None                              # or the figures, as corrected by the farmer


@app.post("/api/slip")
def check_slip(body: SlipIn):
    """A sale slip: the vision model copies its figures (never stored with the photo), code checks every sum."""
    read_by = None
    if body.image:
        m = re.fullmatch(r"data:(image/(?:jpeg|png|webp));base64,([A-Za-z0-9+/]+=*)", body.image)
        if not m:
            raise HTTPException(422, "send a JPEG, PNG or WebP photo")
        fields = slip.read(base64.b64decode(m.group(2)), m.group(1))
        if fields is None:
            raise HTTPException(503, "the slip could not be read just now; type the figures instead")
        read_by = settings.vision_model
    elif body.fields is not None:
        fields = slip.clean(body.fields)
    else:
        raise HTTPException(422, "send a photo or the figures")
    con = db.connect()
    checks = slip.check(con, fields)
    return {"fields": fields, "checks": checks, "read_by": read_by, "complaint": slip.complaint(con, fields, checks),
            "sale": slip.sale(con, fields)}


@app.post("/api/slip/share")
def share_slip(body: SlipIn):
    """The farmer shares a checked slip's charges with the officials' count: code checks the figures again and keeps
    only rates and which checks failed (slip.report), never the photo, a name, a phone or an amount."""
    if body.fields is None:
        raise HTTPException(422, "send the checked figures")
    con = db.connect()
    fields = slip.clean(body.fields)
    r = slip.report(con, fields, slip.check(con, fields))
    if r is None:
        raise HTTPException(422, "the slip needs a weight, a rate and a mandi we know")
    ok = slip.share(r, today_ist())
    if pg.enabled() and not ok:
        raise HTTPException(503, "the count could not be saved just now; try again")
    return {"shared": ok, "report": r}


@app.get("/api/charges/summary")
def charges_summary(days: int = Query(30, ge=1, le=365)):
    """Charges on the slips farmers shared, by mandi, against the charges we assume; null without the database."""
    return slip.charges_summary(today_ist(), days)


@app.get("/api/dashboard/brief")
def dashboard_brief(crop: str = "paddy", lang: str = "hi"):
    """This week for one crop in a few sentences: figures from the dashboard, wording by the LLM (number-guarded)."""
    known_crop(crop)
    return brief.get(db.connect(), today_ist(), crop, lang if lang in brief.LANGS else "hi")


class DashAskIn(BaseModel):
    text: str = Field(min_length=2, max_length=300)


@app.post("/api/dashboard/ask")
def dashboard_ask(body: DashAskIn):
    """An official's question in their own words: the LLM picks the list (and period), code builds and filters it."""
    a = dash_ask.answer(db.connect(), today_ist(), body.text)
    a["names_hi"] = {r["market"]: compose.mandi_name(r["market"], "hi") for r in a["rows"] if "market" in r}
    return a


@app.get("/api/dashboard/notice")
def dashboard_notice(crop: str, kind: str, market: str, day: date, variety: str = "", lang: str = "hi"):
    """A draft letter to the district officer about one flagged sale; the officer edits and sends it themselves."""
    known_crop(crop)
    n = notice.get(db.connect(), today_ist(), crop, kind, market, day, variety, lang if lang in notice.LANGS else "hi")
    if n is None:
        raise HTTPException(404, "this sale is no longer on the dashboard's lists")
    return n


class SchemeIn(BaseModel):
    text: str = Field(min_length=2, max_length=300)


@app.post("/api/schemes")
def scheme_answer(body: SchemeIn):
    """A scheme question: the LLM picks one quoted passage (or none); the reply is that passage, word for word."""
    return schemes.answer(body.text)


@app.get("/api/schemes")
def scheme_list(crop: str | None = Query(None, max_length=30)):
    """Every passage we answer from: title, publisher, date and link. With a crop: that crop's passages, quoted, for
    My Mandi (picked by code from the crops each passage names; no LLM)."""
    if crop:
        return schemes.for_crop(crop)
    return [{k: p[k] for k in ("id", "title", "publisher", "official", "date", "url")} for p in schemes.passages()]


class ComplaintIn(BaseModel):
    text: str = Field("", max_length=500)
    lang: str = "hi"                                  # en, else Hindi
    channel: str = Field("web", max_length=20)
    problem: str | None = Field(None, max_length=20)  # or picked by code from a failed slip check (no words)
    place: str | None = Field(None, max_length=10)
    district: str | None = Field(None, max_length=40)


@app.post("/api/complaint")
def complaint_answer(body: ComplaintIn, tasks: BackgroundTasks):
    """A complaint: the LLM picks the problem and where; code names the offices and numbers; officials get a count,
    saved after the reply so the farmer never waits on the database."""
    if body.problem:
        if not (u := complaint.given(body.problem, body.place or "unknown", body.district)):
            raise HTTPException(422, "unknown problem or place")
    elif len(body.text.strip()) >= 3:
        u = complaint.understand(body.text)
    else:
        raise HTTPException(422, "say what happened")
    tasks.add_task(complaint.record, u, body.channel, today_ist())
    return {**complaint.reply(u, body.lang), "counted": complaint.pg.enabled()}


@app.get("/api/questions/summary")
def question_summary(weeks: int = Query(8, ge=2, le=52), lang: str = "en"):
    """What farmers are asking: weekly counts, the last 7 days by crop, district, channel and language, and one
    checked line; null when the lasting database isn't set up."""
    return questions.summary(today_ist(), weeks, "hi" if lang == "hi" else "en")


@app.get("/api/complaints/summary")
def complaint_summary(days: int = Query(30, ge=1, le=365)):
    """Complaint counts by problem and district for the dashboard; null when the lasting database isn't set up."""
    return complaint.summary(today_ist(), days)


class SignIn(BaseModel):
    credential: str = Field(min_length=20, max_length=4096)   # Google's ID token from the sign-in button


class MyData(BaseModel):
    data: dict


def _me(request: Request) -> str:
    """The signed-in farmer's hashed account ID, from our token in the Authorization header."""
    if not account.enabled():
        raise HTTPException(503, "sign-in is not set up on this server")
    u = account.uid_from(request.headers.get("authorization", "").removeprefix("Bearer "))
    if not u:
        raise HTTPException(401, "please sign in again")
    return u


@app.get("/api/me/config")
def my_config():
    return {"client_id": settings.google_client_id, "enabled": account.enabled()}


@app.post("/api/me")
def sign_in(body: SignIn):
    """Sign in with Google: our token for 30 days, the first name (shown, never stored) and the saved My Mandi."""
    if not account.enabled():
        raise HTTPException(503, "sign-in is not set up on this server")
    try:
        c = account.google_user(body.credential)
    except httpx.HTTPError:
        raise HTTPException(503, "Google could not be reached; try again")
    if not c:
        raise HTTPException(401, "Google did not accept this sign-in; try again")
    u = account.uid(c["sub"])
    return {"token": account.token_for(u), "name": c.get("given_name") or c.get("name") or "", "data": account.load(u)}


@app.get("/api/me")
def my_data(request: Request):
    return {"data": account.load(_me(request))}


@app.put("/api/me")
def my_data_save(body: MyData, request: Request):
    u = _me(request)
    if len(json.dumps(body.data, ensure_ascii=False).encode()) > account.MAX_BYTES:
        raise HTTPException(413, "too much to save")
    try:
        account.save(u, body.data)
    except ValueError:
        raise HTTPException(413, "too much to save")
    return {"ok": True}


@app.delete("/api/me")
def my_data_erase(request: Request):
    """The farmer's copy on the server, deleted (each phone keeps its own until removed there)."""
    account.erase(_me(request))
    return {"ok": True}


DIST =(BACKEND.parent / "frontend" / "dist").resolve()


@app.get("/{path:path}", include_in_schema=False)
def web_app(path: str):
    """The built web app, so the site, the answer links and the webhooks share one address. Defined last: every
    /api route above wins. Unknown paths get index.html and the app's router takes over."""
    if path.startswith("api/") or not DIST.is_dir():
        raise HTTPException(404)
    f = (DIST / path).resolve()
    return FileResponse(f if f.is_file() and f.is_relative_to(DIST) else DIST / "index.html")
