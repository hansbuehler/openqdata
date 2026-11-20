"""FRED transformation over an intentionally retained synthetic local input."""
from datetime import date
from pathlib import Path

import polars as pl
import pytest

import openqdata.fred.rates as rates


def test_fred_fallback_scaling_and_forward_fill(monkeypatch):
    source = pl.read_csv(Path(__file__).parents[1] / "stored_data/processed/fred/rates.csv", try_parse_dates=True)
    source = source.vstack(pl.DataFrame({"date": [date(2025, 1, 5)], "SOFR": [None], "EFFR": [None],
                                         "DGS1MO": [4.6], "DGS3MO": [None], "DGS6MO": [None]}, schema=source.schema)).reverse()
    def fetch(*, api_key, series_id, start, end):
        assert start == date(2025, 1, 2) and end == date(2025, 1, 5)
        return source.select("date", series_id)
    monkeypatch.setattr(rates, "_fetch_fred_series", fetch)
    monkeypatch.setattr(rates.FREDClient, "api_key", staticmethod(lambda: "local-test-placeholder"))
    result = rates.load_fred_rates.__wrapped__("2025-01-02", "2025-01-05")
    assert result["date"].to_list() == [date(2025, 1, 2), date(2025, 1, 3), date(2025, 1, 4), date(2025, 1, 5)]
    assert result["on"].to_list() == pytest.approx([0.0433, 0.0435, 0., 0.046])
    assert result["effr"].to_list() == pytest.approx([0.0433, 0.0433, 0., 0.])
    assert result["sofr"].null_count() == 1
    assert result["sofr"].drop_nulls().to_list() == pytest.approx([.0435, 0., 0.])
    assert result["dgs1mo"].to_list() == pytest.approx([.045, .0455, 0., .046])
    assert result["dgs3mo"].to_list() == pytest.approx([.044, .044, 0., 0.])
    assert result["dgs6mo"].to_list() == pytest.approx([.043, .0435, 0., 0.])
    assert all(dtype == pl.Float32 for name, dtype in result.schema.items() if name != "date")


@pytest.mark.parametrize("values", [[0., 0., 0., 0., 0.], [None, 0., None, None, None],
                                    [1., -1., None, None, None], [-1., -2., None, None, None],
                                    [None, None, None, None, None]])
def test_fred_keeps_observations_regardless_of_rate_sign(monkeypatch, values):
    names = ["SOFR", "EFFR", "DGS1MO", "DGS3MO", "DGS6MO"]
    def fetch(*, series_id, **kwargs):
        return pl.DataFrame({"date": [date(2025, 1, 2)],
                             series_id: pl.Series([values[names.index(series_id)]], dtype=pl.Float64)})
    monkeypatch.setattr(rates, "_fetch_fred_series", fetch)
    monkeypatch.setattr(rates.FREDClient, "api_key", staticmethod(lambda: "local-test-placeholder"))
    result = rates.load_fred_rates.__wrapped__("2025-01-02", "2025-01-02")
    if all(value is None for value in values):
        assert result.is_empty()
    else:
        assert result["date"].to_list() == [date(2025, 1, 2)]
        expected = next(value for value in values[:3] if value is not None) / 100
        assert result["on"][0] == pytest.approx(expected)
