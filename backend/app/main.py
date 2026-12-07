"""HTTP API. One endpoint does the whole job: the farmer's words in, advice out, and every answer logged.

Run: uvicorn app.main:app --reload   (from backend/)
"""
import asyncio
import base64
import hmac
import json
import logging
import os
import re
import uuid
from contextlib import asynccontextmanager
from datetime import date, timedelta

import anyio
import httpx
from fastapi import BackgroundTasks, FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, PlainTextResponse, Response
from pydantic import BaseModel, Field, ValidationError

from . import crops, dashboard, db, ivr, sms, telegram, whatsapp
from .collectors.http import make_client
from .config import BACKEND, settings
from .engine import lookup, rules
from .engine.decide import decide, outlook_at, today_ist
from .language import compose, followup, llm, parse, rules_parser, stt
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
    yield
    if awake:
        awake.cancel()


app = FastAPI(title="Mandi Salah API", lifespan=lifespan)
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


@app.api_route("/api/health", methods=["GET", "HEAD"])   # HEAD for uptime pingers
async def health():                                     # async: answers even while the compute queue is full
    latest = db.connect().execute("SELECT max(date) FROM prices WHERE source = 'datagov'").fetchone()[0]
    return {"ok": True, "latest_price_date": latest, "llm": llm.model_name() if llm.client() else "rules",
            "llm_error": llm.last_error, "stt_error": stt.last_error}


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
    origin = ({"lat": body.lat, "lon": body.lon, "label": "your location", "how": "device"}
              if body.lat is not None and body.lon is not None else None)
    missing = [m for m in slots.missing() if not (m == "location" and origin)]
    if missing:
        return {"status": "need_more", "missing": missing, "slots": slots.model_dump()}

    advice_id, record = advise(db.connect(), slots, origin, channel=body.channel, query=body.text, lang=body.lang)
    return {"status": "ok", "id": advice_id, "slots": slots.model_dump(), **record, "names_hi": names_hi(record["facts"])}


def advise(con, slots: Slots, origin: dict | None, *, channel: str, query: str | None, lang: str | None = None,
           advice_id: str | None = None):
    """Decide, word the answer, log it. Shared by the web app and WhatsApp. advice_id: rebuild a lost answer under
    its old id (see get_answer)."""
    with make_client(20) as client:
        facts = decide(con, slots, today=today_ist(), origin=origin, client=client)
    # dialect words heard, yet the answer settled on Hindi (too few, or both dialects alike): the answer says so
    unsure = not lang and slots.language == "hi" and bool(query) and any(rules_parser.dialect_scores(query).values())
    answer = compose.render(facts, lang or slots.language, rephrase=parse.claude_rephrase if llm.client() else None,
                            dialect_fallback=unsure)
    record = json.loads(json.dumps({"facts": facts, "answer": answer}, default=str, ensure_ascii=False))
    record["q"] = ask_code(slots, origin, answer["lang"])
    if advice_id:
        record["rebuilt"] = True
    advice_id = advice_id or uuid.uuid4().hex[:12]
    con.execute("INSERT OR IGNORE INTO advice_log VALUES (?, ?, ?, ?, ?, ?, ?)",
                (advice_id, db.now_utc(), channel, query, slots.model_dump_json(), json.dumps(record, ensure_ascii=False),
                 llm.model_name() if slots.parser == "llm" else "rules"))
    con.commit()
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
    heard, pin = None, None
    try:
        if m.get("type") == "audio":            # a voice note: what Whisper hears is answered as if it were typed
            fetch = telegram.fetch_voice if channel == "telegram" else whatsapp.fetch_media
            if (audio := fetch(m["audio"]["id"])) and (heard := stt.transcribe(audio)):
                m = {**m, "type": "text", "text": {"body": heard}, "heard": heard}
        logged_as = f"{channel}_voice" if heard else channel
        body, pin = whatsapp.reply_with_pin(con, m, lambda s, o, q: advise(con, s, o, channel=logged_as, query=q),
                                            sms=channel == "sms")
    except Exception as e:
        log.exception("%s reply failed", channel)
        whatsapp.note(f"reply failed: {type(e).__name__}", True, channel)
        body = compose.templates()["hi"]["wa_error"]
    {"sms": sms.send_sms, "telegram": telegram.send_text}.get(channel, whatsapp.send_text)(m["from"], body)
    if pin and channel != "sms":                       # the centre or mandi to go to, as a map pin (SMS: text only)
        (telegram.send_venue if channel == "telegram" else whatsapp.send_location)(m["from"], pin)


# Render's free plan keeps no disk: every redeploy (each evening's prices) and every wake-up from sleep starts from
# the snapshot, and the answers saved since are gone. So each answer's link also carries the question itself (?q=),
# and a link whose answer is gone is worked out again, under the same id, with the latest prices; the page says so.
ASK_CODE_FIELDS = ("crop", "quantity", "unit", "district", "village", "variety", "vehicle", "intent", "sell_within_days")


def ask_code(slots: Slots, origin: dict | None, lang: str) -> str:
    """The question packed for a link, short enough for an SMS (~50 characters for "40 qtl potato, Lucknow"): the
    usually empty fields come last and are dropped. A shared location goes in rounded to ~100 m."""
    pin = origin if origin and origin.get("how") in ("device", "whatsapp") else None
    values = [getattr(slots, f) for f in ASK_CODE_FIELDS]
    values = [None if (f, v) == ("intent", "advice") else int(v) if isinstance(v, float) and v.is_integer() else v
              for f, v in zip(ASK_CODE_FIELDS, values)]
    row = [1, lang, *values, round(pin["lat"], 3) if pin else None, round(pin["lon"], 3) if pin else None]
    while row[-1] is None:
        row.pop()
    return base64.urlsafe_b64encode(json.dumps(row, ensure_ascii=False, separators=(",", ":")).encode()).rstrip(b"=").decode()


def from_code(code: str) -> tuple[Slots, dict | None, str]:
    """ask_code backwards. Anything malformed raises ValueError (pydantic checks every slot)."""
    if len(code) > 800:
        raise ValueError("too long")
    row = json.loads(base64.urlsafe_b64decode(code + "=" * (-len(code) % 4)))
    full = len(ASK_CODE_FIELDS) + 4
    if not isinstance(row, list) or not 2 <= len(row) <= full or row[0] != 1:
        raise ValueError("not an ask code")
    _, lang, *rest = row + [None] * (full - len(row))
    *values, lat, lon = rest
    if lang not in compose.LANGS:
        raise ValueError("language")
    slots = Slots(**{f: v for f, v in zip(ASK_CODE_FIELDS, values) if v is not None}, language=lang)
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
            "slots": json.loads(row["slots_json"]), **rec, "names_hi": names_hi(rec["facts"])}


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
    topic, by = followup.classify(body.text, old.crop)
    return {"kind": "topic", "by": by, "model": llm.model_name() if by == "llm" else "rules",
            **followup.reply(saved_facts(saved), topic, lang)}


def names_hi(facts: dict) -> dict[str, str]:
    """Devanagari names for every mandi on the page, for the Hindi interface."""
    markets = {o["market"] for o in facts.get("options") or []} | {facts.get("best_mandi"), facts.get("compare_mandi")}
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
    for key in ("language_eval", "followup_eval"):               # python -m app.eval_language / app.eval_followup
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


DIST = (BACKEND.parent / "frontend" / "dist").resolve()


@app.get("/{path:path}", include_in_schema=False)
def web_app(path: str):
    """The built web app, so the site, the answer links and the webhooks share one address. Defined last: every
    /api route above wins. Unknown paths get index.html and the app's router takes over."""
    if path.startswith("api/") or not DIST.is_dir():
        raise HTTPException(404)
    f = (DIST / path).resolve()
    return FileResponse(f if f.is_file() and f.is_relative_to(DIST) else DIST / "index.html")
