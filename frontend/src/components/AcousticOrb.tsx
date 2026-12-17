"use client";

import { useEffect, useRef } from "react";

import { useTheme } from "@/components/ThemeProvider";
import type { AudioLevels } from "@/hooks/useCallSession";
import { withAlpha } from "@/lib/theme";
import type { CallState } from "@/types/bolenglish";

interface Props {
  state: CallState;
  getLevels: () => AudioLevels;
  learnerSpeaking: boolean;
  learnerPaused: boolean;
  muted: boolean;
  size?: number;
}

const POINTS = 128;
const TAU = Math.PI * 2;

/**
 * Hairline ring visualizer driven by real audio levels, drawn in the active theme's ink and accent.
 *   idle        a still ring
 *   connecting  a short arc travelling round the ring
 *   listening   the ring breathes with the learner's mic (accent colour while they speak)
 *   pause       dashed, slowly turning ring while the learner thinks mid-sentence
 *   thinking    three dots orbiting while the tutor prepares a reply
 *   speaking    a radial waveform shaped by the tutor's voice
 */
export function AcousticOrb({ state, getLevels, learnerSpeaking, learnerPaused, muted, size = 288 }: Props) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const { colors } = useTheme();
  // Props change at human speed; the draw loop reads them from a ref instead of restarting.
  const live = useRef({ state, getLevels, learnerSpeaking, learnerPaused, muted, colors });
  useEffect(() => {
    live.current = { state, getLevels, learnerSpeaking, learnerPaused, muted, colors };
  });

  useEffect(() => {
    const canvas = canvasRef.current;
    const ctx = canvas?.getContext("2d");
    if (!canvas || !ctx) return;
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    canvas.width = size * dpr;
    canvas.height = size * dpr;
    ctx.scale(dpr, dpr);

    const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const c = size / 2;
    const base = size * 0.3;
    let mic = 0, tutor = 0, raf = 0;

    const ring = (r: number, color: string, width = 1, dash: number[] = [], rot = 0) => {
      ctx.save();
      ctx.translate(c, c);
      ctx.rotate(rot);
      ctx.setLineDash(dash);
      ctx.strokeStyle = color;
      ctx.lineWidth = width;
      ctx.beginPath();
      ctx.arc(0, 0, r, 0, TAU);
      ctx.stroke();
      ctx.restore();
    };

    const draw = (now: number) => {
      const t = reduceMotion ? 0 : now / 1000;
      const { state, getLevels, learnerSpeaking, learnerPaused, muted, colors } = live.current;
      const ink = (a: number) => withAlpha(colors.text, a);
      const accent = (a: number) => withAlpha(colors.accent, a);
      const lv = getLevels();
      mic += (lv.mic - mic) * 0.25;           // smooth so the ring doesn't jitter
      tutor += (lv.tutor - tutor) * 0.3;
      // The tutor portrait inside the ring opens its mouth with this (CSS variable, no React re-render).
      canvas.parentElement?.style.setProperty("--talk", state === "speaking" ? Math.min(1, tutor * 2.5).toFixed(3) : "0");
      ctx.clearRect(0, 0, size, size);

      // Faint outer guide ring is always there: the "instrument" frame.
      ring(base * 1.42, ink(0.05));

      if (state === "idle" || state === "ending") {
        ring(base, ink(state === "ending" ? 0.22 : 0.16), 1);
      } else if (state === "connecting") {
        ring(base, ink(0.08));
        ctx.save();
        ctx.translate(c, c);
        ctx.strokeStyle = ink(0.7);
        ctx.lineWidth = 1.5;
        ctx.lineCap = "round";
        ctx.beginPath();
        ctx.arc(0, 0, base, t * 3, t * 3 + 0.7);
        ctx.stroke();
        ctx.restore();
      } else if (state === "thinking") {
        ring(base, ink(0.12));
        for (let i = 0; i < 3; i++) {
          const a = t * 2.2 + (i * TAU) / 3;
          ctx.fillStyle = ink(0.75 - i * 0.2);
          ctx.beginPath();
          ctx.arc(c + Math.cos(a) * base, c + Math.sin(a) * base, 2.4, 0, TAU);
          ctx.fill();
        }
      } else if (state === "speaking") {
        // Radial waveform: each point pushed out by the tutor's level and a slow travelling wave.
        const amp = 4 + tutor * base * 0.45;
        ctx.beginPath();
        for (let i = 0; i <= POINTS; i++) {
          const a = (i / POINTS) * TAU;
          const wave = Math.sin(a * 6 + t * 5) * 0.5 + Math.sin(a * 11 - t * 3.3) * 0.3 + Math.sin(a * 3 + t * 1.7) * 0.2;
          const r = base + wave * amp;
          const x = c + Math.cos(a) * r, y = c + Math.sin(a) * r;
          if (i === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
        }
        ctx.strokeStyle = ink(0.85);
        ctx.lineWidth = 1.25;
        ctx.stroke();
        ring(base, ink(0.08));
      } else {
        // listening
        if (learnerSpeaking && learnerPaused) {
          ring(base, ink(0.35), 1, [3, 7], t * 0.4);
        } else if (learnerSpeaking && !muted) {
          const r = base + mic * base * 0.35;
          ring(r, accent(0.55 + mic * 0.45), 1.5);
          ring(base, ink(0.08));
        } else {
          const breathe = muted ? 0 : Math.sin(t * 1.6) * 2 + mic * 10;
          ring(base + breathe, ink(muted ? 0.12 : 0.28), 1, muted ? [2, 6] : []);
        }
      }
      raf = requestAnimationFrame(draw);
    };
    raf = requestAnimationFrame(draw);
    return () => cancelAnimationFrame(raf);
  }, [size]);

  return (
    <canvas
      ref={canvasRef}
      style={{ width: size, height: size }}
      role="img"
      aria-label={`Call visualizer: ${state}`}
    />
  );
}
