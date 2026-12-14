"""Reply-model failover: a Groq 429 moves the call to Gemini; other errors don't (no network)."""
import asyncio

from pipecat.frames.frames import ErrorFrame
from pipecat.utils.errors import ErrorCategory

from backend.app import config
from backend.call import bot


class FakeLLM:
    def __init__(self, name):
        self.name, self.is_usable, self.queued = name, True, []

    async def set_usable(self, is_usable):
        self.is_usable = is_usable

    async def queue_frame(self, frame):
        self.queued.append(frame)


def error(processor, text, category=None):
    e = ErrorFrame(error=text, category=category)
    e.processor = processor
    return e


def test_rate_limit_switches_to_the_backup_and_writes_off_the_limited_model():
    groq, gemini = FakeLLM("groq"), FakeLLM("gemini")
    strategy = bot.FailoverOn429([groq, gemini])
    switched = asyncio.run(strategy.handle_error(
        error(groq, "Error code: 429 - Rate limit reached for model on tokens per day", ErrorCategory.RATE_LIMIT)))
    assert switched is gemini and strategy.active_service is gemini and not groq.is_usable


def test_other_errors_do_not_switch():
    groq, gemini = FakeLLM("groq"), FakeLLM("gemini")
    strategy = bot.FailoverOn429([groq, gemini])
    assert asyncio.run(strategy.handle_error(error(groq, "LLM completion timeout"))) is None
    assert strategy.active_service is groq and groq.is_usable


def test_backup_failing_too_cannot_loop_back_to_the_written_off_model():
    groq, gemini = FakeLLM("groq"), FakeLLM("gemini")
    strategy = bot.FailoverOn429([groq, gemini])
    asyncio.run(strategy.handle_error(error(groq, "429", ErrorCategory.RATE_LIMIT)))
    assert asyncio.run(strategy.handle_error(error(gemini, "429", ErrorCategory.RATE_LIMIT))) is None


def test_is_rate_limit_reads_category_or_text():
    assert bot.is_rate_limit(error(None, "x", ErrorCategory.QUOTA))
    assert bot.is_rate_limit(error(None, "Error code: 429 - too many"))
    assert not bot.is_rate_limit(error(None, "Error code: 401 - invalid key", ErrorCategory.AUTHENTICATION))


def test_reply_providers_put_the_configured_one_first_and_need_a_key(monkeypatch):
    monkeypatch.setattr(config, "CALL_LLM_PROVIDER", "groq")
    monkeypatch.setattr(config, "GROQ_API_KEY", "g")
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    assert bot.reply_providers() == ["groq", "gemini"]
    monkeypatch.delenv("GEMINI_API_KEY")
    assert bot.reply_providers() == ["groq"]
    monkeypatch.setattr(config, "CALL_LLM_PROVIDER", "gemini")
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    assert bot.reply_providers() == ["gemini", "groq"]
