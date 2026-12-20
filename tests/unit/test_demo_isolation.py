"""The offline demo must never feed the live system.

The regression: `analyze --offline` (what run-demo.bat does, and what the
README says to try first) stored synthetic candles, analyses and signals in the
same file live mode reads. Live mode falls back to stored bars whenever every
provider fails, so the next Yahoo outage produced a "live" gold analysis on
synthetic prices — and the demo's signals sat in the forward-test ledger that
`analyst stats` reports as real performance.
"""
from __future__ import annotations

import pandas as pd
from sqlalchemy import func, select

from analyst.core.config import load_settings
from analyst.core.enums import Timeframe
from analyst.data.providers.synthetic import SyntheticProvider
from analyst.data.repository import CandleRepository
from analyst.runner import build_service
from analyst.storage.db import session_scope, use_demo_database
from analyst.storage.models import Analysis, Candle


def _count(model) -> int:
    with session_scope() as session:
        return int(session.execute(select(func.count()).select_from(model)).scalar_one())


def _bars(n: int = 5) -> pd.DataFrame:
    idx = pd.date_range("2026-06-01", periods=n, freq="1h", tz="UTC")
    return pd.DataFrame(
        {"open": 100.0, "high": 101.0, "low": 99.0, "close": 100.5, "volume": 1.0}, index=idx
    )


def test_the_demo_database_is_a_sibling_file_not_the_live_one(monkeypatch, tmp_path):
    live = f"sqlite:///{tmp_path / 'analyst.db'}"
    monkeypatch.setenv("ANALYST_DATABASE_URL", live)
    settings = load_settings()

    assert settings.resolved_db_url() == live
    assert settings.resolved_db_url(demo=True) == f"sqlite:///{tmp_path / 'analyst-demo.db'}"


def test_a_server_database_never_receives_demo_data(monkeypatch):
    monkeypatch.setenv("ANALYST_DATABASE_URL", "postgresql://user@db/analyst")
    demo = load_settings().resolved_db_url(demo=True)

    assert demo.startswith("sqlite:///")
    assert demo.endswith("data/analyst-demo.db")


def test_an_offline_run_leaves_the_live_database_untouched():
    service = build_service(offline=True)
    results = service.run_once(alert=False, symbols=["XAUUSD"])
    assert results, "the demo run itself should still work"
    assert _count(Candle) > 0 and _count(Analysis) > 0

    use_demo_database(False)
    assert _count(Candle) == 0, "demo candles reached the live store"
    assert _count(Analysis) == 0, "demo analyses reached the live ledger"


def test_live_mode_clears_synthetic_bars_left_by_an_older_demo():
    """Databases created before the split already hold demo bars."""
    repo = CandleRepository([SyntheticProvider()])
    repo.store("XAUUSD", Timeframe.H1, _bars(), SyntheticProvider.name)
    repo.store("EURUSD", Timeframe.H1, _bars(), "yahoo:EURUSD=X")

    build_service(offline=False)

    assert repo.source_of("XAUUSD", Timeframe.H1) is None, "synthetic bars survived"
    assert repo.coverage("EURUSD", Timeframe.H1)[0] == 5, "real bars must be kept"
