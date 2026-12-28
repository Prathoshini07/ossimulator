import { Injectable, computed, inject, signal } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { firstValueFrom } from 'rxjs';
import {
  PresetDefinition,
  ProcessCreatePayload,
  SimulationConfig,
  SimulationSnapshot,
  SnapshotEnvelope,
} from '../models/simulation.models';

interface HealthResponse {
  status: string;
  websocket_supported?: boolean;
  persistence?: string;
}

@Injectable({
  providedIn: 'root',
})
export class SimulatorService {
  private readonly http = inject(HttpClient);
  private ws: WebSocket | null = null;
  private reconnectTimer: ReturnType<typeof setTimeout> | null = null;
  private httpPlayToken = 0;

  readonly sessionId = signal<string | null>(null);
  readonly snapshot = signal<SimulationSnapshot | null>(null);
  readonly presets = signal<PresetDefinition[]>([]);
  readonly activePresetId = signal<string>('preemption');
  readonly playing = signal<boolean>(false);
  readonly speedMs = signal<number>(450);
  readonly connected = signal<boolean>(false);
  readonly transportMode = signal<'ws' | 'http'>('ws');
  readonly error = signal<string | null>(null);
  readonly selectedPid = signal<number | null>(null);
  readonly maxSeenTick = signal<number>(0);

  readonly processesList = computed(() => {
    const snap = this.snapshot();
    if (!snap) return [];
    return Object.values(snap.processes).sort((a, b) => a.pid - b.pid);
  });

  readonly inspectedProcess = computed(() => {
    const snap = this.snapshot();
    if (!snap) return null;
    const chosen = this.selectedPid();
    if (chosen !== null && snap.processes[String(chosen)]) {
      return snap.processes[String(chosen)];
    }
    if (snap.running_pid !== null && snap.processes[String(snap.running_pid)]) {
      return snap.processes[String(snap.running_pid)];
    }
    const list = this.processesList();
    return list.length > 0 ? list[0] : null;
  });

  async init(): Promise<void> {
    let wsSupported = true;
    try {
      const health = await firstValueFrom(this.http.get<HealthResponse>('/api/health'));
      if (health.websocket_supported === false) {
        wsSupported = false;
      }
    } catch {
      // Ignore health probe failure; presets/session requests below will report connectivity
    }

    try {
      const presetsRes = await firstValueFrom(
        this.http.get<{ presets: PresetDefinition[] }>('/api/presets')
      );
      this.presets.set(presetsRes.presets);
    } catch {
      this.error.set('Failed to fetch preset definitions from kernel API.');
    }

    try {
      const sess = await firstValueFrom(
        this.http.post<SnapshotEnvelope>(`/api/sessions?preset_id=${this.activePresetId()}`, {})
      );
      this.sessionId.set(sess.session_id);
      this.applyEnvelope(sess);
      this.error.set(null);

      if (wsSupported) {
        this.transportMode.set('ws');
        this.connectWebSocket(sess.session_id);
      } else {
        this.transportMode.set('http');
        this.connected.set(true);
      }
    } catch {
      this.connected.set(false);
      this.error.set('Unable to initialize simulation session. Is the FastAPI backend running?');
    }
  }

  private connectWebSocket(sid: string): void {
    this.closeWebSocket();
    let openedOnce = false;
    const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
    const wsUrl = `${protocol}//${window.location.host}/ws/${sid}`;
    const socket = new WebSocket(wsUrl);
    this.ws = socket;

    socket.onopen = () => {
      openedOnce = true;
      this.transportMode.set('ws');
      this.connected.set(true);
      this.error.set(null);
    };

    socket.onmessage = (event) => {
      try {
        const msg = JSON.parse(event.data) as SnapshotEnvelope;
        if (msg.type === 'snapshot') {
          this.applyEnvelope(msg);
        }
      } catch {
        // Ignore malformed frames
      }
    };

    socket.onerror = () => {
      if (!openedOnce) {
        // Serverless / HTTP-only host: cleanly fall back to HTTP transport
        this.transportMode.set('http');
        this.connected.set(true);
      } else {
        this.connected.set(false);
      }
    };

    socket.onclose = () => {
      this.playing.set(false);
      if (!openedOnce) {
        this.transportMode.set('http');
        this.connected.set(true);
        return;
      }
      this.connected.set(false);
      if (this.sessionId() === sid && this.transportMode() === 'ws') {
        this.reconnectTimer = setTimeout(() => this.connectWebSocket(sid), 1500);
      }
    };
  }

  private closeWebSocket(): void {
    if (this.reconnectTimer) {
      clearTimeout(this.reconnectTimer);
      this.reconnectTimer = null;
    }
    if (this.ws) {
      this.ws.onclose = null;
      this.ws.close();
      this.ws = null;
    }
  }

  private applyEnvelope(env: SnapshotEnvelope): void {
    this.snapshot.set(env.snapshot);
    this.playing.set(Boolean(env.playing));
    if (env.snapshot.tick > this.maxSeenTick()) {
      this.maxSeenTick.set(env.snapshot.tick);
    }
  }

  private sendWs(payload: Record<string, unknown>): boolean {
    if (this.transportMode() === 'ws' && this.ws && this.ws.readyState === WebSocket.OPEN) {
      this.ws.send(JSON.stringify(payload));
      return true;
    }
    return false;
  }

  play(): void {
    if (this.snapshot()?.is_finished) return;
    if (this.sendWs({ action: 'play', speed_ms: this.speedMs() })) {
      return;
    }
    if (!this.playing()) {
      this.playing.set(true);
      void this.runHttpPlayLoop();
    }
  }

  private async runHttpPlayLoop(): Promise<void> {
    const token = ++this.httpPlayToken;
    while (this.playing() && this.httpPlayToken === token) {
      const sid = this.sessionId();
      if (!sid) break;
      try {
        const res = await firstValueFrom(
          this.http.post<SnapshotEnvelope>(`/api/sessions/${sid}/step`, {})
        );
        if (!this.playing() || this.httpPlayToken !== token) break;
        const stillRunning = !res.snapshot.is_finished;
        this.applyEnvelope({ ...res, playing: stillRunning });
        if (!stillRunning) {
          this.playing.set(false);
          break;
        }
      } catch {
        this.playing.set(false);
        this.error.set('Connection error while stepping simulation.');
        break;
      }
      await new Promise((resolve) => setTimeout(resolve, Math.max(60, this.speedMs())));
    }
  }

  pause(): void {
    this.httpPlayToken++;
    this.playing.set(false);
    this.sendWs({ action: 'pause' });
  }

  togglePlay(): void {
    if (this.playing()) {
      this.pause();
    } else {
      this.play();
    }
  }

  setSpeed(ms: number): void {
    this.speedMs.set(ms);
    this.sendWs({ action: 'set_speed', speed_ms: ms });
  }

  async stepForward(): Promise<void> {
    this.pause();
    if (this.sendWs({ action: 'step' })) return;
    const sid = this.sessionId();
    if (!sid) return;
    const res = await firstValueFrom(this.http.post<SnapshotEnvelope>(`/api/sessions/${sid}/step`, {}));
    this.applyEnvelope(res);
  }

  async stepBackward(): Promise<void> {
    this.pause();
    if (this.sendWs({ action: 'step_back' })) return;
    const sid = this.sessionId();
    if (!sid) return;
    const res = await firstValueFrom(
      this.http.post<SnapshotEnvelope>(`/api/sessions/${sid}/step-back`, {})
    );
    this.applyEnvelope(res);
  }

  async seek(tick: number): Promise<void> {
    this.pause();
    if (this.sendWs({ action: 'seek', tick })) return;
    const sid = this.sessionId();
    if (!sid) return;
    const res = await firstValueFrom(
      this.http.post<SnapshotEnvelope>(`/api/sessions/${sid}/seek/${tick}`, {})
    );
    this.applyEnvelope(res);
  }

  async reset(): Promise<void> {
    this.pause();
    this.maxSeenTick.set(0);
    if (this.sendWs({ action: 'reset' })) return;
    const sid = this.sessionId();
    if (!sid) return;
    const res = await firstValueFrom(this.http.post<SnapshotEnvelope>(`/api/sessions/${sid}/reset`, {}));
    this.applyEnvelope(res);
  }

  async loadPreset(presetId: string): Promise<void> {
    this.pause();
    this.activePresetId.set(presetId);
    this.selectedPid.set(null);
    this.maxSeenTick.set(0);
    if (this.sendWs({ action: 'load_preset', preset_id: presetId })) return;
    const sid = this.sessionId();
    if (!sid) return;
    const res = await firstValueFrom(
      this.http.post<SnapshotEnvelope>(`/api/sessions/${sid}/preset/${presetId}`, {})
    );
    this.applyEnvelope(res);
  }

  async compactMemory(): Promise<void> {
    this.pause();
    if (this.sendWs({ action: 'compact' })) return;
    const sid = this.sessionId();
    if (!sid) return;
    const res = await firstValueFrom(
      this.http.post<SnapshotEnvelope>(`/api/sessions/${sid}/compact`, {})
    );
    this.applyEnvelope(res);
  }

  async addProcess(payload: ProcessCreatePayload): Promise<void> {
    const sid = this.sessionId();
    if (!sid) return;
    const res = await firstValueFrom(
      this.http.post<SnapshotEnvelope>(`/api/sessions/${sid}/processes`, payload)
    );
    this.applyEnvelope(res);
  }

  async addResource(name: string, capacity: number): Promise<void> {
    const sid = this.sessionId();
    if (!sid) return;
    const res = await firstValueFrom(
      this.http.post<SnapshotEnvelope>(`/api/sessions/${sid}/resources`, { name, capacity })
    );
    this.applyEnvelope(res);
  }

  async updateConfig(updates: Partial<SimulationConfig>): Promise<void> {
    const sid = this.sessionId();
    if (!sid) return;
    const res = await firstValueFrom(
      this.http.patch<SnapshotEnvelope>(`/api/sessions/${sid}/config`, updates)
    );
    this.applyEnvelope(res);
  }

  selectProcess(pid: number): void {
    this.selectedPid.set(pid);
  }
}
