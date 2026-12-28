import { Component, OnInit, inject, signal } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { SimulatorService } from './services/simulator.service';
import { ControlBarComponent } from './components/control-bar/control-bar.component';
import { GanttChartComponent } from './components/gantt-chart/gantt-chart.component';
import { QueuesPanelComponent } from './components/queues-panel/queues-panel.component';
import { MemoryGridComponent } from './components/memory-grid/memory-grid.component';
import { MetricsPanelComponent } from './components/metrics-panel/metrics-panel.component';
import {
  ContiguousFitAlgorithm,
  MemoryMode,
  PageReplacementAlgorithm,
  ProcessCreatePayload,
  SchedulingAlgorithm,
  SimulationConfig,
} from './models/simulation.models';

@Component({
  selector: 'app-root',
  standalone: true,
  imports: [
    CommonModule,
    FormsModule,
    ControlBarComponent,
    GanttChartComponent,
    QueuesPanelComponent,
    MemoryGridComponent,
    MetricsPanelComponent,
  ],
  template: `
    <div class="min-h-screen bg-slate-950 text-slate-100 flex flex-col">
      <app-control-bar
        [snapshot]="sim.snapshot()"
        [presets]="sim.presets()"
        [activePresetId]="sim.activePresetId()"
        [playing]="sim.playing()"
        [speedMs]="sim.speedMs()"
        [connected]="sim.connected()"
        [maxSeenTick]="sim.maxSeenTick()"
        (togglePlay)="sim.togglePlay()"
        (stepForward)="sim.stepForward()"
        (stepBack)="sim.stepBackward()"
        (resetSim)="sim.reset()"
        (seekTick)="sim.seek($event)"
        (speedChange)="sim.setSpeed($event)"
        (presetChange)="sim.loadPreset($event)"
        (openAddProcess)="openAddProcessModal()"
        (openConfig)="openConfigModal()"
      />

      <!-- Error Banner if backend unavailable -->
      <div
        *ngIf="sim.error()"
        class="max-w-[1680px] w-full mx-auto px-4 pt-3"
      >
        <div class="rounded-lg border border-rose-500/40 bg-rose-950/60 px-4 py-2.5 text-xs text-rose-200 flex items-center justify-between">
          <span>{{ sim.error() }}</span>
          <button
            type="button"
            (click)="sim.init()"
            class="px-2.5 py-1 rounded bg-rose-500/20 hover:bg-rose-500/30 font-semibold"
          >
            Retry
          </button>
        </div>
      </div>

      <main class="max-w-[1680px] w-full mx-auto p-4 grid grid-cols-1 xl:grid-cols-12 gap-4 flex-1">
        <!-- Primary Simulation Views -->
        <div class="xl:col-span-8 space-y-4">
          <app-gantt-chart
            [slices]="sim.snapshot()?.gantt_history ?? []"
            [currentTick]="sim.snapshot()?.tick ?? 0"
            (seekTick)="sim.seek($event)"
          />

          <app-queues-panel
            [snapshot]="sim.snapshot()"
            [selectedPid]="sim.inspectedProcess()?.pid ?? null"
            (selectProcess)="sim.selectProcess($event)"
          />

          <app-memory-grid
            [snapshot]="sim.snapshot()"
            [inspectedProcess]="sim.inspectedProcess()"
            [processesList]="sim.processesList()"
            (selectProcess)="sim.selectProcess($event)"
            (updateConfig)="sim.updateConfig($event)"
            (compactMemory)="sim.compactMemory()"
          />
        </div>

        <!-- Telemetry & Event Log Sidebar -->
        <div class="xl:col-span-4">
          <app-metrics-panel
            [snapshot]="sim.snapshot()"
            [processesList]="sim.processesList()"
            [selectedPid]="sim.inspectedProcess()?.pid ?? null"
            (selectProcess)="sim.selectProcess($event)"
          />
        </div>
      </main>

      <!-- Add Process Modal -->
      <div
        *ngIf="showAddProcess()"
        class="fixed inset-0 z-50 bg-slate-950/80 backdrop-blur-sm flex items-center justify-center p-4"
      >
        <div class="w-full max-w-lg rounded-2xl border border-slate-700 bg-slate-900 p-5 shadow-2xl space-y-4">
          <div class="flex items-center justify-between border-b border-slate-800 pb-3">
            <h3 class="text-base font-semibold text-white">Spawn New Process (PCB)</h3>
            <button
              type="button"
              (click)="showAddProcess.set(false)"
              class="text-slate-400 hover:text-white text-sm"
            >
              ✕
            </button>
          </div>

          <div class="grid grid-cols-2 gap-3 text-xs">
            <div>
              <label class="block text-slate-400 mb-1">Process Name</label>
              <input
                type="text"
                [(ngModel)]="newProc.name"
                class="w-full rounded-lg bg-slate-950 border border-slate-700 px-3 py-2 text-slate-100"
              />
            </div>
            <div>
              <label class="block text-slate-400 mb-1">Priority (0 = Highest)</label>
              <input
                type="number"
                min="0"
                max="99"
                [(ngModel)]="newProc.priority"
                class="w-full rounded-lg bg-slate-950 border border-slate-700 px-3 py-2 text-slate-100"
              />
            </div>
            <div>
              <label class="block text-slate-400 mb-1">Arrival Time (Tick)</label>
              <input
                type="number"
                min="0"
                [(ngModel)]="newProc.arrival_time"
                class="w-full rounded-lg bg-slate-950 border border-slate-700 px-3 py-2 text-slate-100"
              />
            </div>
            <div>
              <label class="block text-slate-400 mb-1">CPU Burst Time</label>
              <input
                type="number"
                min="1"
                max="100"
                [(ngModel)]="newProc.burst_time"
                class="w-full rounded-lg bg-slate-950 border border-slate-700 px-3 py-2 text-slate-100"
              />
            </div>
            <div class="col-span-2">
              <label class="block text-slate-400 mb-1">Virtual Page Sequence (comma-separated)</label>
              <input
                type="text"
                [(ngModel)]="pageSeqInput"
                placeholder="e.g. 0,1,2,3,0,1"
                class="w-full rounded-lg bg-slate-950 border border-slate-700 px-3 py-2 text-slate-100 font-mono"
              />
            </div>
            <div>
              <label class="block text-slate-400 mb-1">Initial Working Set (Paging)</label>
              <input
                type="number"
                min="1"
                max="64"
                [(ngModel)]="newProc.initial_working_set"
                class="w-full rounded-lg bg-slate-950 border border-slate-700 px-3 py-2 text-slate-100"
              />
            </div>
            <div>
              <label class="block text-slate-400 mb-1">Contiguous Size (Frames)</label>
              <input
                type="number"
                min="1"
                max="64"
                [(ngModel)]="newProc.memory_size"
                class="w-full rounded-lg bg-slate-950 border border-slate-700 px-3 py-2 text-slate-100"
              />
            </div>
            <div class="col-span-2 border-t border-slate-800 pt-2">
              <label class="flex items-center gap-2 text-slate-300 cursor-pointer">
                <input type="checkbox" [(ngModel)]="enableIoBurst" class="accent-sky-500" />
                Include Simulated I/O Burst
              </label>
              <div *ngIf="enableIoBurst" class="grid grid-cols-3 gap-2 mt-2">
                <div>
                  <label class="block text-[10px] text-slate-400">Trigger at CPU tick</label>
                  <input
                    type="number"
                    min="0"
                    [(ngModel)]="ioAtTick"
                    class="w-full rounded bg-slate-950 border border-slate-700 px-2 py-1 text-slate-100"
                  />
                </div>
                <div>
                  <label class="block text-[10px] text-slate-400">Duration (ticks)</label>
                  <input
                    type="number"
                    min="1"
                    [(ngModel)]="ioDuration"
                    class="w-full rounded bg-slate-950 border border-slate-700 px-2 py-1 text-slate-100"
                  />
                </div>
                <div>
                  <label class="block text-[10px] text-slate-400">Device</label>
                  <input
                    type="text"
                    [(ngModel)]="ioDevice"
                    class="w-full rounded bg-slate-950 border border-slate-700 px-2 py-1 text-slate-100"
                  />
                </div>
              </div>
            </div>
          </div>

          <div class="flex justify-end gap-2 pt-2 border-t border-slate-800">
            <button
              type="button"
              (click)="showAddProcess.set(false)"
              class="px-3.5 py-2 rounded-lg text-xs font-medium bg-slate-800 text-slate-300 hover:bg-slate-700"
            >
              Cancel
            </button>
            <button
              type="button"
              (click)="submitProcess()"
              class="px-4 py-2 rounded-lg text-xs font-semibold bg-sky-500 text-slate-950 hover:bg-sky-400"
            >
              Add to Kernel
            </button>
          </div>
        </div>
      </div>

      <!-- Kernel Config Modal -->
      <div
        *ngIf="showConfig()"
        class="fixed inset-0 z-50 bg-slate-950/80 backdrop-blur-sm flex items-center justify-center p-4"
      >
        <div class="w-full max-w-lg rounded-2xl border border-slate-700 bg-slate-900 p-5 shadow-2xl space-y-4">
          <div class="flex items-center justify-between border-b border-slate-800 pb-3">
            <h3 class="text-base font-semibold text-white">Kernel &amp; MMU Configuration</h3>
            <button
              type="button"
              (click)="showConfig.set(false)"
              class="text-slate-400 hover:text-white text-sm"
            >
              ✕
            </button>
          </div>

          <div class="grid grid-cols-2 gap-3 text-xs">
            <div class="col-span-2">
              <label class="block text-slate-400 mb-1">CPU Scheduling Algorithm</label>
              <select
                [(ngModel)]="draftConfig.scheduling_algorithm"
                class="w-full rounded-lg bg-slate-950 border border-slate-700 px-3 py-2 text-slate-100"
              >
                <option value="PREEMPTIVE_PRIORITY">Preemptive Priority (Primary)</option>
                <option value="ROUND_ROBIN">Round Robin (Quantum)</option>
                <option value="SRTF">Shortest Remaining Time First (SRTF)</option>
                <option value="FCFS">First-Come First-Served (FCFS)</option>
              </select>
            </div>

            <div>
              <label class="block text-slate-400 mb-1">Time Quantum (RR)</label>
              <input
                type="number"
                min="1"
                max="20"
                [(ngModel)]="draftConfig.time_quantum"
                class="w-full rounded-lg bg-slate-950 border border-slate-700 px-3 py-2 text-slate-100"
              />
            </div>

            <div>
              <label class="block text-slate-400 mb-1">Context Switch Overhead (Ticks)</label>
              <input
                type="number"
                min="0"
                max="10"
                [(ngModel)]="draftConfig.context_switch_overhead"
                class="w-full rounded-lg bg-slate-950 border border-slate-700 px-3 py-2 text-slate-100"
              />
            </div>

            <div class="col-span-2 flex items-center justify-between rounded-lg bg-slate-950 border border-slate-800 px-3 py-2">
              <label class="flex items-center gap-2 text-slate-200 cursor-pointer">
                <input type="checkbox" [(ngModel)]="draftConfig.aging_enabled" class="accent-sky-500" />
                Enable Starvation Prevention (Aging)
              </label>
              <div class="flex items-center gap-2">
                <span class="text-slate-400">Every</span>
                <input
                  type="number"
                  min="1"
                  max="50"
                  [(ngModel)]="draftConfig.aging_interval"
                  class="w-14 rounded bg-slate-900 border border-slate-700 px-2 py-1 text-slate-100"
                />
                <span class="text-slate-400">ticks</span>
              </div>
            </div>

            <div>
              <label class="block text-slate-400 mb-1">Memory Mode</label>
              <select
                [(ngModel)]="draftConfig.memory_mode"
                class="w-full rounded-lg bg-slate-950 border border-slate-700 px-3 py-2 text-slate-100"
              >
                <option value="PAGING">Paging (Virtual Memory)</option>
                <option value="CONTIGUOUS">Contiguous Allocation</option>
              </select>
            </div>

            <div>
              <label class="block text-slate-400 mb-1">Physical RAM Frames</label>
              <input
                type="number"
                min="4"
                max="32"
                [(ngModel)]="draftConfig.total_frames"
                class="w-full rounded-lg bg-slate-950 border border-slate-700 px-3 py-2 text-slate-100"
              />
            </div>

            <div>
              <label class="block text-slate-400 mb-1">Page Replacement</label>
              <select
                [(ngModel)]="draftConfig.page_replacement"
                class="w-full rounded-lg bg-slate-950 border border-slate-700 px-3 py-2 text-slate-100"
              >
                <option value="LRU">LRU</option>
                <option value="FIFO">FIFO</option>
                <option value="CLOCK">Clock (Second-Chance)</option>
              </select>
            </div>

            <div>
              <label class="block text-slate-400 mb-1">Page Fault Latency (Ticks)</label>
              <input
                type="number"
                min="1"
                max="15"
                [(ngModel)]="draftConfig.page_fault_latency"
                class="w-full rounded-lg bg-slate-950 border border-slate-700 px-3 py-2 text-slate-100"
              />
            </div>

            <div>
              <label class="block text-slate-400 mb-1">Contiguous Fit</label>
              <select
                [(ngModel)]="draftConfig.contiguous_fit"
                class="w-full rounded-lg bg-slate-950 border border-slate-700 px-3 py-2 text-slate-100"
              >
                <option value="FIRST_FIT">First-Fit</option>
                <option value="BEST_FIT">Best-Fit</option>
                <option value="WORST_FIT">Worst-Fit</option>
              </select>
            </div>

            <div class="flex flex-col justify-center gap-1.5">
              <label class="flex items-center gap-2 text-slate-300 cursor-pointer">
                <input type="checkbox" [(ngModel)]="draftConfig.admission_control_enabled" class="accent-sky-500" />
                Admission Control
              </label>
              <label class="flex items-center gap-2 text-slate-300 cursor-pointer">
                <input type="checkbox" [(ngModel)]="draftConfig.strict_admission_control" class="accent-sky-500" />
                Strict RAM Fit (No Swap)
              </label>
            </div>
          </div>

          <div class="flex justify-end gap-2 pt-2 border-t border-slate-800">
            <button
              type="button"
              (click)="showConfig.set(false)"
              class="px-3.5 py-2 rounded-lg text-xs font-medium bg-slate-800 text-slate-300 hover:bg-slate-700"
            >
              Cancel
            </button>
            <button
              type="button"
              (click)="saveConfig()"
              class="px-4 py-2 rounded-lg text-xs font-semibold bg-sky-500 text-slate-950 hover:bg-sky-400"
            >
              Apply Configuration
            </button>
          </div>
        </div>
      </div>
    </div>
  `,
})
export class AppComponent implements OnInit {
  readonly sim = inject(SimulatorService);

  readonly showAddProcess = signal(false);
  readonly showConfig = signal(false);

  newProc: ProcessCreatePayload = {
    name: 'P-Custom',
    arrival_time: 0,
    burst_time: 6,
    priority: 3,
    page_sequence: [0, 1, 2, 0, 1, 3],
    write_pages: [],
    io_schedule: [],
    resource_ops: [],
    initial_working_set: 2,
    memory_size: 3,
  };
  pageSeqInput = '0,1,2,0,1,3';
  enableIoBurst = false;
  ioAtTick = 2;
  ioDuration = 3;
  ioDevice = 'NVMe';

  draftConfig: SimulationConfig = {
    scheduling_algorithm: 'PREEMPTIVE_PRIORITY' as SchedulingAlgorithm,
    time_quantum: 3,
    context_switch_overhead: 0,
    aging_enabled: true,
    aging_interval: 5,
    aging_step: 1,
    memory_mode: 'PAGING' as MemoryMode,
    total_frames: 16,
    page_replacement: 'LRU' as PageReplacementAlgorithm,
    page_fault_latency: 3,
    contiguous_fit: 'FIRST_FIT' as ContiguousFitAlgorithm,
    admission_control_enabled: true,
    strict_admission_control: false,
    swap_frames_budget: 32,
  };

  ngOnInit(): void {
    this.sim.init();
  }

  openAddProcessModal(): void {
    const snap = this.sim.snapshot();
    const nextIdx = this.sim.processesList().length + 1;
    this.newProc = {
      name: `P${nextIdx}-Task`,
      arrival_time: snap?.tick ?? 0,
      burst_time: 6,
      priority: 3,
      page_sequence: [0, 1, 2, 0, 1, 3],
      write_pages: [],
      io_schedule: [],
      resource_ops: [],
      initial_working_set: 2,
      memory_size: 3,
    };
    this.pageSeqInput = '0,1,2,0,1,3';
    this.enableIoBurst = false;
    this.showAddProcess.set(true);
  }

  async submitProcess(): Promise<void> {
    const parsedPages = this.pageSeqInput
      .split(',')
      .map((s) => parseInt(s.trim(), 10))
      .filter((n) => !Number.isNaN(n) && n >= 0);

    const payload: ProcessCreatePayload = {
      ...this.newProc,
      page_sequence: parsedPages.length > 0 ? parsedPages : [0, 1, 0],
      io_schedule: this.enableIoBurst
        ? [{ at_cpu_tick: this.ioAtTick, duration: this.ioDuration, device: this.ioDevice || 'Disk' }]
        : [],
    };
    await this.sim.addProcess(payload);
    this.showAddProcess.set(false);
  }

  openConfigModal(): void {
    const current = this.sim.snapshot()?.config;
    if (current) {
      this.draftConfig = { ...current };
    }
    this.showConfig.set(true);
  }

  async saveConfig(): Promise<void> {
    await this.sim.updateConfig(this.draftConfig);
    this.showConfig.set(false);
  }
}
