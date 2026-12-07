"""One function, `structured()`, that asks an LLM for JSON matching a Pydantic model.

Providers (LLM_PROVIDER in .env):
  gemini     - Google Gemini, free tier available (GEMINI_API_KEY)   <- default if no Claude key
  anthropic  - Claude API (ANTHROPIC_API_KEY)
Later you can add "local" here for your own fine-tuned model (Phase 4).
"""
import os
from typing import TypeVar

from pydantic import BaseModel, ValidationError

from . import config  # noqa: F401  (loads .env before we read settings)

T = TypeVar("T", bound=BaseModel)

GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")  # check Google's model list for the current Flash
ANTHROPIC_MODEL = os.getenv("TUTOR_MODEL", "claude-opus-5-5")


class LLMError(Exception):
    def __init__(self, message: str, status: int = 502):
        super().__init__(message)
        self.status = status


def provider() -> str:
    p = os.getenv("LLM_PROVIDER", "").strip().lower()
    if p:
        return p
    if os.getenv("ANTHROPIC_API_KEY"):
        return "anthropic"
    if os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY"):
        return "gemini"
    raise LLMError("No LLM key found: put GEMINI_API_KEY (free, from Google AI Studio) "
                   "or ANTHROPIC_API_KEY in .env", 500)


def structured(system: str, messages: list[dict], schema: type[T], effort: str = "low") -> T:
    """messages: [{"role": "user"|"assistant", "content": str}, ...] ending with a user turn."""
    p = provider()
    if p == "gemini":
        return _gemini(system, messages, schema)
    if p == "anthropic":
        return _anthropic(system, messages, schema, effort)
    raise LLMError(f"Unknown LLM_PROVIDER '{p}' (use gemini or anthropic)", 500)


# ---------- Gemini ----------
_gclient = None


def _gemini(system: str, messages: list[dict], schema: type[T]) -> T:
    global _gclient
    from google import genai
    from google.genai import errors, types

    if _gclient is None:
        _gclient = genai.Client()  # reads GEMINI_API_KEY
    contents = [types.Content(role="model" if m["role"] == "assistant" else "user",
                              parts=[types.Part(text=m["content"])]) for m in messages]
    try:
        resp = _gclient.models.generate_content(
            model=GEMINI_MODEL, contents=contents,
            config=types.GenerateContentConfig(
                system_instruction=system,
                response_mime_type="application/json",
                response_schema=schema,
                temperature=0.2,
            ),
        )
    except errors.ClientError as e:
        if e.code == 429:
            raise LLMError("Gemini rate/quota limit reached - wait a minute (free tier limits).", 429)
        if e.code in (400, 401, 403) and "key" in str(e).lower():
            raise LLMError("Gemini API key is invalid - check GEMINI_API_KEY in .env", 500)
        raise LLMError(f"Gemini error {e.code}: {e.message}")
    except errors.ServerError as e:
        raise LLMError(f"Gemini server error {e.code} - try again.")
    if isinstance(resp.parsed, schema):
        return resp.parsed
    try:
        return schema.model_validate_json(resp.text or "")
    except ValidationError:
        raise LLMError("The model's answer was malformed or blocked. Please try again.")


# ---------- Claude ----------
_aclient = None


def _anthropic(system: str, messages: list[dict], schema: type[T], effort: str) -> T:
    global _aclient
    import anthropic

    if _aclient is None:
        _aclient = anthropic.Anthropic()
    try:
        resp = _aclient.beta.messages.parse(
            model=ANTHROPIC_MODEL, max_tokens=16000, system=system, messages=messages,
            output_format=schema, output_config={"effort": effort},
            # If a safety classifier declines, the API retries on a fallback model automatically.
            betas=["server-side-fallback-2026-07-01"], fallbacks="default",
        )
    except anthropic.AuthenticationError:
        raise LLMError("Claude API key is invalid - check ANTHROPIC_API_KEY in .env", 500)
    except anthropic.RateLimitError:
        raise LLMError("Rate limited by the Claude API - wait a moment and retry.", 429)
    except anthropic.APIStatusError as e:
        raise LLMError(f"Claude API error {e.status_code}: {e.message}")
    except anthropic.APIConnectionError:
        raise LLMError("Couldn't reach the Claude API - check your internet connection.")
    if resp.stop_reason == "refusal":
        raise LLMError("The model declined this message. Try rephrasing it.")
    if resp.stop_reason == "max_tokens" or resp.parsed_output is None:
        raise LLMError("The answer was cut off or malformed. Please try again.")
    return resp.parsed_output
