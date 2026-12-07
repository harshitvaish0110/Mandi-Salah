"""Speech to text for WhatsApp and Telegram voice notes: Whisper on Groq (free tier), via STT_API_KEY / STT_BASE_URL
or else the LLM_* ones.

Whisper has no Awadhi or Bhojpuri; told the language is Hindi, it writes dialect speech in Devanagari, which the
parser reads like typed text. Returns None on any failure; the farmer is then asked to try again or type.
"""
import logging
import time

import httpx

from ..collectors.http import make_client, redact, request_with_retry
from ..config import settings

log = logging.getLogger(__name__)
last_error: str | None = None   # why the last transcription failed, for /api/health; never contains the key


def transcribe(audio: bytes, filename: str = "voice.ogg") -> str | None:
    global last_error
    key, base = settings.stt_api_key or settings.llm_api_key, settings.stt_base_url or settings.llm_base_url
    if not (key and audio):
        return None
    try:
        with make_client(30) as c:
            r = request_with_retry(c, "POST", base.rstrip("/") + "/audio/transcriptions",
                                   max_retries=1, sleep=lambda s: time.sleep(min(s, 2)),
                                   headers={"Authorization": f"Bearer {key}"},
                                   files={"file": (filename, audio)},
                                   data={"model": settings.stt_model, "language": "hi", "temperature": "0",
                                         "response_format": "json"})
    except httpx.HTTPError as e:
        last_error = f"unreachable: {type(e).__name__}"
        log.warning("speech to text unreachable")
        return None
    if r.status_code >= 400:
        last_error = f"HTTP {r.status_code}: " + " ".join(redact(r.text[:300]).split())
        log.warning("speech to text error %s", last_error)
        return None
    last_error = None
    return (r.json().get("text") or "").strip() or None
