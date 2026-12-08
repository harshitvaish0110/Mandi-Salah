"""A farmer's complaint, routed to the office that handles it.

The LLM only picks the kind of problem and where it happened (a purchase centre or a mandi), from fixed lists;
keyword rules stand in when it is down. The district comes from the parser's dictionary of UP's 75 districts. The
reply is built by code from data/complaints.yaml: real offices and numbers, each with its source. Nothing is forwarded.
Officials get a count (problem, place kind, district, day) in the lasting database; never the farmer's words.
"""
import logging
from datetime import date, timedelta
from functools import cache
from pathlib import Path

import psycopg
import yaml

from . import brief, crops, pg
from .engine import rules
from .language import llm, rules_parser
from .language.rules_parser import _has

FILE = Path(__file__).resolve().parent.parent / "data" / "complaints.yaml"
PLACES = ("centre", "mandi", "unknown")
log = logging.getLogger(__name__)


@cache
def data() -> dict:
    return yaml.safe_load(FILE.read_text(encoding="utf-8"))


SYSTEM = """A farmer in Uttar Pradesh describes a problem with selling a crop, in Hindi, a dialect, Hinglish or \
English. Pick the problem:
- late_payment: money for a sale not paid, or paid late
- short_weighing: the crop was weighed short, or the scale was wrong
- quality_cut: the crop was rejected, sent back or paid less because of moisture (nami) or quality
- token_issue: a problem with registration, the token, the Farmer ID or the thumbprint (e-POP) check
- centre_closed: a government purchase centre was closed, refused to buy, or sent the farmer back (for no quality or \
registration reason)
- mandi_fee: an extra fee, deduction, commission or bribe was taken
- other: any other problem
and where it happened: centre (a government purchase centre, kray kendra, MSP buying), mandi (a mandi, an arhtiya \
or a trader), or unknown."""


def pick_llm(text: str) -> tuple[str, str] | None:
    schema = {"type": "object", "additionalProperties": False, "required": ["problem", "place"],
              "properties": {"problem": {"type": "string", "enum": list(data()["problems"])},
                             "place": {"type": "string", "enum": list(PLACES)}}}
    got = llm.structured(SYSTEM, text, schema)
    if got and got.get("problem") in data()["problems"] and got.get("place") in PLACES:
        return got["problem"], got["place"]
    return None


def pick_rules(text: str) -> tuple[str, str]:
    """The problem whose words the text uses most (other when none), and the place whose words it uses more."""
    low = text.lower()
    hits = {k: sum(_has(low, [w]) for w in p["words"]) for k, p in data()["problems"].items()}
    problem = max(hits, key=hits.get) if max(hits.values()) else "other"
    c, m = (sum(_has(low, [w]) for w in data()["place_words"][k]) for k in ("centre", "mandi"))
    return problem, "centre" if c > m else "mandi" if m > c else "unknown"


def understand(text: str) -> dict:
    got, by = pick_llm(text), llm.model_name()
    if got is None:
        got, by = pick_rules(text), "rules"
    said = rules_parser.parse(text)
    return {"problem": got[0], "place": got[1], "district": said.district, "crop": said.crop, "by": by}


def given(problem: str, place: str, district: str | None) -> dict | None:
    """A complaint picked by code elsewhere (a failed slip check), checked against the same lists; the district is
    read with the parser's dictionary, so only one of UP's 75 districts (or none) is kept."""
    if problem not in data()["problems"] or place not in PLACES:
        return None
    return {"problem": problem, "place": place, "district": rules_parser.parse(district).district if district else None,
            "crop": None, "by": "slip"}


def reply(u: dict, lang: str) -> dict:
    """The routed answer in the page's language (en, else Hindi): the offices in order, and what to keep ready."""
    lang = "en" if lang == "en" else "hi"
    d, p = data(), data()["problems"][u["problem"]]
    district = brief.district_name(u["district"], lang) if u["district"] else ("your district" if lang == "en" else "आपका ज़िला")
    contacts = []
    for cid in p["route"][u["place"]]:
        c = d["contacts"][cid]
        contacts.append({"id": cid, "name": c["name"][lang].replace("{district}", district), "phone": c.get("phone"),
                         "url": c.get("url"), "source": c["source"], "source_url": c.get("source_url", c.get("url")),
                         "date": str(c["date"]), "assumption": c["assumption"],
                         "template": c["name"][lang],   # with {district}: the page fills in a district picked there
                         "hours": (c.get("hours") or {}).get(lang)})
    return {"problem": u["problem"], "label": p["label"][lang], "place": u["place"], "where": d["places"][u["place"]][lang],
            "district": u["district"], "district_label": district if u["district"] else None, "contacts": contacts,
            "keep": p["keep"][lang], "ask": p["ask"][lang], "note": note(u, lang), "by": u["by"], "lang": lang}


def note(u: dict, lang: str) -> dict | None:
    """The rule that settles the argument, from data/rules/msp.yaml with its source: the official moisture limits for a
    quality rejection (the crop's own when the farmer named one), the Farmer ID rule and registration link for a
    registration or token problem."""
    msp = rules.load("msp")
    if u["problem"] == "token_issue":
        c = msp["up_centres"]
        return {"text": c["farmer_id"][lang], "source": c["source"], "source_url": c["source_url"],
                "link": c["register_url"], "link_label": "Register (eproc)" if lang == "en" else "पंजीकरण (eproc)"}
    if u["problem"] != "quality_cut":
        return None
    limits = {k: c["quality"] for k, c in msp["crops"].items() if (c.get("quality") or {}).get("moisture_max_pct")}
    if u.get("crop") in limits:
        q = limits[u["crop"]]
        more = (q.get("more") or {}).get(lang)
        head = (f"The official limit for {crops.name(u['crop'], 'en').lower()}: moisture up to {q['moisture_max_pct']}%" if lang == "en"
                else f"{crops.name(u['crop'], 'hi')} के लिए सरकारी सीमा: नमी {q['moisture_max_pct']}% तक")
        end = "." if lang == "en" else "।"
        return {"text": head + (f"; {more}{end}" if more else end), "source": q["source"], "source_url": q.get("source_url")}
    if not limits:
        return None
    each = ", ".join(f"{crops.name(k, 'en' if lang == 'en' else 'hi')} {q['moisture_max_pct']}%" for k, q in limits.items())
    return {"text": (f"Official moisture limits: {each}." if lang == "en" else f"नमी की सरकारी सीमा: {each}।"),
            "source": "; ".join(dict.fromkeys(q["source"] for q in limits.values())),
            "source_url": next(iter(limits.values())).get("source_url")}


def text(r: dict) -> str:
    """The reply as one chat message (WhatsApp, Telegram, SMS)."""
    en = r["lang"] == "en"
    head = " · ".join(x for x in (r["label"], r["where"], r["district_label"]) if x)
    lines = [("Complaint: " if en else "शिकायत: ") + head]
    lines += [f"{i}. {c['name']}" + (f": {c['phone']}" if c["phone"] else "") + (f" ({c['url']})" if c["id"] == "cm" else "")
              for i, c in enumerate(r["contacts"], 1)]
    lines.append(("Keep ready: " if en else "साथ रखें: ") + r["keep"])
    if n := r.get("note"):
        lines.append(n["text"] + (f" {n['link']}" if n.get("link") else ""))
    lines.append("We don't forward complaints; only a count reaches officials." if en
                 else "हम शिकायत आगे नहीं भेजते; अधिकारियों तक सिर्फ़ गिनती पहुँचती है।")
    return "\n".join(lines)


def record(u: dict, channel: str, today: date) -> bool:
    """The count officials see, if the lasting database is set up; never the farmer's words. Tried twice: the first
    connection after Neon's idle sleep can time out."""
    if not pg.enabled():
        return False
    for attempt in (1, 2):
        try:
            with pg.connect() as con:
                con.execute("INSERT INTO complaints (day, problem, place, district, channel) VALUES (%s, %s, %s, %s, %s)",
                            (today, u["problem"], u["place"], u["district"], channel))
            return True
        except psycopg.Error as e:
            log.warning("complaint count not saved (try %d): %s", attempt, type(e).__name__)
    return False


def answer(text_: str, lang: str, channel: str, today: date) -> dict:
    u = understand(text_)
    return {**reply(u, lang), "counted": record(u, channel, today)}


def summary(today: date, days: int = 30) -> dict | None:
    """Counts for the dashboard: by problem and by district over the last `days` days (None without the database)."""
    if not pg.enabled():
        return None
    since = today - timedelta(days=days - 1)
    with pg.connect() as con:
        by_problem = con.execute("SELECT problem, count(*) FROM complaints WHERE day >= %s GROUP BY 1 ORDER BY 2 DESC",
                                 (since,)).fetchall()
        by_district = con.execute("SELECT coalesce(district, ''), problem, count(*) FROM complaints WHERE day >= %s "
                                  "GROUP BY 1, 2 ORDER BY 3 DESC, 1 LIMIT 50", (since,)).fetchall()
    return {"since": since.isoformat(), "today": today.isoformat(), "total": sum(n for _, n in by_problem),
            "labels": {k: p["label"] for k, p in data()["problems"].items()},
            "by_problem": [{"problem": k, "n": n} for k, n in by_problem],
            "by_district": [{"district": d or None, "hi": brief.district_name(d, "hi") if d else None, "problem": k, "n": n}
                            for d, k, n in by_district]}
