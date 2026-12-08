"""Standalone background worker: runs timed orders and Scheduled Auto-Close without any browser/Streamlit session."""
from __future__ import annotations

import logging
import signal
import threading

from config import Settings
from database import Database
from runtime import Runtime
from scheduler import Scheduler

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


def main():
    settings = Settings.load()
    db = Database(settings.db_path)
    rt = Runtime(settings, db)
    sched = Scheduler(db, rt.executor, notifier=rt.notifier, active_modes=rt.active_modes)
    sched.start()
    logging.info("worker started (db=%s)", settings.db_path)
    stop = threading.Event()
    for s in (signal.SIGTERM, signal.SIGINT):
        signal.signal(s, lambda *_: stop.set())
    stop.wait()


if __name__ == "__main__":
    main()
