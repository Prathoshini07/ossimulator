import { Component, EventEmitter, Input, Output } from '@angular/core';
import { CommonModule } from '@angular/common';
import { GanttSlice } from '../../models/simulation.models';

@Component({
  selector: 'app-gantt-chart',
  standalone: true,
  imports: [CommonModule],
  template: `
    <section class="bg-slate-900/90 border border-slate-800 rounded-xl p-4 shadow-sm">
      <div class="flex flex-wrap items-center justify-between gap-2 mb-3">
        <div>
          <h2 class="text-sm font-semibold text-slate-100 flex items-center gap-2">
            CPU Execution Timeline (Gantt Chart)
            <span class="text-[11px] font-normal text-slate-400">
              Click any tick slice to time-travel
            </span>
          </h2>
        </div>

        <div class="flex items-center gap-3 text-[11px] text-slate-400">
          <span class="inline-flex items-center gap-1">
            <span class="w-2.5 h-2.5 rounded-sm bg-sky-400"></span> Process Run
          </span>
          <span class="inline-flex items-center gap-1">
            <span class="w-2.5 h-2.5 rounded-sm bg-slate-500"></span> Context Switch (CS)
          </span>
          <span class="inline-flex items-center gap-1">
            <span class="w-2.5 h-2.5 rounded-sm bg-amber-500"></span> Page Fault / Stall
          </span>
          <span class="inline-flex items-center gap-1">
            <span class="text-amber-300">⚡</span> Preempted
          </span>
        </div>
      </div>

      <div
        *ngIf="slices.length === 0"
        class="h-20 rounded-lg border border-dashed border-slate-800 bg-slate-950/60 flex items-center justify-center text-xs text-slate-500"
      >
        Press <span class="mx-1 text-sky-400 font-semibold">Play</span> or
        <span class="mx-1 text-slate-300 font-semibold">Step</span> to start dispatching ticks.
      </div>

      <div *ngIf="slices.length > 0" class="overflow-x-auto pb-2">
        <div class="inline-flex items-stretch gap-1 min-w-full">
          <button
            *ngFor="let slice of slices"
            type="button"
            (click)="seekTick.emit(slice.tick + 1)"
            [title]="'Tick ' + slice.tick + ': ' + slice.label + ' (' + slice.status + ')' + (slice.event_note ? ' — ' + slice.event_note : '')"
            class="group relative flex flex-col items-center justify-between min-w-[44px] h-16 rounded-lg border px-1.5 py-1.5 transition-all hover:-translate-y-0.5"
            [style.backgroundColor]="sliceBg(slice)"
            [style.borderColor]="slice.tick + 1 === currentTick ? '#ffffff' : slice.color + '88'"
            [class.ring-2]="slice.tick + 1 === currentTick"
            [class.ring-white]="slice.tick + 1 === currentTick"
          >
            <div class="flex items-center justify-between w-full text-[9px] font-mono opacity-80">
              <span>t{{ slice.tick }}</span>
              <span *ngIf="slice.status === 'PREEMPTED'" class="text-amber-300" title="Preemption occurred">⚡</span>
              <span *ngIf="slice.event_note.includes('page fault')" class="text-rose-300" title="Page fault occurred">●</span>
            </div>
            <div class="text-[11px] font-bold tracking-tight truncate max-w-[54px] text-white drop-shadow-sm">
              {{ shortLabel(slice.label) }}
            </div>
            <div class="text-[9px] uppercase tracking-wider opacity-75 text-slate-200">
              {{ slice.status === 'CONTEXT_SWITCH' ? 'CS' : (slice.status === 'PAGE_FAULT' ? 'FAULT' : slice.status) }}
            </div>
          </button>
        </div>
      </div>

      <div
        *ngIf="lastSlice"
        class="mt-2 px-3 py-1.5 rounded-lg bg-slate-950/80 border border-slate-800/80 text-xs text-slate-300 flex flex-wrap items-center justify-between gap-2"
      >
        <span>
          Last Tick <span class="font-mono text-sky-400">t{{ lastSlice.tick }}</span>:
          <strong class="text-white">{{ lastSlice.label }}</strong>
          <span class="text-slate-400">({{ lastSlice.status }})</span>
        </span>
        <span *ngIf="lastSlice.event_note" class="text-amber-300/90 font-mono text-[11px]">
          {{ lastSlice.event_note }}
        </span>
      </div>
    </section>
  `,
})
export class GanttChartComponent {
  @Input() slices: GanttSlice[] = [];
  @Input() currentTick = 0;

  @Output() seekTick = new EventEmitter<number>();

  get lastSlice(): GanttSlice | null {
    return this.slices.length > 0 ? this.slices[this.slices.length - 1] : null;
  }

  sliceBg(slice: GanttSlice): string {
    if (slice.status === 'IDLE') return '#1e293b';
    if (slice.status === 'CONTEXT_SWITCH') return '#334155';
    return `${slice.color}33`;
  }

  shortLabel(label: string): string {
    if (label.length <= 7) return label;
    return label.split('-')[0] || label.slice(0, 7);
  }
}
