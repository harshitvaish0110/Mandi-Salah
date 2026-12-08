"""What farmers are asking: a count of every question answered (day, crop, district, kind, channel, language), kept in
the lasting database for the officials' dashboard; never the words, never who asked. One line sums up the last 7 days:
fixed sentences filled by code, reworded by the LLM only when the rewording keeps every figure on its own fact."""
import logging
import threading
from collections import Counter
from datetime import date, timedelta

import psycopg

from . import brief, crops, pg
from .language import compose, llm, meaning

MIN_LEAD = 3            # "most were about paddy (1)" says nothing: name a leader only from a few questions up
SKIP = {"rebuilt", "alert"}   # a reopened answer link or an alert's evening check, worked out again, is not a new question
log = logging.getLogger(__name__)
_cache: dict = {}

T = {
    "en": {"none": "No questions were answered in the last {days} days.",
           "week": "In the last {days} days farmers asked {n} questions, against {prev} in the {days} days before.",
           "week_one": "In the last {days} days farmers asked {n} question, against {prev} in the {days} days before.",
           "top_crop": "Most were about {crop} ({crop_n}).",
           "top_district": "Most came from {district} ({district_n})."},
    "hi": {"none": "पिछले {days} दिनों में कोई सवाल नहीं आया।",
           "week": "पिछले {days} दिनों में किसानों ने {n} सवाल पूछे, उससे पहले के {days} दिनों में {prev}।",
           "week_one": "पिछले {days} दिनों में किसानों ने {n} सवाल पूछा, उससे पहले के {days} दिनों में {prev}।",
           "top_crop": "सबसे ज़्यादा सवाल {crop} पर थे ({crop_n})।",
           "top_district": "सबसे ज़्यादा सवाल {district} से आए ({district_n})।"},
}


def count(slots, facts: dict, channel: str, today: date) -> None:
    """Count one answered question, in the background: an answer (or a call's 5-second step) never waits on the
    database. The district is the farmer's own, else that of the nearest mandi in the answer."""
    if not pg.enabled() or channel in SKIP:
        return
    opts = facts.get("options") or []
    district = slots.district or (min(opts, key=lambda o: o["road_km"])["district"] if opts else None)
    row = (today, facts.get("crop") or slots.crop, district, "msp" if slots.intent == "msp" else "advice", channel,
           slots.language)
    threading.Thread(target=_save, args=(row,), daemon=True).start()


def _save(row: tuple) -> None:
    for attempt in (1, 2):      # the first connection after Neon's idle sleep can time out
        try:
            with pg.connect() as con:
                con.execute("INSERT INTO questions (day, crop, district, kind, channel, lang) "
                            "VALUES (%s, %s, %s, %s, %s, %s)", row)
            return
        except psycopg.Error as e:
            log.warning("question count not saved (try %d): %s", attempt, type(e).__name__)


def family(channel: str) -> str:
    """web, whatsapp, telegram, sms or ivr: voice notes and follow-ups count with their channel."""
    head = channel.split("_")[0]
    return "web" if head in ("web", "my") else head


def rows(today: date, weeks: int) -> list[tuple]:
    since = today - timedelta(days=7 * weeks - 1)
    with pg.connect() as con:
        return con.execute("SELECT day, crop, district, kind, channel, lang, count(*) FROM questions WHERE day >= %s "
                           "GROUP BY 1, 2, 3, 4, 5, 6", (since,)).fetchall()


def build(got: list[tuple], today: date, weeks: int) -> dict:
    """Weekly totals (week 0 = the last 7 days) and the last 7 days by crop, district, channel and language."""
    weekly = [0] * weeks
    crop, district, channel, lang, kind = Counter(), Counter(), Counter(), Counter(), Counter()
    for day, c, d, k, ch, lg, n in got:
        w = (today - day).days // 7
        if 0 <= w < weeks:
            weekly[w] += n
        if w == 0:
            crop[c] += n
            district[d] += n
            channel[family(ch)] += n
            lang[lg] += n
            kind[k] += n
    top = lambda cnt: [{"key": k, "n": n} for k, n in cnt.most_common(8)]
    return {"today": today.isoformat(), "weeks": weeks,
            "weekly": [{"start": (today - timedelta(days=7 * w + 6)).isoformat(), "end": (today - timedelta(days=7 * w)).isoformat(),
                        "n": weekly[w]} for w in range(weeks)],
            "crops": [{**x, "en": crops.name(x["key"], "en"), "hi": crops.name(x["key"], "hi")} if x["key"] else x for x in top(crop)],
            "districts": [{**x, "hi": brief.district_name(x["key"], "hi") if x["key"] else None} for x in top(district)],
            "channels": top(channel), "langs": top(lang), "kinds": top(kind)}


def line(s: dict, lang: str, rephrase=None, check=meaning.kept) -> dict:
    """{text, by}: the fixed sentences for the last 7 days, reworded only if the rewording passes both checks."""
    t, w = T[lang], s["weekly"]
    vals = {"days": "7", "n": str(w[0]["n"]), "prev": str(w[1]["n"] if len(w) > 1 else 0)}
    keys = ["none"] if not w[0]["n"] else ["week_one"] if w[0]["n"] == 1 else ["week"]
    # "most" only for a clear leader: with a tie (or nothing known) the sentence is left out
    leader = lambda xs: (xs := [x for x in xs if x["key"]]) and (len(xs) == 1 or xs[0]["n"] > xs[1]["n"]) and xs[0]
    if w[0]["n"] >= MIN_LEAD and (c := leader(s["crops"])):
        keys.append("top_crop")
        vals.update(crop=c[lang].lower() if lang == "en" else c[lang], crop_n=str(c["n"]))
    if w[0]["n"] >= MIN_LEAD and (d := leader(s["districts"])):
        keys.append("top_district")
        vals.update(district=d["key"] if lang == "en" else d["hi"], district_n=str(d["n"]))
    raw = " ".join(t[k] for k in keys)
    text, by = compose.fill(raw, vals, lang), "rules"
    if rephrase and (cand := rephrase(raw)) and compose.rephrase_is_safe(raw, cand):
        reworded = compose.fill(cand, vals, lang)
        if check(text, reworded):
            text, by = reworded, llm.model_name()
    return {"text": text, "by": by}


def summary(today: date, weeks: int, lang: str) -> dict | None:
    """The dashboard's view (None without the lasting database). The line is reworded once per day, language and
    count, so a busy dashboard costs one LLM call per new question at most."""
    if not pg.enabled():
        return None
    s = build(rows(today, weeks), today, weeks)
    key = (today, lang, s["weekly"][0]["n"], s["weekly"][1]["n"] if weeks > 1 else 0)
    if key not in _cache:
        rephrase = (lambda raw: llm.text(brief.SYSTEM.format(language=brief.LANGS[lang]), raw)) if llm.client() else None
        if len(_cache) > 50:
            _cache.clear()
        _cache[key] = line(s, lang, rephrase)
    return {**s, "line": _cache[key]}
