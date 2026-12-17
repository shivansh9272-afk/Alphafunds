"""
config.py
---------
Settings, read from environment variables (run.py sets them from the command
line):

    ALPHAFUNDS_DATA_MODE   live (Yahoo Finance, default) | synthetic (offline simulator)
    ALPHAFUNDS_DATA_DIR    where the price database and cached results live (default ./data)
    ALPHAFUNDS_HOST        bind address (default 127.0.0.1)
    ALPHAFUNDS_PORT        port (default 8100, so it can run next to Wealthly on 8000)
    ALPHAFUNDS_REFRESH_MIN minutes between price refreshes while running (default 30)
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

HISTORY_START = "2007-01-01"      # covers the 2008 crisis - the stress test every fund is asked about


@dataclass(frozen=True)
class Settings:
    data_mode: str
    data_dir: Path
    host: str
    port: int
    refresh_minutes: int

    @property
    def db_path(self) -> Path:
        return self.data_dir / "alphafunds.db"

    @property
    def synthetic(self) -> bool:
        return self.data_mode == "synthetic"


def load_settings() -> Settings:
    mode = os.environ.get("ALPHAFUNDS_DATA_MODE", "live").strip().lower()
    if mode not in ("live", "synthetic"):
        mode = "live"
    data_dir = Path(os.environ.get("ALPHAFUNDS_DATA_DIR") or ROOT / "data").expanduser().resolve()
    data_dir.mkdir(parents=True, exist_ok=True)
    return Settings(
        data_mode=mode,
        data_dir=data_dir,
        host=os.environ.get("ALPHAFUNDS_HOST", "127.0.0.1"),
        port=int(os.environ.get("ALPHAFUNDS_PORT", "8100")),
        refresh_minutes=max(5, int(os.environ.get("ALPHAFUNDS_REFRESH_MIN", "30"))),
    )
