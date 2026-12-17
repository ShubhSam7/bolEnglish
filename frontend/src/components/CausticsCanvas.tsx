"use client";

import { useEffect, useRef } from "react";

import { WATER, type ThemeId } from "@/lib/theme";

/**
 * Pool-floor caustics: Worley light cells (~150 px) drifting with time, plus expanding ripple rings from the
 * pointer (a wake when it moves fast, a stronger drop on tap) and one opening drop on mount.
 *
 * - WebGL2 fragment shader; a low-resolution Canvas2D version of the same maths where WebGL2 is missing.
 * - Pauses when off-screen (IntersectionObserver) or when the tab is hidden.
 * - prefers-reduced-motion: one calm still frame, no ripples.
 * - audioLevel (0..1, or a getter read every frame) gently speeds up and brightens the water during a call.
 * - Pointer events are read from the parent element, so content laid over the water still makes ripples.
 */
interface Props {
  theme: ThemeId;
  interactive?: boolean;
  audioLevel?: number | (() => number);
  className?: string;
}

const MAX_RIPPLES = 12;
const CELL = 150;                 // CSS px per caustic cell
const WAKE_SPEED = 0.25;          // px/ms before a moving pointer leaves a wake
const WAKE_INTERVAL = 70;         // ms between wake drops
const TAP_STRENGTH = 1.4;
const RIPPLE_LIFE = 3.2;          // s

const VERT = `#version 300 es
in vec2 p;
void main() { gl_Position = vec4(p, 0.0, 1.0); }`;

const FRAG = `#version 300 es
precision highp float;
uniform vec2 uRes;
uniform float uTime;
uniform float uScale;
uniform float uEnergy;
uniform float uStrength;
uniform vec3 uFloor;
uniform vec3 uLight;
uniform vec3 uRipple;
uniform vec4 uRipples[${MAX_RIPPLES}];
out vec4 outColor;

vec2 hash2(vec2 p) {
  p = vec2(dot(p, vec2(127.1, 311.7)), dot(p, vec2(269.5, 183.3)));
  return fract(sin(p) * 43758.5453);
}

// Distance to the nearest cell edge (F2 - F1): small along the bright caustic lines.
float edge(vec2 p, float t) {
  vec2 i = floor(p);
  vec2 f = fract(p);
  float d1 = 8.0, d2 = 8.0;
  for (int y = -1; y <= 1; y++) {
    for (int x = -1; x <= 1; x++) {
      vec2 g = vec2(float(x), float(y));
      vec2 h = hash2(i + g);
      vec2 r = g + 0.5 + 0.42 * sin(t + 6.2831 * h) - f;
      float d = dot(r, r);
      if (d < d1) { d2 = d1; d1 = d; } else if (d < d2) { d2 = d; }
    }
  }
  return sqrt(d2) - sqrt(d1);
}

void main() {
  vec2 frag = gl_FragCoord.xy / uScale;          // CSS px, origin bottom-left
  vec2 disp = vec2(0.0);
  float ring = 0.0;
  for (int k = 0; k < ${MAX_RIPPLES}; k++) {
    vec4 r = uRipples[k];
    if (r.w <= 0.0) continue;
    float age = uTime - r.z;
    if (age < 0.0 || age > ${RIPPLE_LIFE.toFixed(1)}) continue;
    vec2 d = frag - r.xy;
    float dist = length(d);
    float w = dist - age * 240.0;
    float env = r.w * exp(-age * 1.3) * exp(-w * w / 1800.0);
    disp += (d / max(dist, 1.0)) * sin(w * 0.085) * env * 9.0;
    ring += env * (0.5 + 0.5 * cos(w * 0.085));
  }
  float t = uTime * (0.32 + 0.45 * uEnergy);
  vec2 p = (frag + disp) / ${CELL.toFixed(1)};
  p += 0.22 * vec2(sin(p.y * 1.3 + t * 0.8), cos(p.x * 1.1 - t * 0.7));
  float c1 = edge(p, t);
  float c2 = edge(p * 1.7 + 3.1, t * 1.25);
  // Thin bright lines with a soft glow, a fainter second layer for depth; kept calm so text stays readable.
  float e = pow(1.0 - smoothstep(0.0, 0.13, c1), 2.6) * 0.62 + pow(1.0 - smoothstep(0.0, 0.32, c1), 2.0) * 0.12
          + pow(1.0 - smoothstep(0.0, 0.1, c2), 3.0) * 0.16;
  e *= 0.8 + 0.4 * uEnergy;
  vec3 col = mix(uFloor, uLight, clamp(e, 0.0, 1.0) * uStrength);
  col = mix(col, uRipple, clamp(ring * 0.32, 0.0, 0.55));
  outColor = vec4(col, 1.0);
}`;

type Ripple = { x: number; y: number; t: number; s: number };

function rgb(hex: string): [number, number, number] {
  const n = parseInt(hex.slice(1), 16);
  return [((n >> 16) & 255) / 255, ((n >> 8) & 255) / 255, (n & 255) / 255];
}

// ------------------------------------------------------------------ Canvas2D fallback (same maths, low-res)
function hash2(x: number, y: number): [number, number] {
  const a = Math.sin(x * 127.1 + y * 311.7) * 43758.5453;
  const b = Math.sin(x * 269.5 + y * 183.3) * 43758.5453;
  return [a - Math.floor(a), b - Math.floor(b)];
}

function edge2d(px: number, py: number, t: number): number {
  const ix = Math.floor(px), iy = Math.floor(py);
  const fx = px - ix, fy = py - iy;
  let d1 = 8, d2 = 8;
  for (let y = -1; y <= 1; y++) {
    for (let x = -1; x <= 1; x++) {
      const [hx, hy] = hash2(ix + x, iy + y);
      const rx = x + 0.5 + 0.42 * Math.sin(t + 6.2831 * hx) - fx;
      const ry = y + 0.5 + 0.42 * Math.sin(t + 6.2831 * hy) - fy;
      const d = rx * rx + ry * ry;
      if (d < d1) { d2 = d1; d1 = d; } else if (d < d2) d2 = d;
    }
  }
  return Math.sqrt(d2) - Math.sqrt(d1);
}

const smooth = (a: number, b: number, x: number) => {
  const k = Math.min(1, Math.max(0, (x - a) / (b - a)));
  return k * k * (3 - 2 * k);
};

// ------------------------------------------------------------------ WebGL2 setup
function setupGL(canvas: HTMLCanvasElement) {
  const gl = canvas.getContext("webgl2", { antialias: false, premultipliedAlpha: false, alpha: false });
  if (!gl) return null;
  const shader = (type: number, src: string) => {
    const s = gl.createShader(type)!;
    gl.shaderSource(s, src);
    gl.compileShader(s);
    if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(s) ?? "shader");
    return s;
  };
  try {
    const prog = gl.createProgram()!;
    gl.attachShader(prog, shader(gl.VERTEX_SHADER, VERT));
    gl.attachShader(prog, shader(gl.FRAGMENT_SHADER, FRAG));
    gl.linkProgram(prog);
    if (!gl.getProgramParameter(prog, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(prog) ?? "link");
    gl.useProgram(prog);
    const buf = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, buf);
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW);
    const loc = gl.getAttribLocation(prog, "p");
    gl.enableVertexAttribArray(loc);
    gl.vertexAttribPointer(loc, 2, gl.FLOAT, false, 0, 0);
    const u = (n: string) => gl.getUniformLocation(prog, n);
    return {
      gl,
      uRes: u("uRes"), uTime: u("uTime"), uScale: u("uScale"), uEnergy: u("uEnergy"), uStrength: u("uStrength"),
      uFloor: u("uFloor"), uLight: u("uLight"), uRipple: u("uRipple"), uRipples: u("uRipples"),
    };
  } catch (e) {
    console.warn("CausticsCanvas: WebGL2 shader failed, using Canvas2D", e);
    return null;
  }
}

export function CausticsCanvas({ theme, interactive = true, audioLevel, className = "" }: Props) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  // Read by the frame loop without restarting it.
  const live = useRef({ theme, interactive, audioLevel });
  const redraw = useRef<(() => void) | null>(null);
  useEffect(() => { live.current = { theme, interactive, audioLevel }; });
  // A still (reduced-motion) canvas repaints once when the theme changes; a moving one picks it up next frame.
  useEffect(() => { redraw.current?.(); }, [theme]);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const host = canvas.parentElement ?? canvas;
    const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const gl = setupGL(canvas);
    const ctx2d = gl ? null : canvas.getContext("2d");
    const small = document.createElement("canvas");      // fallback's low-res buffer
    const sctx = gl ? null : small.getContext("2d");

    const ripples: Ripple[] = [];
    const t0 = performance.now();
    const now = () => (performance.now() - t0) / 1000;
    let w = 0, h = 0, scale = 1;
    let raf = 0, visible = true, energy = 0, shown = false;

    const resize = () => {
      const r = canvas.getBoundingClientRect();
      w = Math.max(1, r.width); h = Math.max(1, r.height);
      // Large surfaces render slightly below device resolution: the water is soft anyway.
      const dpr = Math.min(window.devicePixelRatio || 1, 1.5);
      scale = w * h > 1_200_000 ? dpr * 0.75 : dpr;
      canvas.width = Math.round(w * scale);
      canvas.height = Math.round(h * scale);
      small.width = Math.max(1, Math.round(w / 6));
      small.height = Math.max(1, Math.round(h / 6));
      if (gl) gl.gl.viewport(0, 0, canvas.width, canvas.height);
    };

    const drop = (x: number, y: number, s: number) => {
      if (reduced) return;
      ripples.push({ x, y, t: now(), s });
      if (ripples.length > MAX_RIPPLES) ripples.shift();
    };

    const draw = () => {
      const t = reduced ? 4 : now();
      const lvl = live.current.audioLevel;
      const target = Math.min(1, Math.max(0, typeof lvl === "function" ? lvl() : lvl ?? 0));
      energy += (target - energy) * 0.08;
      const water = WATER[live.current.theme];
      if (gl) {
        const g = gl.gl;
        g.uniform2f(gl.uRes, canvas.width, canvas.height);
        g.uniform1f(gl.uTime, t);
        g.uniform1f(gl.uScale, scale);
        g.uniform1f(gl.uEnergy, energy);
        g.uniform1f(gl.uStrength, water.strength);
        g.uniform3fv(gl.uFloor, rgb(water.floor));
        g.uniform3fv(gl.uLight, rgb(water.light));
        g.uniform3fv(gl.uRipple, rgb(water.ripple));
        const data = new Float32Array(MAX_RIPPLES * 4);
        ripples.forEach((r, i) => data.set([r.x, h - r.y, r.t, r.s], i * 4));   // GL's y runs upwards
        g.uniform4fv(gl.uRipples, data);
        g.drawArrays(g.TRIANGLES, 0, 3);
      } else if (ctx2d && sctx) {
        const img = sctx.createImageData(small.width, small.height);
        const [fr, fg, fb] = rgb(water.floor), [lr, lg, lb] = rgb(water.light);
        const tt = t * (0.32 + 0.45 * energy);
        const k = (w / small.width) / CELL;
        for (let y = 0; y < small.height; y++) {
          for (let x = 0; x < small.width; x++) {
            let px = x * k, py = y * k;
            px += 0.22 * Math.sin(py * 1.3 + tt * 0.8);
            py += 0.22 * Math.cos(px * 1.1 - tt * 0.7);
            const c = edge2d(px, py, tt);
            const e = Math.min(1, (Math.pow(1 - smooth(0, 0.13, c), 2.6) * 0.62 + Math.pow(1 - smooth(0, 0.32, c), 2) * 0.12)
              * (0.8 + 0.4 * energy)) * water.strength;
            const i = (y * small.width + x) * 4;
            img.data[i] = (fr + (lr - fr) * e) * 255;
            img.data[i + 1] = (fg + (lg - fg) * e) * 255;
            img.data[i + 2] = (fb + (lb - fb) * e) * 255;
            img.data[i + 3] = 255;
          }
        }
        sctx.putImageData(img, 0, 0);
        ctx2d.imageSmoothingEnabled = true;
        ctx2d.drawImage(small, 0, 0, canvas.width, canvas.height);
      }
      if (!shown) { shown = true; canvas.style.opacity = "1"; }
    };

    let last = 0;
    const loop = (ms: number) => {
      raf = 0;
      if (!visible || document.hidden) return;
      // The fallback is CPU work: about 30 fps is plenty for soft water.
      if (gl || ms - last > 33) { last = ms; draw(); }
      raf = requestAnimationFrame(loop);
    };
    const kick = () => {
      if (reduced) { draw(); return; }
      if (!raf && visible && !document.hidden) raf = requestAnimationFrame(loop);
    };

    redraw.current = () => { if (reduced) draw(); };
    resize();
    drop(w / 2, h * 0.42, 1);           // the opening drop
    kick();

    const ro = new ResizeObserver(() => { resize(); if (reduced) draw(); });
    ro.observe(canvas);
    const io = new IntersectionObserver(([entry]) => { visible = entry.isIntersecting; kick(); });
    io.observe(canvas);
    const onVis = () => kick();
    document.addEventListener("visibilitychange", onVis);

    // Pointer: a wake when moving fast, a drop on tap. Read from the host so overlaid content still counts.
    let prev: { x: number; y: number; t: number } | null = null;
    let lastWake = 0;
    const local = (e: PointerEvent) => {
      const r = canvas.getBoundingClientRect();
      return { x: e.clientX - r.left, y: e.clientY - r.top };
    };
    const onMove = (e: PointerEvent) => {
      if (!live.current.interactive) return;
      const p = local(e), t = performance.now();
      if (prev) {
        const speed = Math.hypot(p.x - prev.x, p.y - prev.y) / Math.max(1, t - prev.t);
        if (speed > WAKE_SPEED && t - lastWake > WAKE_INTERVAL) {
          lastWake = t;
          drop(p.x, p.y, Math.min(0.9, 0.35 + speed * 0.25));
        }
      }
      prev = { ...p, t };
    };
    const onDown = (e: PointerEvent) => {
      if (!live.current.interactive) return;
      const p = local(e);
      drop(p.x, p.y, TAP_STRENGTH);
    };
    const onLeave = () => { prev = null; };
    host.addEventListener("pointermove", onMove);
    host.addEventListener("pointerdown", onDown);
    host.addEventListener("pointerleave", onLeave);

    const onLost = (e: Event) => { e.preventDefault(); cancelAnimationFrame(raf); raf = 0; visible = false; };
    canvas.addEventListener("webglcontextlost", onLost);

    return () => {
      cancelAnimationFrame(raf);
      ro.disconnect();
      io.disconnect();
      document.removeEventListener("visibilitychange", onVis);
      host.removeEventListener("pointermove", onMove);
      host.removeEventListener("pointerdown", onDown);
      host.removeEventListener("pointerleave", onLeave);
      canvas.removeEventListener("webglcontextlost", onLost);
      redraw.current = null;
    };
  }, []);

  return (
    <canvas ref={canvasRef} aria-hidden="true"
            className={`pointer-events-none block h-full w-full opacity-0 transition-opacity duration-700 ease-out ${className}`} />
  );
}
