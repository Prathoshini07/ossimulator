from __future__ import annotations

from typing import Any, Dict, List

from .kernel import OSKernel
from .models import (
    ContiguousFitAlgorithm,
    IOBurstIn,
    MemoryMode,
    PageReplacementAlgorithm,
    ProcessCreateIn,
    ResourceCreateIn,
    ResourceOpIn,
    SchedulingAlgorithm,
    SimulationConfig,
)


PRESET_DEFINITIONS: List[Dict[str, Any]] = [
    {
        "id": "preemption",
        "name": "Preemption & I/O Pipeline",
        "description": (
            "Demonstrates Preemptive Priority scheduling with arrivals, I/O bursts, "
            "and paging across 8 RAM frames."
        ),
        "tags": ["Preemption", "I/O", "Paging"],
    },
    {
        "id": "starvation",
        "name": "Starvation & Aging",
        "description": (
            "A low-priority batch process faces continuous high-priority arrivals. "
            "Toggle Aging ON/OFF to observe starvation vs. priority boosting."
        ),
        "tags": ["Aging", "Starvation", "Priority"],
    },
    {
        "id": "thrashing",
        "name": "Virtual Memory Thrashing",
        "description": (
            "Four memory-intensive processes contend for only 6 RAM frames. "
            "Compare FIFO, LRU, and Clock page replacement."
        ),
        "tags": ["Paging", "Thrashing", "FIFO/LRU/Clock"],
    },
    {
        "id": "deadlock",
        "name": "Circular Mutex Deadlock",
        "description": (
            "Two processes acquire Mutex-A and Mutex-B in opposite order, triggering "
            "a cycle detected by the kernel wait-for graph."
        ),
        "tags": ["Mutex", "Deadlock", "Synchronization"],
    },
    {
        "id": "priority_inversion",
        "name": "Priority Inversion",
        "description": (
            "High-priority task blocks on Mutex-DB held by a low-priority task while "
            "medium-priority CPU tasks preempt the lock holder."
        ),
        "tags": ["Priority Inversion", "Mutex", "Preemption"],
    },
    {
        "id": "fragmentation",
        "name": "Contiguous Memory & Fragmentation",
        "description": (
            "Contiguous First-Fit allocation leaves non-contiguous free holes that block "
            "a new process until Memory Compaction or termination."
        ),
        "tags": ["Contiguous", "Fragmentation", "Compaction"],
    },
]


def build_preset_kernel(preset_id: str) -> OSKernel:
    if preset_id == "preemption":
        cfg = SimulationConfig(
            scheduling_algorithm=SchedulingAlgorithm.PREEMPTIVE_PRIORITY,
            context_switch_overhead=1,
            aging_enabled=True,
            aging_interval=8,
            memory_mode=MemoryMode.PAGING,
            total_frames=8,
            page_replacement=PageReplacementAlgorithm.LRU,
            page_fault_latency=2,
        )
        k = OSKernel(cfg)
        k.add_process(
            ProcessCreateIn(
                name="P1-Batch",
                arrival_time=0,
                burst_time=9,
                priority=6,
                page_sequence=[0, 1, 2, 0, 1, 3, 2, 1, 0],
                write_pages=[2],
                initial_working_set=2,
            )
        )
        k.add_process(
            ProcessCreateIn(
                name="P2-Interactive",
                arrival_time=2,
                burst_time=5,
                priority=2,
                page_sequence=[0, 1, 0, 2, 1],
                io_schedule=[IOBurstIn(at_cpu_tick=2, duration=3, device="NVMe")],
                initial_working_set=2,
            )
        )
        k.add_process(
            ProcessCreateIn(
                name="P3-Realtime",
                arrival_time=4,
                burst_time=4,
                priority=1,
                page_sequence=[0, 1, 2, 0],
                initial_working_set=2,
            )
        )
        k.add_process(
            ProcessCreateIn(
                name="P4-Worker",
                arrival_time=6,
                burst_time=5,
                priority=4,
                page_sequence=[0, 1, 2, 3, 0],
                write_pages=[1, 3],
                initial_working_set=2,
            )
        )
        return k

    if preset_id == "starvation":
        cfg = SimulationConfig(
            scheduling_algorithm=SchedulingAlgorithm.PREEMPTIVE_PRIORITY,
            context_switch_overhead=0,
            aging_enabled=True,
            aging_interval=3,
            aging_step=2,
            memory_mode=MemoryMode.PAGING,
            total_frames=16,
            page_replacement=PageReplacementAlgorithm.LRU,
            page_fault_latency=1,
        )
        k = OSKernel(cfg)
        k.add_process(
            ProcessCreateIn(
                name="P1-LowBatch",
                arrival_time=0,
                burst_time=5,
                priority=8,
                page_sequence=[0, 0, 0, 0, 0],
                initial_working_set=1,
            )
        )
        for idx, arr in enumerate([0, 4, 8, 12, 16, 20], start=2):
            k.add_process(
                ProcessCreateIn(
                    name=f"P{idx}-Urgent",
                    arrival_time=arr,
                    burst_time=4,
                    priority=3,
                    page_sequence=[0, 0, 0, 0],
                    initial_working_set=1,
                )
            )
        return k

    if preset_id == "thrashing":
        cfg = SimulationConfig(
            scheduling_algorithm=SchedulingAlgorithm.ROUND_ROBIN,
            time_quantum=3,
            context_switch_overhead=0,
            aging_enabled=False,
            memory_mode=MemoryMode.PAGING,
            total_frames=6,
            page_replacement=PageReplacementAlgorithm.FIFO,
            page_fault_latency=3,
            admission_control_enabled=True,
            strict_admission_control=False,
            swap_frames_budget=24,
        )
        k = OSKernel(cfg)
        for idx in range(1, 5):
            base = (idx - 1) * 5
            seq = [base, base + 1, base + 2, base + 3, base + 4, base, base + 1, base + 2, base + 3, base + 4]
            k.add_process(
                ProcessCreateIn(
                    name=f"P{idx}-Heavy",
                    arrival_time=(idx - 1),
                    burst_time=10,
                    priority=3,
                    page_sequence=seq,
                    write_pages=[base + 1, base + 3],
                    initial_working_set=2,
                )
            )
        return k

    if preset_id == "deadlock":
        cfg = SimulationConfig(
            scheduling_algorithm=SchedulingAlgorithm.PREEMPTIVE_PRIORITY,
            context_switch_overhead=0,
            aging_enabled=False,
            memory_mode=MemoryMode.PAGING,
            total_frames=12,
            page_replacement=PageReplacementAlgorithm.LRU,
            page_fault_latency=1,
        )
        k = OSKernel(cfg)
        k.add_resource("Mutex-A", capacity=1)
        k.add_resource("Mutex-B", capacity=1)
        k.add_process(
            ProcessCreateIn(
                name="P1-Alpha",
                arrival_time=0,
                burst_time=6,
                priority=4,
                page_sequence=[0, 0, 0, 0, 0, 0],
                resource_ops=[
                    ResourceOpIn(resource="Mutex-A", action="ACQUIRE", at_cpu_tick=0),
                    ResourceOpIn(resource="Mutex-B", action="ACQUIRE", at_cpu_tick=1),
                    ResourceOpIn(resource="Mutex-B", action="RELEASE", at_cpu_tick=4),
                    ResourceOpIn(resource="Mutex-A", action="RELEASE", at_cpu_tick=5),
                ],
            )
        )
        k.add_process(
            ProcessCreateIn(
                name="P2-Beta",
                arrival_time=1,
                burst_time=6,
                priority=2,
                page_sequence=[0, 0, 0, 0, 0, 0],
                resource_ops=[
                    ResourceOpIn(resource="Mutex-B", action="ACQUIRE", at_cpu_tick=0),
                    ResourceOpIn(resource="Mutex-A", action="ACQUIRE", at_cpu_tick=1),
                    ResourceOpIn(resource="Mutex-A", action="RELEASE", at_cpu_tick=4),
                    ResourceOpIn(resource="Mutex-B", action="RELEASE", at_cpu_tick=5),
                ],
            )
        )
        return k

    if preset_id == "priority_inversion":
        cfg = SimulationConfig(
            scheduling_algorithm=SchedulingAlgorithm.PREEMPTIVE_PRIORITY,
            context_switch_overhead=0,
            aging_enabled=False,
            memory_mode=MemoryMode.PAGING,
            total_frames=16,
            page_replacement=PageReplacementAlgorithm.LRU,
            page_fault_latency=1,
        )
        k = OSKernel(cfg)
        k.add_resource("Mutex-DB", capacity=1)
        k.add_process(
            ProcessCreateIn(
                name="P1-LowHolder",
                arrival_time=0,
                burst_time=6,
                priority=8,
                page_sequence=[0, 0, 0, 0, 0, 0],
                resource_ops=[
                    ResourceOpIn(resource="Mutex-DB", action="ACQUIRE", at_cpu_tick=0),
                    ResourceOpIn(resource="Mutex-DB", action="RELEASE", at_cpu_tick=4),
                ],
            )
        )
        k.add_process(
            ProcessCreateIn(
                name="P2-HighUrgent",
                arrival_time=2,
                burst_time=4,
                priority=1,
                page_sequence=[0, 0, 0, 0],
                resource_ops=[
                    ResourceOpIn(resource="Mutex-DB", action="ACQUIRE", at_cpu_tick=0),
                    ResourceOpIn(resource="Mutex-DB", action="RELEASE", at_cpu_tick=3),
                ],
            )
        )
        k.add_process(
            ProcessCreateIn(
                name="P3-MedCPU",
                arrival_time=3,
                burst_time=6,
                priority=4,
                page_sequence=[0, 0, 0, 0, 0, 0],
            )
        )
        k.add_process(
            ProcessCreateIn(
                name="P4-MedCPU",
                arrival_time=5,
                burst_time=5,
                priority=4,
                page_sequence=[0, 0, 0, 0, 0],
            )
        )
        return k

    if preset_id == "fragmentation":
        cfg = SimulationConfig(
            scheduling_algorithm=SchedulingAlgorithm.ROUND_ROBIN,
            time_quantum=2,
            context_switch_overhead=0,
            aging_enabled=False,
            memory_mode=MemoryMode.CONTIGUOUS,
            total_frames=16,
            contiguous_fit=ContiguousFitAlgorithm.FIRST_FIT,
            admission_control_enabled=True,
        )
        k = OSKernel(cfg)
        k.add_process(
            ProcessCreateIn(name="P1-Sys", arrival_time=0, burst_time=12, priority=3, memory_size=4)
        )
        k.add_process(
            ProcessCreateIn(name="P2-Short", arrival_time=0, burst_time=2, priority=2, memory_size=5)
        )
        k.add_process(
            ProcessCreateIn(name="P3-Cache", arrival_time=0, burst_time=12, priority=4, memory_size=4)
        )
        # Leaves 3 frames free at end + 5 frames free after P2 exits at tick ~5 => 8 free, max hole = 5!
        k.add_process(
            ProcessCreateIn(name="P4-Large", arrival_time=6, burst_time=5, priority=1, memory_size=6)
        )
        return k

    # Default empty or unknown -> fallback to preemption
    return build_preset_kernel("preemption")
