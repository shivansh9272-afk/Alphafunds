"""The SQLite price store and the Yahoo frame parsing."""

import numpy as np
import pandas as pd

from backend.data import yahoo
from backend.data.store import PriceStore


def test_upsert_and_panel_round_trip(tmp_path):
    st = PriceStore(tmp_path / "p.db")
    idx = pd.bdate_range("2024-01-01", periods=5)
    df = pd.DataFrame({"open": 1.0, "high": 2.0, "low": 0.5, "close": [10, 11, 12, 13, 14], "adj_close": [9, 10, 11, np.nan, 13],
                       "volume": 100.0}, index=idx)
    assert st.upsert("AAA", df) == 5
    st.upsert("BBB", df.iloc[:3])
    p = st.panel(["AAA", "BBB", "ZZZ"])
    assert list(p.columns) == ["AAA", "BBB"] and p.shape == (5, 2)
    assert np.isnan(p.loc[idx[3], "AAA"]) and np.isnan(p.loc[idx[4], "BBB"])
    assert st.last_dates() == {"AAA": "2024-01-05", "BBB": "2024-01-03"}
    st.upsert("AAA", df.assign(adj_close=99.0).iloc[-1:])                      # replace the latest bar
    assert st.panel(["AAA"]).iloc[-1, 0] == 99.0
    assert st.panel(["NOPE"]).empty and isinstance(st.panel(["NOPE"]).index, pd.DatetimeIndex)


def test_yahoo_frames_are_normalised():
    idx = pd.DatetimeIndex(["2024-01-02 00:00", "2024-01-03 00:00", "2024-01-03 00:00"]).tz_localize("Asia/Kolkata")
    raw = pd.DataFrame({"Open": [1, 2, 2], "High": [1, 2, 2], "Low": [1, 2, 2], "Close": [1.0, 2.0, 2.5],
                        "Adj Close": [0.9, np.nan, 2.4], "Volume": [10, 20, 30]}, index=idx)
    d = yahoo.normalize(raw)
    assert list(d.columns) == yahoo.COLUMNS and d.index.tz is None and len(d) == 2
    assert d["adj_close"].iloc[-1] == 2.4 and d["adj_close"].iloc[0] == 0.9
    multi = pd.concat({"AAA": raw, "BBB": raw.iloc[:0]}, axis=1)
    got = yahoo.split_download(multi, ["AAA", "BBB", "CCC"])
    assert list(got) == ["AAA"]
    assert list(yahoo.split_download(raw, ["ONE"])) == ["ONE"]


def test_yahoo_source_retries_missing_symbols(monkeypatch):
    calls = []

    class FakeYF:
        def download(self, chunk, **kw):
            calls.append(list(chunk))
            idx = pd.bdate_range("2024-01-01", periods=3)
            frames = {s: pd.DataFrame({"Close": [1.0, 2.0, 3.0], "Adj Close": [1.0, 2.0, 3.0]}, index=idx)
                      for s in chunk if not (s == "LATE" and len(calls) == 1)}
            return pd.concat(frames, axis=1) if frames else pd.DataFrame()

    src = yahoo.YahooSource.__new__(yahoo.YahooSource)
    src.yf, src.chunk, src.pause = FakeYF(), 10, 0
    monkeypatch.setattr(yahoo.time, "sleep", lambda s: None)
    out = src.history(["A", "LATE", "B"], "2024-01-01")
    assert set(out) == {"A", "LATE", "B"} and calls[-1] == ["LATE"]
