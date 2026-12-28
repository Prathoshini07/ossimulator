from __future__ import annotations

import copy
from typing import Any, Dict, List, Optional, Set, Tuple

from .memory import MemoryManager
from .models import (
    ContiguousFitAlgorithm,
    FrameState,
    GanttSlice,
    IOBurstSpec,
    KernelEvent,
    MemoryMode,
    PCB,
    PageReplacementAlgorithm,
    PageTableEntry,
    ProcessCreateIn,
    ProcessState,
    ResourceOpSpec,
    ResourceState,
    SchedulingAlgorithm,
    SimulationConfig,
    SimulationSnapshot,
    SystemMetrics,
)
from .scheduler import Scheduler

PROCESS_PALETTE = [
    "#38bdf8",  # sky
    "#a78bfa",  # violet
    "#34d399",  # emerald
    "#fbbf24",  # amber
    "#f472b6",  # pink
    "#fb7185",  # rose
    "#2dd4bf",  # teal
    "#60a5fa",  # blue
    "#f97316",  # orange
    "#c084fc",  # purple
]


class OSKernel:
    """Unified discrete-event OS simulation kernel uniting CPU scheduling, MMU paging, I/O, and sync."""

    def __init__(self, config: Optional[SimulationConfig] = None):
        self.config: SimulationConfig = copy.deepcopy(config) if config else SimulationConfig()
        self.scheduler = Scheduler()
        self.memory = MemoryManager(total_frames=self.config.total_frames)

        self.tick: int = 0
        self.next_pid: int = 1
        self.ready_seq: int = 0
        self.processes: Dict[int, PCB] = {}
        self.resources: Dict[str, ResourceState] = {}

        self.running_pid: Optional[int] = None
        self.last_active_pid: Optional[int] = None
        self.context_switch_remaining: int = 0
        self.context_switch_target_pid: Optional[int] = None

        self.gantt_history: List[GanttSlice] = []
        self.event_log: List[KernelEvent] = []
        self.tick_events: List[KernelEvent] = []

        self.busy_ticks: int = 0
        self.idle_ticks: int = 0
        self.context_switch_ticks: int = 0
        self.context_switches: int = 0
        self.preemptions: int = 0
        self.deadlock_reported: bool = False
        self.is_finished: bool = False

        # Snapshot history for time-travel (index == tick)
        self.history: List[SimulationSnapshot] = []
        self.cursor: int = 0
        self._record_initial_snapshot()

    def _record_initial_snapshot(self) -> None:
        snap = self._build_snapshot()
        self.history = [snap]
        self.cursor = 0

    def _sync_live_to_cursor(self) -> None:
        """If user stepped backward and now mutates or branches, restore live state to cursor."""
        if self.cursor < len(self.history) - 1:
            self._restore_from_snapshot(self.history[self.cursor])
            self.history = self.history[: self.cursor + 1]

    def _restore_from_snapshot(self, snap: SimulationSnapshot) -> None:
        s = copy.deepcopy(snap)
        self.tick = s.tick
        self.is_finished = s.is_finished
        self.config = s.config
        self.context_switch_remaining = s.context_switch_remaining
        self.context_switch_target_pid = s.context_switch_target_pid
        self.running_pid = s.running_pid
        self.processes = s.processes
        self.resources = s.resources
        self.gantt_history = s.gantt_history
        self.event_log = s.event_log
        self.tick_events = s.tick_events
        self.memory.total_frames = s.config.total_frames
        self.memory.frames = s.ram_frames
        self.memory.clock_hand = s.clock_hand
        self.busy_ticks = s.metrics.busy_ticks
        self.idle_ticks = s.metrics.idle_ticks
        self.context_switch_ticks = s.metrics.context_switch_ticks
        self.context_switches = s.metrics.context_switches
        self.preemptions = s.metrics.preemptions
        self.deadlock_reported = s.metrics.deadlock_detected
        self.next_pid = max(self.processes.keys(), default=0) + 1
        self.ready_seq = max((p.ready_order for p in self.processes.values()), default=0)
        self.last_active_pid = self.running_pid

    def current_snapshot(self) -> SimulationSnapshot:
        return self.history[self.cursor]

    def serialize_state(self) -> Dict[str, Any]:
        """Serializes full kernel history and cursor to plain JSON-compatible dicts."""
        return {
            "cursor": self.cursor,
            "last_active_pid": self.last_active_pid,
            "history": [snap.to_dict() for snap in self.history],
        }

    @classmethod
    def from_serialized(cls, payload: Dict[str, Any]) -> OSKernel:
        """Reconstructs an OSKernel instance from serialized JSON snapshot history."""
        raw_history = payload.get("history") or []
        if not raw_history:
            return cls()
        history = [_snapshot_from_dict(item) for item in raw_history]
        cursor = max(0, min(int(payload.get("cursor", len(history) - 1)), len(history) - 1))
        kernel = cls(config=history[cursor].config)
        kernel.history = history
        kernel.cursor = cursor
        kernel._restore_from_snapshot(history[cursor])
        if "last_active_pid" in payload:
            kernel.last_active_pid = payload["last_active_pid"]
        return kernel

    def add_resource(self, name: str, capacity: int = 1) -> ResourceState:
        self._sync_live_to_cursor()
        if name not in self.resources:
            self.resources[name] = ResourceState(name=name, capacity=capacity, available=capacity)
            ev = KernelEvent(
                tick=self.tick,
                category="SYNC",
                severity="info",
                message=f"Created synchronization resource '{name}' (capacity={capacity})",
            )
            self.event_log.append(ev)
            self.history[self.cursor] = self._build_snapshot()
        return self.resources[name]

    def add_process(self, spec: ProcessCreateIn) -> PCB:
        self._sync_live_to_cursor()
        pid = self.next_pid
        self.next_pid += 1

        color = spec.color or PROCESS_PALETTE[(pid - 1) % len(PROCESS_PALETTE)]
        pages = list(spec.page_sequence) if spec.page_sequence else [i % 4 for i in range(spec.burst_time)]
        io_sched = [
            IOBurstSpec(at_cpu_tick=io.at_cpu_tick, duration=io.duration, device=io.device)
            for io in spec.io_schedule
        ]
        res_ops = [
            ResourceOpSpec(resource=op.resource, action=op.action, at_cpu_tick=op.at_cpu_tick)
            for op in spec.resource_ops
        ]
        for op in res_ops:
            if op.resource not in self.resources:
                self.resources[op.resource] = ResourceState(
                    name=op.resource, capacity=1, available=1
                )

        pcb = PCB(
            pid=pid,
            name=spec.name,
            arrival_time=spec.arrival_time,
            burst_time=spec.burst_time,
            remaining_time=spec.burst_time,
            base_priority=spec.priority,
            dynamic_priority=spec.priority,
            page_sequence=pages,
            write_pages=list(spec.write_pages),
            io_schedule=io_sched,
            resource_ops=res_ops,
            initial_working_set=spec.initial_working_set,
            memory_size=spec.memory_size,
            color=color,
        )
        self.processes[pid] = pcb
        self.is_finished = False
        self.event_log.append(
            KernelEvent(
                tick=self.tick,
                category="SYSTEM",
                pid=pid,
                severity="info",
                message=(
                    f"Submitted {pcb.name} (PID {pid}): arrival={pcb.arrival_time}, "
                    f"burst={pcb.burst_time}, priority={pcb.base_priority}"
                ),
            )
        )
        self.history[self.cursor] = self._build_snapshot()
        return pcb

    def update_config(self, updates: Dict[str, object]) -> SimulationConfig:
        self._sync_live_to_cursor()
        for key, val in updates.items():
            if val is not None and hasattr(self.config, key):
                setattr(self.config, key, val)
        if "total_frames" in updates and updates["total_frames"] is not None:
            self.memory.resize_ram(self.config.total_frames)
        self.event_log.append(
            KernelEvent(
                tick=self.tick,
                category="SYSTEM",
                severity="info",
                message="Updated kernel configuration",
            )
        )
        self.history[self.cursor] = self._build_snapshot()
        return self.config

    def compact_memory(self) -> SimulationSnapshot:
        self._sync_live_to_cursor()
        events = self.memory.compact_memory(self.processes, self.tick)
        self.tick_events = events
        self.event_log.extend(events)
        self.history[self.cursor] = self._build_snapshot()
        return self.history[self.cursor]

    def reset(self) -> SimulationSnapshot:
        """Resets the simulation back to tick 0 using the initial snapshot."""
        self._restore_from_snapshot(self.history[0])
        self.history = [self.history[0]]
        self.cursor = 0
        return self.history[0]

    def step_backward(self) -> SimulationSnapshot:
        if self.cursor > 0:
            self.cursor -= 1
        return self.history[self.cursor]

    def seek(self, target_tick: int) -> SimulationSnapshot:
        if target_tick < 0:
            target_tick = 0
        if target_tick < len(self.history):
            self.cursor = target_tick
            return self.history[self.cursor]
        while self.cursor < target_tick and not self.history[self.cursor].is_finished:
            self.step_forward()
        return self.history[self.cursor]

    def step_forward(self) -> SimulationSnapshot:
        if self.cursor < len(self.history) - 1:
            self.cursor += 1
            return self.history[self.cursor]

        if self.is_finished:
            return self.history[self.cursor]

        self._execute_one_tick()
        snap = self._build_snapshot()
        self.history.append(snap)
        self.cursor = len(self.history) - 1
        return snap

    def _ready_pids(self) -> List[int]:
        pids = [p.pid for p in self.processes.values() if p.state == ProcessState.READY]
        return self.scheduler.sort_ready_queue(pids, self.processes, self.config)

    def _move_to_ready(self, pcb: PCB) -> None:
        self.ready_seq += 1
        pcb.state = ProcessState.READY
        pcb.wait_reason = ""
        pcb.wait_remaining = 0
        pcb.waiting_for_resource = None
        pcb.ready_wait_ticks = 0
        pcb.ready_order = self.ready_seq

    def _release_resource(self, pcb: PCB, res_name: str, events: List[KernelEvent]) -> None:
        res = self.resources.get(res_name)
        if res is None:
            return
        if pcb.pid in res.owners:
            res.owners.remove(pcb.pid)
            res.available = min(res.capacity, res.available + 1)
        if res_name in pcb.held_resources:
            pcb.held_resources.remove(res_name)
        events.append(
            KernelEvent(
                tick=self.tick,
                category="SYNC",
                pid=pcb.pid,
                severity="info",
                message=f"{pcb.name} released {res_name}",
            )
        )
        while res.available > 0 and res.wait_queue:
            waiter_pid = res.wait_queue.pop(0)
            waiter = self.processes.get(waiter_pid)
            if waiter is None or waiter.state != ProcessState.WAITING:
                continue
            res.available -= 1
            res.owners.append(waiter_pid)
            waiter.held_resources.append(res_name)
            for op in waiter.resource_ops:
                if op.resource == res_name and op.action == "ACQUIRE" and not op.executed:
                    op.executed = True
                    break
            self._move_to_ready(waiter)
            events.append(
                KernelEvent(
                    tick=self.tick,
                    category="SYNC",
                    pid=waiter_pid,
                    severity="info",
                    message=f"{waiter.name} acquired {res_name} and moved WAITING -> READY",
                )
            )

    def _detect_deadlock(self) -> Tuple[bool, List[int]]:
        """Builds wait-for graph for blocked mutex waiters and finds cycles."""
        wait_for: Dict[int, Set[int]] = {}
        for res in self.resources.values():
            if not res.wait_queue or not res.owners:
                continue
            for waiter_pid in res.wait_queue:
                wait_for.setdefault(waiter_pid, set()).update(res.owners)

        if not wait_for:
            return False, []

        deadlocked: Set[int] = set()
        state: Dict[int, int] = {}  # 0=unvisited, 1=visiting, 2=visited

        def dfs(node: int, path: List[int]) -> None:
            state[node] = 1
            path.append(node)
            for nxt in wait_for.get(node, ()):
                if state.get(nxt, 0) == 1:
                    cycle_start = path.index(nxt)
                    deadlocked.update(path[cycle_start:])
                elif state.get(nxt, 0) == 0:
                    dfs(nxt, path)
            path.pop()
            state[node] = 2

        for pid in list(wait_for.keys()):
            if state.get(pid, 0) == 0:
                dfs(pid, [])

        return len(deadlocked) > 0, sorted(deadlocked)

    def _terminate_process(self, pcb: PCB, events: List[KernelEvent]) -> None:
        pcb.state = ProcessState.TERMINATED
        pcb.completion_time = self.tick + 1
        pcb.turnaround_time = pcb.completion_time - pcb.arrival_time
        pcb.quantum_used = 0
        for res_name in list(pcb.held_resources):
            self._release_resource(pcb, res_name, events)
        events.extend(self.memory.release_process_memory(pcb, self.tick))
        events.append(
            KernelEvent(
                tick=self.tick,
                category="TERMINATION",
                pid=pcb.pid,
                severity="success",
                message=(
                    f"{pcb.name} (PID {pcb.pid}) TERMINATED at tick {pcb.completion_time} "
                    f"(TAT={pcb.turnaround_time}, Wait={pcb.waiting_time}, Faults={pcb.page_faults})"
                ),
            )
        )
        if self.running_pid == pcb.pid:
            self.running_pid = None

    def _begin_dispatch_or_cs(self, candidate_pid: int, events: List[KernelEvent]) -> bool:
        """
        Attempts to place candidate_pid onto the CPU.
        Returns True if a context switch consumed the tick (caller should end CPU phase).
        """
        overhead = self.config.context_switch_overhead
        if (
            overhead > 0
            and self.last_active_pid is not None
            and self.last_active_pid != candidate_pid
        ):
            self.context_switch_remaining = overhead
            self.context_switch_target_pid = candidate_pid
            events.append(
                KernelEvent(
                    tick=self.tick,
                    category="SCHEDULER",
                    pid=candidate_pid,
                    severity="info",
                    message=(
                        f"Context switch started -> {self.processes[candidate_pid].name} "
                        f"({overhead} tick overhead)"
                    ),
                )
            )
            return True

        pcb = self.processes[candidate_pid]
        pcb.state = ProcessState.RUNNING
        pcb.ready_wait_ticks = 0
        self.running_pid = candidate_pid
        if self.last_active_pid is not None and self.last_active_pid != candidate_pid:
            self.context_switches += 1
        return False

    def _execute_one_tick(self) -> None:
        events: List[KernelEvent] = []
        gantt_notes: List[str] = []

        # Phase A: Advance WAITING timers (I/O and Page Faults)
        waiting_pids = sorted(
            p.pid for p in self.processes.values() if p.state == ProcessState.WAITING
        )
        for pid in waiting_pids:
            pcb = self.processes[pid]
            if pcb.wait_remaining > 0:
                pcb.wait_remaining -= 1
                if pcb.wait_remaining == 0:
                    if pcb.pending_page_fault_page is not None:
                        completed, pf_events = self.memory.complete_page_fault(
                            pcb, self.tick, self.processes, self.config
                        )
                        events.extend(pf_events)
                        if not completed:
                            pcb.wait_remaining = 1
                            continue
                    else:
                        events.append(
                            KernelEvent(
                                tick=self.tick,
                                category="IO",
                                pid=pid,
                                severity="info",
                                message=f"{pcb.name} completed {pcb.wait_reason or 'I/O'} -> READY",
                            )
                        )
                    self._move_to_ready(pcb)

        # Phase B: Process arrivals & Admission Control (NEW -> READY)
        new_pids = sorted(
            (
                p.pid
                for p in self.processes.values()
                if p.state == ProcessState.NEW and p.arrival_time <= self.tick
            ),
            key=lambda pid: (self.processes[pid].arrival_time, pid),
        )
        for pid in new_pids:
            pcb = self.processes[pid]
            admitted, reason = self.memory.can_admit(pcb, self.processes, self.config)
            if admitted:
                self._move_to_ready(pcb)
                events.extend(self.memory.allocate_on_admit(pcb, self.config, self.tick))
                events.append(
                    KernelEvent(
                        tick=self.tick,
                        category="ADMISSION",
                        pid=pid,
                        severity="info",
                        message=f"Admitted {pcb.name} (PID {pid}, prio {pcb.dynamic_priority}) NEW -> READY",
                    )
                )
            else:
                if pcb.wait_reason != reason:
                    pcb.wait_reason = reason
                    events.append(
                        KernelEvent(
                            tick=self.tick,
                            category="ADMISSION",
                            pid=pid,
                            severity="warning",
                            message=f"Admission Control held {pcb.name} in NEW: {reason}",
                        )
                    )

        # Phase C: Handle ongoing context switch overhead
        executed_pid: Optional[int] = None
        if self.context_switch_remaining > 0:
            ready = self._ready_pids()
            if ready and self.context_switch_target_pid is not None:
                best_pid = ready[0]
                target_pcb = self.processes.get(self.context_switch_target_pid)
                if target_pcb and target_pcb.state == ProcessState.READY:
                    if self.scheduler.should_preempt(target_pcb, self.processes[best_pid], self.config):
                        self.context_switch_target_pid = best_pid
                else:
                    self.context_switch_target_pid = best_pid

            self.context_switch_remaining -= 1
            self.context_switch_ticks += 1
            target_label = (
                self.processes[self.context_switch_target_pid].name
                if self.context_switch_target_pid in self.processes
                else "Next"
            )
            self.gantt_history.append(
                GanttSlice(
                    tick=self.tick,
                    pid=None,
                    label="CS",
                    status="CONTEXT_SWITCH",
                    color="#64748b",
                    event_note=f"Context switching to {target_label}",
                )
            )
            if self.context_switch_remaining == 0 and self.context_switch_target_pid is not None:
                target_pcb = self.processes.get(self.context_switch_target_pid)
                if target_pcb and target_pcb.state == ProcessState.READY:
                    target_pcb.state = ProcessState.RUNNING
                    self.running_pid = target_pcb.pid
                    self.context_switches += 1
                self.context_switch_target_pid = None

            self._finish_tick(events, executed_pid=None)
            return

        # Phase D: Preemption check if a process is already RUNNING
        ready = self._ready_pids()
        if self.running_pid is not None:
            running_pcb = self.processes[self.running_pid]
            preemptor_pid = self.scheduler.best_ready_preemptor(
                running_pcb, ready, self.processes, self.config
            )
            if preemptor_pid is not None:
                preemptor = self.processes[preemptor_pid]
                running_pcb.state = ProcessState.READY
                running_pcb.quantum_used = 0
                running_pcb.ready_wait_ticks = 0
                self.ready_seq += 1
                running_pcb.ready_order = self.ready_seq
                self.running_pid = None
                self.preemptions += 1
                note = (
                    f"{preemptor.name} (prio {preemptor.dynamic_priority}) "
                    f"preempted {running_pcb.name} (prio {running_pcb.dynamic_priority})"
                )
                gantt_notes.append(note)
                events.append(
                    KernelEvent(
                        tick=self.tick,
                        category="PREEMPTION",
                        pid=preemptor_pid,
                        severity="warning",
                        message=note,
                    )
                )

                if self.config.context_switch_overhead > 0:
                    self.context_switch_remaining = self.config.context_switch_overhead - 1
                    self.context_switch_ticks += 1
                    self.gantt_history.append(
                        GanttSlice(
                            tick=self.tick,
                            pid=None,
                            label="CS",
                            status="CONTEXT_SWITCH",
                            color="#64748b",
                            event_note=note,
                        )
                    )
                    if self.context_switch_remaining == 0:
                        preemptor.state = ProcessState.RUNNING
                        self.running_pid = preemptor.pid
                        self.context_switches += 1
                    else:
                        self.context_switch_target_pid = preemptor.pid
                    self._finish_tick(events, executed_pid=None)
                    return

        # Phase E: Dispatch & CPU execution (loop handles immediate re-dispatch on fault/block)
        max_attempts = max(2, len(self.processes) + 1)
        did_execute = False
        had_page_fault_this_tick = False
        had_block_this_tick = False

        for _ in range(max_attempts):
            if self.running_pid is None:
                ready = self._ready_pids()
                if not ready:
                    break
                next_pid = ready[0]
                entered_cs = self._begin_dispatch_or_cs(next_pid, events)
                if entered_cs:
                    self.context_switch_remaining -= 1
                    self.context_switch_ticks += 1
                    self.gantt_history.append(
                        GanttSlice(
                            tick=self.tick,
                            pid=None,
                            label="CS",
                            status="CONTEXT_SWITCH",
                            color="#64748b",
                            event_note=f"Context switching to {self.processes[next_pid].name}",
                        )
                    )
                    if self.context_switch_remaining == 0:
                        self.processes[next_pid].state = ProcessState.RUNNING
                        self.running_pid = next_pid
                        self.context_switches += 1
                        self.context_switch_target_pid = None
                    self._finish_tick(events, executed_pid=None)
                    return

            pcb = self.processes[self.running_pid]
            if pcb.start_time is None:
                pcb.start_time = self.tick
                pcb.response_time = self.tick - pcb.arrival_time

            # 1) Check resource RELEASE / ACQUIRE ops at current cpu_executed_ticks
            blocked_on_sync = False
            for op in pcb.resource_ops:
                if op.executed or op.at_cpu_tick != pcb.cpu_executed_ticks:
                    continue
                if op.action == "RELEASE":
                    op.executed = True
                    self._release_resource(pcb, op.resource, events)
                elif op.action == "ACQUIRE":
                    res = self.resources.setdefault(
                        op.resource, ResourceState(name=op.resource, capacity=1, available=1)
                    )
                    if res.available > 0:
                        res.available -= 1
                        res.owners.append(pcb.pid)
                        pcb.held_resources.append(op.resource)
                        op.executed = True
                        events.append(
                            KernelEvent(
                                tick=self.tick,
                                category="SYNC",
                                pid=pcb.pid,
                                severity="info",
                                message=f"{pcb.name} acquired {op.resource}",
                            )
                        )
                    else:
                        pcb.state = ProcessState.WAITING
                        pcb.wait_reason = f"MUTEX:{op.resource}"
                        pcb.waiting_for_resource = op.resource
                        pcb.wait_remaining = 0
                        pcb.quantum_used = 0
                        res.wait_queue.append(pcb.pid)
                        self.running_pid = None
                        blocked_on_sync = True
                        had_block_this_tick = True
                        msg = f"{pcb.name} blocked on {op.resource} (held by PIDs {res.owners})"
                        gantt_notes.append(msg)
                        events.append(
                            KernelEvent(
                                tick=self.tick,
                                category="SYNC",
                                pid=pcb.pid,
                                severity="warning",
                                message=msg,
                            )
                        )
                        break

            if blocked_on_sync:
                continue

            # If a RELEASE woke up a higher-priority waiter, check preemption before running CPU tick
            ready_now = self._ready_pids()
            preemptor_pid = self.scheduler.best_ready_preemptor(
                pcb, ready_now, self.processes, self.config
            )
            if preemptor_pid is not None:
                preemptor = self.processes[preemptor_pid]
                pcb.state = ProcessState.READY
                pcb.quantum_used = 0
                pcb.ready_wait_ticks = 0
                self.ready_seq += 1
                pcb.ready_order = self.ready_seq
                self.running_pid = None
                self.preemptions += 1
                note = f"{preemptor.name} preempted {pcb.name} after mutex release"
                gantt_notes.append(note)
                events.append(
                    KernelEvent(
                        tick=self.tick,
                        category="PREEMPTION",
                        pid=preemptor_pid,
                        severity="warning",
                        message=note,
                    )
                )
                continue

            # 2) Check scheduled I/O burst at current cpu_executed_ticks
            triggered_io = None
            for io in pcb.io_schedule:
                if not io.triggered and io.at_cpu_tick == pcb.cpu_executed_ticks:
                    triggered_io = io
                    break
            if triggered_io is not None:
                triggered_io.triggered = True
                pcb.state = ProcessState.WAITING
                pcb.wait_reason = f"IO:{triggered_io.device}"
                pcb.wait_remaining = triggered_io.duration
                pcb.quantum_used = 0
                self.running_pid = None
                had_block_this_tick = True
                msg = f"{pcb.name} started {triggered_io.device} I/O ({triggered_io.duration} ticks)"
                gantt_notes.append(msg)
                events.append(
                    KernelEvent(
                        tick=self.tick,
                        category="IO",
                        pid=pcb.pid,
                        severity="info",
                        message=msg,
                    )
                )
                continue

            # 3) MMU Virtual Memory Access
            vp = (
                pcb.page_sequence[pcb.cpu_executed_ticks % len(pcb.page_sequence)]
                if pcb.page_sequence
                else 0
            )
            is_write = vp in pcb.write_pages
            hit, _, mem_events = self.memory.access_page(
                pcb, vp, is_write, self.tick, self.processes, self.config
            )
            events.extend(mem_events)
            if not hit:
                pcb.state = ProcessState.WAITING
                pcb.wait_reason = f"PAGE_FAULT:VP{vp}"
                pcb.wait_remaining = self.config.page_fault_latency
                pcb.quantum_used = 0
                self.running_pid = None
                had_page_fault_this_tick = True
                gantt_notes.append(f"{pcb.name} page fault VP {vp}")
                continue

            # 4) Execute 1 CPU burst tick
            pcb.remaining_time -= 1
            pcb.cpu_executed_ticks += 1
            pcb.quantum_used += 1
            self.busy_ticks += 1
            self.last_active_pid = pcb.pid
            executed_pid = pcb.pid
            did_execute = True

            slice_status = "PREEMPTED" if any(e.category == "PREEMPTION" for e in events) else "RUN"
            self.gantt_history.append(
                GanttSlice(
                    tick=self.tick,
                    pid=pcb.pid,
                    label=pcb.name,
                    status=slice_status,
                    color=pcb.color,
                    event_note=" | ".join(gantt_notes),
                )
            )

            if pcb.remaining_time <= 0:
                self._terminate_process(pcb, events)
            elif (
                self.config.scheduling_algorithm == SchedulingAlgorithm.ROUND_ROBIN
                and pcb.quantum_used >= self.config.time_quantum
            ):
                pcb.state = ProcessState.READY
                pcb.quantum_used = 0
                pcb.ready_wait_ticks = 0
                self.ready_seq += 1
                pcb.ready_order = self.ready_seq
                self.running_pid = None
                events.append(
                    KernelEvent(
                        tick=self.tick,
                        category="SCHEDULER",
                        pid=pcb.pid,
                        severity="info",
                        message=f"Time quantum expired for {pcb.name} -> READY",
                    )
                )
            break

        if not did_execute:
            self.idle_ticks += 1
            idle_status = (
                "PAGE_FAULT"
                if had_page_fault_this_tick
                else ("IO_WAIT" if had_block_this_tick else "IDLE")
            )
            self.gantt_history.append(
                GanttSlice(
                    tick=self.tick,
                    pid=None,
                    label="PF" if had_page_fault_this_tick else "IDLE",
                    status=idle_status,
                    color="#334155" if not had_page_fault_this_tick else "#f59e0b",
                    event_note=" | ".join(gantt_notes) if gantt_notes else "CPU idle",
                )
            )

        self._finish_tick(events, executed_pid=executed_pid)

    def _finish_tick(self, events: List[KernelEvent], executed_pid: Optional[int]) -> None:
        # Update waiting_time and aging for processes that waited in READY this tick
        ready_waiters = [
            p.pid
            for p in self.processes.values()
            if p.state == ProcessState.READY and p.pid != executed_pid
        ]
        for pid in ready_waiters:
            self.processes[pid].waiting_time += 1

        aging_events = self.scheduler.apply_aging(
            ready_waiters, self.processes, self.config, self.tick
        )
        events.extend(aging_events)

        # Deadlock detection
        deadlock, deadlocked_pids = self._detect_deadlock()
        if deadlock and not self.deadlock_reported:
            self.deadlock_reported = True
            names = [self.processes[pid].name for pid in deadlocked_pids if pid in self.processes]
            events.append(
                KernelEvent(
                    tick=self.tick,
                    category="DEADLOCK",
                    severity="error",
                    message=f"DEADLOCK DETECTED involving processes: {', '.join(names)} (PIDs {deadlocked_pids})",
                )
            )
        elif not deadlock:
            self.deadlock_reported = False

        self.tick += 1
        self.tick_events = events
        self.event_log.extend(events)

        # Determine if simulation has completed
        if self.processes:
            all_done = all(p.state == ProcessState.TERMINATED for p in self.processes.values())
            if all_done:
                self.is_finished = True
            elif deadlock:
                # Stop auto-play cleanly if no timed waiters, no ready/running/future arrivals remain
                has_active_work = any(
                    p.state in (ProcessState.READY, ProcessState.RUNNING)
                    or (p.state == ProcessState.WAITING and p.wait_remaining > 0)
                    or (p.state == ProcessState.NEW and p.arrival_time >= self.tick)
                    for p in self.processes.values()
                )
                if not has_active_work:
                    self.is_finished = True

    def _compute_metrics(self, deadlock: bool, deadlocked_pids: List[int]) -> SystemMetrics:
        procs = list(self.processes.values())
        completed = [p for p in procs if p.state == ProcessState.TERMINATED]

        avg_wait = (
            sum(p.waiting_time for p in completed) / len(completed)
            if completed
            else (sum(p.waiting_time for p in procs) / len(procs) if procs else 0.0)
        )
        avg_tat = (
            sum(p.turnaround_time or 0 for p in completed) / len(completed)
            if completed
            else 0.0
        )
        responded = [p for p in procs if p.response_time is not None]
        avg_resp = (
            sum(p.response_time or 0 for p in responded) / len(responded)
            if responded
            else 0.0
        )

        cpu_util = (self.busy_ticks / self.tick * 100.0) if self.tick > 0 else 0.0
        total_hits = sum(p.page_hits for p in procs)
        total_faults = sum(p.page_faults for p in procs)
        total_accesses = total_hits + total_faults
        fault_rate = (total_faults / total_accesses * 100.0) if total_accesses > 0 else 0.0

        used_frames = self.memory.used_frame_count()
        total_frames = self.memory.total_frames
        ram_util = (used_frames / total_frames * 100.0) if total_frames > 0 else 0.0
        ext_frag = self.memory.external_fragmentation_frames(self.config.memory_mode)

        return SystemMetrics(
            total_processes=len(procs),
            completed_processes=len(completed),
            avg_waiting_time=round(avg_wait, 2),
            avg_turnaround_time=round(avg_tat, 2),
            avg_response_time=round(avg_resp, 2),
            cpu_utilization=round(cpu_util, 2),
            busy_ticks=self.busy_ticks,
            idle_ticks=self.idle_ticks,
            context_switch_ticks=self.context_switch_ticks,
            context_switches=self.context_switches,
            preemptions=self.preemptions,
            page_hits=total_hits,
            page_faults=total_faults,
            page_fault_rate=round(fault_rate, 2),
            ram_used_frames=used_frames,
            ram_total_frames=total_frames,
            ram_utilization=round(ram_util, 2),
            external_fragmentation_frames=ext_frag,
            deadlock_detected=deadlock,
            deadlocked_pids=deadlocked_pids,
        )

    def _build_snapshot(self) -> SimulationSnapshot:
        deadlock, deadlocked_pids = self._detect_deadlock()
        queues = {
            ProcessState.NEW.value: sorted(
                [p.pid for p in self.processes.values() if p.state == ProcessState.NEW],
                key=lambda pid: (self.processes[pid].arrival_time, pid),
            ),
            ProcessState.READY.value: self._ready_pids(),
            ProcessState.RUNNING.value: [self.running_pid] if self.running_pid is not None else [],
            ProcessState.WAITING.value: sorted(
                [p.pid for p in self.processes.values() if p.state == ProcessState.WAITING]
            ),
            ProcessState.TERMINATED.value: sorted(
                [p.pid for p in self.processes.values() if p.state == ProcessState.TERMINATED],
                key=lambda pid: (self.processes[pid].completion_time or 0, pid),
            ),
        }
        metrics = self._compute_metrics(deadlock, deadlocked_pids)
        return copy.deepcopy(
            SimulationSnapshot(
                tick=self.tick,
                is_finished=self.is_finished,
                config=self.config,
                context_switch_remaining=self.context_switch_remaining,
                context_switch_target_pid=self.context_switch_target_pid,
                clock_hand=self.memory.clock_hand,
                queues=queues,
                running_pid=self.running_pid,
                processes=self.processes,
                ram_frames=self.memory.frames,
                resources=self.resources,
                gantt_history=self.gantt_history,
                event_log=self.event_log,
                tick_events=self.tick_events,
                metrics=metrics,
            )
        )


def _snapshot_from_dict(d: Dict[str, Any]) -> SimulationSnapshot:
    cfg_raw = d["config"]
    config = SimulationConfig(
        scheduling_algorithm=SchedulingAlgorithm(cfg_raw["scheduling_algorithm"]),
        time_quantum=int(cfg_raw["time_quantum"]),
        context_switch_overhead=int(cfg_raw["context_switch_overhead"]),
        aging_enabled=bool(cfg_raw["aging_enabled"]),
        aging_interval=int(cfg_raw["aging_interval"]),
        aging_step=int(cfg_raw["aging_step"]),
        memory_mode=MemoryMode(cfg_raw["memory_mode"]),
        total_frames=int(cfg_raw["total_frames"]),
        page_replacement=PageReplacementAlgorithm(cfg_raw["page_replacement"]),
        page_fault_latency=int(cfg_raw["page_fault_latency"]),
        contiguous_fit=ContiguousFitAlgorithm(cfg_raw["contiguous_fit"]),
        admission_control_enabled=bool(cfg_raw["admission_control_enabled"]),
        strict_admission_control=bool(cfg_raw["strict_admission_control"]),
        swap_frames_budget=int(cfg_raw["swap_frames_budget"]),
    )

    processes: Dict[int, PCB] = {}
    for pid_key, p_raw in d.get("processes", {}).items():
        pid = int(pid_key)
        page_table: Dict[int, PageTableEntry] = {
            int(vp_key): PageTableEntry(
                virtual_page=int(entry["virtual_page"]),
                frame_number=entry.get("frame_number"),
                valid_bit=bool(entry.get("valid_bit", False)),
                referenced_bit=bool(entry.get("referenced_bit", False)),
                dirty_bit=bool(entry.get("dirty_bit", False)),
                loading=bool(entry.get("loading", False)),
                loaded_tick=entry.get("loaded_tick"),
                last_used_tick=entry.get("last_used_tick"),
            )
            for vp_key, entry in p_raw.get("page_table", {}).items()
        }
        io_schedule = [
            IOBurstSpec(
                at_cpu_tick=int(io["at_cpu_tick"]),
                duration=int(io["duration"]),
                device=str(io.get("device", "Disk")),
                triggered=bool(io.get("triggered", False)),
            )
            for io in p_raw.get("io_schedule", [])
        ]
        resource_ops = [
            ResourceOpSpec(
                resource=str(op["resource"]),
                action=str(op["action"]),
                at_cpu_tick=int(op["at_cpu_tick"]),
                executed=bool(op.get("executed", False)),
            )
            for op in p_raw.get("resource_ops", [])
        ]
        processes[pid] = PCB(
            pid=pid,
            name=str(p_raw["name"]),
            arrival_time=int(p_raw["arrival_time"]),
            burst_time=int(p_raw["burst_time"]),
            remaining_time=int(p_raw["remaining_time"]),
            cpu_executed_ticks=int(p_raw.get("cpu_executed_ticks", 0)),
            base_priority=int(p_raw["base_priority"]),
            dynamic_priority=int(p_raw["dynamic_priority"]),
            state=ProcessState(p_raw["state"]),
            page_sequence=[int(x) for x in p_raw.get("page_sequence", [])],
            write_pages=[int(x) for x in p_raw.get("write_pages", [])],
            page_table=page_table,
            io_schedule=io_schedule,
            resource_ops=resource_ops,
            held_resources=list(p_raw.get("held_resources", [])),
            initial_working_set=int(p_raw.get("initial_working_set", 1)),
            memory_size=int(p_raw.get("memory_size", 2)),
            contiguous_start=p_raw.get("contiguous_start"),
            contiguous_size=int(p_raw.get("contiguous_size", 0)),
            wait_reason=str(p_raw.get("wait_reason", "")),
            wait_remaining=int(p_raw.get("wait_remaining", 0)),
            waiting_for_resource=p_raw.get("waiting_for_resource"),
            pending_page_fault_page=p_raw.get("pending_page_fault_page"),
            pending_page_fault_is_write=bool(p_raw.get("pending_page_fault_is_write", False)),
            ready_wait_ticks=int(p_raw.get("ready_wait_ticks", 0)),
            ready_order=int(p_raw.get("ready_order", 0)),
            quantum_used=int(p_raw.get("quantum_used", 0)),
            page_hits=int(p_raw.get("page_hits", 0)),
            page_faults=int(p_raw.get("page_faults", 0)),
            color=str(p_raw.get("color", "#38bdf8")),
            start_time=p_raw.get("start_time"),
            completion_time=p_raw.get("completion_time"),
            waiting_time=int(p_raw.get("waiting_time", 0)),
            turnaround_time=p_raw.get("turnaround_time"),
            response_time=p_raw.get("response_time"),
        )

    ram_frames = [
        FrameState(
            frame_id=int(f["frame_id"]),
            pid=f.get("pid"),
            process_name=f.get("process_name"),
            virtual_page=f.get("virtual_page"),
            occupied=bool(f.get("occupied", False)),
            loading=bool(f.get("loading", False)),
            referenced_bit=bool(f.get("referenced_bit", False)),
            dirty_bit=bool(f.get("dirty_bit", False)),
            loaded_tick=f.get("loaded_tick"),
            last_used_tick=f.get("last_used_tick"),
            color=f.get("color"),
        )
        for f in d.get("ram_frames", [])
    ]

    resources = {
        name: ResourceState(
            name=str(r["name"]),
            capacity=int(r.get("capacity", 1)),
            available=int(r.get("available", 1)),
            owners=[int(x) for x in r.get("owners", [])],
            wait_queue=[int(x) for x in r.get("wait_queue", [])],
        )
        for name, r in d.get("resources", {}).items()
    }

    gantt_history = [
        GanttSlice(
            tick=int(g["tick"]),
            pid=g.get("pid"),
            label=str(g["label"]),
            status=str(g["status"]),
            color=str(g["color"]),
            event_note=str(g.get("event_note", "")),
        )
        for g in d.get("gantt_history", [])
    ]

    def _ev(e: Dict[str, Any]) -> KernelEvent:
        return KernelEvent(
            tick=int(e["tick"]),
            category=str(e["category"]),
            message=str(e["message"]),
            pid=e.get("pid"),
            severity=str(e.get("severity", "info")),
        )

    m_raw = d.get("metrics", {})
    metrics = SystemMetrics(
        total_processes=int(m_raw.get("total_processes", 0)),
        completed_processes=int(m_raw.get("completed_processes", 0)),
        avg_waiting_time=float(m_raw.get("avg_waiting_time", 0.0)),
        avg_turnaround_time=float(m_raw.get("avg_turnaround_time", 0.0)),
        avg_response_time=float(m_raw.get("avg_response_time", 0.0)),
        cpu_utilization=float(m_raw.get("cpu_utilization", 0.0)),
        busy_ticks=int(m_raw.get("busy_ticks", 0)),
        idle_ticks=int(m_raw.get("idle_ticks", 0)),
        context_switch_ticks=int(m_raw.get("context_switch_ticks", 0)),
        context_switches=int(m_raw.get("context_switches", 0)),
        preemptions=int(m_raw.get("preemptions", 0)),
        page_hits=int(m_raw.get("page_hits", 0)),
        page_faults=int(m_raw.get("page_faults", 0)),
        page_fault_rate=float(m_raw.get("page_fault_rate", 0.0)),
        ram_used_frames=int(m_raw.get("ram_used_frames", 0)),
        ram_total_frames=int(m_raw.get("ram_total_frames", 16)),
        ram_utilization=float(m_raw.get("ram_utilization", 0.0)),
        external_fragmentation_frames=int(m_raw.get("external_fragmentation_frames", 0)),
        deadlock_detected=bool(m_raw.get("deadlock_detected", False)),
        deadlocked_pids=[int(x) for x in m_raw.get("deadlocked_pids", [])],
    )

    return SimulationSnapshot(
        tick=int(d["tick"]),
        is_finished=bool(d["is_finished"]),
        config=config,
        context_switch_remaining=int(d.get("context_switch_remaining", 0)),
        context_switch_target_pid=d.get("context_switch_target_pid"),
        clock_hand=int(d.get("clock_hand", 0)),
        queues={k: [int(x) for x in v] for k, v in d.get("queues", {}).items()},
        running_pid=d.get("running_pid"),
        processes=processes,
        ram_frames=ram_frames,
        resources=resources,
        gantt_history=gantt_history,
        event_log=[_ev(e) for e in d.get("event_log", [])],
        tick_events=[_ev(e) for e in d.get("tick_events", [])],
        metrics=metrics,
    )
