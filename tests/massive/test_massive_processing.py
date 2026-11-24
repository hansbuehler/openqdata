"""Offline market-processing contracts over independent synthetic observations."""
import runpy
from datetime import date
from pathlib import Path

import numpy as np
import polars as pl
import pytest

from openqdata.massive import MassiveClient
from openqdata.massive.processing import (
    SCHEMA_ALIGN_QUOTES_TO_TRADES,
    SCHEMA_ALIGN_TRADES_TO_QUOTES,
    align_quotes_to_trades,
    align_trades_to_quotes,
    filter_valid_quotes,
    filter_valid_trades,
)
from openqdata.massive.testing.scope import DATES, TICKERS
from openqdata.massive.trade_conds import ConditionFlag

pytestmark = pytest.mark.usefixtures("synthetic_massive")
synthetic = runpy.run_path(str(Path(__file__).resolve().parents[1] / "stored_data/synthetic_massive.py"))
# Captured before the fixture replaces the client methods: real payload conversion.
_fetch_trades, _fetch_quotes = MassiveClient.fetch_trades.__wrapped__, MassiveClient.fetch_quotes.__wrapped__
DAY = date(2024, 1, 2)


def _serve(monkeypatch, fetch, name: str, payload: list[dict]) -> pl.DataFrame:
    """Convert ``payload`` with the real client and serve it to the processing functions."""
    client = MassiveClient()
    monkeypatch.setattr(client, "get", lambda url, params=None: {"results": payload})
    raw = fetch(client, "KWR", DAY)
    monkeypatch.setattr(MassiveClient, name, lambda self, ticker, d: raw)
    return raw


@pytest.mark.parametrize("within_session,expected", [
    # 1-9: closing prints 8/19, official close 15, corrected close 38, opening print 25,
    # official open 16, cross 9, contingent 52 and QCT 53 are removed. 10 odd lot, 11 regular
    # and 12 ISO remain; 13 (08:00) and 15 (16:00:01) are outside [open, close]; 14 is at close.
    (True, [10, 11, 12, 17, 14]),
    (False, [13, 10, 11, 12, 17, 14, 15]),
])
def test_filter_valid_trades_condition_and_window_matrix(monkeypatch, within_session, expected):
    raw = _serve(monkeypatch, _fetch_trades, "fetch_trades", synthetic["trade_condition_payload"](DAY))
    assert raw["sequence_number"].to_list() == [13, *range(1, 13), 16, 17, 14, 15]
    result = filter_valid_trades("KWR", DAY, within_session)
    assert result.schema == MassiveClient.SCHEMA_TRADES
    assert result["sequence_number"].to_list() == expected
    # 16 (1@100) and 17 (3@104) share a SIP timestamp: one row with total size and VWAP, last sequence number.
    shared = result.filter(pl.col("sequence_number") == 17).row(0, named=True)
    assert (shared["price"], shared["size"]) == (103., 4.)
    assert result.filter(pl.col("sequence_number") == 10)["trade_code"].item() == int(ConditionFlag.ODD_LOT)
    assert result.filter(pl.col("sequence_number") == 12)["trade_code"].item() == int(ConditionFlag.ISO)


@pytest.mark.parametrize("within_session,expected", [
    # 2 crossed, 3 locked, 4 zero bid, 6 zero sizes and 12 crossed are removed; 5 has one zero size
    # only. 10 and 11 share 11:00:00 and the later sequence number wins after invalid 12 is removed.
    (True, [1, 5, 11, 8]),
    (False, [7, 1, 5, 11, 8, 9]),
])
def test_filter_valid_quotes_rejection_matrix(monkeypatch, within_session, expected):
    raw = _serve(monkeypatch, _fetch_quotes, "fetch_quotes", synthetic["quote_validity_payload"](DAY))
    assert raw.height == 12
    result = filter_valid_quotes("KWR", DAY, within_session)
    assert result["sequence_number"].to_list() == expected
    assert result.filter(pl.col("sequence_number") == 11).select("bid_price", "ask_price").row(0) == (100.5, 101.5)


@pytest.mark.parametrize("within_session", [False, True])
@pytest.mark.parametrize("direction", ["quotes_to_trades", "trades_to_quotes"])
def test_alignment_keeps_observations_and_enforces_match_rules(direction, within_session):
    function, schema, matched_ts = (
        (align_quotes_to_trades, SCHEMA_ALIGN_QUOTES_TO_TRADES, "quote_ts_ns")
        if direction == "quotes_to_trades" else
        (align_trades_to_quotes, SCHEMA_ALIGN_TRADES_TO_QUOTES, "trade_ts_ns")
    )
    complete = function(TICKERS[0], DATES[0], within_session=within_session, drop_unmatched=False)
    matched = function(TICKERS[0], DATES[0], within_session=within_session, drop_unmatched=True)
    assert complete.height >= matched.height > 0
    assert set(complete.columns) == set(schema)
    assert set(matched.columns) == set(schema)
    assert matched[matched_ts].null_count() == 0
    assert matched["ts_ns"].is_sorted()
    expected = complete.filter(pl.col(matched_ts).is_not_null())
    from polars.testing import assert_frame_equal
    assert_frame_equal(matched, expected)
    price = matched["price"].to_numpy()
    assert np.all(price >= matched["bid_price"].to_numpy())
    assert np.all(price <= matched["ask_price"].to_numpy())
