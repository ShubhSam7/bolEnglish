"""WebRTC signalling for the voice call, mounted on the main FastAPI app.

The browser (frontend/src/hooks/useCallSession.ts, a plain RTCPeerConnection) POSTs its SDP offer to
/api/offer; we answer and start one bot per connection. Pipecat is imported lazily so the
rest of the app (and the test suite) does not load it.
"""
from __future__ import annotations

import asyncio

from fastapi import APIRouter, BackgroundTasks, HTTPException, Request

from backend.app import auth, config, db

router = APIRouter()
_handler = None


def _get_handler():
    global _handler
    if _handler is None:
        from pipecat.transports.smallwebrtc.connection import IceServer
        from pipecat.transports.smallwebrtc.request_handler import SmallWebRTCRequestHandler
        # The server side gathers candidates with the same STUN/TURN servers as the browser (GET /api/ice).
        _handler = SmallWebRTCRequestHandler(ice_servers=[
            IceServer(urls=s["urls"], username=s.get("username"), credential=s.get("credential"))
            for s in config.ice_servers()])
    return _handler


async def signed_in_user(request: Request) -> dict:
    """The Better Auth user behind this request's session cookie, or 401."""
    try:
        user = await asyncio.to_thread(auth.current_user, dict(request.cookies))
    except db.DBNotConfigured as e:
        raise HTTPException(500, str(e)) from e
    if not user:
        raise HTTPException(401, "Please sign in to start a call.")
    return user


@router.get("/api/ice")
async def ice(request: Request):
    """STUN/TURN servers for the browser's RTCPeerConnection, from env (TURN credentials stay out of the JS
    bundle). Signed-in users only, so a TURN relay isn't handed to anyone who asks."""
    await signed_in_user(request)
    return {"iceServers": config.ice_servers()}


@router.post("/api/offer")
async def offer(request: Request, background_tasks: BackgroundTasks):
    from pipecat.transports.smallwebrtc.request_handler import SmallWebRTCRequest

    from .bot import require_keys, run_bot

    try:
        require_keys()
    except RuntimeError as e:
        raise HTTPException(500, str(e)) from e
    user = await signed_in_user(request)
    body = await request.json()
    webrtc_request = SmallWebRTCRequest.from_dict(
        {k: body[k] for k in ("sdp", "type", "pc_id", "restart_pc", "requestData", "request_data")
         if k in body})

    async def on_connection(connection):
        background_tasks.add_task(run_bot, connection, webrtc_request.request_data or {}, user)

    return await _get_handler().handle_web_request(request=webrtc_request,
                                                   webrtc_connection_callback=on_connection)


@router.patch("/api/offer")
async def ice_candidate(request: Request):
    from pipecat.transports.smallwebrtc.request_handler import IceCandidate, SmallWebRTCPatchRequest

    body = await request.json()
    await _get_handler().handle_patch_request(SmallWebRTCPatchRequest(
        pc_id=body["pc_id"], candidates=[IceCandidate(**c) for c in body.get("candidates", [])]))
    return {"status": "success"}


async def shutdown() -> None:
    if _handler is not None:
        await _handler.close()
