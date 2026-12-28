from __future__ import annotations

import argparse
import os
import socket
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

# PyInstaller --windowed on Windows sets sys.stdout / sys.stderr to None;
# uvicorn/click/logging expect writable streams with isatty().
if sys.stdout is None:
    sys.stdout = open(os.devnull, "w", encoding="utf-8")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w", encoding="utf-8")

import uvicorn

# Ensure repo root is on sys.path in source mode
REPO_ROOT = Path(__file__).resolve().parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from backend.app.main import app  # noqa: E402


def find_free_port(host: str = "127.0.0.1") -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind((host, 0))
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        return int(s.getsockname()[1])


def wait_for_server(url: str, timeout_sec: float = 15.0) -> bool:
    deadline = time.time() + timeout_sec
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=1.0) as resp:
                if resp.status == 200:
                    return True
        except Exception:
            time.sleep(0.15)
    return False


def main() -> None:
    parser = argparse.ArgumentParser(description="OS Simulator Desktop & Web Launcher")
    parser.add_argument("--host", default="127.0.0.1", help="Bind host (default 127.0.0.1)")
    parser.add_argument("--port", type=int, default=0, help="Port (0 = auto-select free port)")
    parser.add_argument("--browser", action="store_true", help="Open in default browser instead of pywebview")
    parser.add_argument("--headless", action="store_true", help="Run API/UI server without opening a window")
    args = parser.parse_args()

    port = args.port or find_free_port(args.host)
    base_url = f"http://{args.host}:{port}"

    config = uvicorn.Config(
        app=app,
        host=args.host,
        port=port,
        log_level="warning",
        log_config=None,
        access_log=False,
    )
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()

    if not wait_for_server(f"{base_url}/api/health"):
        print("Failed to start OS Simulator backend server.", file=sys.stderr)
        sys.exit(1)

    if args.headless:
        print(f"OS Simulator running at {base_url}")
        try:
            while thread.is_alive():
                time.sleep(0.5)
        except KeyboardInterrupt:
            server.should_exit = True
        return

    if not args.browser:
        try:
            import webview  # type: ignore

            webview.create_window(
                title="OS Kernel Simulator",
                url=base_url,
                width=1440,
                height=920,
                min_size=(1120, 720),
            )
            webview.start()
            server.should_exit = True
            return
        except ImportError:
            print("pywebview not installed; falling back to system web browser.")

    print(f"Opening OS Simulator at {base_url}")
    webbrowser.open(base_url)
    try:
        while thread.is_alive():
            time.sleep(0.5)
    except KeyboardInterrupt:
        server.should_exit = True


if __name__ == "__main__":
    main()
