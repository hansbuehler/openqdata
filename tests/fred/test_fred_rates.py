"""Exercise FRED response conversion without network access."""
from datetime import date
from types import SimpleNamespace

import polars as pl
import pytest

import openqdata.fred.rates as rates


@pytest.mark.parametrize("observations", [[], [
    {"date": "2025-01-02", "value": "."}, {"date": "2025-01-03", "value": "4.35"},
]])
def test_fetch_fred_series_converts_dates_values_and_missing(monkeypatch, observations):
    monkeypatch.setattr(rates.env, "require_live", lambda provider: None)
    requests_made = []
    def get(url, *, params, timeout):
        requests_made.append((url, params, timeout))
        return SimpleNamespace(raise_for_status=lambda: None, json=lambda: {"observations": observations})
    monkeypatch.setattr(rates.requests, "get", get)
    result = rates._fetch_fred_series("test-key", "SOFR", date(2025, 1, 2), date(2025, 1, 3))
    assert requests_made == [("https://api.stlouisfed.org/fred/series/observations",
                              {"series_id": "SOFR", "api_key": "test-key", "file_type": "json",
                               "observation_start": "2025-01-02", "observation_end": "2025-01-03"}, 30)]
    assert result.schema == {"date": pl.Date, "SOFR": pl.Float64}
    assert result["date"].to_list() == ([date(2025, 1, 2), date(2025, 1, 3)] if observations else [])
    assert result["SOFR"].to_list() == ([None, 4.35] if observations else [])


@pytest.mark.parametrize("error", [
    rates.requests.exceptions.HTTPError("500 Server Error for url: https://api.stlouisfed.org/fred/series/observations?api_key=secret-key&series_id=SOFR"),
    rates.requests.exceptions.ConnectionError("Max retries exceeded with url: /fred/series/observations?api_key=secret-key"),
    rates.requests.exceptions.ReadTimeout("HTTPSConnectionPool: Read timed out. (api_key=secret-key)"),
])
def test_fetch_fred_series_redacts_api_key_from_errors(monkeypatch, error):
    monkeypatch.setattr(rates.env, "require_live", lambda provider: None)
    def get(url, *, params, timeout):
        raise error
    monkeypatch.setattr(rates.requests, "get", get)
    with pytest.raises(type(error)) as err:
        rates._fetch_fred_series("secret-key", "SOFR", date(2025, 1, 2), date(2025, 1, 3))
    assert "secret-key" not in str(err.value) and "***" in str(err.value)
    assert err.value.__cause__ is None and err.value.__suppress_context__
    assert getattr(err.value, "response", None) is None


def test_fred_fetch_and_api_key_are_refused_in_test_mode(monkeypatch):
    monkeypatch.setenv("FRED_API_KEY", "set-but-unused")
    monkeypatch.setattr(rates.requests, "get", lambda *args, **kwargs: pytest.fail("network request in test mode"))
    with pytest.raises(RuntimeError, match="OQ_DATA_TEST_MODE"):
        rates.FREDClient.api_key()
    with pytest.raises(RuntimeError, match="OQ_DATA_TEST_MODE"):
        rates._fetch_fred_series("key", "SOFR", date(2025, 1, 2), date(2025, 1, 3))


def test_fred_api_key_comes_from_environment(monkeypatch):
    monkeypatch.setattr(rates.env, "require_live", lambda provider: None)
    monkeypatch.delenv("FRED_API_KEY", raising=False)
    with pytest.raises(RuntimeError, match="FRED_API_KEY"):
        rates.FREDClient.api_key()
    monkeypatch.setenv("FRED_API_KEY", "from-environment")
    assert rates.FREDClient.api_key() == "from-environment"
