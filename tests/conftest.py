"""Shared fixtures. Every test runs offline against the simulated market (no
internet needed); the price database is built once per test session."""

from __future__ import annotations

import os

import pandas as pd
import pytest


@pytest.fixture(scope="session")
def app(tmp_path_factory):
    os.environ["ALPHAFUNDS_DATA_MODE"] = "synthetic"
    os.environ["ALPHAFUNDS_DATA_DIR"] = str(tmp_path_factory.mktemp("alphafunds"))
    from backend.main import create_app

    app = create_app(start_background=False)
    app.state.md.update()
    return app


@pytest.fixture(scope="session")
def engine(app):
    return app.state.engine


@pytest.fixture(scope="session")
def px(engine) -> pd.DataFrame:
    return engine.px()


@pytest.fixture(scope="session")
def client(app):
    from fastapi.testclient import TestClient

    return TestClient(app)
