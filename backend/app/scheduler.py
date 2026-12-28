from __future__ import annotations

from typing import Dict, List, Optional, Tuple

from .models import (
    KernelEvent,
    PCB,
    SchedulingAlgorithm,
    SimulationConfig,
)


class Scheduler:
    """CPU Scheduler supporting Preemptive Priority (default), Aging, RR, SRTF, and FCFS."""

    @staticmethod
    def selection_key(pcb: PCB, algorithm: SchedulingAlgorithm) -> Tuple[int, ...]:
        if algorithm == SchedulingAlgorithm.PREEMPTIVE_PRIORITY:
            return (pcb.dynamic_priority, pcb.arrival_time, pcb.pid)
        if algorithm == SchedulingAlgorithm.SRTF:
            return (pcb.remaining_time, pcb.dynamic_priority, pcb.arrival_time, pcb.pid)
        if algorithm == SchedulingAlgorithm.FCFS:
            return (pcb.arrival_time, pcb.pid)
        # Round Robin maintains FIFO ready queue ordering via ready_order
        return (pcb.ready_order, pcb.pid)

    def sort_ready_queue(
        self,
        ready_queue: List[int],
        processes: Dict[int, PCB],
        config: SimulationConfig,
    ) -> List[int]:
        return sorted(
            ready_queue,
            key=lambda pid: self.selection_key(processes[pid], config.scheduling_algorithm),
        )

    def pick_next_pid(
        self,
        ready_queue: List[int],
        processes: Dict[int, PCB],
        config: SimulationConfig,
    ) -> Optional[int]:
        if not ready_queue:
            return None
        sorted_q = self.sort_ready_queue(ready_queue, processes, config)
        return sorted_q[0]

    def should_preempt(
        self,
        running_pcb: Optional[PCB],
        candidate_pcb: PCB,
        config: SimulationConfig,
    ) -> bool:
        if running_pcb is None:
            return False
        algo = config.scheduling_algorithm
        if algo == SchedulingAlgorithm.PREEMPTIVE_PRIORITY:
            return candidate_pcb.dynamic_priority < running_pcb.dynamic_priority
        if algo == SchedulingAlgorithm.SRTF:
            return candidate_pcb.remaining_time < running_pcb.remaining_time
        return False

    def best_ready_preemptor(
        self,
        running_pcb: Optional[PCB],
        ready_queue: List[int],
        processes: Dict[int, PCB],
        config: SimulationConfig,
    ) -> Optional[int]:
        if running_pcb is None or not ready_queue:
            return None
        best_pid = self.pick_next_pid(ready_queue, processes, config)
        if best_pid is None:
            return None
        if self.should_preempt(running_pcb, processes[best_pid], config):
            return best_pid
        return None

    def apply_aging(
        self,
        ready_queue: List[int],
        processes: Dict[int, PCB],
        config: SimulationConfig,
        tick: int,
    ) -> List[KernelEvent]:
        events: List[KernelEvent] = []
        if (
            not config.aging_enabled
            or config.scheduling_algorithm != SchedulingAlgorithm.PREEMPTIVE_PRIORITY
        ):
            return events

        for pid in ready_queue:
            pcb = processes[pid]
            pcb.ready_wait_ticks += 1
            if pcb.ready_wait_ticks >= config.aging_interval:
                pcb.ready_wait_ticks = 0
                if pcb.dynamic_priority > 0:
                    old_prio = pcb.dynamic_priority
                    pcb.dynamic_priority = max(0, pcb.dynamic_priority - config.aging_step)
                    events.append(
                        KernelEvent(
                            tick=tick,
                            category="AGING",
                            pid=pid,
                            severity="info",
                            message=(
                                f"Aging boosted {pcb.name} (PID {pid}) priority "
                                f"from {old_prio} to {pcb.dynamic_priority} after waiting"
                            ),
                        )
                    )
        return events
