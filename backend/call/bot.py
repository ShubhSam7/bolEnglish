"""The call pipeline (fast loop), built with Pipecat.

    browser mic -> SmallWebRTC -> [audio tap] -> Sarvam STT (streaming, verbatim)
      -> user turn (Silero VAD + smart-turn end-of-turn, patient with thinking pauses)
      -> reply LLM (Groq gpt-oss-120b or Gemini Flash-Lite; streamed, short, at most one recast)
      -> Sarvam TTS -> browser

The audio tap keeps recent input audio; when a learner turn ends, `CallSession` cuts that turn
out and runs the slow feedback loop in the background (see session.py).
"""
from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass

from loguru import logger
from pipecat.audio.turn.smart_turn.base_smart_turn import SmartTurnParams
from pipecat.audio.turn.smart_turn.local_smart_turn_v3 import LocalSmartTurnAnalyzerV3
from pipecat.audio.vad.silero import SileroVADAnalyzer
from pipecat.audio.vad.vad_analyzer import VADParams
from pipecat.frames.frames import InputAudioRawFrame, LLMRunFrame, LLMUpdateSettingsFrame
from pipecat.observers.user_bot_latency_observer import UserBotLatencyObserver
from pipecat.pipeline.llm_switcher import LLMSwitcher
from pipecat.pipeline.pipeline import Pipeline
from pipecat.pipeline.service_switcher import ServiceSwitcherStrategyFailover
from pipecat.pipeline.worker import PipelineParams, PipelineWorker
from pipecat.processors.aggregators.llm_context import LLMContext
from pipecat.processors.aggregators.llm_response_universal import (
    LLMContextAggregatorPair,
    LLMUserAggregatorParams,
)
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor
from pipecat.services.sarvam.stt import SarvamRealtimeSTTService
from pipecat.services.sarvam.tts import SarvamTTSService
from pipecat.transcriptions.language import Language
from pipecat.transports.base_transport import TransportParams
from pipecat.transports.smallwebrtc.transport import SmallWebRTCTransport
from pipecat.turns.user_stop.turn_analyzer_user_turn_stop_strategy import (
    TurnAnalyzerUserTurnStopStrategy,
)
from pipecat.turns.user_turn_strategies import UserTurnStrategies, default_user_turn_start_strategies
from pipecat.utils.errors import ErrorCategory
from pipecat.workers.runner import WorkerRunner

from backend.app import config, llm, services, store, tutor, tutors

from .latency import latency_record, latency_summary
from .reminder import ReminderQueue, drillable, make_reminder_speaker
from .reply_guard import make_reply_guard
from .session import AudioRing, CallSession, trim_messages

PRE_ROLL_SECS = 0.6     # turn-start fires a little after speech starts; keep the first word
GREETING = ("[The call has just connected. Greet the learner warmly in one short sentence and "
            "ask one easy opening question that fits the scenario.]")
GREETINGS = {
    "sprint": "[The call has just connected. Greet the learner in a few words, then give the sprint prompt "
              "and tell them to start speaking.]",
    "mission": "[The call has just connected. Greet the learner in your role in one short sentence and "
               "open the mission with one easy question towards its first objective.]",
}


def greeting(mode: str) -> str:
    return GREETINGS.get(mode, GREETING)


@dataclass
class CallMemory:
    """Who is on the call and what we know about them (None for anonymous/test calls)."""
    user: dict                 # {"id", "name", "email"} from backend.app.auth
    call_id: str               # row in the calls table
    history: dict              # store.learner_history(): last 30 days, before this call
    profile: dict | None = None   # store.get_profile(): onboarding topics, level, daily goal


class AudioTap(FrameProcessor):
    """Copies learner audio into a ring buffer and passes every frame on unchanged."""

    def __init__(self, ring: AudioRing):
        super().__init__()
        self.ring = ring

    async def process_frame(self, frame, direction: FrameDirection):
        await super().process_frame(frame, direction)
        if isinstance(frame, InputAudioRawFrame):
            self.ring.add(frame.audio, frame.sample_rate)
        await self.push_frame(frame, direction)


_gemini_key = services.gemini_key
reply_providers = services.reply_providers      # failover order; also what the services log line reports


def require_keys() -> None:
    llm_key = (("GROQ_API_KEY", config.GROQ_API_KEY) if config.CALL_LLM_PROVIDER == "groq"
               else ("GEMINI_API_KEY", _gemini_key()))
    voice_keys = {"elevenlabs": ("ELEVENLABS_API_KEY", config.ELEVENLABS_API_KEY),
                  "sarvam": ("SARVAM_API_KEY", config.SARVAM_API_KEY)}
    needed = {voice_keys[services.call_stt()], voice_keys[services.call_tts()], llm_key}
    missing = sorted(k for k, v in needed if not v)
    if missing:
        raise RuntimeError(f"Voice call needs {' and '.join(missing)} in .env")


def make_stt():
    """Live speech-to-text. Both providers leave turn-taking to our VAD + smart-turn (manual commit)."""
    if services.call_stt() == "elevenlabs":
        from pipecat.services.elevenlabs.stt import CommitStrategy, ElevenLabsRealtimeSTTService
        return ElevenLabsRealtimeSTTService(
            api_key=config.ELEVENLABS_API_KEY, commit_strategy=CommitStrategy.MANUAL,
            settings=ElevenLabsRealtimeSTTService.Settings(
                model=config.ELEVENLABS_REALTIME_MODEL, language=Language.EN, no_verbatim=False))
    return SarvamRealtimeSTTService(
        api_key=config.SARVAM_API_KEY,
        endpointing="manual",   # our VAD + smart-turn decide when the learner is done
        settings=SarvamRealtimeSTTService.Settings(language=Language.EN_IN, mode=config.SARVAM_STT_MODE),
    )


def make_tts(tutor_id: str | None):
    """The tutor's voice: the chosen tutor's ElevenLabs voice, or the configured Sarvam voice."""
    if services.call_tts() == "elevenlabs":
        from pipecat.services.elevenlabs.tts import ElevenLabsTTSService
        return ElevenLabsTTSService(
            api_key=config.ELEVENLABS_API_KEY,
            settings=ElevenLabsTTSService.Settings(model=config.ELEVENLABS_TTS_MODEL,
                                                   voice=tutors.get(tutor_id)["voice_id"],
                                                   language=Language.EN, speed=config.ELEVENLABS_TTS_SPEED))
    return SarvamTTSService(
        api_key=config.SARVAM_API_KEY,
        settings=SarvamTTSService.Settings(model=config.SARVAM_TTS_MODEL, voice=config.SARVAM_TTS_VOICE,
                                           language=Language.EN_IN, pace=config.SARVAM_TTS_PACE),
    )


def _groq_llm(system: str):
    from pipecat.services.groq.llm import GroqLLMService
    return GroqLLMService(api_key=config.GROQ_API_KEY, settings=GroqLLMService.Settings(
        model=config.GROQ_MODEL, system_instruction=system, temperature=0.7,
        max_tokens=400,           # includes the model's reasoning tokens
        reasoning_effort=config.GROQ_REASONING_EFFORT))


def _gemini_llm(system: str):
    from pipecat.services.google.llm import GoogleLLMService
    return GoogleLLMService(api_key=_gemini_key(), settings=GoogleLLMService.Settings(
        model=config.GEMINI_CALL_MODEL, system_instruction=system, temperature=0.7,
        max_tokens=400,           # thinking counts too: 150 cut a reply to "Oh, you have" (R12)
        thinking=GoogleLLMService.ThinkingConfig(thinking_level=config.GEMINI_THINKING_LEVEL)))


def make_reply_llms(system: str) -> list:
    """The fast loop's LLMs: short streamed replies. Groq by default, Gemini as its backup."""
    return [{"groq": _groq_llm, "gemini": _gemini_llm}[p](system) for p in reply_providers()]


def is_rate_limit(error) -> bool:
    """A 429 / quota error. Pipecat counts these as recoverable, so its stock failover never switches."""
    text = str(getattr(error, "error", "")).lower()
    return (getattr(error, "category", None) in (ErrorCategory.RATE_LIMIT, ErrorCategory.QUOTA)
            or "429" in text or "rate limit" in text)


class FailoverOn429(ServiceSwitcherStrategyFailover):
    """Switch reply models when the active one is rate limited. Groq's free tier returns 429 once its daily
    token budget is spent (R11) and stays that way for hours, so the limited model is marked unusable for
    the rest of the call; the stock failover then moves to the next model in the list."""

    async def handle_error(self, error):
        failed = error.processor or self.active_service
        if failed.is_usable and is_rate_limit(error):
            exc = getattr(error, "exception", None)
            reason = llm.rate_limit_detail(exc) if exc else error.error
            logger.warning(f"{failed.name} is rate limited; switching the reply model for this call. Reason: {reason}")
            await failed.set_usable(False)
        return await super().handle_error(error)


def build_call(webrtc_connection, request_data: dict | None = None,
               memory: CallMemory | None = None) -> tuple[PipelineWorker, CallSession]:
    """Wire up the pipeline and its event handlers; nothing connects until the worker runs."""
    opts = tutor.normalize_call_options(request_data, memory.profile if memory else None)
    scenario, level, mode = opts["scenario"], opts["level"], opts["mode"]
    practice = opts["practice"]
    if not practice and memory:
        practice = tutor.practice_from_history(memory.history)   # recurring, not yet improving

    transport = SmallWebRTCTransport(
        webrtc_connection=webrtc_connection,
        params=TransportParams(audio_in_enabled=True, audio_out_enabled=True),
    )
    stt = make_stt()
    base_prompt = tutor.reply_prompt(scenario, level, practice, mode=mode, topic=opts["topic"],
                                     prompt=opts["prompt"], interests=opts["interests"], tutor=opts["tutor"])
    if memory:
        first_name = (memory.user.get("name") or "").split(" ")[0]
        if first_name:
            base_prompt += f"\nThe learner's name is {first_name}."
        base_prompt += tutor.history_section(memory.history)
    llms = make_reply_llms(base_prompt)
    llm_stage = llms[0] if len(llms) == 1 else LLMSwitcher(llms=llms, strategy_type=FailoverOn429)
    tts = make_tts(opts["tutor"])

    context = LLMContext()
    aggregators = LLMContextAggregatorPair(
        context,
        user_params=LLMUserAggregatorParams(
            vad_analyzer=SileroVADAnalyzer(params=VADParams(stop_secs=config.VAD_STOP_SECS)),
            user_turn_strategies=UserTurnStrategies(
                start=default_user_turn_start_strategies(),
                stop=[TurnAnalyzerUserTurnStopStrategy(turn_analyzer=LocalSmartTurnAnalyzerV3(
                    params=SmartTurnParams(stop_secs=config.TURN_STOP_SECS)))],
            ),
        ),
    )
    user_agg, assistant_agg = aggregators.user(), aggregators.assistant()

    ring = AudioRing()
    reminders = ReminderQueue()
    speaker = make_reminder_speaker(reminders, on_drill_change=lambda: refresh_system())
    pipeline = Pipeline([transport.input(), AudioTap(ring), stt, user_agg, llm_stage,
                         make_reply_guard(), speaker, tts, transport.output(), assistant_agg])
    latency_observer = UserBotLatencyObserver()      # per-turn breakdown (needs enable_metrics)
    worker = PipelineWorker(pipeline, params=PipelineParams(enable_metrics=True,
                                                            enable_usage_metrics=True),
                            observers=[latency_observer])

    # The reply model's system prompt = base + this call's mistakes so far, refreshed after every
    # feedback card, so it can answer "what mistakes have I made?". Repeat reminders are NOT left to
    # the model (it ignored them, R10): the bot speaks them itself, see reminder.py.
    def compose_system() -> str:
        return tutor.call_system_prompt(base_prompt, session.summary()["top_mistakes"], reminders.drill)

    async def refresh_system() -> None:
        # One update per reply model: a switcher delivers updates addressed to a member even while it is
        # inactive, so the backup already has the current prompt when it takes over.
        system = compose_system()
        await worker.queue_frames([LLMUpdateSettingsFrame(
            delta=type(s).Settings(system_instruction=system), service=s) for s in llms])

    retried = {"turn": False}      # at most one re-run per learner turn after a failover

    if isinstance(llm_stage, LLMSwitcher):
        @llm_stage.strategy.event_handler("on_service_switched")
        async def _switched(strategy, service):
            logger.warning(f"reply model is now {service.name}")
            if not retried["turn"]:
                retried["turn"] = True
                await worker.queue_frames([LLMRunFrame()])   # answer the turn whose reply failed

    def background(coro, what: str) -> None:
        """Run DB writes off the call's path; a failed save is logged, never breaks the call."""
        async def guarded():
            try:
                await coro
            except Exception:  # noqa: BLE001
                logger.exception(f"{what} failed")
        task = asyncio.create_task(guarded())
        session._tasks.add(task)
        task.add_done_callback(session._tasks.discard)

    async def send(msg: dict) -> None:
        await worker.rtvi.send_server_message(msg)
        if msg.get("type") == "feedback_card":
            await refresh_system()
            if memory:
                row = {**msg, "tutor_reply": session.replies.get(msg["turn"])}
                background(asyncio.to_thread(store.save_card, memory.call_id, memory.user["id"], row), "save card")

    saved = {"done": False}

    async def save_summary() -> None:
        """Store the summary once, when the learner ends the call or the connection drops."""
        if not memory or saved["done"]:
            return
        saved["done"] = True
        await session.drain(timeout=15)
        await asyncio.to_thread(store.finish_call, memory.call_id, session.summary(),
                                latency_summary(session.latencies))
        if session.replies:   # replies that arrived after their feedback card was saved
            await asyncio.to_thread(store.save_replies, memory.call_id, dict(session.replies))
        await asyncio.to_thread(store.purge_old, memory.user["id"])   # keep 30 days; off the call's start path

    async def on_repeat(m: dict) -> None:
        """The learner made this mistake again: the tutor says the right form once, before its next reply."""
        if not drillable(m["original"], m["corrected"]):
            logger.info(f"repeat not drilled (only deletes words): {m['original']!r} -> {m['corrected']!r}")
            return
        logger.info(f"repeat reminder queued: {m['original']!r} -> {m['corrected']!r}")
        reminders.queue(m["original"], m["corrected"])

    session = CallSession(send=send, on_repeat=on_repeat, scenario=scenario, level=level,
                          keep_audio=config.KEEP_CALL_AUDIO)
    turn_start = {"t": None}

    @latency_observer.event_handler("on_latency_breakdown")
    async def _latency(observer, breakdown):
        record = latency_record(session._turn_no, breakdown)
        if record:
            session.latencies.append(record)
            logger.info(f"latency turn {record['turn']}: {record['total_ms']} ms "
                        f"(eot {record['eot_ms']}, llm {record['llm_ttfb_ms']}, tts {record['tts_ttfb_ms']})")

    @user_agg.event_handler("on_user_turn_started")
    async def _turn_started(aggregator, strategy):
        turn_start["t"] = time.monotonic()

    @user_agg.event_handler("on_user_turn_stopped")
    async def _turn_stopped(aggregator, strategy, message):
        end = time.monotonic()
        start = (turn_start["t"] or end - 10) - PRE_ROLL_SECS
        pcm, rate = ring.slice(start, end)
        session.on_user_turn(message.content or "", pcm, rate)
        reminders.on_user_turn_end()             # the reply to this turn opens with any queued reminder
        retried["turn"] = False
        logger.debug(f"user turn ended; reminder armed={reminders.armed}")

    @assistant_agg.event_handler("on_assistant_turn_stopped")
    async def _assistant_done(aggregator, message):
        session.add_assistant(message.content or "")
        trimmed = trim_messages(context.messages)
        if len(trimmed) < len(context.messages):
            context.set_messages(trimmed)       # cap tokens per reply (R12)

    @worker.rtvi.event_handler("on_client_message")
    async def _client_message(rtvi, message):
        if message.type == "end_call":
            # Let feedback for the last turns finish, then send the after-call summary.
            await session.drain(timeout=15)
            # call_id lets the browser open the saved scorecard (/report/<id>); None without an account.
            await send({**session.summary(), "call_id": memory.call_id if memory else None})
            background(save_summary(), "save summary")

    @transport.event_handler("on_client_connected")
    async def _connected(transport, client):
        logger.info(f"call {session.session_id} connected ({scenario}, {level}, {mode}, tutor {opts['tutor']})")
        logger.info(f"services: {services.describe()}")
        await send({"type": "call_started", "session_id": session.session_id,
                    "call_id": memory.call_id if memory else None})
        warm = asyncio.create_task(session.warm_up())       # first feedback card ~5 s faster
        session._tasks.add(warm)
        warm.add_done_callback(session._tasks.discard)
        context.add_message({"role": "user", "content": greeting(mode)})
        await worker.queue_frames([LLMRunFrame()])

    @transport.event_handler("on_client_disconnected")
    async def _disconnected(transport, client):
        logger.info(f"call {session.session_id} ended after {len(session.cards)} feedback cards")
        background(save_summary(), "save summary")   # if the learner just closed the tab
        await worker.cancel()

    return worker, session


async def load_memory(user: dict, request_data: dict | None) -> CallMemory | None:
    """Last 30 days for this learner, their onboarding profile, and a new call row. A database problem
    means a call without memory, not a failed call."""
    try:
        t0 = time.perf_counter()
        # Profile and history at the same time (both cached briefly in store); the 30-day purge runs after the call.
        profile, history = await asyncio.gather(asyncio.to_thread(store.get_profile, user["id"]),
                                                asyncio.to_thread(store.learner_history, user["id"]))
        opts = tutor.normalize_call_options(request_data, profile)
        call_id = await asyncio.to_thread(store.create_call, user["id"], opts["scenario"], opts["level"],
                                          opts["mode"], opts["topic"])
        logger.info(f"memory for {user['id']}: {history['calls']} calls, {len(history['patterns'])} patterns "
                    f"in {(time.perf_counter() - t0) * 1000:.0f} ms")
        return CallMemory(user=user, call_id=call_id, history=history, profile=profile)
    except Exception:  # noqa: BLE001
        logger.exception("could not load learner memory; continuing without it")
        return None


async def run_bot(webrtc_connection, request_data: dict | None = None, user: dict | None = None) -> None:
    memory = await load_memory(user, request_data) if user else None
    worker, _ = build_call(webrtc_connection, request_data, memory)
    runner = WorkerRunner(handle_sigint=False)
    await runner.add_workers(worker)
    await runner.run()
