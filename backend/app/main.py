from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Set

from fastapi import FastAPI, HTTPException, Query, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .models import ConfigUpdateIn, ProcessCreateIn, ResourceCreateIn
from .presets import PRESET_DEFINITIONS
from .session_manager import SessionManager

app = FastAPI(title="OS Simulator Kernel API", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

session_manager = SessionManager(default_preset="preemption")


class WSConnectionRegistry:
    """Tracks active WebSocket connections per session so REST updates also sync live UIs."""

    def __init__(self) -> None:
        self._connections: Dict[str, Set[WebSocket]] = {}

    def register(self, session_id: str, ws: WebSocket) -> None:
        self._connections.setdefault(session_id, set()).add(ws)

    def unregister(self, session_id: str, ws: WebSocket) -> None:
        conns = self._connections.get(session_id)
        if conns:
            conns.discard(ws)
            if not conns:
                self._connections.pop(session_id, None)

    async def broadcast_snapshot(self, session_id: str, payload: Dict[str, Any]) -> None:
        conns = list(self._connections.get(session_id, ()))
        for ws in conns:
            try:
                await ws.send_json(payload)
            except Exception:
                self.unregister(session_id, ws)


ws_registry = WSConnectionRegistry()


def _model_to_dict(model: Any) -> Dict[str, Any]:
    if hasattr(model, "model_dump"):
        return model.model_dump(exclude_unset=True)
    return model.dict(exclude_unset=True)


def _snapshot_payload(session_id: str, snapshot_dict: Dict[str, Any], playing: bool = False) -> Dict[str, Any]:
    return {
        "type": "snapshot",
        "session_id": session_id,
        "playing": playing,
        "snapshot": snapshot_dict,
    }


@app.get("/api/health")
def health() -> Dict[str, Any]:
    is_vercel = os.environ.get("VERCEL") == "1"
    return {
        "status": "ok",
        "websocket_supported": not is_vercel,
        "persistence": session_manager.persistence_mode,
    }


@app.get("/api/presets")
def get_presets() -> Dict[str, List[Dict[str, Any]]]:
    return {"presets": PRESET_DEFINITIONS}


@app.post("/api/sessions")
def create_session(preset_id: Optional[str] = Query(default="preemption")) -> Dict[str, Any]:
    entry = session_manager.create_session(preset_id=preset_id)
    with entry.lock:
        return _snapshot_payload(entry.session_id, entry.kernel.current_snapshot().to_dict())


@app.get("/api/sessions/{session_id}/snapshot")
def get_snapshot(session_id: str) -> Dict[str, Any]:
    entry = session_manager.get_or_create(session_id)
    with entry.lock:
        return _snapshot_payload(entry.session_id, entry.kernel.current_snapshot().to_dict())


@app.post("/api/sessions/{session_id}/preset/{preset_id}")
async def load_preset(session_id: str, preset_id: str) -> Dict[str, Any]:
    entry = session_manager.load_preset(session_id, preset_id)
    with entry.lock:
        payload = _snapshot_payload(entry.session_id, entry.kernel.current_snapshot().to_dict())
    await ws_registry.broadcast_snapshot(session_id, payload)
    return payload


@app.post("/api/sessions/{session_id}/step")
async def step_forward(session_id: str, steps: int = Query(default=1, ge=1, le=500)) -> Dict[str, Any]:
    entry = session_manager.get_or_create(session_id)
    with entry.lock:
        snap = entry.kernel.current_snapshot()
        for _ in range(steps):
            snap = entry.kernel.step_forward()
            if snap.is_finished:
                break
        payload = _snapshot_payload(entry.session_id, snap.to_dict())
    session_manager.save_session(entry)
    await ws_registry.broadcast_snapshot(session_id, payload)
    return payload


@app.post("/api/sessions/{session_id}/step-back")
async def step_backward(session_id: str) -> Dict[str, Any]:
    entry = session_manager.get_or_create(session_id)
    with entry.lock:
        snap = entry.kernel.step_backward()
        payload = _snapshot_payload(entry.session_id, snap.to_dict())
    session_manager.save_session(entry)
    await ws_registry.broadcast_snapshot(session_id, payload)
    return payload


@app.post("/api/sessions/{session_id}/seek/{tick}")
async def seek_tick(session_id: str, tick: int) -> Dict[str, Any]:
    entry = session_manager.get_or_create(session_id)
    with entry.lock:
        snap = entry.kernel.seek(tick)
        payload = _snapshot_payload(entry.session_id, snap.to_dict())
    session_manager.save_session(entry)
    await ws_registry.broadcast_snapshot(session_id, payload)
    return payload


@app.post("/api/sessions/{session_id}/reset")
async def reset_simulation(session_id: str) -> Dict[str, Any]:
    entry = session_manager.get_or_create(session_id)
    with entry.lock:
        snap = entry.kernel.reset()
        payload = _snapshot_payload(entry.session_id, snap.to_dict())
    session_manager.save_session(entry)
    await ws_registry.broadcast_snapshot(session_id, payload)
    return payload


@app.post("/api/sessions/{session_id}/processes")
async def add_process(session_id: str, spec: ProcessCreateIn) -> Dict[str, Any]:
    entry = session_manager.get_or_create(session_id)
    with entry.lock:
        pcb = entry.kernel.add_process(spec)
        payload = _snapshot_payload(entry.session_id, entry.kernel.current_snapshot().to_dict())
        payload["added_pid"] = pcb.pid
    session_manager.save_session(entry)
    await ws_registry.broadcast_snapshot(session_id, payload)
    return payload


@app.post("/api/sessions/{session_id}/resources")
async def add_resource(session_id: str, spec: ResourceCreateIn) -> Dict[str, Any]:
    entry = session_manager.get_or_create(session_id)
    with entry.lock:
        entry.kernel.add_resource(spec.name, capacity=spec.capacity)
        payload = _snapshot_payload(entry.session_id, entry.kernel.current_snapshot().to_dict())
    session_manager.save_session(entry)
    await ws_registry.broadcast_snapshot(session_id, payload)
    return payload


@app.patch("/api/sessions/{session_id}/config")
async def update_config(session_id: str, cfg: ConfigUpdateIn) -> Dict[str, Any]:
    entry = session_manager.get_or_create(session_id)
    with entry.lock:
        entry.kernel.update_config(_model_to_dict(cfg))
        payload = _snapshot_payload(entry.session_id, entry.kernel.current_snapshot().to_dict())
    session_manager.save_session(entry)
    await ws_registry.broadcast_snapshot(session_id, payload)
    return payload


@app.post("/api/sessions/{session_id}/compact")
async def compact_memory(session_id: str) -> Dict[str, Any]:
    entry = session_manager.get_or_create(session_id)
    with entry.lock:
        snap = entry.kernel.compact_memory()
        payload = _snapshot_payload(entry.session_id, snap.to_dict())
    session_manager.save_session(entry)
    await ws_registry.broadcast_snapshot(session_id, payload)
    return payload


@app.websocket("/ws/{session_id}")
async def websocket_endpoint(websocket: WebSocket, session_id: str) -> None:
    await websocket.accept()
    entry = session_manager.get_or_create(session_id)
    ws_registry.register(session_id, websocket)

    playing = False
    speed_ms = 450
    play_task: Optional[asyncio.Task[None]] = None

    async def send_current(is_playing: bool) -> None:
        with entry.lock:
            snap_dict = entry.kernel.current_snapshot().to_dict()
        await websocket.send_json(_snapshot_payload(session_id, snap_dict, playing=is_playing))

    async def stop_playback() -> None:
        nonlocal playing, play_task
        playing = False
        if play_task is not None and not play_task.done():
            play_task.cancel()
            try:
                await play_task
            except asyncio.CancelledError:
                pass
        play_task = None

    async def playback_loop() -> None:
        nonlocal playing
        try:
            while playing:
                await asyncio.sleep(max(0.05, speed_ms / 1000.0))
                if not playing:
                    break
                with entry.lock:
                    snap = entry.kernel.step_forward()
                    finished = snap.is_finished
                    snap_dict = snap.to_dict()
                if finished:
                    playing = False
                await websocket.send_json(
                    _snapshot_payload(session_id, snap_dict, playing=playing)
                )
                if finished:
                    break
        except asyncio.CancelledError:
            pass

    try:
        await send_current(playing)
        while True:
            raw = await websocket.receive_text()
            try:
                msg = json.loads(raw)
            except json.JSONDecodeError:
                continue

            action = msg.get("action")
            if action == "play":
                if "speed_ms" in msg:
                    speed_ms = max(50, min(2000, int(msg["speed_ms"])))
                with entry.lock:
                    already_done = entry.kernel.current_snapshot().is_finished
                if not already_done and not playing:
                    playing = True
                    play_task = asyncio.create_task(playback_loop())
                await send_current(playing)

            elif action == "pause":
                await stop_playback()
                await send_current(False)

            elif action == "set_speed":
                speed_ms = max(50, min(2000, int(msg.get("speed_ms", speed_ms))))

            elif action == "step":
                await stop_playback()
                with entry.lock:
                    entry.kernel.step_forward()
                await send_current(False)

            elif action == "step_back":
                await stop_playback()
                with entry.lock:
                    entry.kernel.step_backward()
                await send_current(False)

            elif action == "seek":
                await stop_playback()
                tick = int(msg.get("tick", 0))
                with entry.lock:
                    entry.kernel.seek(tick)
                await send_current(False)

            elif action == "reset":
                await stop_playback()
                with entry.lock:
                    entry.kernel.reset()
                await send_current(False)

            elif action == "load_preset":
                await stop_playback()
                preset_id = str(msg.get("preset_id", "preemption"))
                entry = session_manager.load_preset(session_id, preset_id)
                await send_current(False)

            elif action == "compact":
                await stop_playback()
                with entry.lock:
                    entry.kernel.compact_memory()
                await send_current(False)

            elif action == "snapshot":
                await send_current(playing)

    except WebSocketDisconnect:
        pass
    finally:
        await stop_playback()
        ws_registry.unregister(session_id, websocket)


def resolve_frontend_dist() -> Optional[Path]:
    """Locates built Angular static files in both source and PyInstaller frozen modes."""
    if os.environ.get("VERCEL") == "1":
        # Vercel CDN serves static Angular assets via outputDirectory
        return None
    candidates: List[Path] = []
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        meipass = Path(sys._MEIPASS)  # type: ignore[attr-defined]
        candidates.extend([meipass / "frontend_dist", meipass / "dist"])
    repo_root = Path(__file__).resolve().parents[2]
    candidates.extend(
        [
            repo_root / "frontend" / "dist" / "frontend" / "browser",
            repo_root / "frontend" / "dist" / "frontend",
            repo_root / "frontend" / "dist",
        ]
    )
    for path in candidates:
        if path.is_dir() and (path / "index.html").is_file():
            return path
    return None


FRONTEND_DIST = resolve_frontend_dist()
if FRONTEND_DIST is not None:
    app.mount("/assets", StaticFiles(directory=str(FRONTEND_DIST)), name="static-root")

    @app.get("/{full_path:path}")
    def serve_spa(full_path: str) -> FileResponse:
        if full_path.startswith("api/") or full_path.startswith("ws/"):
            raise HTTPException(status_code=404, detail="Not found")
        target = FRONTEND_DIST / full_path
        if full_path and target.is_file():
            return FileResponse(str(target))
        return FileResponse(str(FRONTEND_DIST / "index.html"))
