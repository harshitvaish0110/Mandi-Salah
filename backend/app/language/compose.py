"""Turns the engine's facts into a reply in Hindi, Awadhi, Bhojpuri or English.

Templates hold {placeholders}; code fills every number. Claude may rephrase a template for natural wording, but the
rephrase is accepted only if it keeps exactly the same placeholders and contains no digits, so the model can't
introduce or alter a number.
"""
import re
from collections import Counter
from datetime import date
from functools import lru_cache

import yaml

from .. import crops
from ..config import BACKEND
from .numbers import format_inr, hindi_words

LANGS = ("hi", "awadhi", "bhojpuri", "en")
MONEY = {"gain_per_qtl", "gain_total", "p10", "p90", "hold_cost", "msp", "msp_gap", "allowance", "mandi_price",
         "centre_gain_per_qtl", "centre_gain_total", "mandi_over", "take_home", "rise", "min_rise"}
COUNTS = {"hold_days", "hold_wins", "out_of", "window_days", "moisture_max", "pay_hours", "centre_km", "alert_days"}
PHONE = {"helpline"}                 # read out digit by digit
WEB = {"portal"}                     # a site's name; spoken from names.portals_voice
NO_ANSWER = ("no_price", "no_location", "msp_only")   # actions with no mandi to recommend
_PH = re.compile(r"\{(\w+)\}")
_DIGIT = re.compile(r"[0-9०-९]")
AND = {"hi": "और", "awadhi": "अउर", "bhojpuri": "आ", "en": "and"}


@lru_cache
def templates() -> dict:
    return yaml.safe_load((BACKEND / "data" / "language" / "templates.yaml").read_text(encoding="utf-8"))


def _script(lang: str) -> str:
    return "en" if lang == "en" else "hi"


@lru_cache
def ai_names() -> dict[str, str]:
    """Hindi mandi names drafted by an LLM once, offline (app/name_mandis.py), some corrected by hand; never live."""
    path = BACKEND / "data" / "language" / "mandi_names_ai.yaml"
    return (yaml.safe_load(path.read_text(encoding="utf-8")) or {}).get("names", {}) if path.exists() else {}


def mandi_name(name: str, lang: str) -> str:
    if lang != "en":
        local = templates()["names"]["mandis"].get(name) or ai_names().get(name)   # the team's names first
        if local:
            return local
    return re.sub(r"\s*APMC$", "", name).strip()


def date_text(d: date, lang: str, voice: bool = False) -> str:
    if lang == "en":
        return f"{d.day} {d.strftime('%b')} {d.year}"
    month = templates()["names"]["months_hi"][d.month - 1]
    if voice:
        return f"{hindi_words(d.day)} {month} {hindi_words(d.year)}"
    return f"{d.day} {month} {d.year}"


def format_value(key: str, value, lang: str, voice: bool) -> str:
    if key in MONEY:
        if voice:
            return f"{hindi_words(value)} रुपये" if lang != "en" else f"{format_inr(value)} rupees"
        return f"₹{format_inr(value)}"
    if key in COUNTS:
        return hindi_words(value) if (voice and lang != "en") else str(int(value))
    if key in PHONE:
        if not voice:
            return str(value)
        digits = [d for d in str(value) if d.isdigit()]
        return " ".join(hindi_words(int(d)) for d in digits) if lang != "en" else " ".join(digits)
    if key in WEB:
        return templates()["names"]["portals_voice"].get(value, value) if voice and lang != "en" else str(value)
    if isinstance(value, date):
        return date_text(value, lang, voice)
    if voice and lang != "en":         # a variety name like "पूसा 1121", read out as words
        return re.sub(r"\d+", lambda m: hindi_words(int(m.group())), str(value))
    return str(value)


def fill(template: str, values: dict, lang: str, voice: bool = False) -> str:
    def sub(m):
        key = m.group(1)
        if key not in values:
            raise KeyError(f"template needs {{{key}}}")
        return format_value(key, values[key], lang, voice)
    return _PH.sub(sub, template)


def rephrase_is_safe(original: str, candidate: str) -> bool:
    """Same placeholders, same counts, and no digits of its own."""
    return Counter(_PH.findall(original)) == Counter(_PH.findall(candidate)) and not _DIGIT.search(
        _PH.sub("", candidate))


def _best_arrivals(facts: dict) -> dict:
    return next((o.get("arrivals") or {} for o in facts.get("options") or []
                 if o["market"] == facts.get("best_mandi")), {})


def plan_parts(facts: dict) -> list[str]:
    """Which template keys make up this answer, in reading order."""
    no_answer = facts["action"] in NO_ANSWER
    parts = [] if facts["action"] == "msp_only" else [facts["action"] if no_answer else f"action_{facts['action']}"]
    if facts.get("hold_ruled_out"):                    # waiting would have paid, past the farmer's deadline: say so
        parts.append({0: "deadline_today", 1: "deadline_tomorrow"}.get(facts.get("sell_within_days"), "deadline_week"))
    if not no_answer:
        weather = facts.get("hold_weather")
        if weather:
            effect = weather["effect"]
            if effect == "conditional" and facts["action"] in ("hold", "store"):
                parts[0] = f"action_conditional_{facts['action']}"
            elif effect in ("sell", "protected"):
                parts.append(f"weather_{effect}")
            elif weather["status"] in ("clear", "unavailable"):
                parts.append(f"weather_{weather['status']}")
        if facts["action"] in ("move", "sell_here") and _best_arrivals(facts).get("above_typical"):
            parts.append("large_load")
        found = facts.get("variety_found")
        if found is not None:
            parts.append("variety_used" if found else "variety_missing")
        elif facts.get("nearby_varieties"):
            parts.append("variety_hint")
        if facts.get("p10") is None:
            parts.append("outlook_unavailable")
        else:
            parts.append("outlook_history" if weather else "outlook")
    parts += msp_parts(facts)
    if not no_answer:
        parts.append("source")
        if facts.get("assumed"):
            parts.append("assumed_note_own" if facts.get("transport_x") else "assumed_note")
    return parts


def msp_parts(facts: dict) -> list[str]:
    """The MSP sentences: the crop's MSP, whether and how the government buys it here and now, and (while its purchase
    centres are open) whether a centre beats the mandi after transport."""
    msp = facts.get("msp") or {}
    if not msp.get("known"):
        return []
    if not msp.get("has_msp"):
        return ["msp_none"] + [f"scheme_{s}" for s in msp.get("schemes") or []]
    status, centre = msp.get("status"), facts.get("msp_centre")
    if msp.get("buying") == "centres":
        how = ((["msp_centre_near"] if facts.get("centre_near") else [])
               + (["msp_quality"] if (msp.get("quality") or {}).get("moisture_max_pct") else [])
               + (["msp_allowance"] if msp.get("allowance_rs_per_qtl") else []) + ["msp_centre_how"])
        if facts["action"] == "sell_msp":
            return how                                    # the lead sentence already gave the MSP and the gain
        if status == "open":
            if centre is None:                            # no mandi to compare (an MSP question, no price near)
                return ["msp_open"] + how
            return ["msp_centre_close"] + how if centre["gain_per_qtl"] > 0 else ["msp_mandi_better"]
        if status == "upcoming":
            return ["msp_upcoming"]
        if status == "over":
            return ["msp_closed"]
        if status == "not_here":
            return ["msp_not_here"]
        if status == "by_district":                       # no place given: ask for it, and say how to sell there
            return ["msp_by_district", "msp_centre_how"]
        return ["msp_next_season"] if msp.get("usual") else ["msp_no_dates"]
    if msp.get("buying") == "none":
        return ["msp_not_bought"]
    parts = ["msp_cci"] if msp.get("buying") == "cci" else ["msp_pss"]
    if facts.get("msp_gap"):
        parts.append("msp_below")
    if msp.get("usual") and msp.get("buying") == "pss":
        parts.append("msp_pss_season")                    # when UP bought it last season; this season's dates aren't out
    if msp.get("pulses_full"):
        parts.append("msp_pulses_full")
    return parts


def values_for(facts: dict, lang: str) -> dict:
    t = templates()["names"]
    msp = facts.get("msp") or {}
    vals = {k: facts[k] for k in MONEY | COUNTS if facts.get(k) is not None}
    if weather := facts.get("hold_weather"):
        vals["weather_source"] = weather["source"]
        for source, field in (("risk_date", "risk_date"), ("to_date", "weather_end")):
            if weather.get(source):
                vals[field] = date.fromisoformat(weather[source])
    crop = facts["crop"]
    vals.update({"crop": crops.name(crop, lang), "out_of": 10})
    vals["arrival_product"] = _best_arrivals(facts).get("reported_product", {}).get(_script(lang), vals["crop"])
    if facts.get("variety") in crops.varieties(crop):
        vals["variety"] = crops.variety_name(crop, facts["variety"], lang)
    if facts.get("compared_variety"):
        vals["compared"] = facts["compared_variety"][_script(lang)]
    if nearby := [crops.variety_name(crop, v, lang) for v in facts.get("nearby_varieties") or []]:
        vals["examples"] = nearby[0] if len(nearby) == 1 else f"{', '.join(nearby[:-1])} {AND[lang]} {nearby[-1]}"
    if facts.get("best_mandi"):
        vals.update({
            "best_mandi": mandi_name(facts["best_mandi"], lang),
            "compare_mandi": mandi_name(facts.get("compare_mandi") or facts["best_mandi"], lang),
            "source": t["sources"][facts["source"]][_script(lang)],
            "price_date": facts["price_date"],
        })
    if msp.get("has_msp"):
        vals["msp"] = msp["msp_rs_per_qtl"]
        if w := msp.get("window"):
            vals["window_start"], vals["window_end"] = date.fromisoformat(w["start"]), date.fromisoformat(w["end"])
        if usual := msp.get("usual"):
            vals["usual"] = usual.get(lang) or usual["hi" if lang != "en" else "en"]
        if centres := msp.get("centres"):
            vals.update(portal=centres["portal"], helpline=centres["helpline"], pay_hours=centres["payment_hours"])
            if needs := (centres.get("needs") or {}).get("en" if lang == "en" else "hi"):
                vals["needs"] = needs              # the documents for registration, as msp.yaml words them
        if (msp.get("quality") or {}).get("moisture_max_pct"):
            vals["moisture_max"] = msp["quality"]["moisture_max_pct"]
        if msp.get("allowance_rs_per_qtl"):
            vals["allowance"] = msp["allowance_rs_per_qtl"]
        if pss := msp.get("pss"):
            vals["portal"] = pss["portal"]
    if c := facts.get("msp_centre"):
        vals.update(centre_gain_per_qtl=max(c["gain_per_qtl"], 0), centre_gain_total=max(c["gain_total"], 0),
                    mandi_price=c["mandi_price"], mandi_over=max(-c["gain_per_qtl"], 0))
    if spot := facts.get("centre_near"):                 # the state's list names centres in Hindi only
        vals.update(centre_name=spot["name"], centre_place=spot["place"] or spot["block"], centre_km=spot["km"])
    return vals


def render(facts: dict, lang: str, voice: bool = False, rephrase=None, dialect_fallback: bool = False) -> dict:
    """rephrase: optional callable(template_text, lang) -> str, e.g. Claude. Unsafe rephrases are discarded."""
    lang = lang if lang in LANGS else "hi"
    tset = templates()[lang]
    keys = plan_parts(facts)
    raw = " ".join(tset[k] for k in keys)
    used_llm = False
    if rephrase and not facts.get("hold_weather") and "large_load" not in keys:
        candidate = rephrase(raw, lang)
        if candidate and rephrase_is_safe(raw, candidate):
            raw, used_llm = candidate, True
    vals = values_for(facts, lang)
    prefix = templates()["hi"]["dialect_fallback"] + " " if dialect_fallback and lang == "hi" else ""
    text = prefix + fill(raw, vals, lang, voice)
    # each template part on its own, always in the checked template wording (a rephrase merges the parts): the page
    # leads with the action sentence, and SMS drops parts to stay short
    part_texts = [fill(tset[k], vals, lang, voice) for k in keys]
    # the same answer with numbers and dates as words, for text-to-speech (web "listen" button, IVR)
    voice_text = prefix + fill(raw, vals, lang, True)
    return {"lang": lang, "text": text, "parts": keys, "part_texts": part_texts, "rephrased_by_llm": used_llm,
            "wording_reviewed": bool(tset.get("reviewed") and not facts.get("hold_weather") and "large_load" not in keys),
            "voice_text": voice_text, "dialect_fallback": bool(prefix)}
