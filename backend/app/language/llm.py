"""LLM access for the two language jobs: parsing questions and rephrasing templates.

Claude when ANTHROPIC_API_KEY is set; otherwise an OpenAI-compatible API (Gemini, Grok) when LLM_API_KEY is.

Every call returns None on any failure (no key, network, rate limit, refusal); callers then use the rule-based path,
so the demo never depends on the API being reachable.
"""
import json
import logging
import time

import anthropic
import httpx

from ..collectors.http import redact, request_with_retry
from ..config import settings

log = logging.getLogger(__name__)
_client: anthropic.Anthropic | httpx.Client | None = None
last_error: str | None = None   # why the last OpenAI-compatible call failed, for /api/health; never contains the key
last_model: str | None = None   # the model that last answered: the main one, or the fallback when that was rate-limited

# Models with a server-side refusal fallback. Haiku has none, so plain requests are sent there.
_FALLBACK_MODELS = ("claude-opus-5-5", "claude-sonnet-5-5", "claude-fable-5-2")


def client() -> anthropic.Anthropic | httpx.Client | None:
    global _client
    if _client is None and settings.anthropic_api_key:
        _client = anthropic.Anthropic(api_key=settings.anthropic_api_key, timeout=30, max_retries=2)
    elif _client is None and settings.llm_api_key:
        _client = httpx.Client(base_url=settings.llm_base_url, timeout=12,
                               headers={"Authorization": f"Bearer {settings.llm_api_key}"})
    return _client


def model_name() -> str:
    """The model that answers, for advice_log."""
    return settings.claude_model if settings.anthropic_api_key else last_model or settings.llm_model


def _compat(c: httpx.Client, system: str, user: str, output_format: dict | None) -> str | None:
    """OpenAI-style chat completion (Gemini's, Groq's and xAI's compatible endpoints)."""
    body = {"model": settings.llm_model,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
    if output_format:
        body["response_format"] = {"type": "json_schema",
                                   "json_schema": {"name": "fields", "schema": output_format["schema"], "strict": True}}
    if settings.llm_model.startswith(("gemini", "openai/gpt-oss", "gpt-5")):
        body["reasoning_effort"] = "low"          # these jobs are simple; thinking only adds seconds
    global last_error, last_model
    fallback = settings.llm_fallback_model if settings.llm_fallback_model != settings.llm_model else ""

    def post(model: str, retries: int) -> httpx.Response:
        # a rate limit can ask for 30 s or more (Groq's free tier: 8,000 tokens a minute); the farmer shouldn't wait
        # that long, so a retry waits at most 2 s, then the rules answer
        return request_with_retry(c, "POST", "chat/completions", max_retries=retries,
                                  sleep=lambda s: time.sleep(min(s, 2)), json={**body, "model": model})
    try:
        r, model = post(settings.llm_model, 0 if fallback else 1), settings.llm_model
        if r.status_code == 429 and fallback:
            # the free tier's limits are per model: when the main one is used up, the smaller one has its own
            r, model = post(fallback, 1), fallback
    except httpx.HTTPError as e:
        last_error = f"unreachable: {type(e).__name__}"
        log.warning("%s unreachable; using rule-based fallback", settings.llm_model)
        return None
    if r.status_code >= 400:
        # the reason (bad key, region, quota) is in the body; it never echoes the key
        last_error = f"HTTP {r.status_code}: " + " ".join(redact(r.text[:400]).split())
        log.warning("%s API error %s; using rule-based fallback", settings.llm_model, last_error)
        return None
    last_error, last_model = None, model
    choice = (r.json().get("choices") or [{}])[0]
    if choice.get("finish_reason") not in ("stop", None):
        log.warning("%s stopped with %s; using rule-based fallback", settings.llm_model, choice.get("finish_reason"))
        return None
    return (choice.get("message") or {}).get("content")


def _create(c: anthropic.Anthropic, **kw):
    if settings.claude_model in _FALLBACK_MODELS:
        try:
            return c.beta.messages.create(betas=["server-side-fallback-2026-07-01"], fallbacks="default", **kw)
        except anthropic.BadRequestError as e:  # e.g. fallbacks not accepted for this account: retry plain
            log.warning("fallback request rejected (%s); retrying without fallbacks", e.message)
    return c.messages.create(**kw)


def _call(system: str, user: str, output_format: dict | None = None, max_tokens: int = 4000) -> str | None:
    c = client()
    if c is None:
        return None
    if not isinstance(c, anthropic.Anthropic):
        return _compat(c, system, user, output_format)
    output_config = {"effort": "low"}
    if output_format:
        output_config["format"] = output_format
    try:
        resp = _create(c, model=settings.claude_model, max_tokens=max_tokens, system=system,
                       messages=[{"role": "user", "content": user}], output_config=output_config)
    except anthropic.RateLimitError:
        log.warning("Claude rate limited; using rule-based fallback")
        return None
    except anthropic.APIStatusError as e:
        log.warning("Claude API error %s; using rule-based fallback", e.status_code)
        return None
    except anthropic.APIConnectionError:
        log.warning("Claude unreachable; using rule-based fallback")
        return None
    if resp.stop_reason in ("refusal", "max_tokens"):
        log.warning("Claude stopped with %s; using rule-based fallback", resp.stop_reason)
        return None
    return next((b.text for b in resp.content if b.type == "text"), None)


def structured(system: str, user: str, schema: dict) -> dict | None:
    text = _call(system, user, {"type": "json_schema", "schema": schema})
    if not text:
        return None
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        log.warning("the LLM returned invalid JSON; using rule-based fallback")
        return None


def text(system: str, user: str) -> str | None:
    return _call(system, user)
