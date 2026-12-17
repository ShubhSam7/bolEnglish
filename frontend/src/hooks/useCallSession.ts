"use client";

import { useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";

import { useStoredFlag } from "@/hooks/useBrowserState";
import { getIceServers } from "@/lib/api";

import {
  DATA_CHANNEL_NAME,
  RTVI_LABEL,
  RTVI_VERSION,
  type CallOptions,
  type CallServerMessage,
  type CallState,
  type CallSummary,
  type CaptionLine,
  type ClientMessageType,
  type FeedbackCard,
  type OfferResponse,
  type ServerRtviMessage,
} from "@/types/bolenglish";

const ICE_GATHER_TIMEOUT_MS = 3000;   // localhost gathers host candidates in well under this
const END_SUMMARY_TIMEOUT_MS = 20000; // wait this long for call_summary after End call
const PAUSE_AFTER_MS = 700;           // learner silent this long mid-turn = "thinking pause"
const SILENCE_LEVEL = 0.035;          // mic level below this counts as silence
const MAX_CAPTIONS = 60;
const CAPTIONS_KEY = "bol.captions";

export interface AudioLevels {
  /** 0..1 loudness of the learner's mic. */
  mic: number;
  /** 0..1 loudness of the tutor's voice. */
  tutor: number;
}

const rid = () => Math.random().toString(36).slice(2, 10);

function makeAudioElement(): HTMLAudioElement {
  const audio = new Audio();
  audio.autoplay = true;
  return audio;
}

function waitForIceGathering(pc: RTCPeerConnection, timeoutMs: number): Promise<void> {
  return new Promise((resolve) => {
    if (pc.iceGatheringState === "complete") return resolve();
    const timer = setTimeout(resolve, timeoutMs);
    pc.addEventListener("icegatheringstatechange", () => {
      if (pc.iceGatheringState === "complete") {
        clearTimeout(timer);
        resolve();
      }
    });
  });
}

function rms(analyser: AnalyserNode | null, buf: Float32Array<ArrayBuffer> | null): number {
  if (!analyser || !buf) return 0;
  analyser.getFloatTimeDomainData(buf);
  let sum = 0;
  for (let i = 0; i < buf.length; i++) sum += buf[i] * buf[i];
  return Math.min(1, Math.sqrt(sum / buf.length) * 4);
}

/**
 * One real-time practice call: WebRTC to the Pipecat bot (POST /api/offer), mic capture, tutor
 * audio playback, Web Audio levels for the visualizer, and the RTVI data channel (captions, turn
 * state, background feedback cards, after-call summary).
 */
export function useCallSession() {
  const router = useRouter();
  const [state, setState] = useState<CallState>("idle");
  const [error, setError] = useState<string | null>(null);
  const [muted, setMuted] = useState(false);
  const [captionsOn, setCaptionsOn] = useStoredFlag(CAPTIONS_KEY, false);
  const [captions, setCaptions] = useState<CaptionLine[]>([]);
  const [cards, setCards] = useState<FeedbackCard[]>([]);
  const [feedbackErrors, setFeedbackErrors] = useState(0);
  const [summary, setSummary] = useState<CallSummary | null>(null);
  const [startedAt, setStartedAt] = useState<number | null>(null);
  /** The saved call row (from call_started), for the scorecard link. */
  const [callId, setCallId] = useState<string | null>(null);
  const [learnerSpeaking, setLearnerSpeaking] = useState(false);
  const [learnerPaused, setLearnerPaused] = useState(false);

  const stateRef = useRef<CallState>("idle");
  const pcRef = useRef<RTCPeerConnection | null>(null);
  const dcRef = useRef<RTCDataChannel | null>(null);
  const micRef = useRef<MediaStream | null>(null);
  const ctxRef = useRef<AudioContext | null>(null);
  const micAnalyser = useRef<AnalyserNode | null>(null);
  const tutorAnalyser = useRef<AnalyserNode | null>(null);
  const micBuf = useRef<Float32Array<ArrayBuffer> | null>(null);
  const tutorBuf = useRef<Float32Array<ArrayBuffer> | null>(null);
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const endTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const lineId = useRef(0);
  const partialLine = useRef<number | null>(null);
  const tutorLine = useRef<number | null>(null);

  const go = useCallback((next: CallState) => {
    // While ending, only "idle" may follow (late speaking events must not revive the call).
    if (stateRef.current === "ending" && next !== "idle") return;
    stateRef.current = next;
    setState(next);
  }, []);

  // ---- captions preference (remembered across visits) ----
  const toggleCaptions = useCallback(() => setCaptionsOn(!captionsOn), [captionsOn, setCaptionsOn]);

  /** Current loudness, read by the visualizer every animation frame (no React re-render). */
  const getLevels = useCallback((): AudioLevels => ({
    mic: muted ? 0 : rms(micAnalyser.current, micBuf.current),
    tutor: rms(tutorAnalyser.current, tutorBuf.current),
  }), [muted]);

  // ---- teardown ----
  const teardown = useCallback(() => {
    if (endTimer.current) clearTimeout(endTimer.current);
    endTimer.current = null;
    try { dcRef.current?.close(); } catch { /* already closed */ }
    try { pcRef.current?.close(); } catch { /* already closed */ }
    micRef.current?.getTracks().forEach((t) => t.stop());
    ctxRef.current?.close().catch(() => {});
    if (audioRef.current) {
      audioRef.current.pause();
      audioRef.current.srcObject = null;
    }
    dcRef.current = pcRef.current = micRef.current = ctxRef.current = null;
    micAnalyser.current = tutorAnalyser.current = null;
    setLearnerSpeaking(false);
    setLearnerPaused(false);
    setMuted(false);
  }, []);

  const finish = useCallback(() => {
    teardown();
    go("idle");
    setStartedAt(null);
  }, [teardown, go]);

  const sendClientMessage = useCallback((t: ClientMessageType, d?: unknown) => {
    const dc = dcRef.current;
    if (!dc || dc.readyState !== "open") return false;
    dc.send(JSON.stringify({ label: RTVI_LABEL, type: "client-message", id: rid(), data: { t, d } }));
    return true;
  }, []);

  // ---- captions ----
  const pushLine = useCallback((who: CaptionLine["who"], text: string, partial: boolean) => {
    const id = ++lineId.current;
    setCaptions((lines) => [...lines, { id, who, text, partial }].slice(-MAX_CAPTIONS));
    return id;
  }, []);
  const updateLine = useCallback((id: number, patch: Partial<CaptionLine>, append = false) => {
    setCaptions((lines) => lines.map((l) => (l.id === id
      ? { ...l, ...patch, text: append && patch.text ? `${l.text} ${patch.text}` : (patch.text ?? l.text) }
      : l)));
  }, []);

  // ---- data channel messages ----
  const onServerMessage = useCallback((msg: CallServerMessage) => {
    switch (msg.type) {
      case "feedback_card":
        setCards((c) => [msg, ...c]);
        break;
      case "feedback_error":
        setFeedbackErrors((n) => n + 1);
        break;
      case "call_summary":
        setSummary(msg);
        if (stateRef.current === "ending") finish();
        break;
      case "call_started":
        setCallId(msg.call_id ?? null);
        break;
    }
  }, [finish]);

  const onMessage = useCallback((raw: string) => {
    let msg: ServerRtviMessage | { type: "signalling"; message?: { type?: string } };
    try { msg = JSON.parse(raw); } catch { return; }
    if (msg.type === "signalling") {
      if (msg.message?.type === "peerLeft") finish();
      return;
    }
    if ((msg as ServerRtviMessage).label !== RTVI_LABEL) return;
    const m = msg as ServerRtviMessage;
    switch (m.type) {
      case "bot-ready":
        go("listening");
        setStartedAt(Date.now());
        break;
      case "user-started-speaking":
        setLearnerSpeaking(true);
        tutorLine.current = null;
        if (stateRef.current !== "speaking") go("listening");
        break;
      case "user-stopped-speaking":
        setLearnerSpeaking(false);
        setLearnerPaused(false);
        go("thinking");
        break;
      case "bot-started-speaking":
        go("speaking");
        break;
      case "bot-stopped-speaking":
        go("listening");
        break;
      case "user-transcription":
        if (!m.data.final) {
          if (partialLine.current === null) partialLine.current = pushLine("learner", m.data.text, true);
          else updateLine(partialLine.current, { text: m.data.text });
        } else {
          if (partialLine.current !== null) updateLine(partialLine.current, { text: m.data.text, partial: false });
          else pushLine("learner", m.data.text, false);
          partialLine.current = null;
          tutorLine.current = null;
        }
        break;
      case "bot-tts-text":
        if (tutorLine.current === null) tutorLine.current = pushLine("tutor", m.data.text, false);
        else updateLine(tutorLine.current, { text: m.data.text }, true);
        break;
      case "error":
        if (m.data.fatal) setError(m.data.error);
        break;
      case "server-message":
        onServerMessage(m.data);
        break;
    }
  }, [finish, go, onServerMessage, pushLine, updateLine]);

  // ---- start / end ----
  const start = useCallback(async (opts: CallOptions) => {
    if (stateRef.current !== "idle") return;
    setError(null);
    setCaptions([]);
    setCards([]);
    setFeedbackErrors(0);
    setSummary(null);
    setCallId(null);
    partialLine.current = tutorLine.current = null;
    go("connecting");
    try {
      const mic = await navigator.mediaDevices.getUserMedia({
        audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true },
      });
      micRef.current = mic;

      const ctx = new AudioContext();
      ctxRef.current = ctx;
      const ma = ctx.createAnalyser();
      ma.fftSize = 1024;
      ctx.createMediaStreamSource(mic).connect(ma);   // analysis only, not to the speakers
      micAnalyser.current = ma;
      micBuf.current = new Float32Array(ma.fftSize);

      const audio = audioRef.current ?? makeAudioElement();
      audioRef.current = audio;

      // STUN/TURN from the backend: without TURN, calls on mobile data often never connect (docs/DEPLOY.md).
      const pc = new RTCPeerConnection({ iceServers: await getIceServers() });
      pcRef.current = pc;
      pc.addTransceiver(mic.getAudioTracks()[0], { direction: "sendrecv", streams: [mic] });
      pc.ontrack = (e) => {
        if (e.track.kind !== "audio") return;
        const stream = e.streams[0] ?? new MediaStream([e.track]);
        audio.srcObject = stream;      // Chrome also needs the element for WebAudio to get remote audio
        audio.play().catch(() => setError("Your browser blocked sound: click anywhere, then try again."));
        const ta = ctx.createAnalyser();
        ta.fftSize = 1024;
        ctx.createMediaStreamSource(stream).connect(ta);
        tutorAnalyser.current = ta;
        tutorBuf.current = new Float32Array(ta.fftSize);
      };
      pc.onconnectionstatechange = () => {
        if (["failed", "closed", "disconnected"].includes(pc.connectionState) && pcRef.current === pc) {
          if (stateRef.current !== "ending" && stateRef.current !== "idle") setError("The call connection dropped.");
          finish();
        }
      };

      const dc = pc.createDataChannel(DATA_CHANNEL_NAME, { ordered: true });
      dcRef.current = dc;
      dc.onopen = () => dc.send(JSON.stringify({
        label: RTVI_LABEL, type: "client-ready", id: rid(),
        data: { version: RTVI_VERSION, about: { library: "bolenglish-web", platform: "browser" } },
      }));
      dc.onmessage = (e) => onMessage(typeof e.data === "string" ? e.data : "");

      await pc.setLocalDescription(await pc.createOffer());
      await waitForIceGathering(pc, ICE_GATHER_TIMEOUT_MS);
      const res = await fetch("/api/offer", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ sdp: pc.localDescription?.sdp, type: "offer", requestData: opts }),
      });
      const body = await res.json().catch(() => ({}));
      if (res.status === 401) {                       // session expired: sign in again, then come back
        router.replace(`/login?next=${encodeURIComponent(window.location.pathname + window.location.search)}`);
        throw new Error("Please sign in to start a call.");
      }
      if (!res.ok) throw new Error(body.detail || `Server error ${res.status}`);
      if (pcRef.current !== pc) return;            // ended while connecting
      await pc.setRemoteDescription({ sdp: (body as OfferResponse).sdp, type: "answer" });
    } catch (e) {
      const msg = e instanceof Error ? e.message : String(e);
      setError(msg.includes("Permission") || msg.includes("NotAllowed")
        ? "Microphone permission is needed for the call." : msg);
      finish();
    }
  }, [finish, go, onMessage, router]);

  const end = useCallback(() => {
    const s = stateRef.current;
    if (s === "idle" || s === "ending") return;
    if (s === "connecting") return finish();
    go("ending");
    // Ask for the after-call summary; the server waits for unfinished feedback first.
    if (!sendClientMessage("end_call")) return finish();
    endTimer.current = setTimeout(finish, END_SUMMARY_TIMEOUT_MS);
  }, [finish, go, sendClientMessage]);

  /**
   * Forget a finished call (summary, cards, captions, id) so the page is fresh for the next one. Next.js keeps a
   * left page alive in the background and shows it again on return, so without this an ended call would still
   * be on screen, and its "open the scorecard" step would run again.
   */
  const reset = useCallback(() => {
    if (stateRef.current !== "idle") return;
    setSummary(null);
    setCallId(null);
    setCards([]);
    setCaptions([]);
    setFeedbackErrors(0);
    setError(null);
  }, []);

  const toggleMute = useCallback(() => {
    const track = micRef.current?.getAudioTracks()[0];
    if (!track) return;
    track.enabled = !track.enabled;   // a disabled track sends silence; the call stays up
    setMuted(!track.enabled);
  }, []);

  // ---- learner "thinking pause": speaking turn open, but the mic has gone quiet ----
  useEffect(() => {
    if (!learnerSpeaking) return;
    let quietSince: number | null = null;
    const timer = setInterval(() => {
      const level = rms(micAnalyser.current, micBuf.current);
      if (level < SILENCE_LEVEL) {
        quietSince ??= Date.now();
        setLearnerPaused(Date.now() - quietSince > PAUSE_AFTER_MS);
      } else {
        quietSince = null;
        setLearnerPaused(false);
      }
    }, 120);
    return () => clearInterval(timer);
  }, [learnerSpeaking]);

  // ---- keyboard: Space = mute, C = captions ----
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement | null;
      if (e.repeat || e.metaKey || e.ctrlKey || e.altKey) return;
      // Typing fields keep their keys. Buttons don't: the dock blurs after clicks, so a focused
      // button never turns Space into "end call".
      if (t && (t.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(t.tagName))) return;
      if (e.code === "Space" && pcRef.current) {
        e.preventDefault();
        toggleMute();
      } else if (e.key === "c" || e.key === "C") {
        toggleCaptions();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [toggleMute, toggleCaptions]);

  // ---- leaving the page (or Next hiding it on navigation) ends the call ----
  useEffect(() => () => {
    teardown();
    stateRef.current = "idle";
    setState("idle");
    setStartedAt(null);
  }, [teardown]);

  return {
    state, error, muted, captionsOn, captions, cards, feedbackErrors, summary, startedAt, callId,
    learnerSpeaking, learnerPaused, inCall: state !== "idle",
    start, end, reset, toggleMute, toggleCaptions, getLevels,
  };
}

export type CallSession = ReturnType<typeof useCallSession>;
