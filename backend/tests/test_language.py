import pytest

from app.language import numbers, rules_parser


@pytest.mark.parametrize("words,expected", [
    ("Paddy is stored in the open. Should I sell?", "exposed"),
    ("धान खुले में रखा है, कब बेचूँ?", "exposed"),
    ("My harvest is under cover", "covered"),
    ("गेहूँ गोदाम में रखा है", "covered"),
    ("What if it is kept in a shed?", None),
    ("The mandi is outside town. Should I sell my paddy?", None),
    ("My paddy is covered in mud", None),
    ("Is my wheat stored outside?", None),
    ("क्या धान खुले में है?", None),
    ("The crop is not under cover", None),
    ("Should I put my wheat in storage?", None),
    ("20 qtl paddy and 10 qtl wheat, it is uncovered", None),
])
def test_explicit_storage_exposure(words, expected):
    assert rules_parser.parse(words).storage_exposure == expected


# --- numbers ---

@pytest.mark.parametrize("n,expected", [(1215, "1,215"), (140000, "1,40,000"), (35, "35"), (12345678, "1,23,45,678"),
                                        (-1400, "-1,400"), (999.6, "1,000")])
def test_format_inr(n, expected):
    assert numbers.format_inr(n) == expected


@pytest.mark.parametrize("n,expected", [
    (0, "शून्य"), (35, "पैंतीस"), (99, "निन्यानवे"), (100, "एक सौ"),
    (1215, "एक हज़ार दो सौ पंद्रह"), (140000, "एक लाख चालीस हज़ार"),
])
def test_hindi_words(n, expected):
    assert numbers.hindi_words(n) == expected


def test_devanagari_digits():
    assert numbers.to_ascii_digits("४० क्विंटल") == "40 क्विंटल"


# --- rule-based parsing in three languages ---

def test_awadhi_romanized_from_the_deck():
    s = rules_parser.parse("Hamre paas 40 kuntal aloo hai. Aaj bechi ki ruki?")
    assert (s.language, s.crop, s.quantity, s.unit, s.intent, s.sell_within_days) == \
           ("awadhi", "potato", 40, "qtl", "advice", None)   # "sell today or wait?" asks to compare: no deadline


def test_bhojpuri_devanagari():
    s = rules_parser.parse("हमरा लगे 40 क्विंटल आलू बा, आज बेचीं कि रुकीं? ट्रैक्टर से बाराबंकी ले जा सकत बानी")
    assert s.language == "bhojpuri"
    assert (s.crop, s.quantity, s.vehicle, s.district) == ("potato", 40, "tractor_trolley", "Barabanki")


@pytest.mark.parametrize("said,crop,qty,place", [       # Bhojpuri as a phone recogniser writes it down
    ("हमरा लगे चालीस कुंटल आलू बा बाराबंकी में आज बेचीं कि रुकीं", "potato", 40, "Barabanki"),
    ("हमार पचीस कुंटल धान बा सीतापुर में का करीं", "paddy", 25, "Sitapur"),   # "का करीं" is not Awadhi "का करी"
    ("पनरह कुंटल पियाज बा हरदोई में", "onion", 15, "Hardoi"),
    ("40 कुंटल आलू बा बाराबंकी", "potato", 40, "Barabanki"),
])
def test_bhojpuri_speech_with_dialect_numbers_and_spellings(said, crop, qty, place):
    s = rules_parser.parse(said)
    assert (s.language, s.crop, s.quantity, s.unit, s.district) == ("bhojpuri", crop, qty, "qtl", place)


@pytest.mark.parametrize("typed,crop,qty,place", [    # misses from the 7 Dec language check, as farmers type them
    ("das quintal masoor hai lalitpur me", "masur", 10, "Lalitpur"),
    ("hamra lage pachis kuntal aalu ba, gorakhpur me", "potato", 25, "Gorakhpur"),
    ("hamre paas pachchis kuntal dhan hai, barabanki ma", "paddy", 25, "Barabanki"),
    ("hamra lage 15 kuntal piyaj ba varanasi me", "onion", 15, "Varanasi"),
    ("हमरा लगे चालीस कुंटल धान बा, महराजगंज में", "paddy", 40, "Maharajganj"),
])
def test_roman_number_words_and_common_spellings(typed, crop, qty, place):
    s = rules_parser.parse(typed)
    assert (s.crop, s.quantity, s.unit, s.district) == (crop, qty, "qtl", place)
    assert rules_parser.parse("bara banki me 20 quintal dhan").district == "Barabanki"   # "bara" is not 12 here
    assert rules_parser.parse("हमार 30 कुंटल गेहूं बा देवरिया में, अबहीं बेचे के चाहीं?").language == "bhojpuri"


def test_a_district_the_words_never_name_loses_to_the_one_they_do(monkeypatch):
    from app.language import llm, parse
    fake = {"language": "bhojpuri", "intent": "advice", "crop": "paddy", "variety": None, "quantity": 40,
            "unit": "qtl", "village": None, "district": "Balrampur", "vehicle": None, "sell_within_days": None}
    monkeypatch.setattr(llm, "structured", lambda *a, **k: fake)
    assert parse.parse_query("हमरा लगे 40 कुंटल धान बा, बलिया में बेचीं कि रुकीं?").district == "Ballia"
    fake.update(district="Barabanki", village="Sultanpur")      # both named: the model's reading stands
    assert parse.parse_query("sultanpur gaon, barabanki, 40 quintal dhan").district == "Barabanki"
    fake.update(district="Bareilly", village=None)          # gpt-oss-120b, 7 Dec: "rae bareli" is not Bareilly
    assert parse.parse_query("hamre lagge 20 bori sarson hai, rae bareli mandi ma ka bhav").district == "Rae Bareli"
    assert parse.parse_query("20 bori sarson, bareli mandi").district == "Bareilly"


def test_hindi_with_number_word_and_bags():
    s = rules_parser.parse("मेरे पास चालीस बोरी धान है, सीतापुर में बेचूं या रुकूं?")
    assert s.language == "hi"
    assert (s.crop, s.quantity, s.unit, s.district) == ("paddy", 40, "bag", "Sitapur")


def test_every_up_district_is_understood_in_roman_and_devanagari():
    from app.engine.places import DIVISIONS, same_district
    for name in (d for ds in DIVISIONS.values() for d in ds):
        hit = rules_parser.parse(f"40 quintal aloo {name.lower()}").district
        assert hit and same_district(hit, name), (name, hit)
    for name, words in rules_parser.DISTRICTS.items():         # each Devanagari name, alone, finds its own district
        for w in (w for w in words if not w.isascii()):
            assert rules_parser.parse(f"40 कुंतल आलू {w}").district == name, (w, name)
    assert len({k for ds in DIVISIONS.values() for k in ds}) == 75 == len(rules_parser.DISTRICTS)
    said = {"फैजाबाद": "Ayodhya", "बदायूं": "Budaun", "राय बरेली": "Rae Bareli", "kanpur dehat": "Kanpur Dehat",
            "rampur gaon, sitapur": "Sitapur", "हमारी बस्ती बहराइच में": "Bahraich"}   # spellings, common words
    for text, name in said.items():
        assert rules_parser.parse(f"धान 20 क्विंटल {text}").district == name, text


def test_hinglish_msp_question():
    s = rules_parser.parse("gehun ka MSP kya hai")
    assert s.crop == "wheat" and s.intent == "msp"


def test_parse_query_falls_back_to_rules_without_claude(monkeypatch):
    from app.language import llm, parse
    monkeypatch.setattr(llm, "client", lambda: None)
    s = parse.parse_query("Hamre paas 40 kuntal aloo hai. Aaj bechi ki ruki?")
    assert s.parser == "rules" and s.language == "awadhi" and s.crop == "potato"


def test_parse_query_merges_claude_output_with_rules(monkeypatch):
    from app.language import llm, parse
    fake = {"language": "bhojpuri", "intent": "advice", "crop": "potato", "variety": None, "quantity": 40,
            "unit": "qtl", "village": "Haidergarh", "district": None, "vehicle": None, "sell_within_days": 0}
    monkeypatch.setattr(llm, "structured", lambda *a, **k: fake)
    s = parse.parse_query("हमरा लगे 40 क्विंटल आलू बा, ट्रैक्टर से बाराबंकी ले जाइब")
    assert s.parser == "llm" and s.village == "Haidergarh"
    assert s.district == "Barabanki" and s.vehicle == "tractor_trolley"  # filled from the rules


def test_clear_dialect_markers_outrank_the_llms_language(monkeypatch):
    from app.language import llm, parse
    fake = {"language": "awadhi", "intent": "advice", "crop": "potato", "variety": None, "quantity": 40,
            "unit": "qtl", "village": None, "district": "Lucknow", "vehicle": None, "sell_within_days": 0}
    monkeypatch.setattr(llm, "structured", lambda *a, **k: fake)
    assert parse.parse_query("हमरा लगे 40 क्विंटल आलू बा, लखनऊ ले जा सकत बानी").language == "bhojpuri"
    assert parse.parse_query("मेरे पास 40 क्विंटल आलू है, लखनऊ").language == "awadhi"   # no markers: the LLM's


def test_plain_english_outranks_the_llms_hindi_but_hinglish_stays_hindi(monkeypatch):
    from app.language import llm, parse
    fake = {"language": "hi", "intent": "advice", "crop": "wheat", "variety": None, "quantity": 30,
            "unit": "qtl", "village": None, "district": "Hardoi", "vehicle": None, "sell_within_days": None}
    monkeypatch.setattr(llm, "structured", lambda *a, **k: fake)
    assert parse.parse_query("I have 30 quintals of wheat in Hardoi, where should I sell it?").language == "en"
    assert parse.parse_query("mera 30 quintal gehun hai hardoi, sell karu ya wait?").language == "hi"


def test_gemini_or_grok_stands_in_when_there_is_no_claude_key(monkeypatch):
    import json

    import httpx

    from app.config import settings
    from app.language import llm, parse
    fake = {"language": "awadhi", "intent": "advice", "crop": "potato", "variety": None, "quantity": 40,
            "unit": "qtl", "village": "Haidergarh", "district": None, "vehicle": None, "sell_within_days": None}
    sent, reply = [], {"status": 200}

    def server(req):
        sent.append((str(req.url), req.headers["authorization"], json.loads(req.content)))
        if sent[-1][2]["model"] in reply.get("limited", ()):
            return httpx.Response(429, headers={"Retry-After": "20"}, json={"error": {"message": "tokens per minute"}})
        if reply["status"] != 200:
            return httpx.Response(reply["status"], headers=reply.get("headers"), json={"error": {"message": "quota"}})
        return httpx.Response(200, json={"choices": [{"finish_reason": "stop",
                                                      "message": {"content": json.dumps(fake)}}]})
    real = httpx.Client
    monkeypatch.setattr(llm.httpx, "Client", lambda **kw: real(transport=httpx.MockTransport(server), **kw))
    monkeypatch.setattr(llm, "_client", None)
    monkeypatch.setattr(llm, "last_error", None)
    monkeypatch.setattr(llm, "last_model", None)
    monkeypatch.setattr(settings, "llm_fallback_model", "small-model")
    monkeypatch.setattr(settings, "anthropic_api_key", "")
    monkeypatch.setattr(settings, "llm_api_key", "test-key")
    # the default (Gemini), whatever LLM_BASE_URL the local .env points at
    monkeypatch.setattr(settings, "llm_base_url", type(settings).model_fields["llm_base_url"].default)

    s = parse.parse_query("Hamre paas 40 kuntal aloo hai, Haidergarh")
    url, auth, body = sent[-1]
    assert url == "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"
    assert auth == "Bearer test-key" and body["response_format"]["type"] == "json_schema"
    assert s.parser == "llm" and s.village == "Haidergarh" and llm.model_name() == settings.llm_model

    fake["language"] = "hi"                                 # the model misses the dialect:
    assert parse.parse_query("Hamre paas 40 kuntal aloo hai").language == "hi"                 # one Awadhi word: model
    assert parse.parse_query("Hamre paas 40 kuntal aloo hai, bechi ki ruki?").language == "awadhi"   # three: rules

    reply["limited"] = {settings.llm_model}                 # the main model's free minute is used up:
    slept = []
    monkeypatch.setattr(llm.time, "sleep", slept.append)
    assert parse.parse_query("Hamre paas 40 kuntal aloo hai").parser == "llm"                   # the smaller one answers
    assert [b["model"] for _, _, b in sent[-2:]] == [settings.llm_model, "small-model"] and slept == []   # no waiting
    assert llm.model_name() == "small-model"                # advice_log records the model that answered
    reply["limited"] = set()

    reply["status"] = 400                                   # a refused key or a used-up quota: the rules answer
    assert parse.parse_query("Hamre paas 40 kuntal aloo hai").parser == "rules"
    assert llm.last_error.startswith("HTTP 400") and "quota" in llm.last_error and "test-key" not in llm.last_error

    reply.update(status=429, headers={"Retry-After": "30"})   # rate limited: one short retry, never a 30 s wait
    slept = []
    monkeypatch.setattr(llm.time, "sleep", slept.append)
    assert parse.parse_query("Hamre paas 40 kuntal aloo hai").parser == "rules" and slept == [2]

def test_voice_notes_go_to_whisper_in_hindi_script(monkeypatch):
    import httpx

    from app.config import settings
    from app.language import stt
    sent, reply = [], {"status": 200}

    def server(req):
        sent.append((str(req.url), req.headers["authorization"], req.read()))
        if reply["status"] != 200:
            return httpx.Response(reply["status"], json={"error": {"message": "could not process file"}})
        return httpx.Response(200, json={"text": " हमरा लगे चालीस कुंटल आलू बा "})
    real = httpx.Client
    monkeypatch.setattr(stt, "make_client", lambda timeout: real(transport=httpx.MockTransport(server)))
    monkeypatch.setattr(settings, "llm_api_key", "test-key")
    monkeypatch.setattr(settings, "llm_base_url", "https://api.groq.com/openai/v1")

    assert stt.transcribe(b"OggS") == "हमरा लगे चालीस कुंटल आलू बा"
    url, auth, body = sent[-1]
    assert url == "https://api.groq.com/openai/v1/audio/transcriptions" and auth == "Bearer test-key"
    assert f'name="model"\r\n\r\n{settings.stt_model}'.encode() in body
    assert b'name="language"\r\n\r\nhi' in body and b"OggS" in body       # Hindi: Devanagari, not Urdu
    reply["status"] = 400
    assert stt.transcribe(b"OggS") is None
    assert stt.last_error.startswith("HTTP 400") and "test-key" not in stt.last_error
    monkeypatch.setattr(settings, "llm_api_key", "")
    n = len(sent)
    assert stt.transcribe(b"OggS") is None and len(sent) == n                # no key: no call, the farmer types


def test_missing_fields_are_reported():
    s = rules_parser.parse("aloo bechu ya ruku?")
    assert set(s.missing()) == {"quantity", "location"}


def test_the_rules_read_every_question_of_the_language_check():
    """data/eval/questions.yaml (python -m app.eval_language): the backup parser alone gets all of it right."""
    import yaml

    from app import eval_language
    from app.config import settings
    q = yaml.safe_load((settings.data_dir / "eval" / "questions.yaml").read_text(encoding="utf-8"))
    out = eval_language.run(q, with_llm=False)["by_language"]
    assert {lang: v["rules"]["all"] for lang, v in out.items()} == {lang: len(items) for lang, items in q.items()}


def test_voice_notes_can_use_their_own_key_and_address(monkeypatch):
    """The LLM can move to a provider without Whisper (OpenAI) while voice notes stay on Groq."""
    from app.config import settings
    from app.language import stt
    seen = {}

    class Reply:
        status_code, text = 200, ""
        json = staticmethod(lambda: {"text": "चालीस कुंटल धान"})

    def fake(c, method, url, headers, **kw):
        seen.update(url=url, auth=headers["Authorization"])
        return Reply()
    monkeypatch.setattr(stt, "request_with_retry", fake)
    monkeypatch.setattr(settings, "llm_api_key", "llm-key")
    monkeypatch.setattr(settings, "llm_base_url", "https://api.openai.com/v1")
    monkeypatch.setattr(settings, "stt_api_key", "")
    monkeypatch.setattr(settings, "stt_base_url", "")
    assert stt.transcribe(b"ogg") == "चालीस कुंटल धान" and seen["url"].startswith("https://api.openai.com/v1/")
    monkeypatch.setattr(settings, "stt_api_key", "stt-key")
    monkeypatch.setattr(settings, "stt_base_url", "https://api.groq.com/openai/v1/")
    stt.transcribe(b"ogg")
    assert seen == {"url": "https://api.groq.com/openai/v1/audio/transcriptions", "auth": "Bearer stt-key"}


@pytest.mark.parametrize("text, first, also", [
    ("40 quintal aloo aur 20 quintal tamatar, lucknow", ("potato", 40), [("tomato", 20)]),
    ("aloo 40 quintal, tamatar 20 quintal barabanki", ("potato", 40), [("tomato", 20)]),
    ("मेरे पास 40 क्विंटल आलू और 20 क्विंटल टमाटर है", ("potato", 40), [("tomato", 20)]),
    ("dhan 50 quintal aur makka 10 quintal, gehun bhi 5 quintal", ("paddy", 50), [("maize", 10), ("wheat", 5)]),
    ("aloo aur tamatar 40 quintal", ("tomato", 40), [("potato", None)]),        # one load: never shared out
    ("basmati dhan 30 quintal", ("basmati", 30), []),                            # one crop, said two ways
    ("40 kuntal aloo, store karun?", ("potato", 40), []),
])
def test_each_crop_named_keeps_its_own_load(text, first, also):
    s = rules_parser.parse(text)
    assert (s.crop, s.quantity) == first and [(a.crop, a.quantity) for a in s.also] == also
