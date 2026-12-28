import { Component, EventEmitter, Input, Output } from '@angular/core';
import { CommonModule } from '@angular/common';
import { KernelEvent, PCB, SimulationSnapshot } from '../../models/simulation.models';

@Component({
  selector: 'app-metrics-panel',
  standalone: true,
  imports: [CommonModule],
  template: `
    <aside class="space-y-4">
      <!-- Deadlock Alert -->
      <div
        *ngIf="snapshot?.metrics?.deadlock_detected"
        class="rounded-xl border border-rose-500/60 bg-rose-950/50 p-3.5 text-rose-200 shadow-lg shadow-rose-950/30"
      >
        <div class="flex items-center gap-2 font-semibold text-sm text-rose-300">
          <span>⚠ Circular Wait Deadlock Detected</span>
        </div>
        <p class="mt-1 text-xs text-rose-200/90">
          Processes stuck in mutex wait-for cycle:
          <span class="font-mono font-bold">
            {{ deadlockedNames }}
          </span>
        </p>
      </div>

      <!-- KPI Telemetry Grid -->
      <section class="bg-slate-900/90 border border-slate-800 rounded-xl p-4 shadow-sm">
        <h2 class="text-sm font-semibold text-slate-100 mb-3">System Telemetry &amp; Metrics</h2>
        <div class="grid grid-cols-2 gap-2.5">
          <div class="rounded-lg bg-slate-950/80 border border-slate-800 p-2.5">
            <div class="text-[10px] uppercase tracking-wider text-slate-400">CPU Utilization</div>
            <div class="mt-0.5 font-mono text-lg font-bold text-emerald-400 tabular-nums">
              {{ snapshot?.metrics?.cpu_utilization ?? 0 }}%
            </div>
            <div class="text-[10px] text-slate-500 font-mono">
              Busy {{ snapshot?.metrics?.busy_ticks ?? 0 }}t · Idle {{ snapshot?.metrics?.idle_ticks ?? 0 }}t
            </div>
          </div>

          <div class="rounded-lg bg-slate-950/80 border border-slate-800 p-2.5">
            <div class="text-[10px] uppercase tracking-wider text-slate-400">Page Fault Rate</div>
            <div class="mt-0.5 font-mono text-lg font-bold text-amber-400 tabular-nums">
              {{ snapshot?.metrics?.page_fault_rate ?? 0 }}%
            </div>
            <div class="text-[10px] text-slate-500 font-mono">
              Hits {{ snapshot?.metrics?.page_hits ?? 0 }} · Faults {{ snapshot?.metrics?.page_faults ?? 0 }}
            </div>
          </div>

          <div class="rounded-lg bg-slate-950/80 border border-slate-800 p-2.5">
            <div class="text-[10px] uppercase tracking-wider text-slate-400">Avg Wait / TAT</div>
            <div class="mt-0.5 font-mono text-base font-bold text-sky-400 tabular-nums">
              {{ snapshot?.metrics?.avg_waiting_time ?? 0 }}t / {{ snapshot?.metrics?.avg_turnaround_time ?? 0 }}t
            </div>
            <div class="text-[10px] text-slate-500 font-mono">
              Avg Resp: {{ snapshot?.metrics?.avg_response_time ?? 0 }}t
            </div>
          </div>

          <div class="rounded-lg bg-slate-950/80 border border-slate-800 p-2.5">
            <div class="text-[10px] uppercase tracking-wider text-slate-400">Preemptions / CS</div>
            <div class="mt-0.5 font-mono text-base font-bold text-purple-400 tabular-nums">
              {{ snapshot?.metrics?.preemptions ?? 0 }} / {{ snapshot?.metrics?.context_switches ?? 0 }}
            </div>
            <div class="text-[10px] text-slate-500 font-mono">
              Done {{ snapshot?.metrics?.completed_processes ?? 0 }}/{{ snapshot?.metrics?.total_processes ?? 0 }}
            </div>
          </div>
        </div>
      </section>

      <!-- Per-Process Metrics Table -->
      <section class="bg-slate-900/90 border border-slate-800 rounded-xl p-4 shadow-sm">
        <h2 class="text-sm font-semibold text-slate-100 mb-2.5">Process Table Summary</h2>
        <div class="overflow-x-auto max-h-56">
          <table class="w-full text-left text-[11px] font-mono">
            <thead class="text-slate-400 border-b border-slate-800">
              <tr>
                <th class="py-1.5 px-1.5">Proc</th>
                <th class="py-1.5 px-1.5">State</th>
                <th class="py-1.5 px-1.5">Prio</th>
                <th class="py-1.5 px-1.5">Rem</th>
                <th class="py-1.5 px-1.5">Wait</th>
                <th class="py-1.5 px-1.5">PF</th>
              </tr>
            </thead>
            <tbody class="divide-y divide-slate-800/60">
              <tr
                *ngFor="let p of processesList"
                (click)="selectProcess.emit(p.pid)"
                class="cursor-pointer hover:bg-slate-800/50 transition"
                [ngClass]="selectedPid === p.pid ? 'bg-slate-800/70' : ''"
              >
                <td class="py-1.5 px-1.5 flex items-center gap-1.5">
                  <span class="w-2 h-2 rounded-full shrink-0" [style.backgroundColor]="p.color"></span>
                  <span class="text-slate-200 truncate max-w-[78px]">{{ p.name }}</span>
                </td>
                <td class="py-1.5 px-1.5">
                  <span class="px-1.5 py-0.5 rounded text-[9px]" [ngClass]="stateBadge(p.state)">
                    {{ p.state }}
                  </span>
                </td>
                <td class="py-1.5 px-1.5 text-slate-300">
                  {{ p.dynamic_priority }}<span *ngIf="p.dynamic_priority < p.base_priority" class="text-amber-300">*</span>
                </td>
                <td class="py-1.5 px-1.5 text-slate-300">{{ p.remaining_time }}/{{ p.burst_time }}</td>
                <td class="py-1.5 px-1.5 text-slate-300">{{ p.waiting_time }}</td>
                <td class="py-1.5 px-1.5 text-amber-300">{{ p.page_faults }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>

      <!-- Live Kernel Event Log -->
      <section class="bg-slate-900/90 border border-slate-800 rounded-xl p-4 shadow-sm">
        <div class="flex items-center justify-between mb-2.5">
          <h2 class="text-sm font-semibold text-slate-100">Kernel Event Log</h2>
          <span class="text-[10px] font-mono text-slate-400">
            {{ (snapshot?.event_log ?? []).length }} events
          </span>
        </div>

        <div class="space-y-1.5 max-h-72 overflow-y-auto pr-1">
          <div
            *ngFor="let ev of reversedEvents"
            class="rounded-lg border px-2.5 py-1.5 text-[11px]"
            [ngClass]="eventStyle(ev)"
          >
            <div class="flex items-center justify-between gap-2 mb-0.5">
              <span class="font-mono font-bold text-[10px] uppercase tracking-wider">
                {{ ev.category }}
              </span>
              <span class="font-mono text-[10px] opacity-75">t{{ ev.tick }}</span>
            </div>
            <p class="leading-snug">{{ ev.message }}</p>
          </div>
          <div *ngIf="reversedEvents.length === 0" class="text-xs text-slate-500 text-center py-6">
            No kernel events emitted yet.
          </div>
        </div>
      </section>
    </aside>
  `,
})
export class MetricsPanelComponent {
  @Input() snapshot: SimulationSnapshot | null = null;
  @Input() processesList: PCB[] = [];
  @Input() selectedPid: number | null = null;

  @Output() selectProcess = new EventEmitter<number>();

  get reversedEvents(): KernelEvent[] {
    const log = this.snapshot?.event_log ?? [];
    return [...log].reverse().slice(0, 80);
  }

  get deadlockedNames(): string {
    const pids = this.snapshot?.metrics?.deadlocked_pids ?? [];
    return pids
      .map((pid) => this.snapshot?.processes?.[String(pid)]?.name ?? `PID ${pid}`)
      .join(', ');
  }

  stateBadge(state: string): string {
    switch (state) {
      case 'RUNNING':
        return 'bg-emerald-500/20 text-emerald-300';
      case 'READY':
        return 'bg-sky-500/20 text-sky-300';
      case 'WAITING':
        return 'bg-amber-500/20 text-amber-300';
      case 'TERMINATED':
        return 'bg-purple-500/20 text-purple-300';
      default:
        return 'bg-slate-800 text-slate-400';
    }
  }

  eventStyle(ev: KernelEvent): string {
    if (ev.severity === 'error' || ev.category === 'DEADLOCK') {
      return 'bg-rose-950/50 border-rose-500/40 text-rose-200';
    }
    if (ev.severity === 'warning' || ev.category === 'PREEMPTION' || ev.category === 'PAGE_FAULT') {
      return 'bg-amber-950/35 border-amber-500/30 text-amber-200';
    }
    if (ev.severity === 'success' || ev.category === 'TERMINATION') {
      return 'bg-emerald-950/35 border-emerald-500/30 text-emerald-200';
    }
    return 'bg-slate-950/75 border-slate-800 text-slate-300';
  }
}
