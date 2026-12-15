"""V2.1-S2 tests: SSE auth/pool isolation, PG LISTEN/NOTIFY multi-worker fan-out, and Last-Event-ID replay."""

from __future__ import annotations

import json
import os
from pathlib import Path
import queue
import threading
import time
from uuid import UUID, uuid4

from sqlalchemy.engine import make_url

from app.main import app
from app.modules.workspaces.events import WorkspaceEventBroker, emit_workspace_event
from tests.fixtures_generator import make_fjnu_pdf
from tests.test_guidance import second_mentor
from tests.test_s0_platform_core import (
    API, _analysis, _claim, _class, _join, _json, _publish, _task, _upload, login,
)
from tests.test_s4_polyglot_mongo_render import real_mongo, s4_pg, s4_runtime

BACKEND_DIR = Path(__file__).resolve().parents[1]
ROOT = Path(os.getenv("TEST_REPO_ROOT", str(BACKEND_DIR.parent)))
CONTRACT_PAYLOAD_KEYS = {
    "event_id",
    "workspace_id",
    "kind",
    "entity_id",
    "version_id",
    "action",
    "actor_id",
    "ts",
}


def _pg_dsn_from_engine(engine) -> str:
    return engine.url.set(drivername="postgresql").render_as_string(hide_password=False)


def _read_sse_frames(resp, *, count: int) -> list[dict]:
    """Read `count` non-comment SSE event frames from an open streaming httpx response."""
    frames: list[dict] = []
    event_name = "message"
    event_id: str | None = None
    data_lines: list[str] = []
    for raw_line in resp.iter_lines():
        line = raw_line.strip("\r")
        if line == "":
            if data_lines:
                frames.append({
                    "id": event_id,
                    "event": event_name,
                    "data": json.loads("\n".join(data_lines)),
                })
                if len(frames) >= count:
                    break
            event_name = "message"
            event_id = None
            data_lines = []
            continue
        if line.startswith(":"):
            continue
        field, _, value = line.partition(":")
        if value.startswith(" "):
            value = value[1:]
        if field == "event":
            event_name = value
        elif field == "id":
            event_id = value
        elif field == "data":
            data_lines.append(value)
    return frames


def _setup_pdf_workspace(client, db_sessions, tmp_path):
    sec, _ = login(client, "sec_lin")
    mentor, mentor_user = login(client, "mentor_chen")
    student, student_user = login(client, "stu_zhang")
    peer, _ = login(client, "stu_li")
    other_mentor = second_mentor(db_sessions)

    group = _class(client, mentor)
    _json(_join(client, student, group))
    _json(_join(client, peer, group))
    task = _task(client, sec, targets=[group["id"]])
    _publish(client, sec, task)
    workspace = _json(_claim(client, student, task), 201)

    pdf_path = make_fjnu_pdf(tmp_path / "v21_s2_case", violation="LINE_SPACING_MIN")
    pdf_ver = _upload(client, student, workspace, pdf_path.name, pdf_path.read_bytes())
    pdf_detail = _analysis(client, student, workspace, pdf_ver)
    assert pdf_detail["analysis_status"] == "completed"

    return {
        "workspace": workspace["id"],
        "workspace_obj": workspace,
        "pdf_ver": pdf_ver["version_id"],
        "pdf_detail": pdf_detail,
        "sec": sec,
        "mentor": mentor,
        "mentor_user": mentor_user,
        "student": student,
        "student_user": student_user,
        "peer": peer,
        "other_mentor": other_mentor,
    }


def _create_pdf_bbox_issue(client, ctx, *, title="实时坐标批注"):
    return _json(
        client.post(
            f"{API}/workspaces/{ctx['workspace']}/issues",
            headers=ctx["mentor"],
            json={
                "anchor_kind": "pdf_bbox",
                "version_id": ctx["pdf_ver"],
                "run_id": ctx["pdf_detail"]["run_id"],
                "page": 1,
                "bbox": {"x0": 0.12, "y0": 0.22, "x1": 0.84, "y1": 0.34},
                "quads": [[0.12, 0.22, 0.84, 0.28], [0.12, 0.28, 0.72, 0.34]],
                "excerpt": "实时批注测试摘录",
                "category": "内容",
                "title": title,
                "body": "请核对本段图表与正文论述一致性。",
            },
        ),
        201,
    )


def _wait_broker_events(broker: WorkspaceEventBroker, ws_id: str, min_count: int, timeout: float = 5.0) -> list[dict]:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        with broker._lock:
            items = list(broker._history.get(ws_id, ()))
        if len(items) >= min_count:
            return items
        time.sleep(0.05)
    with broker._lock:
        return list(broker._history.get(ws_id, ()))


def test_sse_auth_and_stream_headers(s4_runtime, s4_pg, tmp_path):
    client, db_sessions, _ = s4_runtime
    ctx = _setup_pdf_workspace(client, db_sessions, tmp_path)
    stream_url = f"{API}/workspaces/{ctx['workspace']}/events/stream"
    missing_url = f"{API}/workspaces/{uuid4()}/events/stream"
    student_jwt = ctx["student"]["Authorization"].split(" ", 1)[1]

    # 1. Unauthenticated, invalid Bearer token & URL query token rejection (401)
    unauth = client.get(stream_url)
    assert unauth.status_code == 401
    assert unauth.headers.get("www-authenticate") == "Bearer"
    invalid_tok = client.get(stream_url, headers={"Authorization": "Bearer invalid.jwt.token"})
    assert invalid_tok.status_code == 401
    assert invalid_tok.headers.get("www-authenticate") == "Bearer"
    assert client.get(f"{stream_url}?token={student_jwt}").status_code == 401
    assert client.get(f"{stream_url}?access_token={student_jwt}").status_code == 401
    assert client.get(f"{stream_url}?token={student_jwt}", headers=ctx["student"]).status_code == 401

    # 2. Cross-role isolation (403) & non-existent workspace (404)
    for denied in (ctx["peer"], ctx["other_mentor"], ctx["sec"]):
        assert client.get(stream_url, headers=denied).status_code == 403
    assert client.get(missing_url, headers=ctx["student"]).status_code == 404
    assert client.get(missing_url, headers=ctx["mentor"]).status_code == 404

    # 3. Authorized student & mentor SSE headers, initial `connected` frame, and DB pool release
    broker: WorkspaceEventBroker = app.state.workspace_events
    for allowed in (ctx["student"], ctx["mentor"]):
        with client.stream("GET", stream_url, headers=allowed) as resp:
            assert resp.status_code == 200
            assert resp.headers["content-type"].lower().startswith("text/event-stream")
            assert "charset=utf-8" in resp.headers["content-type"].lower()
            assert resp.headers["cache-control"] == "no-cache, no-transform"
            assert resp.headers["x-accel-buffering"] == "no"

            frames = _read_sse_frames(resp, count=1)
            assert len(frames) == 1
            assert frames[0]["event"] == "connected"
            assert frames[0]["data"]["workspace_id"] == ctx["workspace"]
            assert isinstance(frames[0]["data"]["heartbeat_seconds"], int)
            assert frames[0]["data"]["heartbeat_seconds"] >= 1
            assert frames[0]["data"]["ts"].endswith("Z")

            # While the SSE stream is actively open, zero SQLAlchemy pool slots may be checked out!
            assert broker.subscriber_count(ctx["workspace"]) >= 1
            assert s4_pg.pool.checkedout() == 0

    # Wait briefly for ASGI generator cleanup on disconnect
    deadline = time.monotonic() + 2.0
    while broker.subscriber_count(ctx["workspace"]) > 0 and time.monotonic() < deadline:
        time.sleep(0.05)
    assert broker.subscriber_count(ctx["workspace"]) == 0


def test_pg_notify_transactional_and_multiworker(s4_runtime, s4_pg, tmp_path):
    client, db_sessions, _ = s4_runtime
    dsn = _pg_dsn_from_engine(s4_pg)

    worker_a = WorkspaceEventBroker(dsn, buffer_size=64, subscriber_queue_size=32)
    worker_b = WorkspaceEventBroker(dsn, buffer_size=64, subscriber_queue_size=32)
    worker_a.start()
    worker_b.start()
    try:
        assert worker_a.wait_ready(timeout=5.0)
        assert worker_b.wait_ready(timeout=5.0)

        ctx = _setup_pdf_workspace(client, db_sessions, tmp_path)
        ws_id = ctx["workspace"]

        # Both workers must already have received version_uploaded & analysis_completed from setup!
        hist_a = _wait_broker_events(worker_a, ws_id, 2)
        hist_b = _wait_broker_events(worker_b, ws_id, 2)
        assert [e["kind"] for e in hist_a[:2]] == ["version_uploaded", "analysis_completed"]
        assert [e["kind"] for e in hist_b[:2]] == ["version_uploaded", "analysis_completed"]
        assert [e["event_id"] for e in hist_a[:2]] == [e["event_id"] for e in hist_b[:2]]

        with worker_a.subscribe_sync(ws_id) as sub_a, worker_b.subscribe_sync(ws_id) as sub_b:
            # 1. Create pdf_bbox manual issue
            issue = _create_pdf_bbox_issue(client, ctx, title="双 worker 扇出测试")
            # 2. Student comment, mentor close, mentor reopen
            for headers, action, msg in (
                (ctx["student"], "comment", "已收到，正在核对图 1 数据。"),
                (ctx["mentor"], "close", "修改已核实。"),
                (ctx["mentor"], "reopen", "请补充图注单位。"),
            ):
                _json(
                    client.post(
                        f"{API}/workspaces/{ws_id}/issues/{issue['id']}/events",
                        headers=headers,
                        json={
                            "version_id": ctx["pdf_ver"],
                            "run_id": ctx["pdf_detail"]["run_id"],
                            "action": action,
                            "message": msg,
                        },
                    )
                )

            # 3. Upload a second PDF version and let analysis finish
            v2_path = make_fjnu_pdf(tmp_path / "v21_s2_v2", violation=None)
            v2_ver = _upload(client, ctx["student"], ctx["workspace_obj"], v2_path.name, v2_path.read_bytes())
            v2_detail = _analysis(client, ctx["student"], ctx["workspace_obj"], v2_ver)
            assert v2_detail["analysis_status"] == "completed"

            expected_seq = [
                ("issue_created", None),
                ("issue_event", "comment"),
                ("issue_event", "close"),
                ("issue_event", "reopen"),
                ("version_uploaded", None),
                ("analysis_completed", None),
            ]
            for worker_label, sub in (("worker_a", sub_a), ("worker_b", sub_b)):
                received = [sub.get(timeout=5.0) for _ in expected_seq]
                actual_seq = [(f["data"]["kind"], f["data"]["action"]) for f in received]
                assert actual_seq == expected_seq, f"{worker_label} mismatch: {actual_seq}"
                for frame in received:
                    payload = frame["data"]
                    assert set(payload.keys()) == CONTRACT_PAYLOAD_KEYS
                    assert payload["workspace_id"] == ws_id
                    # Ensure lightweight metadata only: no body/excerpt/title/token leaked
                    serialized = json.dumps(payload, ensure_ascii=False)
                    assert "双 worker 扇出测试" not in serialized
                    assert "已收到，正在核对图 1 数据" not in serialized

            # 4. Transaction rollback MUST emit ZERO ghost events to either worker!
            ghost_entity = uuid4()
            with db_sessions() as db:
                emit_workspace_event(
                    db,
                    workspace_id=ws_id,
                    kind="issue_created",
                    entity_id=ghost_entity,
                    version_id=ctx["pdf_ver"],
                    actor_id=ctx["mentor_user"]["id"],
                )
                db.flush()
                db.rollback()

            # Verify silence for 0.4s, then commit a sentinel event and assert sentinel is the FIRST event received.
            for sub in (sub_a, sub_b):
                try:
                    unexpected = sub.get(timeout=0.4)
                    raise AssertionError(f"Ghost event emitted after rollback: {unexpected}")
                except queue.Empty:
                    pass

            sentinel_entity = uuid4()
            with db_sessions() as db:
                emit_workspace_event(
                    db,
                    workspace_id=ws_id,
                    kind="rejudge_completed",
                    entity_id=sentinel_entity,
                    version_id=ctx["pdf_ver"],
                    actor_id=ctx["mentor_user"]["id"],
                )
                db.commit()

            for sub in (sub_a, sub_b):
                frame = sub.get(timeout=5.0)
                assert frame["data"]["kind"] == "rejudge_completed"
                assert frame["data"]["entity_id"] == str(sentinel_entity)
    finally:
        worker_a.close()
        worker_b.close()


def test_sse_reconnect_last_event_id(s4_runtime, s4_pg, tmp_path):
    client, db_sessions, _ = s4_runtime
    ctx = _setup_pdf_workspace(client, db_sessions, tmp_path)
    ws_id = ctx["workspace"]
    stream_url = f"{API}/workspaces/{ws_id}/events/stream"
    broker: WorkspaceEventBroker = app.state.workspace_events

    # 1. Create baseline issue E1 and record its event_id from the live SSE stream
    issue = _create_pdf_bbox_issue(client, ctx, title="断线重连测试")
    baseline = _wait_broker_events(broker, ws_id, 3)
    e1 = next(item for item in baseline if item["kind"] == "issue_created" and item["entity_id"] == issue["id"])
    e1_id = e1["event_id"]

    # 2. While client is disconnected, perform 3 sequential mutations (E2, E3, E4)
    for headers, action, msg in (
        (ctx["student"], "comment", "断线期间学生回复 1"),
        (ctx["mentor"], "close", "断线期间导师关闭"),
        (ctx["mentor"], "reopen", "断线期间导师重开"),
    ):
        _json(
            client.post(
                f"{API}/workspaces/{ws_id}/issues/{issue['id']}/events",
                headers=headers,
                json={
                    "version_id": ctx["pdf_ver"],
                    "run_id": ctx["pdf_detail"]["run_id"],
                    "action": action,
                    "message": msg,
                },
            )
        )

    # Wait until broker's LISTEN thread has buffered E2, E3, E4 (3 setup/create + 3 events = 6)
    buffered = _wait_broker_events(broker, ws_id, 6)
    assert len(buffered) >= 6

    # 3. Reconnect with Last-Event-ID = E1 -> must replay E2, E3, E4 in exact order without gaps!
    with client.stream("GET", stream_url, headers=ctx["student"] | {"Last-Event-ID": e1_id}) as resp:
        assert resp.status_code == 200
        frames = _read_sse_frames(resp, count=4)
        assert frames[0]["event"] == "connected"
        replayed = frames[1:]
        assert [f["event"] for f in replayed] == ["workspace_event", "workspace_event", "workspace_event"]
        assert [(f["data"]["kind"], f["data"]["action"]) for f in replayed] == [
            ("issue_event", "comment"),
            ("issue_event", "close"),
            ("issue_event", "reopen"),
        ]
        # Every replayed frame must carry its event_id as SSE id in strictly increasing order
        ids = [f["id"] for f in replayed]
        assert all(i and i > e1_id for i in ids)
        assert ids == sorted(ids)

    # 4. Reconnect with expired/unknown cursor -> must receive event: resync_required (reason=cursor_expired)
    with client.stream(
        "GET", stream_url, headers=ctx["mentor"] | {"Last-Event-ID": "0000000000000000000-unknown0"}
    ) as resp:
        assert resp.status_code == 200
        frames = _read_sse_frames(resp, count=2)
        assert frames[0]["event"] == "connected"
        assert frames[1]["event"] == "resync_required"
        assert frames[1]["data"]["workspace_id"] == ws_id
        assert frames[1]["data"]["reason"] == "cursor_expired"

    # 5. Slow subscriber overflow -> emits resync_required(subscriber_overflow) without blocking other workspaces
    dsn = _pg_dsn_from_engine(s4_pg)
    small_broker = WorkspaceEventBroker(dsn, buffer_size=16, subscriber_queue_size=2)
    small_broker.start()
    try:
        assert small_broker.wait_ready(timeout=5.0)
        other_ws = str(uuid4())
        with small_broker.subscribe_sync(ws_id) as slow_sub, small_broker.subscribe_sync(other_ws) as fast_sub:
            with db_sessions() as db:
                for i in range(5):
                    emit_workspace_event(
                        db,
                        workspace_id=ws_id,
                        kind="issue_event",
                        entity_id=issue["id"],
                        version_id=ctx["pdf_ver"],
                        action="comment",
                    )
                emit_workspace_event(
                    db,
                    workspace_id=other_ws,
                    kind="version_uploaded",
                    entity_id=uuid4(),
                    version_id=uuid4(),
                )
                db.commit()

            # Fast subscriber on another workspace is unaffected and gets its event promptly
            fast_frame = fast_sub.get(timeout=5.0)
            assert fast_frame["event"] == "workspace_event"
            assert fast_frame["data"]["workspace_id"] == other_ws
            assert fast_frame["data"]["kind"] == "version_uploaded"

            # Slow subscriber queue (maxsize=2) overflowed on 5 events -> receives resync_required(subscriber_overflow)
            slow_frames = []
            deadline = time.monotonic() + 5.0
            while time.monotonic() < deadline:
                try:
                    slow_frames.append(slow_sub.get(timeout=0.3))
                    if any(f["event"] == "resync_required" for f in slow_frames):
                        break
                except queue.Empty:
                    if slow_frames:
                        break
            resync = next((f for f in slow_frames if f["event"] == "resync_required"), None)
            assert resync is not None, f"expected subscriber_overflow resync_required, got {slow_frames}"
            assert resync["data"]["workspace_id"] == ws_id
            assert resync["data"]["reason"] == "subscriber_overflow"
    finally:
        small_broker.close()
