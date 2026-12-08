"""Price alerts by Telegram and SMS, for a farmer who asks for them.

After an answer the farmer sends ALERT (अलर्ट); STOP ends every alert and deletes what was kept. Each evening the
day's prices arrive with a new snapshot, which redeploys the service; once per price day the farmer's own question
is worked out again by the engine, and a message goes out only when the advice is worth one:
  - it turned from wait or store to sell, or
  - the take-home a quintal rose by alerts.min_rise_rs_per_qtl (costs.yaml) since sign-up or the last alert.
Never on a price flagged as a likely slip, only on a newer price day than the last check, at most once a crop in
cooldown_days. Code decides and writes every number, in the farmer's language; the full answer follows.

Kept in Postgres (pg.py) only while an alert is on: the chat id or phone number, encrypted with a key derived from
the WhatsApp app secret (it lives on Render and the laptop, not in the database), a keyed code of it to find it, and
the question with its place (a pin rounded to ~100 m).

Run by hand:  python -m app.alerts run [--dry-run] [--force]
"""
import base64
import hashlib
import json
import logging
import sys
from datetime import date, timedelta

from cryptography.fernet import Fernet, InvalidToken
from psycopg.rows import dict_row

from . import crops, pg
from .config import settings
from .engine import rules
from .language import compose
from .language.slots import Slots

log = logging.getLogger(__name__)
CHANNELS = ("telegram", "sms")             # WhatsApp needs a template approved by Meta to message first
SELL = ("move", "sell_here", "sell_msp")
WAIT = ("hold", "store")
ON = {"alert", "alerts", "अलर्ट", "एलर्ट"}
OFF = {"stop", "off", "band", "बंद", "बन्द", "unsubscribe"}


def rule() -> dict:
    return rules.load("costs")["alerts"]


def enabled() -> bool:
    return pg.enabled() and bool(settings.wa_app_secret)


def wants(text: str) -> str | None:
    """"on", "off" or None. STOP on its own, or an alert word with an off word ("alert band"), ends alerts; a short
    message with an alert word ("alert", "अलर्ट चालू") starts one. "केंद्र बंद है" is neither."""
    words = set(text.lower().translate({ord(c): " " for c in ",.!?।/'\""}).split())
    if words == {"stop"} or (words & ON and words & OFF):
        return "off"
    if words & ON and len(words) <= 4:
        return "on"
    return None


def _key() -> Fernet:
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(b"mandi-salah-alerts:" + settings.wa_app_secret.encode()).digest()))


def seal(addr: str) -> bytes:
    return _key().encrypt(addr.encode())


def unseal(blob: bytes) -> str | None:
    """None if the app secret changed since: that alert can no longer be sent (the farmer sends ALERT again)."""
    try:
        return _key().decrypt(bytes(blob)).decode()
    except InvalidToken:
        return None


def take_home(facts: dict) -> int | None:
    """Rs a quintal in hand from the sale the advice names today (the centre's for a centre sale), or None."""
    if facts.get("action") in compose.NO_ANSWER:
        return None
    if facts["action"] == "sell_msp" and facts.get("msp_centre"):
        return round(facts["msp_centre"]["net_per_qtl"])
    o = next((o for o in facts.get("options") or [] if o["market"] == facts.get("best_mandi")), None)
    return round(o["net_per_qtl"]) if o else None


def worth(facts: dict, row: dict, today: date, r: dict) -> str | None:
    """"sell_now", "rise" or None: whether this evening's advice on the saved question is worth a message."""
    now = take_home(facts)
    if now is None or facts.get("price_check") or facts["action"] not in SELL:
        return None
    if str(facts["price_date"]) <= str(row["seen_date"]):
        return None                                     # no newer price than at the last check
    if row["last_sent"] and today - row["last_sent"] < timedelta(days=r["cooldown_days"]):
        return None
    if row["seen_action"] in WAIT:
        return "sell_now"
    return "rise" if now - row["base_rs"] >= r["min_rise_rs_per_qtl"] else None


def _values(facts: dict, lang: str, base_rs: float = 0, head: bool = False) -> dict:
    name = crops.name(facts["crop"], lang)
    now = take_home(facts) or 0
    return {"crop": name[:1].upper() + name[1:] if head and lang == "en" else name, "take_home": now,
            "rise": max(now - round(base_rs), 0), "price_date": date.fromisoformat(str(facts["price_date"])),
            "min_rise": rule()["min_rise_rs_per_qtl"], "alert_days": rule()["lasts_days"]}


def headline(kind: str, facts: dict, base_rs: float, lang: str) -> tuple[str, str]:
    """The alert's first sentence, as text and for the voice."""
    t, vals = compose.templates()[lang]["alert_sell_now" if kind == "sell_now" else "alert_rise"], _values(facts, lang, base_rs, True)
    return compose.fill(t, vals, lang), compose.fill(t, vals, lang, voice=True)


def offered(channel: str, facts: dict) -> bool:
    """Whether an answer ends with "send ALERT for a message when the price rises"."""
    return enabled() and channel in CHANNELS and take_home(facts) is not None


def _question(slots: Slots, origin: dict | None) -> dict:
    pin = origin and {**origin, "lat": round(origin["lat"], 3), "lon": round(origin["lon"], 3)}
    return {"slots": slots.model_copy(update={"also": []}).model_dump(), "origin": pin}


def subscribe(channel: str, addr: str, slots: Slots, origin: dict | None, facts: dict, today: date) -> str:
    """Save the alert (a new crop beyond max_crops replaces the oldest) and say what it will watch for."""
    from .whatsapp import _who
    lang, r = slots.language, rule()
    now = take_home(facts)
    if now is None:
        return compose.templates()[lang]["alert_need_question"]
    with pg.connect() as con:
        con.execute("""INSERT INTO alerts (who, channel, addr, crop, question, lang, base_rs, seen_action, seen_date, expires)
                       VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                       ON CONFLICT (who, crop) DO UPDATE SET channel = EXCLUDED.channel, addr = EXCLUDED.addr,
                         question = EXCLUDED.question, lang = EXCLUDED.lang, base_rs = EXCLUDED.base_rs,
                         seen_action = EXCLUDED.seen_action, seen_date = EXCLUDED.seen_date, created = now(),
                         expires = EXCLUDED.expires, last_sent = NULL""",
                    (_who(addr), channel, seal(addr), facts["crop"], json.dumps(_question(slots, origin), default=str),
                     lang, now, facts["action"], date.fromisoformat(str(facts["price_date"])),
                     today + timedelta(days=r["lasts_days"])))
        con.execute("DELETE FROM alerts WHERE who = %s AND id NOT IN (SELECT id FROM alerts WHERE who = %s "
                    "ORDER BY created DESC LIMIT %s)", (_who(addr), _who(addr), r["max_crops"]))
    return compose.fill(compose.templates()[lang]["alert_on"], _values(facts, lang), lang)


def stop(addr: str) -> int:
    from .whatsapp import _who
    with pg.connect() as con:
        return con.execute("DELETE FROM alerts WHERE who = %s", (_who(addr),)).rowcount


def check(rows: list[dict], advise, send, today: date, r: dict, dry: bool = False) -> tuple[list[tuple], dict]:
    """Each saved question worked out again: advise(slots, origin) -> (advice_id, record), as the chat's. Sends
    what is worth it: send(channel, addr, body, (voice_text, lang)). Returns the updates to save, and counts."""
    from .whatsapp import answer_text
    updates, stats, sms_left = [], {"checked": 0, "sent": 0, "would_send": [], "failed": 0}, r["max_sms_per_run"]
    for row in rows:
        try:
            q = row["question"]
            advice_id, record = advise(Slots(**q["slots"]), q.get("origin"))
            facts, lang = record["facts"], row["lang"]
            stats["checked"] += 1
            kind = worth(facts, row, today, r)
            if kind and row["channel"] == "sms" and sms_left <= 0:
                log.warning("alert held back: the day's SMS allowance is used up")
                kind = None
            change = {}
            if take_home(facts) is not None and not facts.get("price_check"):
                change = {"seen_action": facts["action"], "seen_date": date.fromisoformat(str(facts["price_date"]))}
            if kind:
                stats["would_send"].append({"crop": row["crop"], "channel": row["channel"], "kind": kind,
                                            "take_home": take_home(facts), "base_rs": row["base_rs"]})
            if kind and not dry and (addr := unseal(row["addr"])):
                head, head_voice = headline(kind, facts, row["base_rs"], lang)
                sms = row["channel"] == "sms"
                body = f"{head}\n\n{answer_text(advice_id, record, sms)}\n\n{compose.templates()[lang]['alert_stop']}"
                send(row["channel"], addr, body, (f"{head_voice} {record['answer']['voice_text']}", lang))
                stats["sent"] += 1
                sms_left -= sms
                change.update(base_rs=take_home(facts), last_sent=today)
            if change:
                updates.append((row["id"], change))
        except Exception as e:                          # one bad question never stops the others
            log.exception("alert check failed for one question")
            stats["failed"] += 1
            stats.setdefault("errors", []).append(type(e).__name__)
    return updates, stats


def run(advise, send, today: date, price_date: date, *, force: bool = False, dry: bool = False) -> dict:
    """Once per price day (force: again). Expired alerts are deleted first."""
    with pg.connect() as con:
        if not (dry or force) and not con.execute(
                "INSERT INTO alert_runs (price_date) VALUES (%s) ON CONFLICT DO NOTHING RETURNING price_date",
                (price_date,)).fetchone():
            return {"skipped": f"already ran for the prices of {price_date}"}
        if not dry:
            con.execute("DELETE FROM alerts WHERE expires < %s", (today,))
        rows = con.cursor(row_factory=dict_row).execute(
            "SELECT id, channel, addr, crop, question, lang, base_rs, seen_action, seen_date, last_sent FROM alerts "
            "WHERE expires >= %s ORDER BY id", (today,)).fetchall()
    updates, stats = check(rows, advise, send, today, rule(), dry)
    if not dry:
        with pg.connect() as con:
            for row_id, change in updates:
                con.execute(f"UPDATE alerts SET {', '.join(f'{k} = %s' for k in change)} WHERE id = %s",
                            (*change.values(), row_id))
            con.execute("UPDATE alert_runs SET checked = %s, sent = %s WHERE price_date = %s",
                        (stats["checked"], stats["sent"], price_date))
    return stats


if __name__ == "__main__":
    if sys.argv[1:2] != ["run"]:
        raise SystemExit(__doc__)
    from . import main
    print(main.alert_check(wait=0, force="--force" in sys.argv, dry="--dry-run" in sys.argv))
