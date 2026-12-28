# Standalone & Web-Ready Operating System (OS) Simulator

An interactive, unified tick-based Operating System kernel simulator built with **Python (FastAPI)** and **Angular (TypeScript + Tailwind CSS)**, packaged as a standalone desktop application via **pywebview** and **PyInstaller** while remaining session-isolated for multi-user web deployment.

---

## Architecture & Implemented OS Concepts

Every subsystem operates inside a single discrete-event kernel clock (`tick = 0, 1, 2, ...`):

1. **Process Lifecycle & PCB (`NEW`, `READY`, `RUNNING`, `WAITING`, `TERMINATED`)**
   - Tracks PID, arrival/burst/remaining times, base & dynamic priorities, virtual page sequences, page tables, I/O bursts, mutex/semaphore operations, and turnaround/waiting/response metrics.
2. **CPU Scheduling (`backend/app/scheduler.py`)**
   - **Preemptive Priority Scheduling** (default; lower number = higher urgency, Arrival Time / PID tie-break) with immediate preemption and configurable context-switch overhead ticks.
   - **Starvation Prevention (Aging)** with configurable interval and boost step.
   - Secondary modes: **Round Robin**, **SRTF**, and **FCFS**.
3. **Memory Management & Virtual Memory (`backend/app/memory.py`)**
   - **Admission Control** before transitioning `NEW -> READY`.
   - **Paging & MMU**: Configurable physical RAM frames (`4–32`), per-process Page Tables (`frame_number`, `valid_bit`, `referenced_bit`, `dirty_bit`), configurable page fault latency, and **`FIFO`**, **`LRU`**, and **`Clock (Second-Chance)`** replacement algorithms.
   - **Contiguous Allocation Mode**: **`First-Fit`**, **`Best-Fit`**, and **`Worst-Fit`** with live external fragmentation metrics and one-click **Memory Compaction**.
4. **I/O Bursts & Synchronization (`backend/app/kernel.py`)**
   - Scheduled I/O bursts (`RUNNING -> WAITING -> READY`).
   - Named Mutexes & Counting Semaphores with wait queues and **Wait-For Graph Deadlock Detection**.
5. **Time-Travel Snapshots**
   - Immutable tick snapshots allow **Play, Pause, Step Forward, Step Backward, Seek, and Reset**.

---

## Built-In Scenarios (`backend/app/presets.py`)

- **Preemption & I/O Pipeline** (`preemption`)
- **Starvation & Aging** (`starvation`)
- **Virtual Memory Thrashing** (`thrashing`)
- **Circular Mutex Deadlock** (`deadlock`)
- **Priority Inversion** (`priority_inversion`)
- **Contiguous Memory & Fragmentation** (`fragmentation`)

---

## Running Locally (Development Mode)

### 1. Backend (FastAPI + Uvicorn)
```bash
pip install -r backend/requirements.txt
uvicorn backend.app.main:app --reload --port 8000
```

### 2. Frontend (Angular + Tailwind CSS)
```bash
cd frontend
npm install
npm start
```
Open `http://localhost:4200` (API and WebSocket traffic proxies to `http://127.0.0.1:8000`).

### 3. Desktop Window Mode (Source)
```bash
cd frontend && npm run build && cd ..
python launcher.py
```
Pass `--browser` to open in your default browser or `--headless --port 8000` to serve as a web app.

---

## Standalone Executable Build

Build the Angular production bundle and package into a single native executable using PyInstaller:

```bash
python build_standalone.py
```
The output executable is created at `dist/OSSimulator.exe` (Windows) or `dist/OSSimulator` (Linux/macOS).

---

## Running Backend Tests

```bash
python -m pytest backend/tests/test_kernel.py -v
```
