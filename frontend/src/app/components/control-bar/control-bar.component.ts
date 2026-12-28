import { Component, EventEmitter, Input, Output } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { PresetDefinition, SimulationSnapshot } from '../../models/simulation.models';

@Component({
  selector: 'app-control-bar',
  standalone: true,
  imports: [CommonModule, FormsModule],
  template: `
    <header class="bg-slate-900/95 border-b border-slate-800 px-4 py-3 sticky top-0 z-30 backdrop-blur">
      <div class="max-w-[1680px] mx-auto flex flex-wrap items-center justify-between gap-3">
        <!-- Brand & Clock -->
        <div class="flex items-center gap-3">
          <div class="h-9 w-9 rounded-lg bg-gradient-to-br from-sky-500 to-indigo-600 flex items-center justify-center shadow-lg shadow-sky-900/30 font-mono font-bold text-white text-sm">
            OS
          </div>
          <div>
            <div class="flex items-center gap-2">
              <h1 class="text-sm sm:text-base font-semibold tracking-tight text-slate-100">
                Kernel &amp; Memory Simulator
              </h1>
              <span
                class="inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full text-[11px] font-medium border"
                [ngClass]="connected
                  ? 'bg-emerald-500/10 text-emerald-300 border-emerald-500/30'
                  : 'bg-rose-500/10 text-rose-300 border-rose-500/30'"
              >
                <span
                  class="w-1.5 h-1.5 rounded-full"
                  [ngClass]="connected ? 'bg-emerald-400 animate-pulse' : 'bg-rose-400'"
                ></span>
                {{ connected ? 'Live' : 'Offline' }}
              </span>
            </div>
            <p class="text-xs text-slate-400 hidden sm:block">
              {{ snapshot?.config?.scheduling_algorithm?.replace('_', ' ') }} ·
              {{ snapshot?.config?.memory_mode }}
              <ng-container *ngIf="snapshot?.config?.memory_mode === 'PAGING'">
                ({{ snapshot?.config?.page_replacement }})
              </ng-container>
              <ng-container *ngIf="snapshot?.config?.memory_mode === 'CONTIGUOUS'">
                ({{ snapshot?.config?.contiguous_fit?.replace('_', '-') }})
              </ng-container>
            </p>
          </div>
        </div>

        <!-- Master Clock + Playback Controls -->
        <div class="flex flex-wrap items-center gap-2">
          <div class="flex items-center gap-2 bg-slate-950 border border-slate-800 rounded-lg px-3 py-1.5">
            <span class="text-[11px] uppercase tracking-wider text-slate-400 font-semibold">Tick</span>
            <span class="font-mono text-lg font-bold text-sky-400 tabular-nums">
              {{ (snapshot?.tick ?? 0).toString().padStart(3, '0') }}
            </span>
            <span
              *ngIf="snapshot?.metrics?.deadlock_detected"
              class="ml-1 px-2 py-0.5 rounded text-[10px] font-bold bg-rose-500/20 text-rose-300 border border-rose-500/40 animate-pulse"
            >
              DEADLOCK
            </span>
            <span
              *ngIf="!snapshot?.metrics?.deadlock_detected && snapshot?.is_finished"
              class="ml-1 px-2 py-0.5 rounded text-[10px] font-semibold bg-emerald-500/15 text-emerald-300 border border-emerald-500/30"
            >
              DONE
            </span>
            <span
              *ngIf="!snapshot?.is_finished && playing"
              class="ml-1 px-2 py-0.5 rounded text-[10px] font-semibold bg-sky-500/15 text-sky-300 border border-sky-500/30"
            >
              RUNNING
            </span>
          </div>

          <div class="flex items-center bg-slate-950 border border-slate-800 rounded-lg p-1 gap-1">
            <button
              type="button"
              (click)="resetSim.emit()"
              title="Reset to Tick 0"
              class="px-2.5 py-1.5 rounded-md text-xs font-medium text-slate-300 hover:text-white hover:bg-slate-800 transition"
            >
              ⟲ Reset
            </button>
            <button
              type="button"
              (click)="stepBack.emit()"
              [disabled]="(snapshot?.tick ?? 0) === 0"
              title="Step Backward 1 Tick"
              class="px-2.5 py-1.5 rounded-md text-xs font-medium text-slate-300 hover:text-white hover:bg-slate-800 disabled:opacity-40 disabled:pointer-events-none transition"
            >
              ◀ Back
            </button>
            <button
              type="button"
              (click)="togglePlay.emit()"
              [disabled]="snapshot?.is_finished && !playing"
              class="px-3.5 py-1.5 rounded-md text-xs font-semibold transition flex items-center gap-1.5"
              [ngClass]="playing
                ? 'bg-amber-500/20 text-amber-300 border border-amber-500/40 hover:bg-amber-500/30'
                : 'bg-sky-500 text-slate-950 hover:bg-sky-400 disabled:opacity-40'"
            >
              {{ playing ? '❚❚ Pause' : '▶ Play' }}
            </button>
            <button
              type="button"
              (click)="stepForward.emit()"
              [disabled]="snapshot?.is_finished"
              title="Step Forward 1 Tick"
              class="px-2.5 py-1.5 rounded-md text-xs font-medium text-slate-300 hover:text-white hover:bg-slate-800 disabled:opacity-40 disabled:pointer-events-none transition"
            >
              Step ▶
            </button>
          </div>

          <!-- Speed Control -->
          <div class="flex items-center gap-2 bg-slate-950 border border-slate-800 rounded-lg px-2.5 py-1.5">
            <span class="text-[11px] text-slate-400">Speed</span>
            <input
              type="range"
              min="60"
              max="1200"
              step="40"
              [ngModel]="1260 - speedMs"
              (ngModelChange)="speedChange.emit(1260 - $event)"
              class="w-20 accent-sky-400 cursor-pointer"
            />
            <span class="font-mono text-[11px] text-slate-300 w-11 text-right">{{ speedMs }}ms</span>
          </div>
        </div>

        <!-- Presets & Actions -->
        <div class="flex flex-wrap items-center gap-2">
          <select
            [ngModel]="activePresetId"
            (ngModelChange)="presetChange.emit($event)"
            class="bg-slate-950 border border-slate-700 text-slate-200 text-xs rounded-lg px-2.5 py-2 focus:outline-none focus:border-sky-500"
          >
            <option *ngFor="let preset of presets" [value]="preset.id">
              Scenario: {{ preset.name }}
            </option>
          </select>

          <button
            type="button"
            (click)="openAddProcess.emit()"
            class="px-3 py-2 rounded-lg text-xs font-semibold bg-emerald-500/15 text-emerald-300 border border-emerald-500/30 hover:bg-emerald-500/25 transition"
          >
            + Add Process
          </button>

          <button
            type="button"
            (click)="openConfig.emit()"
            class="px-3 py-2 rounded-lg text-xs font-semibold bg-slate-800 text-slate-200 border border-slate-700 hover:bg-slate-700 transition"
          >
            ⚙ Kernel Config
          </button>
        </div>
      </div>

      <!-- Time-travel scrubber + active preset description -->
      <div
        class="max-w-[1680px] mx-auto mt-2.5 pt-2 border-t border-slate-800/70 flex flex-wrap items-center justify-between gap-3 text-xs"
      >
        <p class="text-slate-400 truncate max-w-2xl">
          <span class="text-slate-300 font-medium">{{ activePreset?.name }}:</span>
          {{ activePreset?.description }}
        </p>

        <div *ngIf="maxSeenTick > 0" class="flex items-center gap-2 min-w-[240px]">
          <span class="text-[11px] text-slate-400">Time-Travel:</span>
          <input
            type="range"
            min="0"
            [max]="maxSeenTick"
            [ngModel]="snapshot?.tick ?? 0"
            (ngModelChange)="seekTick.emit($event)"
            class="w-36 accent-indigo-400 cursor-pointer"
          />
          <span class="font-mono text-[11px] text-indigo-300">
            {{ snapshot?.tick ?? 0 }} / {{ maxSeenTick }}
          </span>
        </div>
      </div>
    </header>
  `,
})
export class ControlBarComponent {
  @Input() snapshot: SimulationSnapshot | null = null;
  @Input() presets: PresetDefinition[] = [];
  @Input() activePresetId = 'preemption';
  @Input() playing = false;
  @Input() speedMs = 450;
  @Input() connected = false;
  @Input() maxSeenTick = 0;

  @Output() togglePlay = new EventEmitter<void>();
  @Output() stepForward = new EventEmitter<void>();
  @Output() stepBack = new EventEmitter<void>();
  @Output() resetSim = new EventEmitter<void>();
  @Output() seekTick = new EventEmitter<number>();
  @Output() speedChange = new EventEmitter<number>();
  @Output() presetChange = new EventEmitter<string>();
  @Output() openAddProcess = new EventEmitter<void>();
  @Output() openConfig = new EventEmitter<void>();

  get activePreset(): PresetDefinition | undefined {
    return this.presets.find((p) => p.id === this.activePresetId);
  }
}
