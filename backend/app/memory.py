from __future__ import annotations

from typing import Dict, List, Optional, Tuple

from .models import (
    ContiguousFitAlgorithm,
    FrameState,
    KernelEvent,
    MemoryMode,
    PCB,
    PageReplacementAlgorithm,
    PageTableEntry,
    ProcessState,
    SimulationConfig,
)


class MemoryManager:
    """MMU & Physical RAM manager supporting Paging (FIFO/LRU/Clock) and Contiguous Allocation."""

    def __init__(self, total_frames: int = 16):
        self.total_frames = total_frames
        self.frames: List[FrameState] = [FrameState(frame_id=i) for i in range(total_frames)]
        self.clock_hand: int = 0

    def resize_ram(self, new_total_frames: int) -> None:
        if new_total_frames == self.total_frames:
            return
        if new_total_frames > self.total_frames:
            for i in range(self.total_frames, new_total_frames):
                self.frames.append(FrameState(frame_id=i))
        else:
            self.frames = self.frames[:new_total_frames]
            self.clock_hand = self.clock_hand % max(1, new_total_frames)
        self.total_frames = new_total_frames

    def free_frame_count(self) -> int:
        return sum(1 for f in self.frames if not f.occupied)

    def used_frame_count(self) -> int:
        return sum(1 for f in self.frames if f.occupied)

    def free_holes(self) -> List[Tuple[int, int]]:
        """Returns list of (start_frame, length) for contiguous free regions."""
        holes: List[Tuple[int, int]] = []
        i = 0
        n = len(self.frames)
        while i < n:
            if not self.frames[i].occupied:
                start = i
                while i < n and not self.frames[i].occupied:
                    i += 1
                holes.append((start, i - start))
            else:
                i += 1
        return holes

    def external_fragmentation_frames(self, mode: MemoryMode) -> int:
        if mode != MemoryMode.CONTIGUOUS:
            return 0
        holes = self.free_holes()
        if len(holes) <= 1:
            return 0
        total_free = sum(length for _, length in holes)
        largest = max(length for _, length in holes)
        return total_free - largest

    def find_contiguous_hole(
        self, size: int, fit: ContiguousFitAlgorithm
    ) -> Optional[int]:
        candidates = [(start, length) for start, length in self.free_holes() if length >= size]
        if not candidates:
            return None
        if fit == ContiguousFitAlgorithm.FIRST_FIT:
            return candidates[0][0]
        if fit == ContiguousFitAlgorithm.BEST_FIT:
            return min(candidates, key=lambda h: (h[1], h[0]))[0]
        if fit == ContiguousFitAlgorithm.WORST_FIT:
            return max(candidates, key=lambda h: (h[1], -h[0]))[0]
        return candidates[0][0]

    def can_admit(
        self,
        pcb: PCB,
        processes: Dict[int, PCB],
        config: SimulationConfig,
    ) -> Tuple[bool, str]:
        if not config.admission_control_enabled:
            if config.memory_mode == MemoryMode.CONTIGUOUS:
                start = self.find_contiguous_hole(pcb.memory_size, config.contiguous_fit)
                if start is None:
                    return False, f"Needs {pcb.memory_size} contiguous frames"
            return True, ""

        if config.memory_mode == MemoryMode.CONTIGUOUS:
            if pcb.memory_size > self.total_frames:
                return (
                    False,
                    f"Requested {pcb.memory_size} frames exceeds RAM ({self.total_frames})",
                )
            start = self.find_contiguous_hole(pcb.memory_size, config.contiguous_fit)
            if start is None:
                return (
                    False,
                    f"No contiguous hole >= {pcb.memory_size} frames (free={self.free_frame_count()})",
                )
            return True, ""

        # Paging mode admission control
        if pcb.initial_working_set > self.total_frames:
            return (
                False,
                f"Initial working set ({pcb.initial_working_set}) exceeds RAM ({self.total_frames})",
            )

        if config.strict_admission_control:
            free = self.free_frame_count()
            if free < pcb.initial_working_set:
                return (
                    False,
                    f"Strict admission: needs {pcb.initial_working_set} free frames (free={free})",
                )
            return True, ""

        # Virtual memory budget check (RAM + Swap budget)
        active_ws = sum(
            p.initial_working_set
            for p in processes.values()
            if p.pid != pcb.pid and p.state in (ProcessState.READY, ProcessState.RUNNING, ProcessState.WAITING)
        )
        total_budget = self.total_frames + config.swap_frames_budget
        if active_ws + pcb.initial_working_set > total_budget:
            return (
                False,
                f"Admission budget exceeded ({active_ws + pcb.initial_working_set}/{total_budget} WS frames)",
            )
        return True, ""

    def allocate_on_admit(
        self, pcb: PCB, config: SimulationConfig, tick: int
    ) -> List[KernelEvent]:
        events: List[KernelEvent] = []
        if config.memory_mode == MemoryMode.CONTIGUOUS:
            start = self.find_contiguous_hole(pcb.memory_size, config.contiguous_fit)
            if start is not None:
                for idx in range(start, start + pcb.memory_size):
                    f = self.frames[idx]
                    f.occupied = True
                    f.loading = False
                    f.pid = pcb.pid
                    f.process_name = pcb.name
                    f.virtual_page = idx - start
                    f.loaded_tick = tick
                    f.last_used_tick = tick
                    f.referenced_bit = True
                    f.dirty_bit = False
                    f.color = pcb.color
                pcb.contiguous_start = start
                pcb.contiguous_size = pcb.memory_size
                events.append(
                    KernelEvent(
                        tick=tick,
                        category="MEMORY",
                        pid=pcb.pid,
                        severity="info",
                        message=(
                            f"Allocated contiguous frames [{start}..{start + pcb.memory_size - 1}] "
                            f"to {pcb.name} ({config.contiguous_fit.value})"
                        ),
                    )
                )
        return events

    def compact_memory(
        self, processes: Dict[int, PCB], tick: int
    ) -> List[KernelEvent]:
        """Slides all contiguous allocations to lower frame addresses to remove external fragmentation."""
        active_blocks: List[Tuple[int, PCB]] = []
        for pcb in processes.values():
            if (
                pcb.contiguous_start is not None
                and pcb.contiguous_size > 0
                and pcb.state in (ProcessState.READY, ProcessState.RUNNING, ProcessState.WAITING)
            ):
                active_blocks.append((pcb.contiguous_start, pcb))

        active_blocks.sort(key=lambda item: item[0])
        self.frames = [FrameState(frame_id=i) for i in range(self.total_frames)]

        cursor = 0
        moved = 0
        for old_start, pcb in active_blocks:
            if old_start != cursor:
                moved += 1
            pcb.contiguous_start = cursor
            for offset in range(pcb.contiguous_size):
                f = self.frames[cursor + offset]
                f.occupied = True
                f.pid = pcb.pid
                f.process_name = pcb.name
                f.virtual_page = offset
                f.loaded_tick = tick
                f.last_used_tick = tick
                f.referenced_bit = True
                f.color = pcb.color
            cursor += pcb.contiguous_size

        return [
            KernelEvent(
                tick=tick,
                category="MEMORY",
                severity="success",
                message=f"Memory compaction completed: relocated {moved} process block(s), free tail starts at frame {cursor}",
            )
        ]

    def _select_victim_frame(
        self,
        processes: Dict[int, PCB],
        algo: PageReplacementAlgorithm,
    ) -> Optional[int]:
        candidates = [f for f in self.frames if f.occupied and not f.loading]
        if not candidates:
            return None

        if algo == PageReplacementAlgorithm.FIFO:
            victim = min(
                candidates,
                key=lambda f: (f.loaded_tick if f.loaded_tick is not None else 0, f.frame_id),
            )
            return victim.frame_id

        if algo == PageReplacementAlgorithm.LRU:
            victim = min(
                candidates,
                key=lambda f: (
                    f.last_used_tick if f.last_used_tick is not None else 0,
                    f.loaded_tick if f.loaded_tick is not None else 0,
                    f.frame_id,
                ),
            )
            return victim.frame_id

        # CLOCK / Second-Chance
        n = len(self.frames)
        scanned = 0
        while scanned < n * 2:
            idx = self.clock_hand % n
            f = self.frames[idx]
            self.clock_hand = (idx + 1) % n
            if not f.occupied or f.loading:
                scanned += 1
                continue
            if f.referenced_bit:
                f.referenced_bit = False
                if f.pid is not None and f.pid in processes and f.virtual_page is not None:
                    entry = processes[f.pid].page_table.get(f.virtual_page)
                    if entry is not None:
                        entry.referenced_bit = False
                scanned += 1
                continue
            return f.frame_id

        return candidates[0].frame_id

    def access_page(
        self,
        pcb: PCB,
        virtual_page: int,
        is_write: bool,
        tick: int,
        processes: Dict[int, PCB],
        config: SimulationConfig,
    ) -> Tuple[bool, Optional[int], List[KernelEvent]]:
        """
        Translates virtual_page via the process Page Table.
        Returns (is_hit, frame_number, events).
        """
        events: List[KernelEvent] = []

        if config.memory_mode == MemoryMode.CONTIGUOUS:
            # Contiguous mode has resident base+limit block; access is always a hit
            if pcb.contiguous_start is not None:
                offset = virtual_page % max(1, pcb.contiguous_size)
                frame_idx = pcb.contiguous_start + offset
                if 0 <= frame_idx < len(self.frames):
                    self.frames[frame_idx].last_used_tick = tick
                    self.frames[frame_idx].referenced_bit = True
                    if is_write:
                        self.frames[frame_idx].dirty_bit = True
                pcb.page_hits += 1
                return True, frame_idx, events
            pcb.page_hits += 1
            return True, None, events

        if virtual_page not in pcb.page_table:
            pcb.page_table[virtual_page] = PageTableEntry(virtual_page=virtual_page)
        entry = pcb.page_table[virtual_page]

        # Page Hit
        if entry.valid_bit and entry.frame_number is not None and not entry.loading:
            entry.referenced_bit = True
            entry.last_used_tick = tick
            if is_write:
                entry.dirty_bit = True
            frame = self.frames[entry.frame_number]
            frame.referenced_bit = True
            frame.last_used_tick = tick
            frame.dirty_bit = entry.dirty_bit
            pcb.page_hits += 1
            return True, entry.frame_number, events

        # Page Fault
        pcb.page_faults += 1
        target_frame_id: Optional[int] = None
        for f in self.frames:
            if not f.occupied:
                target_frame_id = f.frame_id
                break

        eviction_note = ""
        if target_frame_id is None:
            victim_id = self._select_victim_frame(processes, config.page_replacement)
            if victim_id is None:
                # All frames are currently loading; cannot evict immediately
                events.append(
                    KernelEvent(
                        tick=tick,
                        category="PAGE_FAULT",
                        pid=pcb.pid,
                        severity="warning",
                        message=(
                            f"Page fault on {pcb.name} VP {virtual_page}: all frames busy loading; waiting for free frame"
                        ),
                    )
                )
                pcb.pending_page_fault_page = virtual_page
                pcb.pending_page_fault_is_write = is_write
                return False, None, events

            victim_frame = self.frames[victim_id]
            victim_pid = victim_frame.pid
            victim_vp = victim_frame.virtual_page
            dirty_str = " (dirty writeback)" if victim_frame.dirty_bit else ""
            if victim_pid is not None and victim_pid in processes and victim_vp is not None:
                v_pcb = processes[victim_pid]
                v_entry = v_pcb.page_table.get(victim_vp)
                if v_entry is not None:
                    v_entry.valid_bit = False
                    v_entry.frame_number = None
                    v_entry.referenced_bit = False
                    v_entry.loading = False
                eviction_note = (
                    f"; evicted Frame {victim_id} ({v_pcb.name} VP {victim_vp}) "
                    f"via {config.page_replacement.value}{dirty_str}"
                )
            target_frame_id = victim_id

        frame = self.frames[target_frame_id]
        frame.occupied = True
        frame.loading = True
        frame.pid = pcb.pid
        frame.process_name = pcb.name
        frame.virtual_page = virtual_page
        frame.loaded_tick = tick
        frame.last_used_tick = tick
        frame.referenced_bit = True
        frame.dirty_bit = is_write
        frame.color = pcb.color

        entry.frame_number = target_frame_id
        entry.valid_bit = False
        entry.loading = True
        entry.referenced_bit = True
        entry.dirty_bit = is_write
        entry.loaded_tick = tick
        entry.last_used_tick = tick

        pcb.pending_page_fault_page = virtual_page
        pcb.pending_page_fault_is_write = is_write

        events.append(
            KernelEvent(
                tick=tick,
                category="PAGE_FAULT",
                pid=pcb.pid,
                severity="warning",
                message=(
                    f"Page Fault: {pcb.name} (PID {pcb.pid}) missed VP {virtual_page} "
                    f"-> loading into Frame {target_frame_id}{eviction_note}"
                ),
            )
        )
        return False, target_frame_id, events

    def complete_page_fault(
        self,
        pcb: PCB,
        tick: int,
        processes: Dict[int, PCB],
        config: SimulationConfig,
    ) -> Tuple[bool, List[KernelEvent]]:
        """Finalizes a pending page fault when disk swap latency completes. Returns (completed, events)."""
        events: List[KernelEvent] = []
        vp = pcb.pending_page_fault_page
        if vp is None:
            return True, events

        entry = pcb.page_table.get(vp)
        if entry is None or entry.frame_number is None:
            # Rare fallback: frame was not reserved earlier because all frames were loading
            hit, frame_id, alloc_events = self.access_page(
                pcb, vp, pcb.pending_page_fault_is_write, tick, processes, config
            )
            events.extend(alloc_events)
            if frame_id is None and not hit:
                return False, events
            entry = pcb.page_table.get(vp)

        if entry is not None and entry.frame_number is not None:
            entry.valid_bit = True
            entry.loading = False
            entry.referenced_bit = True
            entry.last_used_tick = tick
            f = self.frames[entry.frame_number]
            f.loading = False
            f.referenced_bit = True
            f.last_used_tick = tick
            events.append(
                KernelEvent(
                    tick=tick,
                    category="MEMORY",
                    pid=pcb.pid,
                    severity="info",
                    message=(
                        f"Page Fault resolved: {pcb.name} VP {vp} now valid in Frame {entry.frame_number}"
                    ),
                )
            )
        pcb.pending_page_fault_page = None
        pcb.pending_page_fault_is_write = False
        return True, events

    def release_process_memory(self, pcb: PCB, tick: int) -> List[KernelEvent]:
        freed_frames: List[int] = []
        for f in self.frames:
            if f.occupied and f.pid == pcb.pid:
                freed_frames.append(f.frame_id)
                f.pid = None
                f.process_name = None
                f.virtual_page = None
                f.occupied = False
                f.loading = False
                f.referenced_bit = False
                f.dirty_bit = False
                f.loaded_tick = None
                f.last_used_tick = None
                f.color = None

        for entry in pcb.page_table.values():
            entry.valid_bit = False
            entry.loading = False
            entry.frame_number = None

        pcb.contiguous_start = None
        pcb.contiguous_size = 0

        if freed_frames:
            return [
                KernelEvent(
                    tick=tick,
                    category="MEMORY",
                    pid=pcb.pid,
                    severity="info",
                    message=f"Freed {len(freed_frames)} RAM frame(s) from terminated {pcb.name}: {freed_frames}",
                )
            ]
        return []
