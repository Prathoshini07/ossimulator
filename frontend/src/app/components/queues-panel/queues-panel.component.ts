import { Component, EventEmitter, Input, Output } from '@angular/core';
import { CommonModule } from '@angular/common';
import { PCB, ProcessState, SimulationSnapshot } from '../../models/simulation.models';

interface QueueColumnDef {
  state: ProcessState;
  title: string;
  accent: string;
  badgeClass: string;
}

@Component({
  selector: 'app-queues-panel',
  standalone: true,
  imports: [CommonModule],
  template: `
    <section class="bg-slate-900/90 border border-slate-800 rounded-xl p-4 shadow-sm">
      <div class="flex flex-wrap items-center justify-between gap-2 mb-3">
        <h2 class="text-sm font-semibold text-slate-100">
          Process Lifecycle &amp; Scheduler Queues
        </h2>
        <span class="text-[11px] text-slate-400">
          Click any PCB card to inspect its Page Table &amp; virtual address trace
        </span>
      </div>

      <div class="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-5 gap-3">
        <div
          *ngFor="let col of columns"
          class="bg-slate-950/75 border border-slate-800 rounded-xl p-2.5 flex flex-col min-h-[210px]"
        >
          <div class="flex items-center justify-between mb-2 pb-1.5 border-b border-slate-800/80">
            <span class="text-xs font-semibold tracking-wide" [ngClass]="col.accent">
              {{ col.title }}
            </span>
            <span
              class="px-1.5 py-0.5 rounded text-[10px] font-mono font-bold"
              [ngClass]="col.badgeClass"
            >
              {{ getQueuePids(col.state).length }}
            </span>
          </div>

          <div *ngIf="getQueuePids(col.state).length === 0" class="flex-1 flex items-center justify-center">
            <span class="text-[11px] text-slate-600 italic">Empty</span>
          </div>

          <div class="space-y-2 overflow-y-auto max-h-[280px] pr-0.5">
            <button
              *ngFor="let pid of getQueuePids(col.state)"
              type="button"
              (click)="selectProcess.emit(pid)"
              class="w-full text-left rounded-lg border p-2 transition-all hover:bg-slate-900"
              [ngClass]="selectedPid === pid
                ? 'bg-slate-900 border-sky-400 ring-1 ring-sky-400/40'
                : 'bg-slate-900/60 border-slate-800 hover:border-slate-700'"
            >
              <ng-container *ngIf="getPcb(pid) as pcb">
                <div class="flex items-center justify-between gap-1">
                  <div class="flex items-center gap-1.5 min-w-0">
                    <span
                      class="w-2.5 h-2.5 rounded-full shrink-0"
                      [style.backgroundColor]="pcb.color"
                    ></span>
                    <span class="text-xs font-semibold text-slate-100 truncate">
                      {{ pcb.name }}
                    </span>
                  </div>
                  <span class="font-mono text-[10px] text-slate-400 shrink-0">
                    PID {{ pcb.pid }}
                  </span>
                </div>

                <!-- Priority & Aging indicator -->
                <div class="mt-1.5 flex flex-wrap items-center gap-1 text-[10px] font-mono">
                  <span
                    class="px-1.5 py-0.5 rounded bg-slate-800 text-slate-300"
                    [ngClass]="pcb.dynamic_priority < pcb.base_priority ? 'bg-amber-500/15 text-amber-300 border border-amber-500/30' : ''"
                  >
                    Prio {{ pcb.dynamic_priority }}
                    <ng-container *ngIf="pcb.dynamic_priority < pcb.base_priority">
                      (base {{ pcb.base_priority }})
                    </ng-container>
                  </span>

                  <span class="px-1.5 py-0.5 rounded bg-slate-800 text-slate-300">
                    Rem {{ pcb.remaining_time }}/{{ pcb.burst_time }}
                  </span>
                </div>

                <!-- Progress Bar -->
                <div class="mt-1.5 h-1.5 w-full rounded-full bg-slate-800 overflow-hidden">
                  <div
                    class="h-full rounded-full transition-all"
                    [style.width.%]="((pcb.burst_time - pcb.remaining_time) / pcb.burst_time) * 100"
                    [style.backgroundColor]="pcb.color"
                  ></div>
                </div>

                <!-- State-specific metadata -->
                <div class="mt-1.5 text-[10px] text-slate-400 space-y-0.5">
                  <div *ngIf="col.state === 'NEW'" class="flex justify-between">
                    <span>Arrives t{{ pcb.arrival_time }}</span>
                    <span *ngIf="pcb.wait_reason" class="text-amber-300 truncate max-w-[130px]" [title]="pcb.wait_reason">
                      {{ pcb.wait_reason }}
                    </span>
                  </div>

                  <div *ngIf="col.state === 'READY'" class="flex justify-between">
                    <span>Wait: {{ pcb.waiting_time }}t</span>
                    <span>Faults: {{ pcb.page_faults }}</span>
                  </div>

                  <div *ngIf="col.state === 'RUNNING'" class="flex justify-between text-sky-300 font-mono">
                    <span>Next VP: {{ nextVirtualPage(pcb) }}</span>
                    <span>Hits: {{ pcb.page_hits }}</span>
                  </div>

                  <div *ngIf="col.state === 'WAITING'" class="flex items-center justify-between text-amber-300">
                    <span class="truncate max-w-[120px]" [title]="pcb.wait_reason">
                      {{ pcb.wait_reason || 'WAITING' }}
                    </span>
                    <span *ngIf="pcb.wait_remaining > 0" class="font-mono font-bold">
                      {{ pcb.wait_remaining }}t
                    </span>
                    <span *ngIf="pcb.wait_remaining === 0 && pcb.waiting_for_resource" class="text-rose-300 font-semibold">
                      Blocked
                    </span>
                  </div>

                  <div *ngIf="col.state === 'TERMINATED'" class="flex justify-between text-emerald-300/90 font-mono">
                    <span>TAT {{ pcb.turnaround_time }}t</span>
                    <span>Wait {{ pcb.waiting_time }}t</span>
                  </div>

                  <div *ngIf="pcb.held_resources.length > 0" class="flex flex-wrap gap-1 pt-0.5">
                    <span
                      *ngFor="let res of pcb.held_resources"
                      class="px-1.5 py-0.5 rounded bg-indigo-500/20 text-indigo-300 border border-indigo-500/30 font-mono text-[9px]"
                    >
                      🔒 {{ res }}
                    </span>
                  </div>
                </div>
              </ng-container>
            </button>
          </div>
        </div>
      </div>
    </section>
  `,
})
export class QueuesPanelComponent {
  @Input() snapshot: SimulationSnapshot | null = null;
  @Input() selectedPid: number | null = null;

  @Output() selectProcess = new EventEmitter<number>();

  readonly columns: QueueColumnDef[] = [
    {
      state: 'NEW',
      title: 'NEW (Admission)',
      accent: 'text-slate-300',
      badgeClass: 'bg-slate-800 text-slate-300',
    },
    {
      state: 'READY',
      title: 'READY (Sorted)',
      accent: 'text-sky-300',
      badgeClass: 'bg-sky-500/20 text-sky-300',
    },
    {
      state: 'RUNNING',
      title: 'RUNNING (CPU)',
      accent: 'text-emerald-300',
      badgeClass: 'bg-emerald-500/20 text-emerald-300',
    },
    {
      state: 'WAITING',
      title: 'WAITING (I/O & PF)',
      accent: 'text-amber-300',
      badgeClass: 'bg-amber-500/20 text-amber-300',
    },
    {
      state: 'TERMINATED',
      title: 'TERMINATED',
      accent: 'text-purple-300',
      badgeClass: 'bg-purple-500/20 text-purple-300',
    },
  ];

  getQueuePids(state: ProcessState): number[] {
    return this.snapshot?.queues?.[state] ?? [];
  }

  getPcb(pid: number): PCB | undefined {
    return this.snapshot?.processes?.[String(pid)];
  }

  nextVirtualPage(pcb: PCB): string {
    if (!pcb.page_sequence || pcb.page_sequence.length === 0) return '0';
    return String(pcb.page_sequence[pcb.cpu_executed_ticks % pcb.page_sequence.length]);
  }
}
