"""Follow-up questions on an answer already given. Two kinds:

1. A change of one thing ("50 quintal ho to?", "gehun ka?", "Lucknow mein?"): the parser reads the new slots, and the
   engine decides again (main.ask_followup, whatsapp._reply). The LLM never computes the new answer.
2. A question about the answer ("kaun se kagaz?", "nami kitni?", "kab tak kharid?"): the LLM only PICKS one topic from
   a fixed list (keyword rules when it can't), and the reply is the answer's own reviewed template parts for that
   topic, filled by code from the same facts. It never writes a reply. Nothing fits: the reply says so and gives the
   toll-free helpline.
"""
from ..engine import places, rules
from . import compose, llm
from .rules_parser import _TOKEN, _plain
from .slots import Slots

CHANGES = ("crop", "variety", "quantity", "village", "district", "vehicle", "storage_exposure")

# what each topic covers, for the LLM; the keys are what the eval scores
TOPICS = {
    "why_this_mandi": "why this mandi or this action was advised, how much more it pays",
    "price_outlook": "where the price may go, whether waiting or storing pays",
    "msp_and_dates": "the MSP rate, whether the government buys this crop, the buying dates",
    "how_to_sell_at_centre": "how to sell at a government purchase centre: Farmer ID, registration, documents, and "
                             "when and how the payment reaches the bank",
    "quality_rules": "moisture limit, dryness and cleaning, the unloading allowance",
    "nearest_centre": "where the nearest government purchase centre is",
    "data_source": "where the prices come from, how recent they are, whether costs are assumed",
    "schemes": "government schemes or support for this crop (price support, PM-AASHA, potato scheme)",
}

# keyword rules, for when the LLM is unavailable: Roman and Devanagari words, and two-word phrases joined by "_"
WORDS = {
    "why_this_mandi": "kyon kyun kyu kahe kaahe why क्यों क्यूँ क्यूं काहे",
    "price_outlook": "badhega badhegi girega giregi rukna ruke rok rokna aage outlook rise fall store "
                     "बढ़ेगा बढ़ेगी बढ़ी गिरेगा गिरेगी गिरी रुकें रुकूं रोकें रोकूं आगे चढ़ी चढ़ेगा",
    "msp_and_dates": "msp kab_tak kharid kharidi sarkari date tarikh last एमएसपी समर्थन कब_तक ख़रीद खरीद ख़रीदी खरीदी "
                     "सरकारी तारीख़ तारीख",
    "how_to_sell_at_centre": "kagaz kagzat dastavez documents document papers panjikaran registration register farmer_id "
                             "bhugtan payment paisa kaise कागज़ कागज कागजात दस्तावेज़ दस्तावेज पंजीकरण रजिस्ट्रेशन "
                             "फ़ार्मर फार्मर आईडी भुगतान पैसा कइसे कैसे",
    "quality_rules": "nami moisture sukha sookha saaf safai quality utrai unloading नमी सूखा सूखल साफ़ साफ सफ़ाई सफाई "
                     "गुणवत्ता उतराई",
    "nearest_centre": "kendra centre center kahan kaha कहाँ कहां केंद्र केन्द्र सेंटर",
    "data_source": "source data kahan_se purana bhada assumed स्रोत आँकड़े आंकड़े कहाँ_से कहां_से पुराना पुरान भाड़ा",
    "schemes": "yojana scheme aasha subsidy madad sahayata योजना स्कीम आशा सब्सिडी मदद सहायता",
}
MSP_STATUS = {"msp_none", "msp_open", "msp_centre_close", "msp_mandi_better", "msp_upcoming", "msp_closed",
              "msp_not_here", "msp_by_district", "msp_next_season", "msp_no_dates", "msp_not_bought", "msp_cci",
              "msp_pss", "msp_below", "msp_pss_season", "msp_pulses_full"}
SCHEMES = {"msp_none", "msp_not_bought", "msp_cci", "msp_pss", "msp_pss_season", "msp_pulses_full"}

SYSTEM = ("A farmer in Uttar Pradesh got advice on selling a crop and now asks a follow-up question, in Hindi, Awadhi, "
          "Bhojpuri or English, in Devanagari or Roman letters. Pick the one topic the question asks about:\n"
          + "\n".join(f"- {k}: {v}" for k, v in TOPICS.items())
          + "\n- none: anything else (weather, loans, other crops' advice, chit-chat), or more than these topics cover."
          "\nPick none rather than guess.")
SCHEMA = {"type": "object", "properties": {"topic": {"type": "string", "enum": [*TOPICS, "none"]}},
          "required": ["topic"], "additionalProperties": False}


def changes(old: Slots, new: Slots, facts: dict | None = None) -> list[str]:
    """The slots the follow-up changes. Repeating the crop or place already asked about is not a change, nor is
    naming a mandi the answer talks about ("बरेली ही काहे?" asks why Bareilly, not for advice from there)."""
    named = {_plain(compose.mandi_name(m, lang).lower()) for m in ((facts or {}).get("best_mandi"),
             (facts or {}).get("compare_mandi")) if m for lang in ("en", "hi")}
    out = []
    for k in CHANGES:
        v, was = getattr(new, k), getattr(old, k)
        if v is None or v == was:
            continue
        if k in ("district", "village") and (was and places.same_district(str(v), str(was))
                                             or _plain(str(v).lower()) in named):
            continue
        out.append(k)
    return out


_WORDS = {k: {_plain(w.replace("_", " ")) for w in v.split()} for k, v in WORDS.items()}


def _hits(text: str, words: set[str]) -> int:
    tokens = _TOKEN.findall(_plain(text.lower()))
    joined = f" {' '.join(tokens)} "
    return sum((2 * (f" {w} " in joined)) if " " in w else (w in tokens) for w in words)   # a phrase outweighs a word


def rules_topic(text: str) -> str:
    """The topic whose words occur most (ties: the earlier topic); none when no word occurs."""
    scores = {k: _hits(text, w) for k, w in _WORDS.items()}
    best = max(scores, key=scores.get)
    return best if scores[best] else "none"


def classify(text: str, crop: str | None = None, *, weather: bool = False) -> tuple[str, str]:
    """(topic, who picked it: 'llm' or 'rules')."""
    if weather and _hits(text, {"weather", "rain", "rainfall", "barish", "baarish", "barkha", "mausam",
                                "बारिश", "बरसात", "बरखा", "वर्षा", "मौसम"}):
        return "hold_weather", "rules"
    data = llm.structured(SYSTEM, f"Crop: {crop or 'unknown'}\nQuestion: {text}", SCHEMA)
    if data and data.get("topic") in (*TOPICS, "none"):
        return data["topic"], "llm"
    return rules_topic(text), "rules"


def parts_for(facts: dict, topic: str) -> list[str]:
    """The template keys that answer the topic for these facts: only parts this answer already carries, or (for the
    how-to-sell facts) parts whose every value the facts hold. Empty: nothing verified fits."""
    plan = compose.plan_parts(facts)
    have = compose.values_for(facts, "en")
    usable = [k for k in ("msp_centre_near", "msp_quality", "msp_allowance", "msp_centre_how", "msp_centre_needs")
              if set(compose._PH.findall(compose.templates()["en"][k])) <= set(have)]
    if topic == "hold_weather":
        return [k for k in plan if k.startswith(("weather_", "action_conditional"))]
    if topic == "why_this_mandi":
        return [k for k in plan if k.startswith(("action_", "weather_")) or k in ("variety_used", "variety_missing")]
    if topic == "price_outlook":
        return [k for k in plan if k.startswith(("outlook", "weather_", "action_conditional"))]
    if topic == "msp_and_dates":
        return [k for k in plan if k in MSP_STATUS] or (["action_sell_msp"] if facts["action"] == "sell_msp" else [])
    if topic == "schemes":
        return [k for k in plan if k in SCHEMES or k.startswith("scheme_")] or parts_for(facts, "msp_and_dates")
    if topic == "how_to_sell_at_centre":
        return [k for k in usable if k in ("msp_centre_how", "msp_centre_needs")]
    if topic == "quality_rules":
        return [k for k in usable if k in ("msp_quality", "msp_allowance")]
    if topic == "nearest_centre":
        return [k for k in usable if k == "msp_centre_near"] or [k for k in usable if k == "msp_centre_how"]
    if topic == "data_source":
        return [k for k in plan if k in ("source", "assumed_note")]
    return []


def reply(facts: dict, topic: str, lang: str) -> dict:
    """The reply in the farmer's language: reviewed template parts filled by code, never LLM text."""
    lang = lang if lang in compose.LANGS else "hi"
    tset, keys = compose.templates()[lang], parts_for(facts, topic)
    vals = compose.values_for(facts, lang)
    if not keys:
        keys, topic = ["followup_unknown"], "none"
        vals["helpline"] = rules.load("msp")["up_centres"]["helpline"]
    return {"topic": topic, "parts": keys, "lang": lang,
            "text": " ".join(compose.fill(tset[k], vals, lang) for k in keys),
            "voice_text": " ".join(compose.fill(tset[k], vals, lang, voice=True) for k in keys)}
