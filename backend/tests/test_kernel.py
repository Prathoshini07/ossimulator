from __future__ import annotations

import sys
from pathlib import Path

from fastapi.testclient import TestClient

# Ensure backend package is importable when running from repo root or backend/
REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from backend.app.kernel import OSKernel
from backend.app.main import app
from backend.app.models import (
    ContiguousFitAlgorithm,
    IOBurstIn,
    MemoryMode,
    PageReplacementAlgorithm,
    ProcessCreateIn,
    ProcessState,
    ResourceOpIn,
    SchedulingAlgorithm,
    SimulationConfig,
)
from backend.app.presets import build_preset_kernel


def test_preemptive_priority_and_context_switch_overhead():
    cfg = SimulationConfig(
        scheduling_algorithm=SchedulingAlgorithm.PREEMPTIVE_PRIORITY,
        context_switch_overhead=1,
        aging_enabled=False,
        memory_mode=MemoryMode.CONTIGUOUS,
        total_frames=16,
    )
    kernel = OSKernel(cfg)
    p1 = kernel.add_process(
        ProcessCreateIn(name="P1-Low", arrival_time=0, burst_time=5, priority=5, page_sequence=[0])
    )
    p2 = kernel.add_process(
        ProcessCreateIn(name="P2-High", arrival_time=2, burst_time=2, priority=1, page_sequence=[0])
    )

    # Tick 0, 1: P1 runs (remaining 5 -> 3)
    kernel.step_forward()
    kernel.step_forward()
    snap2 = kernel.current_snapshot()
    assert snap2.processes[p1.pid].remaining_time == 3
    assert snap2.running_pid == p1.pid

    # Tick 2: P2 arrives with higher priority (1 < 5) -> preempts P1, 1 tick CS
    snap3 = kernel.step_forward()
    assert snap3.gantt_history[-1].status == "CONTEXT_SWITCH"
    assert snap3.metrics.preemptions == 1
    assert snap3.running_pid == p2.pid

    # Tick 3, 4: P2 executes 2 ticks and terminates
    kernel.step_forward()
    snap5 = kernel.step_forward()
    assert snap5.processes[p2.pid].state == ProcessState.TERMINATED
    assert snap5.processes[p2.pid].completion_time == 5

    # Run to completion
    while not kernel.current_snapshot().is_finished:
        kernel.step_forward()

    final = kernel.current_snapshot()
    assert final.processes[p1.pid].state == ProcessState.TERMINATED
    assert final.metrics.completed_processes == 2


def test_aging_prevents_starvation():
    # With aging disabled, low-priority P1 starves until urgent stream stops
    no_age = build_preset_kernel("starvation")
    no_age.update_config({"aging_enabled": False})
    while not no_age.current_snapshot().is_finished:
        no_age.step_forward()
    no_age_p1_completion = no_age.current_snapshot().processes[1].completion_time

    # With aging enabled, P1 gets boosted and completes much earlier
    with_age = build_preset_kernel("starvation")
    with_age.update_config({"aging_enabled": True, "aging_interval": 3, "aging_step": 2})
    while not with_age.current_snapshot().is_finished:
        with_age.step_forward()
    with_age_snap = with_age.current_snapshot()
    assert with_age_snap.processes[1].completion_time < no_age_p1_completion
    assert with_age_snap.processes[1].dynamic_priority < with_age_snap.processes[1].base_priority
    assert any(e.category == "AGING" for e in with_age_snap.event_log)


def test_paging_fault_latency_and_replacement_algorithms():
    for algo in (
        PageReplacementAlgorithm.FIFO,
        PageReplacementAlgorithm.LRU,
        PageReplacementAlgorithm.CLOCK,
    ):
        cfg = SimulationConfig(
            scheduling_algorithm=SchedulingAlgorithm.PREEMPTIVE_PRIORITY,
            total_frames=2,
            page_replacement=algo,
            page_fault_latency=2,
            aging_enabled=False,
        )
        kernel = OSKernel(cfg)
        p1 = kernel.add_process(
            ProcessCreateIn(
                name="P1",
                arrival_time=0,
                burst_time=4,
                priority=1,
                page_sequence=[0, 1, 2, 0],
                write_pages=[1],
                initial_working_set=1,
            )
        )
        p2 = kernel.add_process(
            ProcessCreateIn(
                name="P2",
                arrival_time=0,
                burst_time=2,
                priority=3,
                page_sequence=[0, 0],
                initial_working_set=1,
            )
        )

        # Tick 0: P1 faults on VP 0 -> goes WAITING(2), P2 immediately dispatches and faults on VP 0
        s1 = kernel.step_forward()
        assert s1.processes[p1.pid].state == ProcessState.WAITING
        assert s1.processes[p2.pid].state == ProcessState.WAITING
        assert s1.processes[p1.pid].page_faults == 1
        assert s1.processes[p2.pid].page_faults == 1

        while not kernel.current_snapshot().is_finished:
            kernel.step_forward()

        final = kernel.current_snapshot()
        assert final.processes[p1.pid].state == ProcessState.TERMINATED
        assert final.processes[p2.pid].state == ProcessState.TERMINATED
        assert final.metrics.page_faults >= 3
        # Ensure frames freed upon termination
        assert final.metrics.ram_used_frames == 0


def test_contiguous_fragmentation_and_compaction():
    kernel = build_preset_kernel("fragmentation")
    # Advance until tick 7 (P2 finished at ~5, P4 arrived at 6 and is held in NEW due to fragmentation)
    snap = kernel.seek(8)
    p4_pid = 4
    assert snap.processes[p4_pid].state == ProcessState.NEW
    assert snap.metrics.external_fragmentation_frames > 0

    # Compact memory and step forward: P4 should now be admitted!
    kernel.compact_memory()
    snap_after_compact = kernel.step_forward()
    assert snap_after_compact.processes[p4_pid].state in (
        ProcessState.READY,
        ProcessState.RUNNING,
    )
    assert snap_after_compact.metrics.external_fragmentation_frames == 0


def test_io_burst_and_deadlock_detection():
    # Test I/O burst transition RUNNING -> WAITING -> READY
    cfg = SimulationConfig(total_frames=8, page_fault_latency=1)
    k = OSKernel(cfg)
    p1 = k.add_process(
        ProcessCreateIn(
            name="P1-IO",
            arrival_time=0,
            burst_time=3,
            priority=2,
            page_sequence=[0, 0, 0],
            io_schedule=[IOBurstIn(at_cpu_tick=1, duration=2, device="SSD")],
        )
    )
    k.seek(2)  # tick 0: PF(0), tick 1: PF resolved + runs cpu_tick 0 -> cpu_executed=1
    s3 = k.step_forward()  # tick 2: triggers IO at cpu_tick=1 -> WAITING
    assert s3.processes[p1.pid].state == ProcessState.WAITING
    assert "IO:SSD" in s3.processes[p1.pid].wait_reason

    # Test deterministic deadlock preset
    dk = build_preset_kernel("deadlock")
    while not dk.current_snapshot().is_finished and dk.current_snapshot().tick < 20:
        dk.step_forward()
    final = dk.current_snapshot()
    assert final.metrics.deadlock_detected is True
    assert set(final.metrics.deadlocked_pids) == {1, 2}
    assert any(e.category == "DEADLOCK" for e in final.event_log)


def test_time_travel_and_branching():
    kernel = build_preset_kernel("preemption")
    kernel.seek(6)
    snap6 = kernel.current_snapshot()
    assert snap6.tick == 6

    s5 = kernel.step_backward()
    assert s5.tick == 5
    s3 = kernel.seek(3)
    assert s3.tick == 3

    # Step forward from cached history
    s4 = kernel.step_forward()
    assert s4.tick == 4

    # Reset back to tick 0
    s0 = kernel.reset()
    assert s0.tick == 0
    assert len(s0.gantt_history) == 0


def test_fastapi_rest_and_websocket():
    client = TestClient(app)

    res = client.get("/api/presets")
    assert res.status_code == 200
    assert len(res.json()["presets"]) >= 4

    sess_res = client.post("/api/sessions?preset_id=preemption")
    assert sess_res.status_code == 200
    sid = sess_res.json()["session_id"]
    assert sess_res.json()["snapshot"]["tick"] == 0

    step_res = client.post(f"/api/sessions/{sid}/step?steps=3")
    assert step_res.status_code == 200
    assert step_res.json()["snapshot"]["tick"] == 3

    back_res = client.post(f"/api/sessions/{sid}/step-back")
    assert back_res.status_code == 200
    assert back_res.json()["snapshot"]["tick"] == 2

    with client.websocket_connect(f"/ws/{sid}") as ws:
        init_msg = ws.receive_json()
        assert init_msg["type"] == "snapshot"
        assert init_msg["snapshot"]["tick"] == 2

        ws.send_json({"action": "step"})
        step_msg = ws.receive_json()
        assert step_msg["snapshot"]["tick"] == 3

        ws.send_json({"action": "reset"})
        reset_msg = ws.receive_json()
        assert reset_msg["snapshot"]["tick"] == 0


def test_kernel_serialization_and_vercel_entry():
    import json
    import os
    from backend.app.session_manager import SessionManager

    # 1) Full JSON round-trip of OSKernel history + cursor
    k = build_preset_kernel("preemption")
    k.seek(5)
    k.step_backward()
    raw_json = json.dumps(k.serialize_state())
    restored = OSKernel.from_serialized(json.loads(raw_json))
    assert restored.current_snapshot().tick == 4
    assert len(restored.history) == 6
    assert restored.step_forward().tick == 5
    assert restored.step_backward().tick == 4

    # 2) Simulated serverless external store across two SessionManager instances
    backing: dict[str, dict] = {}

    class FakeStore:
        def save(self, session_id: str, kernel: OSKernel, ttl_seconds: int) -> None:
            backing[session_id] = json.loads(json.dumps(kernel.serialize_state()))

        def load(self, session_id: str):
            data = backing.get(session_id)
            return OSKernel.from_serialized(data) if data else None

        def delete(self, session_id: str) -> None:
            backing.pop(session_id, None)

    sm1 = SessionManager(store=FakeStore())  # type: ignore[arg-type]
    entry1 = sm1.create_session("preemption")
    entry1.kernel.seek(3)
    sm1.save_session(entry1)

    sm2 = SessionManager(store=FakeStore())  # type: ignore[arg-type]
    entry2 = sm2.get_or_create(entry1.session_id)
    assert entry2.kernel.current_snapshot().tick == 3

    # 3) Vercel entrypoint + health flag
    from api.index import app as vercel_app

    os.environ["VERCEL"] = "1"
    try:
        client = TestClient(vercel_app)
        h = client.get("/api/health")
        assert h.status_code == 200
        assert h.json()["websocket_supported"] is False
    finally:
        os.environ.pop("VERCEL", None)
