"""A symbol must price the instrument its name claims, and say which one it used.

XAUUSD used to be fetched from GC=F -- COMEX gold futures -- while being labelled
and traded as spot. Futures carry a premium over spot (about +0.9% on gold three
months from delivery), so every entry, stop and target came out roughly forty
points away from what a broker would actually fill.
"""
from __future__ import annotations

import pandas as pd
import pytest

from analyst.core.config import active_instruments, fallbacks_for
from analyst.core.enums import Timeframe
from analyst.data.providers.base import PriceProvider
from analyst.data.providers.yahoo import YahooProvider
from analyst.data.repository import CandleRepository


@pytest.fixture
def instruments() -> dict:
    return {i.symbol: i for i in active_instruments()}


# ------------------------------------------------------------------ watchlist


def test_metals_price_spot_not_futures(instruments):
    """The name says spot, so the primary source must be spot."""
    assert instruments["XAUUSD"].provider_symbol == "XAUUSD=X"
    assert instruments["XAGUSD"].provider_symbol == "XAGUSD=X"


def test_futures_remain_available_as_a_fallback():
    assert "GC=F" in fallbacks_for("XAUUSD")
    assert "SI=F" in fallbacks_for("XAGUSD")


def test_no_etf_proxy_is_listed_as_a_price_fallback():
    """GLD trades near a tenth of an ounce of gold. Substituted into this
    series it would forge a collapse that never happened."""
    assert "GLD" not in fallbacks_for("XAUUSD")


# -------------------------------------------------------------- ticker travels


class _StubYahoo(YahooProvider):
    """Yahoo without the network: the first ticker fails, the fallback answers."""

    def __init__(self, working: str) -> None:
        super().__init__(fallbacks={"XAUUSD": ["GC=F"]})
        self._working = working

    def _download(self, ticker, timeframe, bars):
        if ticker != self._working:
            return pd.DataFrame()
        idx = pd.date_range(end=pd.Timestamp.utcnow().floor("h"), periods=bars,
                            freq=timeframe.pandas_rule, tz="UTC")
        return pd.DataFrame(
            {"open": 2400.0, "high": 2401.0, "low": 2399.0, "close": 2400.0, "volume": 10.0},
            index=idx,
        )


def test_the_ticker_that_answered_is_recorded_not_just_the_provider(instruments):
    provider = _StubYahoo(working="GC=F")
    repo = CandleRepository([provider])
    repo.load(instruments["XAUUSD"], Timeframe.H1, 50)

    assert provider.last_ticker == "GC=F"
    assert repo.source_of("XAUUSD", Timeframe.H1) == "yahoo:GC=F"


def test_switching_ticker_clears_the_series_instead_of_blending_it(instruments):
    """Two contracts at two price levels must never share one history."""
    gold = instruments["XAUUSD"]

    spot = CandleRepository([_StubYahoo(working="XAUUSD=X")])
    spot.load(gold, Timeframe.H1, 50)
    assert spot.source_of("XAUUSD", Timeframe.H1) == "yahoo:XAUUSD=X"
    before, _ = spot.coverage("XAUUSD", Timeframe.H1)
    assert before == 50

    # the same symbol now answered by the futures contract
    futures = CandleRepository([_StubYahoo(working="GC=F")])
    futures.load(gold, Timeframe.H1, 30)

    assert futures.source_of("XAUUSD", Timeframe.H1) == "yahoo:GC=F"
    after, _ = futures.coverage("XAUUSD", Timeframe.H1)
    assert after == 30, "spot bars were blended into a futures series"


def test_an_unchanged_ticker_still_merges_into_a_longer_history(instruments):
    """The drop is for a changed instrument only -- growing a local history from
    a short provider window is the whole point of the merge."""
    gold = instruments["XAUUSD"]
    repo = CandleRepository([_StubYahoo(working="XAUUSD=X")])

    repo.load(gold, Timeframe.D1, 40)
    first, _ = repo.coverage("XAUUSD", Timeframe.D1)
    repo.load(gold, Timeframe.D1, 60)
    second, _ = repo.coverage("XAUUSD", Timeframe.D1)

    assert first == 40
    assert second >= first, "an unchanged source should never shorten the history"


# --------------------------------------------------------------------- the API


class _FlatProvider(PriceProvider):
    name = "flat"
    native_timeframes = (Timeframe.M1, Timeframe.H1, Timeframe.D1)

    def fetch(self, instrument, timeframe, bars):
        idx = pd.date_range(end=pd.Timestamp.utcnow().floor("min"), periods=bars,
                            freq=timeframe.pandas_rule, tz="UTC")
        return pd.DataFrame(
            {"open": 100.0, "high": 101.0, "low": 99.0, "close": 100.0, "volume": 1.0},
            index=idx,
        )


def test_the_candles_endpoint_reports_its_source_and_what_was_expected():
    from fastapi.testclient import TestClient

    from analyst.api.app import create_app

    app = create_app(offline=True, schedule=False)
    with TestClient(app) as client:
        body = client.get("/api/candles/XAUUSD?timeframe=1h&bars=50").json()

    assert "candles" in body
    assert body["expected"] == "XAUUSD=X", "the chart must know which ticker it should be on"
    assert "source" in body
