"""
store.py
--------
The local price database (SQLite, Python's built-in sqlite3 - no extra
compiled packages, which matters on Windows PCs that block unsigned files).

One table of daily bars, keyed by (symbol, date). `adj_close` is the close
adjusted for splits and dividends, i.e. what an investor actually earned;
every return in the app is computed from it.
"""

from __future__ import annotations

import itertools
import sqlite3
import threading
from pathlib import Path

import pandas as pd

COLUMNS = ["open", "high", "low", "close", "adj_close", "volume"]

SCHEMA = """
CREATE TABLE IF NOT EXISTS prices (
    symbol TEXT NOT NULL, date TEXT NOT NULL,
    open REAL, high REAL, low REAL, close REAL, adj_close REAL, volume REAL,
    PRIMARY KEY (symbol, date)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
"""


class PriceStore:
    def __init__(self, path: Path):
        self.path = Path(path)
        self._lock = threading.Lock()
        with self._conn() as c:
            c.executescript(SCHEMA)

    def _conn(self) -> sqlite3.Connection:
        c = sqlite3.connect(self.path, timeout=30)
        c.execute("PRAGMA journal_mode=WAL")
        c.execute("PRAGMA synchronous=NORMAL")
        return c

    # ---------------------------------------------------------------- write
    @staticmethod
    def _rows(symbol: str, df: pd.DataFrame) -> list[tuple]:
        d = df.reindex(columns=COLUMNS).astype(float)
        vals = d.to_numpy(dtype=object).copy()
        vals[d.isna().to_numpy()] = None                  # NULL in SQLite
        return list(zip(itertools.repeat(symbol), d.index.strftime("%Y-%m-%d"), *vals.T))

    def upsert(self, symbol: str, df: pd.DataFrame) -> int:
        """Insert or replace daily bars (index = dates)."""
        return self.upsert_many({symbol: df})

    def upsert_many(self, frames: dict[str, pd.DataFrame]) -> int:
        """Several symbols in one transaction (much faster than one by one)."""
        n = 0
        with self._lock, self._conn() as c:
            for symbol, df in frames.items():
                if df is None or df.empty:
                    continue
                rows = self._rows(symbol, df)
                c.executemany("INSERT OR REPLACE INTO prices (symbol, date, open, high, low, close, adj_close, volume) "
                              "VALUES (?,?,?,?,?,?,?,?)", rows)
                n += len(rows)
        return n

    def set_meta(self, key: str, value: str) -> None:
        with self._lock, self._conn() as c:
            c.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)", (key, value))

    def get_meta(self, key: str, default: str | None = None) -> str | None:
        with self._conn() as c:
            row = c.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
        return row[0] if row else default

    # ----------------------------------------------------------------- read
    def last_dates(self) -> dict[str, str]:
        with self._conn() as c:
            return dict(c.execute("SELECT symbol, MAX(date) FROM prices GROUP BY symbol").fetchall())

    def coverage(self) -> dict:
        with self._conn() as c:
            n, rows, first, last = c.execute(
                "SELECT COUNT(DISTINCT symbol), COUNT(*), MIN(date), MAX(date) FROM prices").fetchone()
        return {"symbols": n or 0, "rows": rows or 0, "first_date": first, "last_date": last}

    def panel(self, symbols: list[str], field: str = "adj_close", start: str | None = None) -> pd.DataFrame:
        """dates x symbols frame of one field (missing values stay NaN)."""
        if field not in COLUMNS:
            raise ValueError(field)
        out = []
        with self._conn() as c:
            for i in range(0, len(symbols), 400):
                chunk = symbols[i:i + 400]
                q = (f"SELECT symbol, date, {field} FROM prices WHERE symbol IN ({','.join('?' * len(chunk))})"
                     + (" AND date >= ?" if start else ""))
                out += c.execute(q, [*chunk, start] if start else chunk).fetchall()
        if not out:
            return pd.DataFrame(columns=symbols, index=pd.DatetimeIndex([], name="date"), dtype=float)
        df = pd.DataFrame(out, columns=["symbol", "date", "v"])
        wide = df.pivot(index="date", columns="symbol", values="v")
        wide.index = pd.DatetimeIndex(wide.index)
        return wide.reindex(columns=[s for s in symbols if s in wide.columns]).sort_index().astype(float)

    def bars(self, symbol: str) -> pd.DataFrame:
        with self._conn() as c:
            rows = c.execute(f"SELECT date, {', '.join(COLUMNS)} FROM prices WHERE symbol = ? ORDER BY date",
                             (symbol,)).fetchall()
        df = pd.DataFrame(rows, columns=["date", *COLUMNS])
        df.index = pd.DatetimeIndex(df.pop("date"))
        return df
