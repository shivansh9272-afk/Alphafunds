"""
yahoo.py
--------
Daily price history from Yahoo Finance (through the yfinance package).

Yahoo throttles clients that ask for too much at once, so symbols are
downloaded in chunks with a pause in between, and failures are retried with
growing waits. `normalize` turns yfinance's frame into the app's columns.
"""

from __future__ import annotations

import logging
import time

import numpy as np
import pandas as pd

log = logging.getLogger(__name__)

RENAME = {"Open": "open", "High": "high", "Low": "low", "Close": "close", "Adj Close": "adj_close", "Volume": "volume"}
COLUMNS = ["open", "high", "low", "close", "adj_close", "volume"]


def normalize(df: pd.DataFrame | None) -> pd.DataFrame:
    """yfinance history -> columns open..volume, tz-naive daily index, no bad rows."""
    if df is None or df.empty:
        return pd.DataFrame(columns=COLUMNS, dtype=float)
    d = df.rename(columns=RENAME).copy()
    for col in COLUMNS:
        if col not in d.columns:
            d[col] = np.nan
    d = d[COLUMNS].apply(pd.to_numeric, errors="coerce").astype(float)
    d["adj_close"] = d["adj_close"].fillna(d["close"])
    d = d[d["close"].notna() & (d["close"] != 0)]
    idx = pd.DatetimeIndex(d.index)
    if idx.tz is not None:
        idx = idx.tz_localize(None)
    d.index = idx.normalize()
    return d[~d.index.duplicated(keep="last")].sort_index()


def split_download(raw: pd.DataFrame | None, chunk: list[str]) -> dict[str, pd.DataFrame]:
    """yf.download(group_by='ticker') result -> {symbol: normalized frame}."""
    out: dict[str, pd.DataFrame] = {}
    if raw is None or raw.empty:
        return out
    if isinstance(raw.columns, pd.MultiIndex):
        level0 = set(raw.columns.get_level_values(0))
        for sym in chunk:
            if sym in level0:
                d = normalize(raw[sym])
                if not d.empty:
                    out[sym] = d
    elif len(chunk) == 1:
        d = normalize(raw)
        if not d.empty:
            out[chunk[0]] = d
    return out


class YahooSource:
    name = "Yahoo Finance"

    def __init__(self, chunk: int = 25, pause: float = 1.5):
        import yfinance as yf          # imported here so the offline mode needs no network package

        self.yf = yf
        self.chunk = chunk
        self.pause = pause

    def history(self, symbols: list[str], start: str, progress=None) -> dict[str, pd.DataFrame]:
        out: dict[str, pd.DataFrame] = {}
        pending = list(dict.fromkeys(symbols))
        total = len(pending)
        for attempt in range(3):
            failed: list[str] = []
            size = self.chunk if attempt == 0 else max(4, self.chunk // 4)
            for i in range(0, len(pending), size):
                chunk = pending[i:i + size]
                got = self._download(chunk, start)
                out.update(got)
                failed += [s for s in chunk if s not in got]
                if progress:
                    progress(min(len(out), total), total)
                time.sleep(self.pause)
            if not failed:
                break
            log.info("Retrying %d symbols without data (pass %d): %s", len(failed), attempt + 1, failed[:8])
            time.sleep(4 * (attempt + 1))
            pending = failed
        return out

    def _download(self, chunk: list[str], start: str) -> dict[str, pd.DataFrame]:
        for attempt in range(3):
            try:
                raw = self.yf.download(chunk, start=start, interval="1d", auto_adjust=False, actions=False,
                                       group_by="ticker", threads=True, progress=False, timeout=30,
                                       multi_level_index=True)
                return split_download(raw, chunk)
            except Exception as exc:              # network error / rate limit
                wait = 8 * (2 ** attempt)
                log.warning("Yahoo download failed for %s... (%s) - retrying in %ss", chunk[:3], exc, wait)
                time.sleep(wait)
        return {}
