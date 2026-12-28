from __future__ import annotations

import base64
import json
import os
import threading
import time
import urllib.request
import uuid
import zlib
from dataclasses import dataclass
from typing import Any, Dict, Optional

from .kernel import OSKernel
from .models import SimulationConfig
from .presets import build_preset_kernel


class UpstashRestStore:
    """Zero-dependency Upstash Redis / Vercel KV REST persistence for serverless deployments."""

    def __init__(self, url: str, token: str, prefix: str = "os_sim:sess:") -> None:
        self.url = url.rstrip("/")
        self.token = token
        self.prefix = prefix

    @classmethod
    def from_env(cls) -> Optional[UpstashRestStore]:
        url = os.environ.get("UPSTASH_REDIS_REST_URL") or os.environ.get("KV_REST_API_URL")
        token = os.environ.get("UPSTASH_REDIS_REST_TOKEN") or os.environ.get("KV_REST_API_TOKEN")
        if url and token:
            return cls(url=url, token=token)
        return None

    def _command(self, cmd: list[Any]) -> Any:
        req = urllib.request.Request(
            self.url,
            data=json.dumps(cmd).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {self.token}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=5.0) as resp:
            body = json.loads(resp.read().decode("utf-8"))
        return body.get("result")

    def save(self, session_id: str, kernel: OSKernel, ttl_seconds: int) -> None:
        raw = json.dumps(kernel.serialize_state(), separators=(",", ":")).encode("utf-8")
        encoded = base64.b64encode(zlib.compress(raw, level=6)).decode("ascii")
        self._command(["SET", f"{self.prefix}{session_id}", encoded, "EX", int(ttl_seconds)])

    def load(self, session_id: str) -> Optional[OSKernel]:
        encoded = self._command(["GET", f"{self.prefix}{session_id}"])
        if not encoded:
            return None
        raw = zlib.decompress(base64.b64decode(encoded))
        payload = json.loads(raw.decode("utf-8"))
        return OSKernel.from_serialized(payload)

    def delete(self, session_id: str) -> None:
        self._command(["DEL", f"{self.prefix}{session_id}"])


@dataclass
class SessionEntry:
    session_id: str
    kernel: OSKernel
    lock: threading.RLock
    last_accessed: float


class SessionManager:
    """Manages isolated per-session OSKernel instances (in-memory or Upstash/KV backed)."""

    def __init__(
        self,
        default_preset: str = "preemption",
        ttl_seconds: int = 3600,
        store: Optional[UpstashRestStore] = None,
    ):
        self._sessions: Dict[str, SessionEntry] = {}
        self._global_lock = threading.Lock()
        self._default_preset = default_preset
        self._ttl_seconds = ttl_seconds
        self._store = store if store is not None else UpstashRestStore.from_env()

    @property
    def persistence_mode(self) -> str:
        return "upstash" if self._store is not None else "memory"

    def create_session(
        self,
        preset_id: Optional[str] = None,
        config: Optional[SimulationConfig] = None,
    ) -> SessionEntry:
        sid = str(uuid.uuid4())
        if preset_id == "empty":
            kernel = OSKernel(config=config)
        else:
            kernel = build_preset_kernel(preset_id or self._default_preset)
            if config is not None:
                kernel.update_config(config.__dict__)
        entry = SessionEntry(
            session_id=sid,
            kernel=kernel,
            lock=threading.RLock(),
            last_accessed=time.time(),
        )
        with self._global_lock:
            self._prune_expired_locked()
            self._sessions[sid] = entry
        self.save_session(entry)
        return entry

    def get_or_create(self, session_id: Optional[str] = None) -> SessionEntry:
        if session_id:
            if self._store is not None:
                # Always hydrate latest state from external store in serverless mode
                try:
                    loaded = self._store.load(session_id)
                except Exception:
                    loaded = None
                if loaded is not None:
                    entry = SessionEntry(
                        session_id=session_id,
                        kernel=loaded,
                        lock=threading.RLock(),
                        last_accessed=time.time(),
                    )
                    with self._global_lock:
                        self._sessions[session_id] = entry
                    return entry

            with self._global_lock:
                entry = self._sessions.get(session_id)
                if entry is not None:
                    entry.last_accessed = time.time()
                    return entry

            kernel = build_preset_kernel(self._default_preset)
            entry = SessionEntry(
                session_id=session_id,
                kernel=kernel,
                lock=threading.RLock(),
                last_accessed=time.time(),
            )
            with self._global_lock:
                self._sessions[session_id] = entry
            self.save_session(entry)
            return entry
        return self.create_session()

    def save_session(self, entry: SessionEntry) -> None:
        if self._store is not None:
            with entry.lock:
                self._store.save(entry.session_id, entry.kernel, self._ttl_seconds)

    def load_preset(self, session_id: str, preset_id: str) -> SessionEntry:
        entry = self.get_or_create(session_id)
        with entry.lock:
            if preset_id == "empty":
                entry.kernel = OSKernel(config=entry.kernel.config)
            else:
                entry.kernel = build_preset_kernel(preset_id)
            entry.last_accessed = time.time()
        self.save_session(entry)
        return entry

    def delete_session(self, session_id: str) -> None:
        with self._global_lock:
            self._sessions.pop(session_id, None)
        if self._store is not None:
            try:
                self._store.delete(session_id)
            except Exception:
                pass

    def _prune_expired_locked(self) -> None:
        now = time.time()
        expired = [
            sid
            for sid, entry in self._sessions.items()
            if now - entry.last_accessed > self._ttl_seconds
        ]
        for sid in expired:
            self._sessions.pop(sid, None)
