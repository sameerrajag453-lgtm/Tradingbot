"""Telegram alerts for trades. Uses only the standard library. Never blocks or breaks order flow."""
from __future__ import annotations

import json
import logging
import threading
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone

from config import EXCHANGES, get_secret

log = logging.getLogger(__name__)
SUCCESS = ("VERIFIED_FILLED", "VERIFIED_OPEN", "VERIFIED_CANCELED", "PARTIAL")
PROBLEM = ("FAILED", "UNVERIFIED")


class TelegramNotifier:
    def __init__(self, db=None, sender=None, blocking: bool = False):
        self.db, self.sender, self.blocking = db, sender, blocking
        self.last_error: str | None = None

    # ---- config (read on every call so Secrets/Variables changes apply) ----
    @staticmethod
    def _clean(v):
        """Strip spaces/quotes that often sneak in when pasting into Variables."""
        return v.strip().strip("\"'").strip() if v else v

    @property
    def token(self):
        t = self._clean(get_secret("TELEGRAM_BOT_TOKEN"))
        if t and t.lower().startswith("bot") and ":" in t:  # people paste "bot<token>"
            t = t[3:]
        return t

    @property
    def chat_id(self): return self._clean(get_secret("TELEGRAM_CHAT_ID"))

    @property
    def enabled(self) -> bool:
        return bool(self.sender or (self.token and self.chat_id))

    def wants(self, mode: str) -> bool:
        key = "tg_paper" if mode == "paper" else "tg_live"
        return (self.db.kv_get(key, "1") if self.db else "1") == "1"

    # ---- sending ----
    def _post(self, text: str) -> tuple[bool, str]:
        try:
            if self.sender:
                self.sender(text)
                return True, "sent"
            if self.token and self.chat_id and self.token.split(":")[0] == self.chat_id:
                msg = ("TELEGRAM_CHAT_ID is your BOT's own number (the part before ':' in the token). "
                       "Use YOUR chat id instead: send a message to the bot, open getUpdates, copy chat > id.")
                self.last_error = msg
                return False, msg
            data = urllib.parse.urlencode({"chat_id": self.chat_id, "text": text}).encode()
            req = urllib.request.Request(f"https://api.telegram.org/bot{self.token}/sendMessage", data=data)
            with urllib.request.urlopen(req, timeout=10) as r:
                ok = bool(json.loads(r.read()).get("ok"))
            return ok, "sent" if ok else "Telegram refused the message"
        except urllib.error.HTTPError as e:
            hints = {404: "Bot token is wrong or incomplete (format 123456789:ABC..., no quotes/spaces). Copy it again from @BotFather.",
                     401: "Bot token was revoked or is invalid. Create a new one with @BotFather.",
                     400: "Chat not found: open your bot in Telegram, press Start, send a message, then recheck TELEGRAM_CHAT_ID.",
                     403: "The bot is blocked or not allowed in that chat. Press Start on the bot (or add it to the group)."}
            try:
                desc = json.loads(e.read()).get("description", "")
            except Exception:
                desc = ""
            msg = f"HTTP {e.code}: " + hints.get(e.code, "Telegram refused the request") + (f" [Telegram says: {desc}]" if desc else "")
            self.last_error = msg
            return False, msg
        except Exception as e:
            msg = str(e).replace(self.token or "\0", "***")
            self.last_error = msg
            log.warning("telegram send failed: %s", msg)
            return False, msg

    def send(self, text: str, blocking: bool | None = None) -> tuple[bool, str]:
        if not self.enabled:
            return False, "Telegram not configured (TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID)"
        if blocking or (blocking is None and self.blocking):
            return self._post(text)
        threading.Thread(target=self._post, args=(text,), daemon=True).start()
        return True, "queued"

    # ---- trade alerts ----
    def notify_result(self, mode: str, res, symbol: str, leverage=None):
        if not self.enabled or not self.wants(mode):
            return
        if res.status in SUCCESS:
            head = "🚫 ORDER CANCELED" if res.status == "VERIFIED_CANCELED" else {"OPEN_LONG": "🟢 OPEN LONG", "OPEN_SHORT": "🔴 OPEN SHORT",
                    "CLOSE_LONG": "⚪ CLOSE LONG", "CLOSE_SHORT": "⚪ CLOSE SHORT"}.get(res.action, res.action)
        elif res.status in PROBLEM and mode != "paper":
            head = f"⚠️ ORDER PROBLEM ({res.action.replace('_', ' ')})"
        else:
            return
        lines = [f"{head} - {mode.upper()}", f"Exchange: {EXCHANGES.get(res.exchange, {}).get('name', res.exchange)}",
                 f"Pair: {symbol}"]
        if res.filled:
            lines.append(f"Filled: {res.filled:g} @ {res.avg_price:,.6g}" if res.avg_price else f"Filled: {res.filled:g}")
        elif res.status == "VERIFIED_OPEN":
            lines.append("Limit order is resting on the order book (not filled yet)")
        if leverage and res.action.startswith("OPEN"):
            lines.append(f"Leverage: {leverage}x")
        lines += [f"Status: {res.status}", f"Note: {res.message[:300]}",
                  datetime.now(timezone.utc).strftime("Time: %Y-%m-%d %H:%M:%S UTC")]
        self.send("\n".join(lines))
