"""One function, `structured()`, that asks an LLM for JSON matching a Pydantic model.

Providers (LLM_PROVIDER in .env; otherwise groq if GROQ_API_KEY is set, else gemini):
  groq    - Groq API (GROQ_API_KEY from console.groq.com): very fast hosted open models.
  gemini  - Google Gemini API, free tier (GEMINI_API_KEY from aistudio.google.com).
  ollama  - a model running on your own computer via Ollama (ollama.com). No key, no
            limits, works offline. Slower, and smaller models make more mistakes.
In Phase 4 your own fine-tuned model can be served through Ollama too.
"""
import os
import time
from typing import TypeVar

from loguru import logger
from pydantic import BaseModel, ValidationError

from . import config  # noqa: F401  (loads .env before we read settings)

T = TypeVar("T", bound=BaseModel)

GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash")  # set GEMINI_MODEL in .env to override
# Used when GEMINI_MODEL is overloaded (503): the next attempt switches to it at once.
GEMINI_FALLBACK_MODEL = os.getenv("GEMINI_FALLBACK_MODEL", "gemini-3.5-flash-lite")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "qwen2.5:7b")


class LLMError(Exception):
    def __init__(self, message: str, status: int = 502):
        super().__init__(message)
        self.status = status


def provider() -> str:
    p = os.getenv("LLM_PROVIDER", "").strip().lower()
    if p:
        return p
    if os.getenv("GROQ_API_KEY"):
        return "groq"
    if os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY"):
        return "gemini"
    raise LLMError("No LLM configured: put GROQ_API_KEY or GEMINI_API_KEY in .env, "
                   "or set LLM_PROVIDER=ollama to use a local model", 500)


def structured(system: str, messages: list[dict], schema: type[T]) -> T:
    """messages: [{"role": "user"|"assistant", "content": str}, ...] ending with a user turn."""
    p = provider()
    if p == "gemini":
        return _gemini(system, messages, schema)
    if p == "ollama":
        return _ollama(system, messages, schema)
    if p == "groq":
        try:
            return _groq(system, messages, schema)
        except LLMError as e:
            # Groq's free tier answers 429 once its daily token budget is spent (R11): fall back once.
            if e.status != 429 or not (os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")):
                raise
            logger.warning("Groq rate limit (429); feedback falls back to Gemini for this request")
            return _gemini(system, messages, schema)
    raise LLMError(f"Unknown LLM_PROVIDER '{p}' (use groq, gemini or ollama)", 500)


# ---------- Gemini ----------
_gclient = None


def gemini_generate(client, *, model: str = "", waits: tuple[int, ...] = (5, 15, 30, 60),
                    fallback: str | None = None, **kwargs):
    """client.models.generate_content, retried on 503 "high demand" and 429 rate limits,
    which are usually brief. Other errors are raised at once.
    fallback: after the first 503, switch to this model straight away (no wait); a 503 means
    that model is overloaded, so another model usually answers at once."""
    from google.genai import errors

    model = model or GEMINI_MODEL
    for attempt in range(len(waits) + 1):
        try:
            return client.models.generate_content(model=model, **kwargs)
        except (errors.ServerError, errors.ClientError) as e:
            retryable = isinstance(e, errors.ServerError) or e.code == 429
            if not retryable or attempt == len(waits):
                raise
            if isinstance(e, errors.ServerError) and fallback and fallback != model:
                print(f"    … Gemini {e.code} on {model}, switching to {fallback}", flush=True)
                model = fallback
                continue
            print(f"    … Gemini {e.code}, retrying in {waits[attempt]}s", flush=True)
            time.sleep(waits[attempt])


def _gemini(system: str, messages: list[dict], schema: type[T]) -> T:
    global _gclient
    from google import genai
    from google.genai import errors, types

    if _gclient is None:
        _gclient = genai.Client()  # reads GEMINI_API_KEY
    contents = [types.Content(role="model" if m["role"] == "assistant" else "user",
                              parts=[types.Part(text=m["content"])]) for m in messages]
    try:
        resp = gemini_generate(
            _gclient, contents=contents, fallback=GEMINI_FALLBACK_MODEL,
            config=types.GenerateContentConfig(
                system_instruction=system,
                response_mime_type="application/json",
                response_schema=schema,
                temperature=0.2,
            ),
        )
    except errors.ClientError as e:
        if e.code == 429:
            raise LLMError("Gemini rate/quota limit reached - wait a minute (free tier limits).", 429) from e
        if e.code in (400, 401, 403) and "key" in str(e).lower():
            raise LLMError("Gemini API key is invalid - check GEMINI_API_KEY in .env", 500) from e
        raise LLMError(f"Gemini error {e.code}: {e.message}") from e
    except errors.ServerError as e:
        raise LLMError(f"Gemini server error {e.code} - try again.") from e
    meta = getattr(resp, "usage_metadata", None)
    if meta is not None:
        logger.debug(f"feedback tokens [gemini {getattr(resp, 'model_version', None) or GEMINI_MODEL}]: "
                     f"prompt={meta.prompt_token_count} completion={meta.candidates_token_count} "
                     f"reasoning={getattr(meta, 'thoughts_token_count', None)} total={meta.total_token_count}")
    if isinstance(resp.parsed, schema):
        return resp.parsed
    try:
        return schema.model_validate_json(resp.text or "")
    except ValidationError as e:
        raise LLMError("The model's answer was malformed or blocked. Please try again.") from e


# ---------- Groq ----------
_groq_client = None


def _groq(system: str, messages: list[dict], schema: type[T]) -> T:
    global _groq_client
    import openai


    if _groq_client is None:
        _groq_client = openai.OpenAI(api_key=config.GROQ_API_KEY,
                                     base_url="https://api.groq.com/openai/v1", max_retries=3)
    try:
        resp = _groq_client.chat.completions.create(
            model=config.GROQ_FEEDBACK_MODEL,
            messages=[{"role": "system", "content": system}, *messages],
            response_format={"type": "json_schema", "json_schema": {
                "name": schema.__name__, "schema": schema.model_json_schema(), "strict": False}},
            reasoning_effort=config.GROQ_FEEDBACK_REASONING_EFFORT,
            temperature=0.2,
        )
    except openai.AuthenticationError as e:
        raise LLMError("Groq API key is invalid - check GROQ_API_KEY in .env", 500) from e
    except openai.RateLimitError as e:
        logger.warning(f"Groq 429 (feedback): {rate_limit_detail(e)}")
        raise LLMError("Groq rate limit reached - wait a minute.", 429) from e
    except openai.APIError as e:
        raise LLMError(f"Groq error: {e.message}") from e
    _log_usage("groq", config.GROQ_FEEDBACK_MODEL, resp.usage)
    try:
        return schema.model_validate_json(resp.choices[0].message.content or "")
    except ValidationError as e:
        raise LLMError("The model's answer was malformed. Please try again.") from e


def rate_limit_detail(exc: BaseException | None) -> str:
    """Why a provider said 429, for the logs: its message (Groq says which limit, e.g. "tokens per minute (TPM)"
    vs "tokens per day (TPD)") plus retry-after and the token budget headers when present."""
    if exc is None:
        return "no details"
    msg = getattr(exc, "message", None) or str(exc)
    headers = getattr(getattr(exc, "response", None), "headers", None) or {}
    keys = ("retry-after", "x-ratelimit-limit-tokens", "x-ratelimit-remaining-tokens", "x-ratelimit-reset-tokens",
            "x-ratelimit-remaining-requests")
    extra = ", ".join(f"{k}={headers[k]}" for k in keys if k in headers)
    return f"{msg[:300]}" + (f" [{extra}]" if extra else "")


def _log_usage(provider: str, model: str, usage) -> None:
    """Token use per feedback request, so a call's share of a daily quota can be measured (R12)."""
    if usage is None:
        return
    details = getattr(usage, "completion_tokens_details", None)
    reasoning = getattr(details, "reasoning_tokens", None) if details else None
    logger.debug(f"feedback tokens [{provider} {model}]: prompt={usage.prompt_tokens} "
                 f"completion={usage.completion_tokens} reasoning={reasoning} total={usage.total_tokens}")


# ---------- Ollama (local) ----------
def _ollama(system: str, messages: list[dict], schema: type[T]) -> T:
    import ollama

    try:
        resp = ollama.chat(
            model=OLLAMA_MODEL,
            messages=[{"role": "system", "content": system}, *messages],
            format=schema.model_json_schema(),   # forces JSON matching the schema
            options={"temperature": 0.2},
        )
    except ollama.ResponseError as e:
        if e.status_code == 404:
            raise LLMError(f"Ollama model '{OLLAMA_MODEL}' not downloaded - run: ollama pull {OLLAMA_MODEL}",
                           500) from e
        raise LLMError(f"Ollama error {e.status_code}: {e.error}") from e
    except ConnectionError as e:
        raise LLMError("Ollama isn't running - open the Ollama app (or run `ollama serve`).", 500) from e
    try:
        return schema.model_validate_json(resp.message.content or "")
    except ValidationError as e:
        raise LLMError("The local model's answer didn't match the expected format. Try again "
                       "or use a bigger model (OLLAMA_MODEL).") from e
