"""Yahoo transformations use local synthetic data; downloads are replaced."""
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

import openqdata.yahoo.client as yahoo


@pytest.fixture
def local_prices(monkeypatch):
    source = pd.read_csv(Path(__file__).parents[1] / "stored_data/processed/yahoo/prices.csv", parse_dates=["date"]).set_index("date")
    downloaded = source.copy()
    downloaded.columns = pd.MultiIndex.from_product([source.columns, ["TEST"]])
    monkeypatch.setattr(yahoo.yf, "download", lambda *a, **kw: downloaded.copy())
    client = yahoo.YFClient()
    monkeypatch.setattr(client, "validate_status", lambda: None)
    return client, source, downloaded


def test_local_yahoo_price_schema(local_prices):
    client, expected, _ = local_prices
    result = yahoo.YFClient.prices.__wrapped__(client, "TEST", date(2025, 1, 2), date(2025, 1, 4))
    np.testing.assert_array_equal(result["Close"], expected["Close"])
    assert set(result.columns) == client.PRICE_FIELDS
    assert all(dtype == np.dtype("float64") for dtype in result.dtypes)


def test_invalid_yahoo_price_raises_data_error_with_context(local_prices, monkeypatch):
    client, _, downloaded = local_prices
    downloaded.loc[:, ("Close", "TEST")] = 0
    monkeypatch.setattr(yahoo.yf, "download", lambda *a, **kw: downloaded)
    with pytest.raises(yahoo.DataError, match="Closing prices") as error:
        yahoo.YFClient.prices.__wrapped__(client, "TEST", date(2025, 1, 2), date(2025, 1, 4))
    assert error.value.context["ticker"] == "TEST"


def test_missing_yahoo_field_with_extra_column_is_rejected(local_prices, monkeypatch):
    client, _, downloaded = local_prices
    downloaded = downloaded.drop(columns="Close", level=0)
    downloaded[("Extra", "TEST")] = 1
    monkeypatch.setattr(yahoo.yf, "download", lambda *a, **kw: downloaded)
    with pytest.raises(AttributeError, match="missing column headers"):
        yahoo.YFClient.prices.__wrapped__(client, "TEST", date(2025, 1, 2), date(2025, 1, 4))


def test_yahoo_end_date_is_inclusive(local_prices, monkeypatch):
    client, _, downloaded = local_prices
    calls = []
    def download(ticker, *, start, end, **kwargs):
        calls.append((start, end))
        return downloaded.copy()
    monkeypatch.setattr(yahoo.yf, "download", download)
    yahoo.YFClient.prices.__wrapped__(client, "TEST", date(2025, 1, 2), date(2025, 1, 3))
    assert calls == [(date(2025, 1, 2), date(2025, 1, 4))]  # yfinance's 'end' is exclusive


@pytest.mark.parametrize("last_page", ["short", "null", "empty", "covered"])
def test_earnings_pages_cover_history(monkeypatch, last_page):
    calls = []
    recent = pd.date_range("2020-01-01", periods=100, freq="D")[::-1]
    older = pd.date_range("2019-01-01", periods=100, freq="D")[::-1]
    if last_page == "short":
        older = older[:2]
    elif last_page == "null":
        older = older[:99].append(pd.DatetimeIndex([pd.NaT]))
    elif last_page == "empty":
        older = pd.DatetimeIndex([])
    start = date(2019, 1, 1) if last_page == "covered" else date(2018, 1, 1)

    class Ticker:
        fast_info = {"quoteType": "EQUITY"}

        def get_earnings_dates(self, *, limit, offset):
            # Mirror yfinance's per-instance cache, which ignores offset.
            if not hasattr(self, "cached"):
                calls.append((limit, offset))
                index = recent if offset == 0 else older
                self.cached = pd.DataFrame({"Reported EPS": [np.nan] * len(index)}, index=index)
            return self.cached

    monkeypatch.setattr(yahoo.yf, "Ticker", lambda ticker: Ticker())
    client = yahoo.YFClient()
    monkeypatch.setattr(client, "validate_status", lambda: None)
    result = yahoo.YFClient.has_earnings.__wrapped__(client, "TEST", start, date(2020, 1, 1))
    expected = sorted({value.date() for value in recent.append(older)
                       if pd.notna(value) and start <= value.date() <= date(2020, 1, 1)})
    assert result["date"].to_list() == expected
    assert result["is_earnings"].to_list() == [True] * len(expected)
    assert calls == [(100, 0), (100, 100)]


def test_earnings_stops_when_first_full_page_covers_start(monkeypatch):
    calls = []
    class Ticker:
        fast_info = {"quoteType": "EQUITY"}
        def get_earnings_dates(self, *, limit, offset):
            calls.append((limit, offset))
            return pd.DataFrame({"Reported EPS": [np.nan] * 100}, index=pd.date_range("2020-01-01", periods=100, freq="D"))
    monkeypatch.setattr(yahoo.yf, "Ticker", lambda ticker: Ticker())
    client = yahoo.YFClient()
    monkeypatch.setattr(client, "validate_status", lambda: None)
    result = yahoo.YFClient.has_earnings.__wrapped__(client, "TEST", date(2020, 2, 1), date(2020, 2, 2))
    assert result["date"].to_list() == [date(2020, 2, 1), date(2020, 2, 2)]
    assert calls == [(100, 0)]


def test_yahoo_index_becomes_naive_trading_dates(local_prices, monkeypatch):
    client, _, downloaded = local_prices
    # yfinance may index by New York midnight; the result is indexed by naive calendar dates.
    downloaded.index = pd.DatetimeIndex(downloaded.index).tz_localize("America/New_York")
    monkeypatch.setattr(yahoo.yf, "download", lambda *a, **kw: downloaded)
    result = yahoo.YFClient.prices.__wrapped__(client, "TEST", date(2025, 1, 2), date(2025, 1, 4))
    assert result.index.tz is None
    assert list(result.index) == [pd.Timestamp("2025-01-02"), pd.Timestamp("2025-01-03")]


@pytest.mark.parametrize("field,value,message", [
    ("Open", 0., "Open prices"),
    ("Low", 102.5, "High and Low are out of order"),   # first row: High 102 < Low 102.5
    ("Low", 0., "Low prices"),
])
def test_invalid_yahoo_bar_raises_data_error(local_prices, monkeypatch, field, value, message):
    client, _, downloaded = local_prices
    downloaded = downloaded.astype({(field, "TEST"): float})     # the fixture has integer prices
    downloaded.loc[downloaded.index[0], (field, "TEST")] = value
    monkeypatch.setattr(yahoo.yf, "download", lambda *a, **kw: downloaded)
    with pytest.raises(yahoo.DataError, match=message):
        yahoo.YFClient.prices.__wrapped__(client, "TEST", date(2025, 1, 2), date(2025, 1, 4))


def _flaky_download(downloaded, failures: int, calls: list):
    def download(*args, **kwargs):
        calls.append(kwargs["start"])
        if len(calls) <= failures:
            raise TimeoutError("synthetic timeout")
        return downloaded.copy()
    return download


def test_yahoo_timeout_retries_with_doubling_sleep(local_prices, monkeypatch):
    client, expected, downloaded = local_prices
    calls, sleeps = [], []
    monkeypatch.setattr(yahoo.yf, "download", _flaky_download(downloaded, 2, calls))
    monkeypatch.setattr(yahoo.time, "sleep", sleeps.append)
    config = yahoo.YFConnectionConfig(max_retries=2, timeout=.5)
    result = yahoo.YFClient.prices.__wrapped__(client, "TEST", date(2025, 1, 2), date(2025, 1, 4), yfconnection_config=config)
    np.testing.assert_array_equal(result["Close"], expected["Close"])
    assert len(calls) == 3
    assert sleeps == [.5, 1.]


def test_yahoo_timeout_gives_up_after_max_retries(local_prices, monkeypatch):
    client, _, downloaded = local_prices
    calls = []
    monkeypatch.setattr(yahoo.yf, "download", _flaky_download(downloaded, 10, calls))
    monkeypatch.setattr(yahoo.time, "sleep", lambda s: None)
    config = yahoo.YFConnectionConfig(max_retries=2, timeout=.5)
    with pytest.raises(TimeoutError, match="Retry later"):
        yahoo.YFClient.prices.__wrapped__(client, "TEST", date(2025, 1, 2), date(2025, 1, 4), yfconnection_config=config)
    assert len(calls) == 3


def test_yahoo_rate_limit_is_not_retried(local_prices, monkeypatch):
    client, _, _ = local_prices
    def download(*args, **kwargs):
        raise yahoo.yf.exceptions.YFRateLimitError()
    monkeypatch.setattr(yahoo.yf, "download", download)
    monkeypatch.setattr(yahoo.time, "sleep", lambda s: pytest.fail("rate limits must not be retried"))
    with pytest.raises(TimeoutError, match="Retry later"):
        yahoo.YFClient.prices.__wrapped__(client, "TEST", date(2025, 1, 2), date(2025, 1, 4))


@pytest.mark.parametrize("fast_info_fails", [False, True])
def test_no_earnings_for_etf(monkeypatch, fast_info_fails):
    class Ticker:
        info = {"quoteType": "etf"}

        @property
        def fast_info(self):
            if fast_info_fails:
                raise KeyError("quoteType")   # falls back to .info
            return {"quoteType": "ETF"}

        def get_earnings_dates(self, *, limit, offset):
            raise AssertionError("ETFs have no earnings to page")

    monkeypatch.setattr(yahoo.yf, "Ticker", lambda ticker: Ticker())
    client = yahoo.YFClient()
    monkeypatch.setattr(client, "validate_status", lambda: None)
    result = yahoo.YFClient.has_earnings.__wrapped__(client, "SPY", date(2020, 1, 1), date(2020, 12, 31))
    assert result.is_empty() and result.schema == yahoo.YFClient.SCHEMA_HAS_EARNINGS
