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
                                    [None, None, 2., 3., 4.], [None, None, None, None, None]])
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
        # on = SOFR, else EFFR, else DGS1MO; every rate is a decimal, not percent.
        expected = next(value for value in values[:3] if value is not None) / 100
        assert result["on"][0] == pytest.approx(expected)
        assert result.columns == ["date", "on", "sofr", "effr", "dgs1mo", "dgs3mo", "dgs6mo"]
        assert result.row(0)[2:] == pytest.approx([None if value is None else value / 100 for value in values])


def test_treasury_curve_joins_series_as_decimals(monkeypatch):
    days = [date(2025, 1, 2), date(2025, 1, 3)]
    def fetch(*, api_key, series_id, start, end):
        assert (start, end) == (date(2025, 1, 2), date(2025, 1, 3))
        value = rates.TREASURY_SERIES[series_id]  # maturity in years, as a recognisable test yield in percent
        rows = days if series_id != "DGS7" else days[:1]
        return pl.DataFrame({"date": rows, series_id: [value] * len(rows)}, schema={"date": pl.Date, series_id: pl.Float64})
    monkeypatch.setattr(rates, "_fetch_fred_series", fetch)
    monkeypatch.setattr(rates.FREDClient, "api_key", staticmethod(lambda: "local-test-placeholder"))
    curve = rates.load_fred_treasury_curve.__wrapped__("2025-01-02", "2025-01-03")
    assert curve.columns == ["date", *rates.TREASURY_SERIES]
    assert curve["date"].to_list() == days
    for series_id, years in rates.TREASURY_SERIES.items():
        assert curve[series_id][0] == pytest.approx(years / 100)
    assert curve["DGS7"][1] is None   # missing observations stay null
