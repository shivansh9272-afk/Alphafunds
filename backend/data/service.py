"""
service.py
----------
MarketData: keeps the local price database up to date and serves price
panels (dates x symbols) to the desks.

* On start-up it downloads whatever is missing (the first live start fetches
  ~19 years of daily prices for ~160 symbols - a few minutes), then refreshes
  recent days every `refresh_minutes` so today's moves come in.
* Every successful update bumps a data `version`; results computed from the
  data are cached per version, so pages are fast and never stale.
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from datetime import datetime, timedelta

import pandas as pd

from .. import universe as U
from ..config import HISTORY_START, Settings
from .store import PriceStore

log = logging.getLogger(__name__)


class MarketData:
    def __init__(self, settings: Settings, source=None):
        self.settings = settings
        self.store = PriceStore(settings.db_path)
        if source is None:
            if settings.synthetic:
                from .simulator import Simulator
                source = Simulator()
            else:
                from .yahoo import YahooSource
                source = YahooSource()
        self.source = source
        self.version = int(self.store.get_meta("version", "0") or 0)
        self.state = {"running": False, "done": 0, "total": 0, "message": "", "error": None,
                      "last_update": self.store.get_meta("last_update")}
        self._cache: dict = {}
        self._cache_version = self.version
        self._locks: dict = {}
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._listeners: list[Callable[[], None]] = []

    # ------------------------------------------------------------- updates
    def update(self, symbols: list[str] | None = None, full: bool = False) -> dict:
        """Download new daily bars. Each symbol restarts a few days before its
        last stored date (Yahoo revises the latest bar during the day)."""
        if not self._lock.acquire(blocking=False):
            return {"skipped": "an update is already running"}
        try:
            symbols = symbols or U.symbols()
            last = {} if full else self.store.last_dates()
            groups: dict[str, list[str]] = {}
            for s in symbols:
                start = HISTORY_START if s not in last else (pd.Timestamp(last[s]) - timedelta(days=7)).strftime("%Y-%m-%d")
                groups.setdefault(start, []).append(s)
            total = len(symbols)
            self.state.update(running=True, done=0, total=total, error=None,
                              message="Downloading price history" if len(last) < len(symbols) // 2 else "Refreshing prices")
            done_before = 0
            rows = got = 0
            for start, syms in sorted(groups.items()):
                def prog(d, t, base=done_before):
                    self.state["done"] = base + d
                frames = self.source.history(syms, start, progress=prog)
                rows += self.store.upsert_many(frames)
                got += len(frames)
                done_before += len(syms)
                self.state["done"] = done_before
            have = self.store.last_dates()
            missing = [s for s in symbols if s not in have]
            if rows:
                self.version += 1
                self.store.set_meta("version", str(self.version))
            now = datetime.now().isoformat(timespec="seconds")
            self.store.set_meta("last_update", now)
            self.state.update(last_update=now, message="", missing=missing)
            if got == 0 and symbols:
                self.state["error"] = (f"No prices came back from {self.source.name}. Check the internet connection "
                                       "(or a firewall blocking finance.yahoo.com); the app retries automatically.")
            log.info("Price update: %d symbols, %d rows, %d missing", got, rows, len(missing))
            for fn in list(self._listeners):
                try:
                    fn()
                except Exception:                  # a listener must never break the updater
                    log.exception("update listener failed")
            return {"symbols": got, "rows": rows, "missing": missing, "version": self.version}
        except Exception as exc:
            log.exception("Price update failed")
            self.state["error"] = f"Price update failed: {exc}"
            return {"error": str(exc)}
        finally:
            self.state["running"] = False
            self._lock.release()

    def on_update(self, fn: Callable[[], None]) -> None:
        self._listeners.append(fn)

    def start(self) -> None:
        """Background thread: update now, then every refresh_minutes."""
        def loop():
            self.update()
            while not self._stop.wait(self.settings.refresh_minutes * 60):
                if not self.settings.synthetic:
                    self.update()
        threading.Thread(target=loop, name="prices", daemon=True).start()

    def stop(self) -> None:
        self._stop.set()

    # --------------------------------------------------------------- reads
    def status(self) -> dict:
        cov = self.store.coverage()
        return {**self.state, **cov, "version": self.version, "source": self.source.name,
                "mode": self.settings.data_mode, "expected_symbols": len(U.symbols()),
                "ready": cov["symbols"] >= len(U.symbols()) * 0.8}

    def cached(self, key, fn: Callable[[], object]):
        """Result of fn() for this data version (computed once, even when
        several requests ask at the same time)."""
        with self._lock_for("__cache__"):
            if self._cache_version != self.version:
                self._cache.clear()
                self._cache_version = self.version
            if key in self._cache:
                return self._cache[key]
        with self._lock_for(key):
            if key in self._cache and self._cache_version == self.version:
                return self._cache[key]
            value = fn()
            self._cache[key] = value
            return value

    def _lock_for(self, key) -> threading.Lock:
        with self._lock_dict_guard():
            return self._locks.setdefault(key, threading.Lock())

    _guard = threading.Lock()

    def _lock_dict_guard(self):
        return MarketData._guard

    def prices(self, symbols: list[str], field: str = "adj_close") -> pd.DataFrame:
        return self.cached(("panel", tuple(symbols), field), lambda: self.store.panel(list(symbols), field))

    def wait_ready(self, timeout: float = 600) -> bool:
        t0 = time.time()
        while time.time() - t0 < timeout:
            if self.status()["ready"] and not self.state["running"]:
                return True
            time.sleep(0.5)
        return False
