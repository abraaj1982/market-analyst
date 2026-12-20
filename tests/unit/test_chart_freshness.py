"""The chart must not freeze at whatever was stored the first time it opened.

The scheduler only keeps the active profile's timeframes current. Every other
timeframe on the chart -- 1m and 5m especially, which no profile tracks -- is
refreshed on demand, and only when what is stored has actually gone stale.
"""
from __future__ import annotations

import pandas as pd
import pytest

from analyst.api import app as app_module
from analyst.api.app import _is_stale, create_app
from analyst.core.clock import now_utc
from analyst.core.enums import Timeframe
from analyst.data.providers.synthetic import SyntheticProvider
from analyst.data.repository import CandleRepository
from analyst.storage.db import init_db, use_demo_database


@pytest.fixture(autouse=True)
def _clear_cooldown():
    """The fetch cooldown is module state; a leftover entry would mask a refresh."""
    app_module._last_live_fetch.clear()
    yield
    app_module._last_live_fetch.clear()


def _one_bar(ts: pd.Timestamp) -> pd.DataFrame:
    return pd.DataFrame(
        {"open": [2400.0], "high": [2401.0], "low": [2399.0], "close": [2400.5],
         "volume": [1000.0]},
        index=pd.DatetimeIndex([ts], tz="UTC"),
    )


def _seed(symbol: str, tf: Timeframe, ts: pd.Timestamp) -> None:
    # The app under test runs offline, and offline reads the demo database.
    use_demo_database(True)
    init_db()
    CandleRepository([SyntheticProvider()]).store(symbol, tf, _one_bar(ts), "test")


# ------------------------------------------------------------------ staleness


def test_empty_history_counts_as_stale():
    empty = pd.DataFrame(columns=["open", "high", "low", "close", "volume"])
    assert _is_stale(empty, Timeframe.M1)


def test_a_bar_younger_than_its_own_timeframe_is_fresh():
    recent = _one_bar(pd.Timestamp(now_utc()) - pd.Timedelta(minutes=30))
    assert not _is_stale(recent, Timeframe.H1)
    # ...and the same bar is long stale on a one-minute chart
    assert _is_stale(recent, Timeframe.M1)


def test_staleness_is_measured_against_the_newest_bar():
    old = _one_bar(pd.Timestamp(now_utc()) - pd.Timedelta(hours=6))
    assert _is_stale(old, Timeframe.H1)
    assert _is_stale(old, Timeframe.H4)
    assert not _is_stale(old, Timeframe.D1)


# -------------------------------------------------------------------- the API


def test_a_stale_minute_chart_is_refetched_rather_than_served_as_is():
    """The regression: 1m/5m are on no schedule, so a stored bar used to be
    served unchanged forever once one existed."""
    from fastapi.testclient import TestClient

    stale_ts = pd.Timestamp(now_utc()).floor("min") - pd.Timedelta(hours=3)
    _seed("XAUUSD", Timeframe.M1, stale_ts)

    app = create_app(offline=True, schedule=False)
    with TestClient(app) as client:
        candles = client.get("/api/candles/XAUUSD?timeframe=1m&bars=400").json()["candles"]

    assert len(candles) > 1, "a stale minute chart should have been refetched"
    newest = pd.Timestamp(candles[-1]["time"], unit="s", tz="UTC")
    assert newest > stale_ts, "the refetch did not bring in anything newer"


def test_a_fresh_chart_is_served_from_store_without_hitting_a_provider():
    """The other half of the rule: refreshing on *every* poll would spend the
    free tier's rate limit on bars that have not changed."""
    from fastapi.testclient import TestClient

    fresh_ts = pd.Timestamp(now_utc()).floor("min")
    _seed("XAUUSD", Timeframe.M1, fresh_ts)

    app = create_app(offline=True, schedule=False)
    with TestClient(app) as client:
        candles = client.get("/api/candles/XAUUSD?timeframe=1m&bars=400").json()["candles"]

    assert len(candles) == 1, "a fresh chart should not have triggered a fetch"


def test_the_cooldown_stops_a_closed_market_fetching_on_every_poll():
    """Outside trading hours the newest bar never gets younger, so staleness
    alone would ask the provider again on every 60-second dashboard poll."""
    from fastapi.testclient import TestClient

    _seed("XAUUSD", Timeframe.M1, pd.Timestamp(now_utc()).floor("min") - pd.Timedelta(hours=3))

    app = create_app(offline=True, schedule=False)
    with TestClient(app) as client:
        client.get("/api/candles/XAUUSD?timeframe=1m&bars=400")
        assert ("XAUUSD", Timeframe.M1) in app_module._last_live_fetch
        stamped = app_module._last_live_fetch[("XAUUSD", Timeframe.M1)]

        client.get("/api/candles/XAUUSD?timeframe=1m&bars=400")
        assert app_module._last_live_fetch[("XAUUSD", Timeframe.M1)] == stamped, (
            "a second poll inside the cooldown re-asked the provider"
        )
