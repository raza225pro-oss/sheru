"""Candle-locked UP/DOWN signals.

A signal is keyed by market + pair + timeframe + the next candle open.
The first result is stored. Later clicks in that same candle return the
same direction, including clicks a few seconds apart and after a restart.
"""

from __future__ import annotations

import hashlib
import json
import os
import threading
from datetime import datetime, timezone

TIMEFRAMES = {
    "M1": 60,
    "M5": 300,
    "M15": 900,
}

TIMEFRAME_LABELS = {
    "M1": "1 Minute",
    "M5": "5 Minutes",
    "M15": "15 Minutes",
}

DEFAULT_SALT = "zain-signals-v1"


def next_entry_unix(now: datetime, timeframe: str) -> int:
    seconds = TIMEFRAMES.get(timeframe)
    if not seconds:
        raise ValueError(f"Unknown timeframe: {timeframe}")
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    ts = int(now.timestamp())
    return ((ts // seconds) + 1) * seconds


def direction_for(pair: str, timeframe: str, entry_unix: int, salt: str) -> str:
    raw = f"{salt}|{pair}|{timeframe}|{entry_unix}".encode()
    digest = hashlib.sha256(raw).hexdigest()
    return "UP" if int(digest[:8], 16) % 2 == 0 else "DOWN"


class Store:
    def __init__(self, path: str, salt: str = DEFAULT_SALT):
        self.path = path
        self.salt = salt or DEFAULT_SALT
        self._lock = threading.Lock()
        folder = os.path.dirname(path)
        if folder:
            os.makedirs(folder, exist_ok=True)

    def _empty(self) -> dict:
        return {"admin_id": 0, "allowed": {}, "pending": {}, "signals": {}}

    def _load(self) -> dict:
        if not os.path.exists(self.path):
            return self._empty()
        try:
            with open(self.path, "r", encoding="utf-8") as handle:
                data = json.load(handle)
        except (OSError, json.JSONDecodeError):
            return self._empty()
        base = self._empty()
        if isinstance(data, dict):
            base.update({k: data.get(k, base[k]) for k in base})
        return base

    def _save(self, data: dict) -> None:
        temp = self.path + ".tmp"
        with open(temp, "w", encoding="utf-8") as handle:
            json.dump(data, handle, indent=2)
        os.replace(temp, self.path)

    def get_admin(self) -> int:
        with self._lock:
            return int(self._load().get("admin_id") or 0)

    def set_admin(self, user_id: int) -> None:
        with self._lock:
            data = self._load()
            data["admin_id"] = int(user_id)
            self._save(data)

    def allow_user(self, user_id: int, name: str = "", username: str = "") -> None:
        with self._lock:
            data = self._load()
            key = str(int(user_id))
            data["allowed"][key] = {
                "name": name or "",
                "username": (username or "").lstrip("@"),
                "added_at": datetime.now(timezone.utc).isoformat(),
            }
            data["pending"].pop(key, None)
            self._save(data)

    def remove_user(self, user_id: int) -> bool:
        with self._lock:
            data = self._load()
            key = str(int(user_id))
            existed = key in data["allowed"]
            data["allowed"].pop(key, None)
            data["pending"].pop(key, None)
            self._save(data)
            return existed

    def is_allowed_id(self, user_id: int) -> bool:
        with self._lock:
            return str(int(user_id)) in self._load()["allowed"]

    def list_allowed(self) -> dict:
        with self._lock:
            return dict(self._load()["allowed"])

    def add_pending(self, user_id: int, name: str = "", username: str = "") -> None:
        with self._lock:
            data = self._load()
            key = str(int(user_id))
            if key in data["allowed"]:
                return
            data["pending"][key] = {
                "name": name or "",
                "username": (username or "").lstrip("@"),
                "requested_at": datetime.now(timezone.utc).isoformat(),
            }
            self._save(data)

    def list_pending(self) -> dict:
        with self._lock:
            return dict(self._load()["pending"])

    def issue(self, market: str, pair: str, timeframe: str, now: datetime) -> dict:
        entry_unix = next_entry_unix(now, timeframe)
        key = f"{market}|{pair}|{timeframe}|{entry_unix}"
        with self._lock:
            data = self._load()
            existing = data["signals"].get(key)
            if existing:
                result = dict(existing)
                result["repeat"] = True
                return result

            record = {
                "market": market,
                "pair": pair,
                "timeframe": timeframe,
                "entry_unix": entry_unix,
                "direction": direction_for(pair, timeframe, entry_unix, self.salt),
                "issued_at": datetime.now(timezone.utc).isoformat(),
            }
            data["signals"][key] = record
            cutoff = int(now.timestamp()) - 86400
            data["signals"] = {
                k: v
                for k, v in data["signals"].items()
                if int(v.get("entry_unix", 0)) >= cutoff
            }
            self._save(data)
            result = dict(record)
            result["repeat"] = False
            return result
