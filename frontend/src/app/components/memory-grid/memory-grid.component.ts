import { Component, EventEmitter, Input, Output } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import {
  ContiguousFitAlgorithm,
  MemoryMode,
  PCB,
  PageReplacementAlgorithm,
  PageTableEntry,
  ResourceState,
  SimulationConfig,
  SimulationSnapshot,
} from '../../models/simulation.models';

@Component({
  selector: 'app-memory-grid',
  standalone: true,
  imports: [CommonModule, FormsModule],
  template: `
    <section class="bg-slate-900/90 border border-slate-800 rounded-xl p-4 shadow-sm space-y-4">
      <!-- Header & Inline Memory Controls -->
      <div class="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 class="text-sm font-semibold text-slate-100">
            Physical RAM Frames &amp; MMU Inspector
          </h2>
          <p class="text-[11px] text-slate-400">
            {{ snapshot?.metrics?.ram_used_frames ?? 0 }} / {{ snapshot?.metrics?.ram_total_frames ?? 0 }} frames occupied
            ({{ snapshot?.metrics?.ram_utilization ?? 0 }}%)
            <ng-container *ngIf="snapshot?.config?.memory_mode === 'CONTIGUOUS'">
              · External Fragmentation:
              <span class="text-amber-300 font-mono">
                {{ snapshot?.metrics?.external_fragmentation_frames ?? 0 }} frames
              </span>
            </ng-container>
          </p>
        </div>

        <div *ngIf="snapshot?.config as cfg" class="flex flex-wrap items-center gap-2">
          <select
            [ngModel]="cfg.memory_mode"
            (ngModelChange)="onMemoryModeChange($event)"
            class="bg-slate-950 border border-slate-700 text-xs text-slate-200 rounded-lg px-2 py-1.5"
          >
            <option value="PAGING">Mode: Paging (MMU)</option>
            <option value="CONTIGUOUS">Mode: Contiguous</option>
          </select>

          <select
            *ngIf="cfg.memory_mode === 'PAGING'"
            [ngModel]="cfg.page_replacement"
            (ngModelChange)="onPageReplacementChange($event)"
            class="bg-slate-950 border border-slate-700 text-xs text-slate-200 rounded-lg px-2 py-1.5"
          >
            <option value="LRU">Replace: LRU</option>
            <option value="FIFO">Replace: FIFO</option>
            <option value="CLOCK">Replace: Clock (2nd-Chance)</option>
          </select>

          <select
            *ngIf="cfg.memory_mode === 'CONTIGUOUS'"
            [ngModel]="cfg.contiguous_fit"
            (ngModelChange)="onContiguousFitChange($event)"
            class="bg-slate-950 border border-slate-700 text-xs text-slate-200 rounded-lg px-2 py-1.5"
          >
            <option value="FIRST_FIT">Fit: First-Fit</option>
            <option value="BEST_FIT">Fit: Best-Fit</option>
            <option value="WORST_FIT">Fit: Worst-Fit</option>
          </select>

          <button
            *ngIf="cfg.memory_mode === 'CONTIGUOUS'"
            type="button"
            (click)="compactMemory.emit()"
            class="px-2.5 py-1.5 rounded-lg text-xs font-semibold bg-amber-500/15 text-amber-300 border border-amber-500/30 hover:bg-amber-500/25 transition"
          >
            ⇄ Compact RAM
          </button>
        </div>
      </div>

      <!-- Physical RAM Frame Grid -->
      <div class="grid grid-cols-2 sm:grid-cols-4 md:grid-cols-8 gap-2">
        <div
          *ngFor="let frame of snapshot?.ram_frames ?? []"
          class="relative rounded-lg border p-2 transition-all min-h-[76px] flex flex-col justify-between"
          [style.backgroundColor]="frame.occupied && frame.color ? frame.color + '20' : '#020617'"
          [style.borderColor]="frame.occupied && frame.color ? frame.color + '88' : '#1e293b'"
          [class.animate-pulse]="frame.loading"
        >
          <div class="flex items-center justify-between text-[10px] font-mono">
            <span class="text-slate-400">F{{ frame.frame_id }}</span>
            <span
              *ngIf="snapshot?.config?.memory_mode === 'PAGING' && snapshot?.config?.page_replacement === 'CLOCK' && snapshot?.clock_hand === frame.frame_id"
              title="Clock Hand Pointer"
              class="text-amber-300 font-bold"
            >
              ⏱
            </span>
          </div>

          <ng-container *ngIf="frame.occupied; else freeFrame">
            <div class="my-0.5">
              <div class="text-[11px] font-semibold text-white truncate">
                {{ frame.process_name || ('PID ' + frame.pid) }}
              </div>
              <div class="text-[10px] font-mono text-slate-300">
                {{ snapshot?.config?.memory_mode === 'CONTIGUOUS' ? 'Offset' : 'VP' }} {{ frame.virtual_page }}
              </div>
            </div>
            <div class="flex items-center justify-between text-[9px] font-mono">
              <div class="flex gap-1">
                <span
                  class="px-1 rounded"
                  [ngClass]="frame.referenced_bit ? 'bg-sky-500/30 text-sky-200' : 'bg-slate-800 text-slate-500'"
                  title="Referenced bit"
                >R:{{ frame.referenced_bit ? 1 : 0 }}</span>
                <span
                  class="px-1 rounded"
                  [ngClass]="frame.dirty_bit ? 'bg-rose-500/30 text-rose-200' : 'bg-slate-800 text-slate-500'"
                  title="Dirty bit"
                >D:{{ frame.dirty_bit ? 1 : 0 }}</span>
              </div>
              <span *ngIf="frame.loading" class="text-amber-300 font-semibold">SWAP</span>
            </div>
          </ng-container>

          <ng-template #freeFrame>
            <div class="flex-1 flex items-center justify-center text-[10px] text-slate-600 font-mono">
              FREE
            </div>
          </ng-template>
        </div>
      </div>

      <!-- Bottom Split: Active Process Page Table + Sync Resources -->
      <div class="grid grid-cols-1 lg:grid-cols-12 gap-4 pt-2 border-t border-slate-800/80">
        <!-- Page Table Inspector -->
        <div class="lg:col-span-8 bg-slate-950/75 border border-slate-800 rounded-xl p-3">
          <div class="flex flex-wrap items-center justify-between gap-2 mb-2.5">
            <div class="flex items-center gap-2">
              <h3 class="text-xs font-semibold text-slate-200">
                Page Table Inspector
              </h3>
              <span
                *ngIf="inspectedProcess"
                class="px-2 py-0.5 rounded text-[11px] font-mono text-white"
                [style.backgroundColor]="inspectedProcess.color + '33'"
                [style.border]="'1px solid ' + inspectedProcess.color + '88'"
              >
                {{ inspectedProcess.name }} (PID {{ inspectedProcess.pid }})
              </span>
            </div>

            <select
              *ngIf="processesList.length > 0"
              [ngModel]="inspectedProcess?.pid"
              (ngModelChange)="selectProcess.emit(+$event)"
              class="bg-slate-900 border border-slate-700 text-[11px] text-slate-200 rounded px-2 py-1"
            >
              <option *ngFor="let p of processesList" [value]="p.pid">
                {{ p.name }} ({{ p.state }})
              </option>
            </select>
          </div>

          <!-- Virtual Page Access Sequence Strip -->
          <div *ngIf="inspectedProcess as proc" class="mb-3">
            <div class="text-[10px] text-slate-400 mb-1 flex justify-between">
              <span>Virtual Page Access Trace (CPU tick {{ proc.cpu_executed_ticks }}/{{ proc.burst_time }})</span>
              <span class="font-mono">Hits: {{ proc.page_hits }} · Faults: {{ proc.page_faults }}</span>
            </div>
            <div class="flex flex-wrap gap-1">
              <span
                *ngFor="let vp of proc.page_sequence; let idx = index"
                class="px-1.5 py-0.5 rounded font-mono text-[10px] border"
                [ngClass]="idx === proc.cpu_executed_ticks % (proc.page_sequence.length || 1) && proc.state !== 'TERMINATED'
                  ? 'bg-sky-500/25 border-sky-400 text-sky-200 font-bold'
                  : (idx < proc.cpu_executed_ticks ? 'bg-slate-800/70 border-slate-700 text-slate-400' : 'bg-slate-900 border-slate-800 text-slate-300')"
              >
                VP{{ vp }}{{ proc.write_pages.includes(vp) ? 'w' : '' }}
              </span>
            </div>
          </div>

          <div *ngIf="pageTableRows.length === 0" class="text-xs text-slate-500 py-4 text-center">
            No page table entries mapped yet for this process.
          </div>

          <div *ngIf="pageTableRows.length > 0" class="overflow-x-auto max-h-44">
            <table class="w-full text-left text-[11px] font-mono">
              <thead class="text-slate-400 border-b border-slate-800">
                <tr>
                  <th class="py-1 px-2">Virtual Page</th>
                  <th class="py-1 px-2">Frame #</th>
                  <th class="py-1 px-2">Valid</th>
                  <th class="py-1 px-2">Ref (R)</th>
                  <th class="py-1 px-2">Dirty (D)</th>
                  <th class="py-1 px-2">Last Used</th>
                </tr>
              </thead>
              <tbody class="divide-y divide-slate-800/60">
                <tr *ngFor="let row of pageTableRows" class="hover:bg-slate-900/60">
                  <td class="py-1 px-2 text-slate-200">VP {{ row.virtual_page }}</td>
                  <td class="py-1 px-2">
                    <span *ngIf="row.frame_number !== null" class="text-sky-300">
                      F{{ row.frame_number }}
                    </span>
                    <span *ngIf="row.frame_number === null" class="text-slate-500">—</span>
                  </td>
                  <td class="py-1 px-2">
                    <span
                      class="px-1.5 py-0.5 rounded text-[10px]"
                      [ngClass]="row.valid_bit
                        ? 'bg-emerald-500/15 text-emerald-300'
                        : (row.loading ? 'bg-amber-500/20 text-amber-300' : 'bg-rose-500/15 text-rose-300')"
                    >
                      {{ row.valid_bit ? '1 (RAM)' : (row.loading ? 'LOADING' : '0 (DISK)') }}
                    </span>
                  </td>
                  <td class="py-1 px-2 text-slate-300">{{ row.referenced_bit ? '1' : '0' }}</td>
                  <td class="py-1 px-2 text-slate-300">{{ row.dirty_bit ? '1' : '0' }}</td>
                  <td class="py-1 px-2 text-slate-400">
                    {{ row.last_used_tick !== null ? 't' + row.last_used_tick : '—' }}
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>

        <!-- Synchronization Resources (Mutexes & Semaphores) -->
        <div class="lg:col-span-4 bg-slate-950/75 border border-slate-800 rounded-xl p-3">
          <div class="flex items-center justify-between mb-2">
            <h3 class="text-xs font-semibold text-slate-200">Mutexes &amp; Semaphores</h3>
            <span class="text-[10px] text-slate-400">{{ resourceList.length }} active</span>
          </div>

          <div *ngIf="resourceList.length === 0" class="text-xs text-slate-500 py-4 text-center">
            No mutexes or semaphores registered in this scenario.
          </div>

          <div class="space-y-2 max-h-48 overflow-y-auto">
            <div
              *ngFor="let res of resourceList"
              class="rounded-lg border border-slate-800 bg-slate-900/60 p-2 text-xs"
            >
              <div class="flex items-center justify-between">
                <span class="font-mono font-semibold text-indigo-300">{{ res.name }}</span>
                <span
                  class="px-1.5 py-0.5 rounded text-[10px] font-mono"
                  [ngClass]="res.available > 0 ? 'bg-emerald-500/15 text-emerald-300' : 'bg-rose-500/15 text-rose-300'"
                >
                  avail {{ res.available }}/{{ res.capacity }}
                </span>
              </div>
              <div class="mt-1 text-[10px] text-slate-400 font-mono">
                Owners:
                <span class="text-slate-200">
                  {{ res.owners.length ? formatPids(res.owners) : 'None' }}
                </span>
              </div>
              <div *ngIf="res.wait_queue.length > 0" class="mt-0.5 text-[10px] text-amber-300 font-mono">
                Wait Queue: {{ formatPids(res.wait_queue) }}
              </div>
            </div>
          </div>
        </div>
      </div>
    </section>
  `,
})
export class MemoryGridComponent {
  @Input() snapshot: SimulationSnapshot | null = null;
  @Input() inspectedProcess: PCB | null = null;
  @Input() processesList: PCB[] = [];

  @Output() selectProcess = new EventEmitter<number>();
  @Output() updateConfig = new EventEmitter<Partial<SimulationConfig>>();
  @Output() compactMemory = new EventEmitter<void>();

  get pageTableRows(): PageTableEntry[] {
    if (!this.inspectedProcess?.page_table) return [];
    return Object.values(this.inspectedProcess.page_table).sort(
      (a, b) => a.virtual_page - b.virtual_page
    );
  }

  get resourceList(): ResourceState[] {
    if (!this.snapshot?.resources) return [];
    return Object.values(this.snapshot.resources);
  }

  formatPids(pids: number[]): string {
    return pids
      .map((pid) => this.snapshot?.processes?.[String(pid)]?.name ?? `PID ${pid}`)
      .join(', ');
  }

  onMemoryModeChange(mode: MemoryMode): void {
    this.updateConfig.emit({ memory_mode: mode });
  }

  onPageReplacementChange(algo: PageReplacementAlgorithm): void {
    this.updateConfig.emit({ page_replacement: algo });
  }

  onContiguousFitChange(fit: ContiguousFitAlgorithm): void {
    this.updateConfig.emit({ contiguous_fit: fit });
  }
}
