"""Runs timed orders (e.g. 11:30:14) from a background thread. Jobs live in SQLite and are claimed atomically.
Preparation (price, balance, risk checks, leverage) happens LEAD seconds early; the order itself is submitted
at the target second. Not guaranteed to the millisecond: network latency and exchange matching add delay."""
from __future__ import annotations

import json
import logging
import threading
import time
from dataclasses import asdict

from autoclose import AutoCloseService
from order_executor import OrderRequest

log = logging.getLogger(__name__)


class Scheduler:
    LEAD = 20.0        # seconds before fire time to start preparing (first price fetch can be slow)
    MAX_LATE = 30.0    # if the app was down and we are this late, skip instead of trading on stale intent

    def __init__(self, db, get_executor, notifier=None, active_modes=None):
        self.db, self.get_executor = db, get_executor
        self.auto = AutoCloseService(db, get_executor, notifier, active_modes)
        self.heartbeat = 0.0
        self._thread: threading.Thread | None = None

    def start(self):
        if self._thread and self._thread.is_alive():
            return
        self._thread = threading.Thread(target=self._loop, name="order-scheduler", daemon=True)
        self._thread.start()

    @property
    def alive(self) -> bool:
        return bool(self._thread and self._thread.is_alive() and time.time() - self.heartbeat < 5)

    def _loop(self):
        while True:
            try:
                self._tick()
                self.auto.tick()
            except Exception:
                log.exception("scheduler tick failed")
            self.heartbeat = time.time()
            time.sleep(0.25)

    def _tick(self):
        now = time.time()
        for job in self.db.due_schedules(now + self.LEAD):
            if not self.db.claim_schedule(job["id"]):
                continue
            if job["fire_at"] < now - self.MAX_LATE:
                self.db.finish_schedule(job["id"], "MISSED", "[]")
                continue
            threading.Thread(target=self._run, args=(job,), daemon=True).start()

    def _run(self, job):
        try:
            d = json.loads(job["request"])
            kind = d.pop("kind", "order")
            ex = self.get_executor(job["mode"])
            if kind == "close":
                results = [ex.close_position(d["exchange"], d["symbol"], d["side"], d.get("order_type", "market"),
                                             d.get("price"), fire_at=job["fire_at"])]
            elif kind == "cancel":
                results = [ex.cancel_order(d["exchange"], d["symbol"], d["order_id"], fire_at=job["fire_at"])]
            else:
                results = ex.execute(OrderRequest(**d), fire_at=job["fire_at"])
            status = "DONE" if results and all(r.ok for r in results) else "DONE_WITH_ERRORS"
            self.db.finish_schedule(job["id"], status, json.dumps([asdict(r) for r in results]))
        except Exception as e:
            self.db.finish_schedule(job["id"], "FAILED", json.dumps([{"message": f"{type(e).__name__}: {e}"}]))
