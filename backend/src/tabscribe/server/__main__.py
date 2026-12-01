"""Backend entry point used by the Electron app.

    python -m tabscribe.server [--port 0] [--parent-pid PID] [--token TOKEN]

Binds 127.0.0.1 (port 0 = any free port), warms up CUDA, then prints one JSON line
{"event": "ready", "port": N, ...} on stdout. Exits when the parent process dies.
"""

from __future__ import annotations

import argparse
import json
import os
import socket
import sys
import threading
import time


def _watch_parent(pid: int) -> None:
    import psutil

    while True:
        time.sleep(2)
        if not psutil.pid_exists(pid):
            os._exit(0)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=0)
    ap.add_argument("--parent-pid", type=int)
    ap.add_argument("--token")
    args = ap.parse_args()
    if args.token:
        os.environ["TABSCRIBE_TOKEN"] = args.token
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)

    import uvicorn

    from tabscribe.config import device, ensure_ffmpeg_on_path
    from tabscribe.server.app import TOKEN, create_app

    ensure_ffmpeg_on_path()
    dev = device()  # imports torch and initialises CUDA once, before we report ready
    if dev == "cuda":
        import torch

        torch.zeros(1, device="cuda")

    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind(("127.0.0.1", args.port))
    port = sock.getsockname()[1]

    if args.parent_pid:
        threading.Thread(target=_watch_parent, args=(args.parent_pid,), daemon=True).start()

    app = create_app()
    config = uvicorn.Config(app, log_level="warning", ws="websockets-sansio")
    server = uvicorn.Server(config)

    def announce() -> None:
        while not server.started:
            time.sleep(0.05)
        info = {"event": "ready", "port": port, "device": dev}
        if not args.token:
            info["token"] = TOKEN
        print(json.dumps(info), flush=True)

    threading.Thread(target=announce, daemon=True).start()
    server.run(sockets=[sock])


if __name__ == "__main__":
    main()
