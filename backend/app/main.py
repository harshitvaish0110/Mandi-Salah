"""HTTP API. One endpoint does the whole job: the farmer's words in, advice out, and every answer logged.

Run: uvicorn app.main:app --reload   (from backend/)
"""
import hmac
import json
import logging
import os
import uuid
from contextlib import asynccontextmanager
from datetime import date, timedelta
from typing import Literal

import anyio
from fastapi import BackgroundTasks, FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, PlainTextResponse, Response
from pydantic import BaseModel, ValidationError

from . import dashboard, db, ivr, sms, telegram, whatsapp
from .collectors.http import make_client
from .config import BACKEND, settings
from .engine import lookup, rules
from .engine.decide import decide, outlook_at, today_ist
from .language import compose, llm, parse, stt
from .language.slots import Slots



@asynccontextmanager
async def lifespan(_app):
    # At most 4 requests compute at once; the rest wait their turn. Each one in flight holds 20-50 MB of pandas
    # frames, and Render's free plan has 512 MB and a tenth of a CPU, so 40 parallel threads (the default) only risk
    # a restart. Measured in Docker at 512 MB: see CLAUDE.md. async routes (health, the webhook's 200) skip the queue.
    anyio.to_thread.current_default_thread_limiter().total_tokens = 4
    # on Render only, so a laptop run never steals the bot's webhook
    if settings.telegram_bot_token and os.environ.get("RENDER_EXTERNAL_URL"):
        await anyio.to_thread.run_sync(telegram.set_webhook, os.environ["RENDER_EXTERNAL_URL"])
    yield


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


def advise(con, slots: Slots, origin: dict | None, *, channel: str, query: str | None, lang: str | None = None):
    """Decide, word the answer, log it. Shared by the web app and WhatsApp."""
    with make_client(20) as client:
        facts = decide(con, slots, today=today_ist(), origin=origin, client=client)
    answer = compose.render(facts, lang or slots.language, rephrase=parse.claude_rephrase if llm.client() else None)
    record = json.loads(json.dumps({"facts": facts, "answer": answer}, default=str, ensure_ascii=False))
    advice_id = uuid.uuid4().hex[:12]
    con.execute("INSERT INTO advice_log VALUES (?, ?, ?, ?, ?, ?, ?)",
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
    heard = None
    try:
        if m.get("type") == "audio":            # a voice note: what Whisper hears is answered as if it were typed
            fetch = telegram.fetch_voice if channel == "telegram" else whatsapp.fetch_media
            if (audio := fetch(m["audio"]["id"])) and (heard := stt.transcribe(audio)):
                m = {**m, "type": "text", "text": {"body": heard}, "heard": heard}
        logged_as = f"{channel}_voice" if heard else channel
        body = whatsapp.reply(con, m, lambda s, o, q: advise(con, s, o, channel=logged_as, query=q),
                              sms=channel == "sms")
    except Exception as e:
        log.exception("%s reply failed", channel)
        whatsapp.note(f"reply failed: {type(e).__name__}", True, channel)
        body = compose.templates()["hi"]["wa_error"]
    {"sms": sms.send_sms, "telegram": telegram.send_text}.get(channel, whatsapp.send_text)(m["from"], body)


@app.get("/api/answer/{advice_id}")
def get_answer(advice_id: str, lang: str | None = None):
    """lang re-renders the saved answer in another language from the same facts (the dialect switch)."""
    row = db.connect().execute("SELECT * FROM advice_log WHERE id = ?", (advice_id,)).fetchone()
    if not row:
        raise HTTPException(404, "no such answer")
    rec = json.loads(row["recommendation_json"])
    facts = dict(rec["facts"])
    if facts.get("price_date"):
        facts["price_date"] = date.fromisoformat(facts["price_date"])
    if lang and lang in compose.LANGS and lang != rec["answer"]["lang"]:
        rec["answer"] = compose.render(facts, lang)
    elif "voice_text" not in rec["answer"]:              # logged before answers carried a spoken version
        rec["answer"]["voice_text"] = compose.render(facts, rec["answer"]["lang"])["voice_text"]
    return {"id": row["id"], "ts": row["ts"], "channel": row["channel"], "query": row["farmer_query"],
            "slots": json.loads(row["slots_json"]), **rec, "names_hi": names_hi(rec["facts"])}


def names_hi(facts: dict) -> dict[str, str]:
    """Devanagari names for every mandi on the page, for the Hindi interface."""
    markets = {o["market"] for o in facts.get("options") or []} | {facts.get("best_mandi"), facts.get("compare_mandi")}
    return {m: compose.mandi_name(m, "hi") for m in markets if m}


@app.get("/api/mandi/{market}")
def mandi_view(market: str, crop: Literal["paddy", "wheat", "mustard", "potato", "onion"] = "paddy",
               qty: float = Query(40, gt=0, le=5000)):
    """One mandi, opened from the officials' map: its prices this fortnight, this week's flags, and the plan for a
    farmer's load sold here (take-home, outlook) against what nearby mandis would pay after transport."""
    con = db.connect()
    m = con.execute("SELECT name, district, lat, lon FROM mandis WHERE name = ?", (market,)).fetchone()
    if not m or m["lat"] is None:
        raise HTTPException(404, "no such mandi")
    today = today_ist()
    names = [n for k, ns in lookup.COMMODITY_NAMES.items() if k.split(":")[0] == crop for n in ns]
    prices = [dict(r) for r in con.execute(
        f"SELECT date, variety, grade, min_price, max_price, modal_price FROM prices WHERE market = ? AND commodity IN "
        f"({','.join('?' * len(names))}) AND date >= ? AND modal_price > 0 ORDER BY date DESC, variety, grade",
        [market, *names, (today - timedelta(days=13)).isoformat()])]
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
    return report


@app.get("/api/dashboard")
def dashboard_view(days: int = 7, crop: Literal["paddy", "wheat", "mustard", "potato", "onion"] = "paddy"):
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
