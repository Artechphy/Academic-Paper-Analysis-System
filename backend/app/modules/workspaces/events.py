"""Zero-middleware real-time workspace event fan-out via PostgreSQL LISTEN/NOTIFY + SSE."""

from __future__ import annotations

import asyncio
from collections import OrderedDict, deque
from contextlib import asynccontextmanager, contextmanager
from datetime import datetime, timezone
import json
import logging
import queue
import threading
import time
from typing import Any
from uuid import UUID, uuid4

import psycopg
from sqlalchemy import event as sa_event, func, select
from sqlalchemy.orm import Session

logger = logging.getLogger(__name__)

WORKSPACE_EVENTS_CHANNEL = "workspace_events"
ALLOWED_EVENT_KINDS = frozenset({
    "issue_created",
    "issue_event",
    "version_uploaded",
    "analysis_completed",
    "analysis_failed",
    "rejudge_completed",
    "review_finalized",
})
ALLOWED_ISSUE_ACTIONS = frozenset({"comment", "request_review", "close", "reopen"})

_id_lock = threading.Lock()
_last_event_ns = 0
_fallback_lock = threading.Lock()
_fallback_broker: WorkspaceEventBroker | None = None


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def next_event_id() -> str:
    """Monotonically increasing, globally unique, lexicographically sortable event ID."""
    global _last_event_ns
    with _id_lock:
        now = time.time_ns()
        if now <= _last_event_ns:
            now = _last_event_ns + 1
        _last_event_ns = now
    return f"{now:019d}-{uuid4().hex[:8]}"


def build_workspace_event(
    *,
    workspace_id: UUID | str,
    kind: str,
    entity_id: UUID | str | None = None,
    version_id: UUID | str | None = None,
    action: str | None = None,
    actor_id: UUID | str | None = None,
    event_id: str | None = None,
    ts: str | None = None,
) -> dict[str, Any]:
    if kind not in ALLOWED_EVENT_KINDS:
        raise ValueError(f"Unsupported workspace event kind: {kind}")
    if kind == "issue_event" and action not in ALLOWED_ISSUE_ACTIONS:
        raise ValueError(f"Unsupported issue_event action: {action}")
    if kind != "issue_event" and action is not None:
        raise ValueError(f"Unexpected action {action!r} for kind {kind}")
    return {
        "event_id": event_id or next_event_id(),
        "workspace_id": str(workspace_id),
        "kind": kind,
        "entity_id": str(entity_id) if entity_id is not None else None,
        "version_id": str(version_id) if version_id is not None else None,
        "action": action,
        "actor_id": str(actor_id) if actor_id is not None else None,
        "ts": ts or utc_now_iso(),
    }


def set_fallback_broker(broker: WorkspaceEventBroker | None) -> None:
    """Register an in-process post-commit fallback broker for non-PostgreSQL test engines."""
    global _fallback_broker
    with _fallback_lock:
        _fallback_broker = broker


def _get_fallback_broker() -> WorkspaceEventBroker | None:
    with _fallback_lock:
        return _fallback_broker


def _attach_sqlite_commit_hooks(db: Session) -> None:
    if db.info.get("_workspace_events_hooked"):
        return
    db.info["_workspace_events_hooked"] = True

    def _on_after_commit(session: Session) -> None:
        pending = session.info.pop("_pending_workspace_events", None) or []
        broker = _get_fallback_broker()
        if broker is not None:
            for item in pending:
                broker.publish_local(item)

    def _on_after_rollback(session: Session) -> None:
        session.info.pop("_pending_workspace_events", None)

    sa_event.listen(db, "after_commit", _on_after_commit)
    sa_event.listen(db, "after_rollback", _on_after_rollback)


def emit_workspace_event(
    db: Session,
    *,
    workspace_id: UUID | str,
    kind: str,
    entity_id: UUID | str | None = None,
    version_id: UUID | str | None = None,
    action: str | None = None,
    actor_id: UUID | str | None = None,
) -> dict[str, Any]:
    """Emit a transactional workspace event.

    On PostgreSQL, calls ``pg_notify('workspace_events', payload)`` inside the active
    transaction so PostgreSQL atomically delivers on COMMIT and drops on ROLLBACK.
    On non-PostgreSQL engines (SQLite unit tests), buffers until after_commit.
    """
    payload = build_workspace_event(
        workspace_id=workspace_id,
        kind=kind,
        entity_id=entity_id,
        version_id=version_id,
        action=action,
        actor_id=actor_id,
    )
    bind = db.get_bind()
    if bind is not None and bind.dialect.name == "postgresql":
        encoded = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        db.execute(select(func.pg_notify(WORKSPACE_EVENTS_CHANNEL, encoded)))
    else:
        _attach_sqlite_commit_hooks(db)
        db.info.setdefault("_pending_workspace_events", []).append(payload)
    return payload


def format_sse_frame(event_name: str, data: dict[str, Any], *, event_id: str | None = None) -> str:
    lines: list[str] = []
    if event_id is not None:
        lines.append(f"id: {event_id}")
    lines.append(f"event: {event_name}")
    lines.append(f"data: {json.dumps(data, ensure_ascii=False, separators=(',', ':'))}")
    return "\n".join(lines) + "\n\n"


def format_sse_heartbeat(ts: str | None = None) -> str:
    return f": heartbeat {ts or utc_now_iso()}\n\n"


def _resync_frame(workspace_id: str, reason: str) -> dict[str, Any]:
    return {
        "event": "resync_required",
        "event_id": None,
        "data": {
            "workspace_id": workspace_id,
            "reason": reason,
            "ts": utc_now_iso(),
        },
    }


def _workspace_event_frame(payload: dict[str, Any]) -> dict[str, Any]:
    return {
        "event": "workspace_event",
        "event_id": payload["event_id"],
        "data": payload,
    }


class _AsyncSubscriber:
    def __init__(self, workspace_id: str, loop: asyncio.AbstractEventLoop, maxsize: int):
        self.workspace_id = workspace_id
        self.loop = loop
        self.queue: asyncio.Queue[dict[str, Any] | None] = asyncio.Queue(maxsize=maxsize)
        self.closed = False

    def _enqueue_on_loop(self, frame: dict[str, Any] | None) -> None:
        if self.closed:
            return
        if frame is None:
            self.closed = True
            self._drain_queue()
            try:
                self.queue.put_nowait(None)
            except asyncio.QueueFull:
                pass
            return
        try:
            self.queue.put_nowait(frame)
        except asyncio.QueueFull:
            self._drain_queue()
            try:
                self.queue.put_nowait(_resync_frame(self.workspace_id, "subscriber_overflow"))
            except asyncio.QueueFull:
                pass

    def _drain_queue(self) -> None:
        while True:
            try:
                self.queue.get_nowait()
            except asyncio.QueueEmpty:
                break

    def push_direct(self, frame: dict[str, Any] | None) -> None:
        self._enqueue_on_loop(frame)

    def push_threadsafe(self, frame: dict[str, Any] | None) -> bool:
        if self.closed or self.loop.is_closed():
            return False
        try:
            self.loop.call_soon_threadsafe(self._enqueue_on_loop, frame)
            return True
        except RuntimeError:
            self.closed = True
            return False


class _SyncSubscriber:
    def __init__(self, workspace_id: str, maxsize: int):
        self.workspace_id = workspace_id
        self.queue: queue.Queue[dict[str, Any] | None] = queue.Queue(maxsize=maxsize)
        self.closed = False
        self._push_lock = threading.Lock()

    def _drain_queue(self) -> None:
        while True:
            try:
                self.queue.get_nowait()
            except queue.Empty:
                break

    def push_direct(self, frame: dict[str, Any] | None) -> None:
        with self._push_lock:
            if self.closed:
                return
            if frame is None:
                self.closed = True
                self._drain_queue()
                try:
                    self.queue.put_nowait(None)
                except queue.Full:
                    pass
                return
            try:
                self.queue.put_nowait(frame)
            except queue.Full:
                self._drain_queue()
                try:
                    self.queue.put_nowait(_resync_frame(self.workspace_id, "subscriber_overflow"))
                except queue.Full:
                    pass

    def push_threadsafe(self, frame: dict[str, Any] | None) -> bool:
        if self.closed:
            return False
        self.push_direct(frame)
        return not self.closed

    def get(self, timeout: float = 5.0) -> dict[str, Any] | None:
        return self.queue.get(timeout=timeout)


class WorkspaceEventBroker:
    """Per-worker PostgreSQL LISTEN/NOTIFY fan-out broker with bounded replay ring buffer."""

    def __init__(
        self,
        pg_dsn: str | None = None,
        *,
        buffer_size: int = 128,
        subscriber_queue_size: int = 64,
        heartbeat_seconds: int = 15,
        max_workspaces: int = 2048,
        channel: str = WORKSPACE_EVENTS_CHANNEL,
    ):
        self.pg_dsn = pg_dsn
        self.buffer_size = max(1, int(buffer_size))
        self.subscriber_queue_size = max(1, int(subscriber_queue_size))
        self.heartbeat_seconds = max(1, int(heartbeat_seconds))
        self.max_workspaces = max(16, int(max_workspaces))
        self.channel = channel

        self._lock = threading.Lock()
        self._history: OrderedDict[str, deque[dict[str, Any]]] = OrderedDict()
        self._subscribers: dict[str, set[_AsyncSubscriber | _SyncSubscriber]] = {}

        self._stop_event = threading.Event()
        self._ready_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._conn_lock = threading.Lock()
        self._active_conn: psycopg.Connection | None = None

    def start(self) -> None:
        if not self.pg_dsn:
            self._ready_event.set()
            return
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return
            self._stop_event.clear()
            self._ready_event.clear()
            self._thread = threading.Thread(
                target=self._listen_loop,
                name="workspace-events-listener",
                daemon=True,
            )
            self._thread.start()

    def wait_ready(self, timeout: float = 5.0) -> bool:
        return self._ready_event.wait(timeout=timeout)

    def close(self) -> None:
        self._stop_event.set()
        with self._conn_lock:
            conn = self._active_conn
        if conn is not None:
            try:
                conn.cancel()
            except Exception:
                pass
        thread = self._thread
        if thread is not None and thread.is_alive():
            thread.join(timeout=3.0)
        with self._lock:
            all_subs = [sub for bucket in self._subscribers.values() for sub in bucket]
            self._subscribers.clear()
        for sub in all_subs:
            sub.push_threadsafe(None)

    def _listen_loop(self) -> None:
        assert self.pg_dsn is not None
        backoff = 0.2
        had_connected = False
        while not self._stop_event.is_set():
            conn: psycopg.Connection | None = None
            try:
                conn = psycopg.connect(self.pg_dsn, autocommit=True, connect_timeout=5)
                with self._conn_lock:
                    self._active_conn = conn
                conn.execute(f"LISTEN {self.channel}")
                self._ready_event.set()
                backoff = 0.2
                if had_connected:
                    self.notify_resync_all("listener_reconnected")
                had_connected = True
                while not self._stop_event.is_set():
                    for notify in conn.notifies(timeout=0.25):
                        if notify.channel != self.channel:
                            continue
                        self._handle_raw_payload(notify.payload)
            except Exception as exc:
                if not self._stop_event.is_set():
                    logger.warning("Workspace LISTEN connection interrupted (%s); retrying in %.1fs", exc, backoff)
            finally:
                with self._conn_lock:
                    if self._active_conn is conn:
                        self._active_conn = None
                if conn is not None:
                    try:
                        conn.close()
                    except Exception:
                        pass
            if not self._stop_event.is_set():
                self._stop_event.wait(backoff)
                backoff = min(backoff * 2.0, 5.0)

    def _handle_raw_payload(self, raw: str) -> None:
        try:
            payload = json.loads(raw)
        except ValueError:
            logger.warning("Ignoring malformed workspace event payload")
            return
        if not isinstance(payload, dict):
            return
        ws_id = payload.get("workspace_id")
        event_id = payload.get("event_id")
        kind = payload.get("kind")
        if not isinstance(ws_id, str) or not isinstance(event_id, str) or kind not in ALLOWED_EVENT_KINDS:
            return
        self.publish_local(payload)

    def publish_local(self, payload: dict[str, Any]) -> None:
        ws_id = str(payload["workspace_id"])
        frame = _workspace_event_frame(payload)
        dead: list[_AsyncSubscriber | _SyncSubscriber] = []
        with self._lock:
            bucket = self._history.get(ws_id)
            if bucket is None:
                bucket = deque(maxlen=self.buffer_size)
                self._history[ws_id] = bucket
                if len(self._history) > self.max_workspaces:
                    self._history.popitem(last=False)
            else:
                self._history.move_to_end(ws_id)
            bucket.append(payload)
            subscribers = list(self._subscribers.get(ws_id, ()))
        for sub in subscribers:
            if not sub.push_threadsafe(frame):
                dead.append(sub)
        if dead:
            with self._lock:
                current = self._subscribers.get(ws_id)
                if current:
                    for sub in dead:
                        current.discard(sub)
                    if not current:
                        self._subscribers.pop(ws_id, None)

    def notify_resync_all(self, reason: str) -> None:
        with self._lock:
            snapshot = [(ws_id, list(subs)) for ws_id, subs in self._subscribers.items()]
        for ws_id, subs in snapshot:
            frame = _resync_frame(ws_id, reason)
            for sub in subs:
                sub.push_threadsafe(frame)

    def _register_and_seed(
        self,
        ws_id: str,
        sub: _AsyncSubscriber | _SyncSubscriber,
        last_event_id: str | None,
    ) -> None:
        with self._lock:
            self._subscribers.setdefault(ws_id, set()).add(sub)
            if last_event_id:
                history = list(self._history.get(ws_id, ()))
                match_idx = next(
                    (idx for idx, item in enumerate(history) if item.get("event_id") == last_event_id),
                    None,
                )
                if match_idx is None:
                    sub.push_direct(_resync_frame(ws_id, "cursor_expired"))
                else:
                    backlog = history[match_idx + 1:]
                    if len(backlog) > self.subscriber_queue_size:
                        sub.push_direct(_resync_frame(ws_id, "subscriber_overflow"))
                    else:
                        for item in backlog:
                            sub.push_direct(_workspace_event_frame(item))

    def _unregister(self, ws_id: str, sub: _AsyncSubscriber | _SyncSubscriber) -> None:
        sub.closed = True
        with self._lock:
            bucket = self._subscribers.get(ws_id)
            if bucket is not None:
                bucket.discard(sub)
                if not bucket:
                    self._subscribers.pop(ws_id, None)

    @asynccontextmanager
    async def subscribe(self, workspace_id: UUID | str, *, last_event_id: str | None = None):
        ws_id = str(workspace_id)
        loop = asyncio.get_running_loop()
        sub = _AsyncSubscriber(ws_id, loop, maxsize=self.subscriber_queue_size)
        self._register_and_seed(ws_id, sub, (last_event_id or "").strip() or None)
        try:
            yield sub
        finally:
            self._unregister(ws_id, sub)

    @contextmanager
    def subscribe_sync(self, workspace_id: UUID | str, *, last_event_id: str | None = None):
        ws_id = str(workspace_id)
        sub = _SyncSubscriber(ws_id, maxsize=self.subscriber_queue_size)
        self._register_and_seed(ws_id, sub, (last_event_id or "").strip() or None)
        try:
            yield sub
        finally:
            self._unregister(ws_id, sub)

    def subscriber_count(self, workspace_id: UUID | str | None = None) -> int:
        with self._lock:
            if workspace_id is None:
                return sum(len(bucket) for bucket in self._subscribers.values())
            return len(self._subscribers.get(str(workspace_id), ()))
