"""Rule-based understanding for Hindi, Awadhi, Bhojpuri and Hinglish. Works offline.

This is the fallback when the Claude API is unavailable; Claude is better with free-form speech.
Dialect markers are common, distinctive words of each language.
"""
import re
import unicodedata

from .. import crops
from ..engine import places
from ..engine.units import UNIT_ALIASES
from .numbers import WORD_TO_NUMBER, to_ascii_digits
from .slots import Load, Slots

VEHICLES = {
    "tractor_trolley": ["tractor", "trolley", "trali", "ट्रैक्टर", "ट्रेक्टर", "ट्राली", "ट्रॉली"],
    "pickup": ["pickup", "pick-up", "tempo", "chhota hathi", "पिकअप", "टेम्पो", "छोटा हाथी"],
    "truck": ["truck", "ट्रक"],
}
# Distinctive words per language (whole-word match). Hindi is the default when none match.
MARKERS = {
    "awadhi": ["hamre", "baatai", "ahai", "bechi", "ruki", "kai", "tohaar", "kaa kari",
               "हमरे", "बाटै", "बाटइ", "अहै", "हवै", "बेची", "रुकी", "कै", "तोहार", "का करी", "मा"],
    "bhojpuri": ["ba", "bate", "bani", "hamni", "hamra", "jaib", "raua", "rauwa", "hokhi", "karin", "bechin", "rukin", "lage",
                 "बा", "बाटे", "बानी", "हमनी", "हमरा", "जाइब", "रखीं", "रउआ", "रउरा", "होखी", "करीं", "बेचीं", "रुकीं", "लगे", "बाड़े", "नइखे",
                 "चाहीं", "chahin"],
}
ENGLISH = ["should", "sell", "wait", "my", "have", "today", "store", "the"]
# Roman Hindi words: "mera aloo hai, sell karu ya wait?" is Hinglish, answered in Hindi, though it has 2 English words
HINGLISH = ["hai", "ka", "ki", "ke", "mein", "mera", "mere", "meri", "karu", "karun", "kya", "ya", "aur", "se", "ko",
            "nahi", "kahan", "bechu", "bechna", "ruku", "tak", "hoon", "kitna", "bhav", "paas"]
# All 75 UP districts. The first Devanagari word is the name shown back to the farmer. Order matters (first match
# wins): "kanpur dehat" before "kanpur", "rae bareli" before "bareli". Names that are also common words or village
# names (basti, banda, mau, rampur...) come last, so a district named alongside them wins. Nukta and chandrabindu are
# ignored when matching (_plain), so फ़ैज़ाबाद and फैजाबाद, बदायूँ and बदायूं match alike.
DISTRICTS = {
    "Lucknow": ["lucknow", "lakhnau", "लखनऊ"], "Barabanki": ["barabanki", "bara banki", "बाराबंकी"],
    "Sitapur": ["sitapur", "सीतापुर"], "Unnao": ["unnao", "उन्नाव"],
    "Rae Bareli": ["raebareli", "rae bareli", "raibareli", "rai bareli", "रायबरेली", "राय बरेली"],
    "Hardoi": ["hardoi", "हरदोई"], "Kheri": ["lakhimpur", "kheri", "लखीमपुर खीरी", "लखीमपुर", "खीरी"],
    "Ayodhya": ["ayodhya", "faizabad", "अयोध्या", "फ़ैज़ाबाद"], "Sultanpur": ["sultanpur", "सुल्तानपुर", "सुलतानपुर"],
    "Kanpur Dehat": ["kanpur dehat", "कानपुर देहात"], "Kanpur Nagar": ["kanpur", "कानपुर नगर", "कानपुर"],
    "Agra": ["agra", "आगरा"], "Farrukhabad": ["farrukhabad", "farukhabad", "फ़र्रुख़ाबाद", "फरुखाबाद"],
    "Kannauj": ["kannauj", "कन्नौज"],
    "Ambedkar Nagar": ["ambedkar nagar", "ambedkarnagar", "अंबेडकर नगर", "अम्बेडकर नगर", "अंबेडकरनगर"],
    "Amethi": ["amethi", "अमेठी"], "Gonda": ["gonda", "गोंडा", "गोण्डा"],
    "Bahraich": ["bahraich", "baharaich", "बहराइच"], "Shravasti": ["shravasti", "sravasti", "श्रावस्ती"],
    "Gorakhpur": ["gorakhpur", "गोरखपुर"], "Deoria": ["deoria", "deoriya", "devria", "देवरिया"],
    "Kushinagar": ["kushinagar", "kushi nagar", "padrauna", "कुशीनगर"],
    "Sant Kabir Nagar": ["sant kabir nagar", "santkabirnagar", "khalilabad", "संत कबीर नगर"],
    "Siddharthnagar": ["siddharthnagar", "siddharth nagar", "सिद्धार्थनगर", "सिद्धार्थ नगर"],
    "Azamgarh": ["azamgarh", "ajamgarh", "आज़मगढ़"], "Ballia": ["ballia", "baliya", "बलिया"],
    "Varanasi": ["varanasi", "banaras", "benaras", "वाराणसी", "बनारस"],
    "Chandauli": ["chandauli", "चंदौली", "चन्दौली"], "Ghazipur": ["ghazipur", "gazipur", "gajipur", "ग़ाज़ीपुर"],
    "Jaunpur": ["jaunpur", "jonpur", "जौनपुर"], "Mirzapur": ["mirzapur", "mirjapur", "मिर्ज़ापुर"],
    "Bhadohi": ["bhadohi", "sant ravidas nagar", "भदोही"], "Sonbhadra": ["sonbhadra", "sonebhadra", "robertsganj", "सोनभद्र"],
    "Prayagraj": ["prayagraj", "allahabad", "प्रयागराज", "इलाहाबाद"], "Kaushambi": ["kaushambi", "कौशाम्बी", "कौशांबी"],
    "Pratapgarh": ["pratapgarh", "partapgarh", "प्रतापगढ़"],
    "Chitrakoot": ["chitrakoot", "chitrakut", "चित्रकूट"], "Mahoba": ["mahoba", "महोबा"],
    "Jhansi": ["jhansi", "झाँसी"], "Jalaun": ["jalaun", "orai", "जालौन", "उरई"], "Lalitpur": ["lalitpur", "ललितपुर"],
    "Etawah": ["etawah", "itawa", "इटावा"], "Auraiya": ["auraiya", "oraiya", "औरैया"],
    "Mainpuri": ["mainpuri", "मैनपुरी"], "Firozabad": ["firozabad", "firojabad", "फ़िरोज़ाबाद"],
    "Mathura": ["mathura", "मथुरा"], "Aligarh": ["aligarh", "अलीगढ़"], "Hathras": ["hathras", "हाथरस"],
    "Kasganj": ["kasganj", "कासगंज"], "Etah": ["etah", "एटा"],
    "Bareilly": ["bareilly", "bareli", "बरेली"], "Budaun": ["budaun", "badaun", "बदायूँ"],
    "Pilibhit": ["pilibhit", "पीलीभीत"], "Shahjahanpur": ["shahjahanpur", "shahjanpur", "शाहजहाँपुर"],
    "Moradabad": ["moradabad", "muradabad", "मुरादाबाद"], "Amroha": ["amroha", "अमरोहा"],
    "Bijnor": ["bijnor", "बिजनौर"],
    "Meerut": ["meerut", "merut", "मेरठ"], "Baghpat": ["baghpat", "bagpat", "बाग़पत"],
    "Bulandshahr": ["bulandshahr", "bulandshahar", "बुलंदशहर"],
    "Gautam Buddha Nagar": ["gautam buddha nagar", "gautam budh nagar", "noida", "गौतम बुद्ध नगर", "नोएडा"],
    "Ghaziabad": ["ghaziabad", "gaziabad", "gajiabad", "ग़ाज़ियाबाद"], "Hapur": ["hapur", "हापुड़"],
    "Saharanpur": ["saharanpur", "सहारनपुर"],
    "Muzaffarnagar": ["muzaffarnagar", "muzafarnagar", "mujaffarnagar", "मुज़फ़्फ़रनगर"], "Shamli": ["shamli", "शामली"],
    "Fatehpur": ["fatehpur", "फ़तेहपुर"], "Hamirpur": ["hamirpur", "हमीरपुर"],
    "Maharajganj": ["maharajganj", "mahrajganj", "महाराजगंज", "महराजगंज"], "Balrampur": ["balrampur", "बलरामपुर"],
    "Sambhal": ["sambhal", "संभल", "सम्भल"], "Rampur": ["rampur", "रामपुर"],
    "Banda": ["banda", "बाँदा"], "Mau": ["mau", "मऊ"], "Basti": ["basti", "बस्ती"],
}



def _plain(text: str) -> str:
    """Nukta and chandrabindu dropped, for matching place names: फ़ैज़ाबाद -> फैजाबाद, बदायूँ -> बदायूं."""
    return unicodedata.normalize("NFD", text).replace("़", "").replace("ँ", "ं")


_DISTRICT_WORDS = {name: [_plain(w) for w in words] for name, words in DISTRICTS.items()}
_TOKEN = re.compile(r"[\wऀ-ॿ]+", re.UNICODE)
_UNIT_WORDS = sorted(UNIT_ALIASES, key=len, reverse=True)
_QTY = re.compile(r"(\d+(?:\.\d+)?)\s*(" + "|".join(map(re.escape, _UNIT_WORDS)) + r")", re.IGNORECASE)


def _has(text: str, words: list[str]) -> bool:
    tokens = set(_TOKEN.findall(text))
    for w in words:
        if " " in w or "-" in w:
            if w in text:
                return True
        elif w in tokens:
            return True
    return False


def names(text: str, district: str) -> bool:
    """Whether the text itself names this district, in any spelling we know."""
    place = _plain(to_ascii_digits(text).lower())
    for name, words in _DISTRICT_WORDS.items():      # in order, so "rae bareli" is used up before "bareli" is tried
        hit = [w for w in words if _has(place, [w])]
        if hit and places.same_district(name, district):
            return True
        for w in hit:
            if " " in w:
                place = place.replace(w, " ")
    return False


def dialect_scores(text: str) -> dict[str, int]:
    """How many of each dialect's own words the text uses."""
    tokens = _TOKEN.findall(text.lower())
    joined = f" {' '.join(tokens)} "        # a phrase counts only as whole words: Awadhi "का करी" is not in "का करीं"
    return {lang: sum(1 for w in words if (f" {w} " in joined if " " in w else w in tokens))
            for lang, words in MARKERS.items()}


def detect_language(text: str) -> str:
    tokens = _TOKEN.findall(text.lower())
    scores = dialect_scores(text)
    best = max(scores, key=scores.get)
    if scores[best] > 0 and scores[best] > min(scores.values()):
        return best
    if scores[best] > 0:  # tie between dialects: prefer the one with more unique hits; fall back to Hindi
        return "hi"
    ascii_share = sum(c.isascii() for c in text) / max(len(text), 1)
    if ascii_share > 0.9 and sum(t in ENGLISH for t in tokens) >= 2 and not any(t in HINGLISH for t in tokens):
        return "en"
    return "hi"


def _words_to_digits(text: str) -> str:
    """'चालीस कुंतल' -> '40 कुंतल' (single-word numbers only; good enough as a fallback)."""
    return _TOKEN.sub(lambda m: str(WORD_TO_NUMBER.get(m[0], m[0])), text)     # "pachis," too


# what separates one crop's part of a question from the next: "40 qtl aloo, aur 20 qtl tamatar"
_SEP = re.compile(r"[,;|।]|\b(?:aur|and|tatha|va|evam|or)\b|और|तथा|एवं")


def loads(low: str) -> list[tuple[str, float | None, str | None]]:
    """Each crop a question names with its own quantity, in the order said. A quantity belongs to the nearest crop
    not cut off from it by "aur" or a comma, so "aloo 40 qtl, tamatar 20 qtl" and "40 qtl aloo aur 20 qtl tamatar"
    both read right; a crop with no quantity of its own gets None (the farmer is asked, never guessed for)."""
    found = crops.mentions(low)
    got: dict[str, tuple[float, str]] = {}
    for m in _QTY.finditer(low):
        def gap(f):
            a, b = (m.end(), f[0]) if m.end() <= f[0] else (f[1], m.start())
            return bool(_SEP.search(low[a:b])), abs(b - a)
        if found:
            got.setdefault(min(found, key=gap)[2], (float(m[1]), UNIT_ALIASES[m[2].lower()]))
    return [(k, *got.get(k, (None, None))) for _, _, k in found]


def several(s: Slots, low: str) -> None:
    """A question naming more than one crop: the first crop with a quantity is answered first, the others ride in
    s.also (each gets its own answer). One crop: nothing changes."""
    crop_loads = loads(low)
    if len(crop_loads) < 2:
        return
    first = next((c for c in crop_loads if c[1] is not None), crop_loads[0])
    s.crop, s.quantity, s.unit = first
    s.variety = crops.find_variety(s.crop, low)
    s.also = [Load(crop=k, variety=crops.find_variety(k, low), quantity=q, unit=u)
              for k, q, u in crop_loads if k != s.crop]


def storage_exposure(text: str) -> str | None:
    # Respond to descriptions of the harvested lot, not hypothetical storage options.
    states = set()
    for clause in re.split(r"[.,;।?!]", text):
        if re.search(r"\b(if|maybe|might|should|could|would|not|isn't|isn’t|nahi|kya)\b|अगर|शायद|नहीं|क्या", clause):
            continue
        if re.match(r"\s*(?:is|are|was|were|does|do|can|will)\b", clause):
            continue
        # "The mandi is outside town" describes a place. Only accept "is/are" after a crop or lot.
        clause = re.sub(r"\b([a-z]+) (?:is|are)\b", lambda m: "lot is" if
                        m[1] in ("it", "they", "crop", "harvest", "lot", "produce", "grain", "bags", "load")
                        or crops.find_crop(m[1]) else m[1], clause)
        if re.search(r"\b(?:lot is|stored|kept|lying) (?:uncovered|exposed|outside|in the open)\b"
                     r"|खुले में (?:रख[ाीे]|पड़[ाीे]|है)|\bkhule (?:mein|me) (?:rakh[aei]|pad[aei]|hai)\b", clause):
            states.add("exposed")
        if re.search(r"\b(?:lot is|stored|kept) (?:under cover|covered(?! (?:in|by) (?:snow|rain|mud))|indoors|in a shed)\b"
                     r"|छत के नीचे (?:रख[ाीे]|है)|गोदाम में (?:रख[ाीे]|है)|\bdhak[ai] (?:hai|ba)\b", clause):
            states.add("covered")
    return states.pop() if len(states) == 1 else None


def parse(text: str) -> Slots:
    raw = to_ascii_digits(text)
    low = _words_to_digits(raw.lower())
    s = Slots(language=detect_language(raw), parser="rules")

    s.crop = crops.find_crop(low)               # crop and variety words live in data/crops.yaml
    s.variety = crops.find_variety(s.crop, low) if s.crop else crops.variety_word(low)

    m = _QTY.search(low)
    if m:
        s.quantity = float(m.group(1))
        s.unit = UNIT_ALIASES[m.group(2).lower()]
    several(s, low)

    for veh, words in VEHICLES.items():
        if _has(low, words):
            s.vehicle = veh
            break

    s.storage_exposure = storage_exposure(low) if not s.also else None
    place = _plain(low)
    for name, words in _DISTRICT_WORDS.items():
        if _has(place, words):
            s.district = name
            break

    if _has(low, ["msp", "एमएसपी", "समर्थन मूल्य", "sarkari kharid", "सरकारी खरीद", "सरकारी ख़रीद", "क्रय केंद्र",
                  "खरीद केंद्र", "ख़रीद केंद्र", "kray kendra", "kharid kendra", "sarkari kendra", "सरकारी केंद्र",
                  "purchase centre", "purchase center", "government purchase"]):
        s.intent = "msp"
    elif _has(low, ["bechu", "bechun", "becho", "ruku", "rukun", "sell", "wait", "hold", "store", "cold",
                    "बेचूं", "बेचूँ", "बेचें", "रुकूं", "रुकूँ", "रुकें", "कोल्ड", "बेची", "रुकी", "बेचीं", "रुकीं"]):
        s.intent = "advice"
    elif _has(low, ["bhav", "rate", "daam", "भाव", "रेट", "दाम"]):
        s.intent = "price"

    s.sell_within_days = deadline(low)
    return s


# A selling deadline only when the farmer must sell by then ("aaj hi bechna hai", "paise chahiye"); never when they ask
# whether to sell or wait ("Aaj bechi ki ruki?", the Ask page's own example), which asks for exactly that comparison.
MUST = ["aaj hi", "आज ही", "आजै", "आजे", "aaje", "bechna hai", "bechna padega", "bechna hoga", "turant bechna",
        "jaldi bechna", "बेचना है", "बेचना पड़ेगा", "बेचना होगा", "तुरंत बेचना", "जल्दी बेचना", "बेचै का है", "बेचे का है",
        "बेचे के बा", "बेचहीं के बा", "paise chahiye", "paisa chahiye", "पैसे चाहिए", "पैसा चाहिए", "must sell",
        "have to sell", "need to sell", "need money"]
WAIT = ["ruk", "ruku", "rukun", "ruki", "ruke", "rukna", "rukoon", "wait", "hold", "store", "cold", "रुक", "रुकूं",
        "रुकूँ", "रुकें", "रुकी", "रुकीं", "रुकना", "रुकब", "रोकें", "कोल्ड", "स्टोर"]


def deadline(low: str) -> int | None:
    """Days within which the farmer must sell (0 today, 1 tomorrow, 7 this week), or None."""
    if not _has(low, MUST) or _has(low, WAIT):
        return None
    if _has(low, ["kal", "कल", "काल्हि", "काल्ह", "tomorrow"]):
        return 1
    if _has(low, ["hafte", "hafta", "week", "हफ्ते", "हफ़्ते", "हफ्ता"]):
        return 7
    return 0
