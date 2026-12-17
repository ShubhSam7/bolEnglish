# Deploying BolEnglish for a few friends

```
browser ──HTTPS──► Caddy :443 ──► Next.js :3000 ──/api/*──► FastAPI + Pipecat :8000
   ▲                                                              │
   └──────────── WebRTC audio (UDP, direct or via TURN) ──────────┘
```

Three things decide whether a friend's call works. Get them right before inviting anyone.

1. **HTTPS.** Browsers only give the microphone to a secure origin, so `http://your-ip:3000` won't work for
   friends; plain `localhost` works only on your own machine.
2. **UDP.** The call's audio is WebRTC, which goes peer to peer over UDP on random ports, not through the
   HTTPS proxy. The server must be reachable over UDP (hence host networking in `docker-compose.yml`).
3. **TURN, required for real users.** Google's STUN (`stun.l.google.com:19302`, the default) is enough on
   most home Wi-Fi. Indian mobile data and carrier NATs often block direct WebRTC, though, and the call
   then never connects ("The call connection dropped"). A TURN server relays the audio in that case. Set it
   with env vars; `GET /api/ice` hands it to signed-in browsers, so there is no code change:
   ```
   STUN_URLS=stun:stun.l.google.com:19302
   TURN_URL=turn:relay.example.com:3478,turns:relay.example.com:5349?transport=tcp
   TURN_USERNAME=...
   TURN_CREDENTIAL=...
   ```
   - **Hosted (easiest):** Metered (free tier, static credentials, works as-is). Cloudflare's TURN issues
     short-lived credentials from an API; using it needs `/api/ice` to fetch them per call (a small change,
     not built yet).
   - **Self-hosted:** coturn on the same VM (UDP 3478 + a relay port range open; static `user=` credentials).
   - **Check it:** open https://webrtc.github.io/samples/src/content/peerconnection/trickle-ice/, add your TURN
     URL and credentials, "Gather candidates": you must see a candidate of type `relay`.

## Environment (`.env` on the server)

Everything from `.env.example`, plus for production:

| Variable | Value |
|---|---|
| `BETTER_AUTH_URL` | `https://<your domain>` (sign-in cookies are tied to it) |
| `BETTER_AUTH_SECRET` | a new long random secret (`openssl rand -base64 32`); not your dev one |
| `DATABASE_URL` | Neon connection string (tables: Better Auth's + `python -m backend.app.db migrate`) |
| `SARVAM_API_KEY`, `GROQ_API_KEY`, `GEMINI_API_KEY` | call + feedback; Gemini is the automatic backup on Groq 429 |
| `ELEVENLABS_API_KEY` | feedback transcription (Scribe); without it the server falls back to local Whisper |
| `STUN_URLS`, `TURN_URL`, `TURN_USERNAME`, `TURN_CREDENTIAL` | see above |

**Budget:** Groq's free tier is 200k tokens/day, about **7 ten-turn calls** (R12). After that every call fails over
to Gemini, which works but answers in 3–10 s instead of ~1 s. For 5–10 friends, Groq's paid Dev tier is the fix.
ElevenLabs credits per call: check the ElevenLabs dashboard after a test call.

## Path A: one Linux VM with Docker (recommended)

Any small VM (2 vCPU / 4 GB is plenty without Whisper) with a public IP and a domain pointing at it.

1. Open ports: TCP 80 and 443 (Caddy, HTTPS); UDP for WebRTC (simplest: allow inbound UDP 1024–65535 to this
   VM, since aiortc picks random ports); and your TURN ports if you self-host coturn.
2. Copy the repo and a production `.env` to the VM. `frontend/.env.local` is not used in Docker; both
   containers read `.env` through `env_file`.
3. `DOMAIN=talk.example.com docker compose up -d --build`. Caddy gets the HTTPS certificate itself.
4. Run the database migration once: `docker compose exec backend python -m backend.app.db migrate`.
5. Sign up at `https://talk.example.com`, make a call, then try again **from a phone on mobile data**.

The images haven't been built yet; the first `docker compose up --build` is their first real test. If the
Next.js build fails for want of env at build time, pass the needed vars as build args.

## Path C: frontend on Vercel, backend on Railway

The browser only ever talks to the Vercel domain: `next.config.ts` keeps `/api/auth/*` on Next.js (Better Auth)
and rewrites every other `/api/*` to `BACKEND_URL` (Railway), so cookies and CORS need nothing extra.

- **TURN is mandatory, over TCP/TLS.** Railway exposes HTTP/TCP only, no inbound UDP, so no direct WebRTC path
  exists. Both sides relay through TURN (the backend uses the same `/api/ice` list), so give a TCP or TLS URL,
  e.g. `TURN_URL=turns:relay.example.com:443?transport=tcp,turn:relay.example.com:443?transport=tcp`.
- **Railway (backend):** deploy from the repo root; `railway.json` builds `Dockerfile.backend` and health-checks
  `/api/health`; the container listens on Railway's `$PORT`. Env: `DATABASE_URL`, `BETTER_AUTH_SECRET`,
  `SARVAM_API_KEY`, `GROQ_API_KEY`, `GEMINI_API_KEY`, `ELEVENLABS_API_KEY`, `TURN_URL`, `TURN_USERNAME`,
  `TURN_CREDENTIAL`. Then `railway up` and `railway domain` for the `https://….up.railway.app` URL.
- **Vercel (frontend):** project Root Directory `frontend`. Env: `DATABASE_URL`, `BETTER_AUTH_SECRET` (the same
  value as Railway: FastAPI verifies the cookie Next.js signs), `BETTER_AUTH_URL=https://<app>.vercel.app`,
  `BACKEND_URL=https://<api>.up.railway.app` (read at build time, so set it before deploying).
- Railway is a paid service after its trial credit; the backend is one always-on container.
- **Gotchas met on the first deploy (2026-12-15):** Railway ignored `railway.json` and auto-detected plain Python
  (no start command); the service variable `RAILWAY_DOCKERFILE_PATH=Dockerfile.backend` fixes it. A Vercel
  project created from the CLI defaulted to the "Other" preset and served 404s; `frontend/vercel.json` pins
  `"framework": "nextjs"`. `psycopg` was missing from `requirements.txt` (installed by hand locally).
- **Live:** frontend https://bolenglish-snowy.vercel.app, backend https://api-production-e1443b8a.up.railway.app
  (`ALLOWED_ORIGINS` and `BETTER_AUTH_URL` set to the Vercel URL). Redeploy: `railway up --service api` from
  the repo root; `vercel deploy --prod` from `frontend/`.
- **Regions (R16):** everything sits next to the Neon database in Singapore (`ap-southeast-1`): the Railway service
  (`railway scale --service api southeast-asia=1 eu-west=0`; `railway.json` is ignored for regions) and Vercel
  functions (`"regions": ["sin1"]` in `frontend/vercel.json`). Across continents every query cost ~1.5 s (R14).

## Path B: your Mac + a tunnel (quick test, no server)

Free, but the Mac must stay awake and online during calls.

1. Run the two servers as in the README (`uvicorn …` and `npm run dev`, or `npm run build && npm start`).
2. HTTPS via a tunnel to port 3000: `cloudflared tunnel --url http://localhost:3000` or `ngrok http 3000`.
3. Put the tunnel's https address in `BETTER_AUTH_URL` and `BETTER_AUTH_TRUSTED_ORIGINS`, and restart Next.
4. **TURN is mandatory here:** tunnels carry only web traffic, not the call's UDP audio, and your Mac sits
   behind your router's NAT. Configure a hosted TURN (above).

## Checklist before inviting friends

- [ ] HTTPS works and the browser asks for the microphone.
- [ ] Sign-up, sign-in and `/progress` work on the public URL.
- [ ] A call connects from a phone **on mobile data** (proves TURN).
- [ ] Feedback cards appear (Scribe or Whisper fallback working) and the after-call summary shows.
- [ ] `python .claude/research/scripts/latency_report.py` shows p50 around 1–1.5 s after a few calls.
- [ ] Groq tier decided (free ≈ 7 calls/day, then slow Gemini backup).
- [ ] A new `BETTER_AUTH_SECRET` for production; `.env` is not in git.
