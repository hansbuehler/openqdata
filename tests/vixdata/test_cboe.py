from __future__ import annotations

from datetime import date
from types import SimpleNamespace

import polars as pl
import pytest
import requests
from cdxcore.subdir import SubDir

from openqdata.vixdata import cboe
from openqdata.vixdata.cboe import load_cboe_vix, parse_cboe_vix_csv

HEADER = b"DATE,OPEN,HIGH,LOW,CLOSE\n"
HISTORY = HEADER + b"01/06/2025,17,18,16,16.5\n01/02/2025,17,18,16,17.5\n01/03/2025,18,20,17,19\n"


def test_parse_cboe_vix_csv_sorts_and_validates() -> None:
    values = parse_cboe_vix_csv(HISTORY)
    assert values.schema == {"date": pl.Date, "open": pl.Float64, "high": pl.Float64, "low": pl.Float64, "close": pl.Float64}
    assert values["date"].to_list() == [date(2025, 1, 2), date(2025, 1, 3), date(2025, 1, 6)]
    assert values.row(0) == (date(2025, 1, 2), 17., 18., 16., 17.5)  # whole rows move with the sort
    assert values["close"].to_list() == [17.5, 19.0, 16.5]


def test_parse_cboe_vix_csv_preserves_early_source_ohlc_anomaly() -> None:
    # High below open and close: retained as published, not rejected or repaired.
    values = parse_cboe_vix_csv(HEADER + b"02/11/1992,19.24,18.57,17.61,17.70\n")
    assert values.row(0) == (date(1992, 2, 11), 19.24, 18.57, 17.61, 17.70)


@pytest.mark.parametrize(("content", "message"), [
    (b"DATE,OPEN,HIGH,LOW\n01/02/2025,17,18,16\n", "schema"),
    (b"DATE,OPEN,HIGH,CLOSE,LOW\n01/02/2025,17,18,17.5,16\n", "schema"),
    (HEADER, "empty"),
    (HEADER + b"01/02/2025,17,18,,17.5\n", "missing"),
    (HEADER + b"01/02/2025,17,18,16,0\n", "non-positive"),
    (HEADER + b"01/02/2025,17,18,-1,17.5\n", "non-positive"),
    (HEADER + b"01/02/2025,17,18,16,17.5\n01/02/2025,17,18,16,17.6\n", "duplicate"),
])
def test_parse_cboe_vix_csv_rejects_invalid_history(content: bytes, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        parse_cboe_vix_csv(content)


@pytest.fixture
def cache(monkeypatch, tmp_path) -> SubDir:
    """A writable native cache and live access to a monkeypatched Cboe endpoint."""
    directory = SubDir(str(tmp_path), fmt=SubDir.POLARS_PARQUET)
    monkeypatch.setattr(cboe, "_raw_cache", directory)
    monkeypatch.setattr(cboe.env, "require_live", lambda provider: None)
    return directory


def test_load_cboe_vix_refreshes_caches_and_filters_inclusively(cache, monkeypatch) -> None:
    requests_made = []

    def get(url, *, headers, timeout):
        requests_made.append((url, timeout))
        return SimpleNamespace(raise_for_status=lambda: None, content=HISTORY)

    monkeypatch.setattr(cboe.requests, "get", get)
    full = load_cboe_vix()  # empty cache: fetch once
    assert requests_made == [(cboe.CBOE_VIX_HISTORY_URL, 30.)]
    assert full.equals(parse_cboe_vix_csv(HISTORY))
    metadata = cache.read("cboe/vix_eod_metadata", version=cboe._CACHE_VERSION, fmt=SubDir.JSON_PLAIN)
    assert (metadata["observations"], metadata["first_date"], metadata["last_date"]) == (3, "2025-01-02", "2025-01-06")

    monkeypatch.setattr(cboe.requests, "get", lambda *args, **kwargs: pytest.fail("cached history was not reused"))
    assert load_cboe_vix("2025-01-03", "2025-01-06")["date"].to_list() == [date(2025, 1, 3), date(2025, 1, 6)]
    assert load_cboe_vix(date(2025, 1, 3), date(2025, 1, 3))["close"].to_list() == [19.]
    assert load_cboe_vix(start="2025-01-04")["date"].to_list() == [date(2025, 1, 6)]
    assert load_cboe_vix(end="2025-01-02")["date"].to_list() == [date(2025, 1, 2)]
    with pytest.raises(ValueError, match="start must not exceed end"):
        load_cboe_vix("2025-01-06", "2025-01-03")
    with pytest.raises(ValueError, match="start must be an ISO date"):
        load_cboe_vix("01/03/2025")


def test_refresh_replaces_cache_and_http_errors_keep_it(cache, monkeypatch) -> None:
    newer = HISTORY + b"01/07/2025,16,17,15,15.5\n"
    monkeypatch.setattr(cboe.requests, "get", lambda *a, **kw: SimpleNamespace(raise_for_status=lambda: None, content=HISTORY))
    load_cboe_vix()
    monkeypatch.setattr(cboe.requests, "get", lambda *a, **kw: SimpleNamespace(raise_for_status=lambda: None, content=newer))
    assert load_cboe_vix(refresh=True)["date"].max() == date(2025, 1, 7)
    assert load_cboe_vix()["date"].max() == date(2025, 1, 7)

    def failed():
        raise requests.HTTPError("503 Server Error")

    monkeypatch.setattr(cboe.requests, "get", lambda *a, **kw: SimpleNamespace(raise_for_status=failed, content=b""))
    with pytest.raises(requests.HTTPError):
        load_cboe_vix(refresh=True)
    assert len(load_cboe_vix()) == 4


def test_refresh_is_refused_in_test_mode(monkeypatch) -> None:
    monkeypatch.setattr(cboe.requests, "get", lambda *args, **kwargs: pytest.fail("network request in test mode"))
    with pytest.raises(RuntimeError, match="OQ_DATA_TEST_MODE"):
        cboe.refresh_cboe_vix()
