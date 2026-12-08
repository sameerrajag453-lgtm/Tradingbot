"""Railway entrypoint: runs the background worker AND the Streamlit dashboard, restarting the worker if it dies.

Why: Streamlit only executes app.py when someone opens the page. Without a worker process, a Scheduled Auto-Close due
after a restart/redeploy would not run until somebody visits the dashboard. Rollback: set the Procfile back to
`web: streamlit run app.py --server.port $PORT --server.address 0.0.0.0 --server.headless true`.
"""
from __future__ import annotations

import os
import shlex
import signal
import subprocess
import sys
import time


def main() -> int:
    env = dict(os.environ, EXTERNAL_WORKER="1")  # tells app.py not to start its own scheduler thread
    port = os.environ.get("PORT", "8501")
    web_cmd = shlex.split(os.environ.get("STREAMLIT_CMD", "")) or [
        sys.executable, "-m", "streamlit", "run", "app.py", "--server.port", port, "--server.address", "0.0.0.0", "--server.headless", "true"]
    worker_cmd = shlex.split(os.environ.get("WORKER_CMD", "")) or [sys.executable, "worker.py"]
    web = subprocess.Popen(web_cmd, env=env)
    worker = subprocess.Popen(worker_cmd, env=env)
    stopping = {"v": False}

    def stop(*_):
        stopping["v"] = True
        for p in (web, worker):
            if p.poll() is None:
                p.terminate()

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    while True:
        if web.poll() is not None:  # dashboard exited -> stop everything so Railway restarts the service
            stop()
            worker.wait(timeout=10) if worker.poll() is None else None
            return web.returncode or 0
        if worker.poll() is not None and not stopping["v"]:
            print("worker exited, restarting in 3s", flush=True)
            time.sleep(3)
            worker = subprocess.Popen(worker_cmd, env=env)
        time.sleep(1)


if __name__ == "__main__":
    sys.exit(main())
