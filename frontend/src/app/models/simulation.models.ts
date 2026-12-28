export type ProcessState = 'NEW' | 'READY' | 'RUNNING' | 'WAITING' | 'TERMINATED';

export type SchedulingAlgorithm =
  | 'PREEMPTIVE_PRIORITY'
  | 'ROUND_ROBIN'
  | 'SRTF'
  | 'FCFS';

export type MemoryMode = 'PAGING' | 'CONTIGUOUS';

export type PageReplacementAlgorithm = 'FIFO' | 'LRU' | 'CLOCK';

export type ContiguousFitAlgorithm = 'FIRST_FIT' | 'BEST_FIT' | 'WORST_FIT';

export interface IOBurstSpec {
  at_cpu_tick: number;
  duration: number;
  device: string;
  triggered?: boolean;
}

export interface ResourceOpSpec {
  resource: string;
  action: 'ACQUIRE' | 'RELEASE';
  at_cpu_tick: number;
  executed?: boolean;
}

export interface PageTableEntry {
  virtual_page: number;
  frame_number: number | null;
  valid_bit: boolean;
  referenced_bit: boolean;
  dirty_bit: boolean;
  loading: boolean;
  loaded_tick: number | null;
  last_used_tick: number | null;
}

export interface PCB {
  pid: number;
  name: string;
  arrival_time: number;
  burst_time: number;
  remaining_time: number;
  cpu_executed_ticks: number;
  base_priority: number;
  dynamic_priority: number;
  state: ProcessState;
  page_sequence: number[];
  write_pages: number[];
  page_table: Record<string, PageTableEntry>;
  io_schedule: IOBurstSpec[];
  resource_ops: ResourceOpSpec[];
  held_resources: string[];
  initial_working_set: number;
  memory_size: number;
  contiguous_start: number | null;
  contiguous_size: number;
  wait_reason: string;
  wait_remaining: number;
  waiting_for_resource: string | null;
  pending_page_fault_page: number | null;
  pending_page_fault_is_write: boolean;
  ready_wait_ticks: number;
  ready_order: number;
  quantum_used: number;
  page_hits: number;
  page_faults: number;
  color: string;
  start_time: number | null;
  completion_time: number | null;
  waiting_time: number;
  turnaround_time: number | null;
  response_time: number | null;
}

export interface FrameState {
  frame_id: number;
  pid: number | null;
  process_name: string | null;
  virtual_page: number | null;
  occupied: boolean;
  loading: boolean;
  referenced_bit: boolean;
  dirty_bit: boolean;
  loaded_tick: number | null;
  last_used_tick: number | null;
  color: string | null;
}

export interface ResourceState {
  name: string;
  capacity: number;
  available: number;
  owners: number[];
  wait_queue: number[];
}

export interface GanttSlice {
  tick: number;
  pid: number | null;
  label: string;
  status: 'RUN' | 'IDLE' | 'CONTEXT_SWITCH' | 'PREEMPTED' | 'PAGE_FAULT' | 'IO_WAIT' | 'MUTEX_WAIT' | string;
  color: string;
  event_note: string;
}

export interface KernelEvent {
  tick: number;
  category: string;
  message: string;
  pid: number | null;
  severity: 'info' | 'warning' | 'error' | 'success' | string;
}

export interface SimulationConfig {
  scheduling_algorithm: SchedulingAlgorithm;
  time_quantum: number;
  context_switch_overhead: number;
  aging_enabled: boolean;
  aging_interval: number;
  aging_step: number;
  memory_mode: MemoryMode;
  total_frames: number;
  page_replacement: PageReplacementAlgorithm;
  page_fault_latency: number;
  contiguous_fit: ContiguousFitAlgorithm;
  admission_control_enabled: boolean;
  strict_admission_control: boolean;
  swap_frames_budget: number;
}

export interface SystemMetrics {
  total_processes: number;
  completed_processes: number;
  avg_waiting_time: number;
  avg_turnaround_time: number;
  avg_response_time: number;
  cpu_utilization: number;
  busy_ticks: number;
  idle_ticks: number;
  context_switch_ticks: number;
  context_switches: number;
  preemptions: number;
  page_hits: number;
  page_faults: number;
  page_fault_rate: number;
  ram_used_frames: number;
  ram_total_frames: number;
  ram_utilization: number;
  external_fragmentation_frames: number;
  deadlock_detected: boolean;
  deadlocked_pids: number[];
}

export interface SimulationSnapshot {
  tick: number;
  is_finished: boolean;
  config: SimulationConfig;
  context_switch_remaining: number;
  context_switch_target_pid: number | null;
  clock_hand: number;
  queues: Record<ProcessState, number[]>;
  running_pid: number | null;
  processes: Record<string, PCB>;
  ram_frames: FrameState[];
  resources: Record<string, ResourceState>;
  gantt_history: GanttSlice[];
  event_log: KernelEvent[];
  tick_events: KernelEvent[];
  metrics: SystemMetrics;
}

export interface SnapshotEnvelope {
  type: string;
  session_id: string;
  playing: boolean;
  snapshot: SimulationSnapshot;
}

export interface PresetDefinition {
  id: string;
  name: string;
  description: string;
  tags: string[];
}

export interface ProcessCreatePayload {
  name: string;
  arrival_time: number;
  burst_time: number;
  priority: number;
  page_sequence: number[];
  write_pages: number[];
  io_schedule: { at_cpu_tick: number; duration: number; device: string }[];
  resource_ops: { resource: string; action: 'ACQUIRE' | 'RELEASE'; at_cpu_tick: number }[];
  initial_working_set: number;
  memory_size: number;
}
