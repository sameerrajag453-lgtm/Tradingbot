"""Process-wide managers/executors (shared by the UI and the scheduler thread)."""
from __future__ import annotations

import threading

from config import Settings
from database import Database
from exchange_manager import ExchangeManager
from order_executor import OrderExecutor
from risk_manager import RiskManager
from telegram_notifier import TelegramNotifier


class Runtime:
    def __init__(self, settings: Settings, db: Database):
        self.settings, self.db = settings, db
        self._mgrs: dict[str, ExchangeManager] = {}
        self._lock = threading.Lock()
        self.notifier = TelegramNotifier(db)

    def manager(self, mode: str) -> ExchangeManager:
        with self._lock:
            if mode not in self._mgrs:
                m = ExchangeManager(self.settings, self.db, mode)
                m.connect_all()
                if mode == "paper":
                    self._warm_up(m)
                self._mgrs[mode] = m
            return self._mgrs[mode]

    def active_modes(self) -> list[str]:
        return list(self._mgrs)

    def executor(self, mode: str) -> OrderExecutor:
        return OrderExecutor(self.manager(mode), RiskManager(self.settings, self.db, mode), self.db, self.settings, self.notifier)

    @staticmethod
    def _warm_up(m: ExchangeManager):
        """Load public markets in the background so the first paper/timed order is not slow."""
        from config import EXCHANGES

        def go(ex):
            try:
                m._price_fn(ex, "BTC/USDT:USDT")
            except Exception:
                pass

        for ex in EXCHANGES:
            threading.Thread(target=go, args=(ex,), daemon=True).start()
