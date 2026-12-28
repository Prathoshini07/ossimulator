from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field


class ProcessState(str, Enum):
    NEW = "NEW"
    READY = "READY"
    RUNNING = "RUNNING"
    WAITING = "WAITING"
    TERMINATED = "TERMINATED"


class SchedulingAlgorithm(str, Enum):
    PREEMPTIVE_PRIORITY = "PREEMPTIVE_PRIORITY"
    ROUND_ROBIN = "ROUND_ROBIN"
    SRTF = "SRTF"
    FCFS = "FCFS"


class MemoryMode(str, Enum):
    PAGING = "PAGING"
    CONTIGUOUS = "CONTIGUOUS"


class PageReplacementAlgorithm(str, Enum):
    FIFO = "FIFO"
    LRU = "LRU"
    CLOCK = "CLOCK"


class ContiguousFitAlgorithm(str, Enum):
    FIRST_FIT = "FIRST_FIT"
    BEST_FIT = "BEST_FIT"
    WORST_FIT = "WORST_FIT"


@dataclass
class IOBurstSpec:
    at_cpu_tick: int
    duration: int
    device: str = "Disk"
    triggered: bool = False


@dataclass
class ResourceOpSpec:
    resource: str
    action: str  # "ACQUIRE" or "RELEASE"
    at_cpu_tick: int
    executed: bool = False


@dataclass
class PageTableEntry:
    virtual_page: int
    frame_number: Optional[int] = None
    valid_bit: bool = False
    referenced_bit: bool = False
    dirty_bit: bool = False
    loading: bool = False
    loaded_tick: Optional[int] = None
    last_used_tick: Optional[int] = None


@dataclass
class PCB:
    pid: int
    name: str
    arrival_time: int
    burst_time: int
    remaining_time: int
    base_priority: int
    dynamic_priority: int
    cpu_executed_ticks: int = 0
    state: ProcessState = ProcessState.NEW
    page_sequence: List[int] = field(default_factory=list)
    write_pages: List[int] = field(default_factory=list)
    page_table: Dict[int, PageTableEntry] = field(default_factory=dict)
    io_schedule: List[IOBurstSpec] = field(default_factory=list)
    resource_ops: List[ResourceOpSpec] = field(default_factory=list)
    held_resources: List[str] = field(default_factory=list)
    initial_working_set: int = 1
    memory_size: int = 2
    contiguous_start: Optional[int] = None
    contiguous_size: int = 0
    wait_reason: str = ""
    wait_remaining: int = 0
    waiting_for_resource: Optional[str] = None
    pending_page_fault_page: Optional[int] = None
    pending_page_fault_is_write: bool = False
    ready_wait_ticks: int = 0
    ready_order: int = 0
    quantum_used: int = 0
    page_hits: int = 0
    page_faults: int = 0
    color: str = "#38bdf8"
    start_time: Optional[int] = None
    completion_time: Optional[int] = None
    waiting_time: int = 0
    turnaround_time: Optional[int] = None
    response_time: Optional[int] = None


@dataclass
class FrameState:
    frame_id: int
    pid: Optional[int] = None
    process_name: Optional[str] = None
    virtual_page: Optional[int] = None
    occupied: bool = False
    loading: bool = False
    referenced_bit: bool = False
    dirty_bit: bool = False
    loaded_tick: Optional[int] = None
    last_used_tick: Optional[int] = None
    color: Optional[str] = None


@dataclass
class ResourceState:
    name: str
    capacity: int = 1
    available: int = 1
    owners: List[int] = field(default_factory=list)
    wait_queue: List[int] = field(default_factory=list)


@dataclass
class GanttSlice:
    tick: int
    pid: Optional[int]
    label: str
    status: str  # RUN, IDLE, CONTEXT_SWITCH, PREEMPTED, PAGE_FAULT, IO_WAIT, MUTEX_WAIT
    color: str
    event_note: str = ""


@dataclass
class KernelEvent:
    tick: int
    category: str
    message: str
    pid: Optional[int] = None
    severity: str = "info"


@dataclass
class SimulationConfig:
    scheduling_algorithm: SchedulingAlgorithm = SchedulingAlgorithm.PREEMPTIVE_PRIORITY
    time_quantum: int = 3
    context_switch_overhead: int = 0
    aging_enabled: bool = True
    aging_interval: int = 5
    aging_step: int = 1
    memory_mode: MemoryMode = MemoryMode.PAGING
    total_frames: int = 16
    page_replacement: PageReplacementAlgorithm = PageReplacementAlgorithm.LRU
    page_fault_latency: int = 3
    contiguous_fit: ContiguousFitAlgorithm = ContiguousFitAlgorithm.FIRST_FIT
    admission_control_enabled: bool = True
    strict_admission_control: bool = False
    swap_frames_budget: int = 32


@dataclass
class SystemMetrics:
    total_processes: int = 0
    completed_processes: int = 0
    avg_waiting_time: float = 0.0
    avg_turnaround_time: float = 0.0
    avg_response_time: float = 0.0
    cpu_utilization: float = 0.0
    busy_ticks: int = 0
    idle_ticks: int = 0
    context_switch_ticks: int = 0
    context_switches: int = 0
    preemptions: int = 0
    page_hits: int = 0
    page_faults: int = 0
    page_fault_rate: float = 0.0
    ram_used_frames: int = 0
    ram_total_frames: int = 16
    ram_utilization: float = 0.0
    external_fragmentation_frames: int = 0
    deadlock_detected: bool = False
    deadlocked_pids: List[int] = field(default_factory=list)


@dataclass
class SimulationSnapshot:
    tick: int
    is_finished: bool
    config: SimulationConfig
    context_switch_remaining: int
    context_switch_target_pid: Optional[int]
    clock_hand: int
    queues: Dict[str, List[int]]
    running_pid: Optional[int]
    processes: Dict[int, PCB]
    ram_frames: List[FrameState]
    resources: Dict[str, ResourceState]
    gantt_history: List[GanttSlice]
    event_log: List[KernelEvent]
    tick_events: List[KernelEvent]
    metrics: SystemMetrics

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


# --- Pydantic API Schemas (v1 & v2 compatible) ---


class IOBurstIn(BaseModel):
    at_cpu_tick: int = Field(..., ge=0)
    duration: int = Field(..., ge=1)
    device: str = "Disk"


class ResourceOpIn(BaseModel):
    resource: str
    action: Literal["ACQUIRE", "RELEASE"]
    at_cpu_tick: int = Field(..., ge=0)


class ProcessCreateIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=32)
    arrival_time: int = Field(0, ge=0)
    burst_time: int = Field(..., ge=1, le=200)
    priority: int = Field(5, ge=0, le=99)
    page_sequence: List[int] = Field(default_factory=list)
    write_pages: List[int] = Field(default_factory=list)
    io_schedule: List[IOBurstIn] = Field(default_factory=list)
    resource_ops: List[ResourceOpIn] = Field(default_factory=list)
    initial_working_set: int = Field(1, ge=1, le=128)
    memory_size: int = Field(2, ge=1, le=128)
    color: Optional[str] = None


class ResourceCreateIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=32)
    capacity: int = Field(1, ge=1, le=16)


class ConfigUpdateIn(BaseModel):
    scheduling_algorithm: Optional[SchedulingAlgorithm] = None
    time_quantum: Optional[int] = Field(None, ge=1, le=50)
    context_switch_overhead: Optional[int] = Field(None, ge=0, le=10)
    aging_enabled: Optional[bool] = None
    aging_interval: Optional[int] = Field(None, ge=1, le=100)
    aging_step: Optional[int] = Field(None, ge=1, le=20)
    memory_mode: Optional[MemoryMode] = None
    total_frames: Optional[int] = Field(None, ge=4, le=64)
    page_replacement: Optional[PageReplacementAlgorithm] = None
    page_fault_latency: Optional[int] = Field(None, ge=1, le=20)
    contiguous_fit: Optional[ContiguousFitAlgorithm] = None
    admission_control_enabled: Optional[bool] = None
    strict_admission_control: Optional[bool] = None
    swap_frames_budget: Optional[int] = Field(None, ge=0, le=256)
