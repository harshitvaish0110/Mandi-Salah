"""Question -> Slots. The LLM first (handles free speech in all three languages), rules as the fallback."""
from pydantic import ValidationError

from .. import crops
from ..engine import places
from . import llm, rules_parser
from .slots import Slots


def _nullable(schema: dict) -> dict:
    return {"anyOf": [schema, {"type": "null"}]}


SLOT_SCHEMA = {
    "type": "object",
    "properties": {
        "language": {"type": "string", "enum": ["hi", "awadhi", "bhojpuri", "en"]},
        "intent": {"type": "string", "enum": ["advice", "price", "msp", "other"]},
        "crop": _nullable({"type": "string", "enum": crops.keys()}),
        "variety": _nullable({"type": "string"}),
        "quantity": _nullable({"type": "number"}),
        "unit": _nullable({"type": "string", "enum": ["qtl", "kg", "tonne", "bag"]}),
        "village": _nullable({"type": "string"}),
        "district": _nullable({"type": "string"}),
        "vehicle": _nullable({"type": "string", "enum": ["tractor_trolley", "pickup", "truck"]}),
        "storage_exposure": _nullable({"type": "string", "enum": ["exposed", "covered"]}),
        "sell_within_days": _nullable({"type": "integer"}),
    },
    "required": ["language", "intent", "crop", "variety", "quantity", "unit", "village", "district", "vehicle",
                 "sell_within_days", "storage_exposure"],
    "additionalProperties": False,
}

def _crop_words(n: int = 2) -> str:
    """'potato (aloo, alu), paddy (dhan, dhaan), ...' from the catalogue, the first romanised words of each crop."""
    return ", ".join(f"{k} ({', '.join([w for w in c['words'] if w.isascii() and w != k][:n])})"
                     for k, c in crops.all_crops().items())


PARSE_SYSTEM = """You read a question from a farmer in Uttar Pradesh, India, and fill in fields. The text may come \
from speech recognition and contain errors. It may be in Hindi, Awadhi, Bhojpuri, Hinglish or English, in Devanagari \
or Roman script.

Fields:
- language: the language the farmer spoke. "awadhi" for Awadhi (e.g. hamre, bechi, ruki, mā, kai, ahai), "bhojpuri" \
for Bhojpuri (e.g. bā, bāte, bānī, hamnī, raua, karīṁ, laage), "hi" for standard Hindi or Hinglish, "en" for English.
- intent: "advice" if they want to know whether to sell, wait, store or move the crop; "price" if they only ask the \
rate; "msp" if they ask about MSP or government purchase; otherwise "other".
- crop: one of these keys, by the words farmers use: {crops}. Basmati paddy is "basmati", not "paddy". null if not said.
- variety: the variety or type of the crop in the farmer's own words, as said (e.g. desi, chipsona, pahari, mota, mahin, pusa 1121, sharbati, kabuli); null if they name none.
- quantity and unit: only what they said. kuntal/quintal -> qtl, kilo -> kg, ton -> tonne, bori/bora/bag -> bag. \
Never convert units and never guess a quantity.
- village and district: place names they mention, district in its usual English spelling (e.g. Barabanki, \
Sitapur, Lucknow). A named village or town goes in village, even if you know its district; fill district only with \
a district they named. null if not said.
- vehicle: tractor/trolley -> tractor_trolley, pickup/tempo/chhota hathi -> pickup, truck -> truck. null if not said.
- sell_within_days: only when they say they must sell by then (aaj hi bechna hai -> 0, kal tak -> 1, is hafte -> 7). \
null when they ask whether to sell or wait (aaj bechu ki ruku?), and null if not said.
- storage_exposure: only an explicit statement about the harvested lot of the primary crop. "exposed" means stored in the open, \
"covered" means kept under cover. Questions, hypothetical storage or no information mean null.

Return only the fields. Do not answer the question.""".replace("{crops}", _crop_words())


def parse_query(text: str) -> Slots:
    rules = rules_parser.parse(text)
    data = llm.structured(PARSE_SYSTEM, text, SLOT_SCHEMA)
    if not data:
        return rules
    try:
        slots = Slots(**data, parser="llm")
    except ValidationError:
        return rules
    # crops that share the feed's commodities (paddy and basmati): the catalogue's longest word decides
    if rules.crop and slots.crop and rules.crop != slots.crop and set(crops.commodities(rules.crop)) & set(
            crops.commodities(slots.crop)):
        slots.crop = rules.crop
    # the dictionary-based matches are reliable; use them to fill gaps
    for field in ("crop", "variety", "quantity", "unit", "district", "vehicle", "storage_exposure"):
        if getattr(slots, field) is None and getattr(rules, field) is not None:
            setattr(slots, field, getattr(rules, field))
    # several crops named: the model's one crop field can't hold them, so the dictionary's reading of which crop has
    # which load decides (rules_parser.several), and each other crop gets its own answer
    if rules.also:
        slots.storage_exposure = None  # a free-text storage statement can refer to a different lot
        slots.crop, slots.variety, slots.quantity, slots.unit = rules.crop, rules.variety, rules.quantity, rules.unit
        slots.also = rules.also
    # a district the model gives but the words never name (gpt-oss-20b heard बलिया as Balrampur, 7 Dec) loses to
    # the district the dictionary found in the words
    if rules.district and slots.district and not places.same_district(slots.district, rules.district)             and not rules_parser.names(text, slots.district):
        slots.district = rules.district
    if slots.crop and slots.variety is None:
        slots.variety = crops.find_variety(slots.crop, text.lower())
    slots = Slots(**slots.model_dump())        # maps the variety to the catalogue for the crop settled on
    # models mix up Awadhi, Bhojpuri and Hindi (gpt-oss on Groq, 4 Dec: one miss each way); a dialect the rules
    # pick out with two or more of its own words outvotes the model
    if rules.language in ("awadhi", "bhojpuri") and rules_parser.dialect_scores(text)[rules.language] >= 2:
        slots.language = rules.language
    # gpt-oss calls plain English "hi" (9 Dec: "I have 30 quintals of wheat in Hardoi, where should I sell it?"); the
    # rules say English only with two English words and no Roman Hindi ones
    if rules.language == "en":
        slots.language = "en"
    # a deadline takes waiting off the table, so only the rules' fixed phrases set it ("aaj hi bechna hai"); a model
    # reading "today" into "aaj bechu ki ruku?" would drop the comparison the farmer asked for
    slots.sell_within_days = rules.sell_within_days
    return slots


REPHRASE_SYSTEM = """You rewrite a short advice message for a farmer so it sounds natural when read aloud in {language}. \
Keep the meaning exactly. Keep every placeholder in curly braces exactly as written, each one exactly once. \
Never write any digit or number yourself; numbers only come from the placeholders. Keep it short and plain. \
Return only the rewritten message."""

LANG_NAMES = {"hi": "simple Hindi", "awadhi": "Awadhi (as spoken around Lucknow and Barabanki)",
              "bhojpuri": "Bhojpuri (as spoken in eastern Uttar Pradesh)", "en": "plain English"}


def claude_rephrase(template_text: str, lang: str) -> str | None:
    return llm.text(REPHRASE_SYSTEM.format(language=LANG_NAMES.get(lang, "simple Hindi")), template_text)
