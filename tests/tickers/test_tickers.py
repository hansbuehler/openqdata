"""
Tests for ticker-level data loading utilities in openqdata.massive.tickers and
openqdata.massive.expiries over synthetic provider payloads.

Mirrors the checks done manually in:
  poly/tickers/test_adj.ipynb
  poly/tickers/test_calendar.ipynb
  poly/tickers/test_filters.ipynb
  poly/expiries/test_expiries.ipynb
  poly/poly/test_fetch.ipynb
"""

from __future__ import annotations

import math
import runpy
from datetime import date, datetime, time
from pathlib import Path
from types import SimpleNamespace

import polars as pl
import pytest

from openqdata.biz_calendar import TZ_NY

pytestmark = pytest.mark.usefixtures("synthetic_massive")
synthetic = runpy.run_path(str(Path(__file__).resolve().parents[1] / "stored_data/synthetic_massive.py"))

# ---------------------------------------------------------------------------
# classify_expiry (no API key needed)
# ---------------------------------------------------------------------------


def test_classify_expiry_is_independent_of_other_rows() -> None:
    from openqdata.massive.expiries import classify_expiry

    # Each date is classified on its own: weeklies are not monthly expiries, and the
    # month's standard expiry is recognised without the rest of the month present.
    single = {d: classify_expiry(pl.DataFrame({"date": [d]}))["has_expiry"][0]
              for d in (date(2024, 6, 7), date(2024, 6, 21), date(2024, 6, 28), date(2022, 4, 14), date(2024, 1, 19))}
    assert single == {date(2024, 6, 7): 0, date(2024, 6, 21): 2, date(2024, 6, 28): 0,
                      date(2022, 4, 14): 3, date(2024, 1, 19): 3}
    df = classify_expiry(pl.DataFrame({"date": list(single), "x": range(len(single))}))
    assert dict(zip(df["date"].to_list(), df["has_expiry"].to_list())) == single
    assert df.columns == ["date", "x", "has_expiry"]


@pytest.mark.parametrize("day,expiring,expected", [
    (date(2024, 6, 7), True, 1),    # weekly -> STANDARD
    (date(2024, 6, 21), True, 2),   # June standard expiry -> QUAD_WITCHING
    (date(2024, 1, 19), True, 3),   # MONTHLY
    (date(2022, 4, 14), True, 3),   # shifted monthly before Good Friday
    (date(2024, 6, 21), False, None),
])
def test_ticker_expiries_day_codes(monkeypatch, day, expiring, expected) -> None:
    from openqdata.massive import expiries

    rows = [{"expiration_date": day.isoformat(), "ticker": "O:SPY"}] if expiring else []
    monkeypatch.setattr(expiries.MassiveClient, "paginate", lambda self, url, params: rows)
    assert expiries.ticker_expiries_day("SPY", day) == (day, expected)


def test_classify_expiry_shifted_when_friday_is_holiday() -> None:
    from openqdata.massive.expiries import classify_expiry

    # Good Friday 2022 (Apr 15) is a market holiday — the third Friday of April falls on it.
    # When only trading days are passed (Apr 15 absent), expiry shifts to Thu Apr 14.
    df = classify_expiry(
        pl.DataFrame({"date": [date(2022, 4, 13), date(2022, 4, 14), date(2022, 4, 19)]})
    )
    codes = dict(zip(df["date"].to_list(), df["has_expiry"].to_list()))
    assert codes[date(2022, 4, 14)] == 3  # shifted monthly expiry (EXPIRY.MONTHLY)
    assert codes[date(2022, 4, 13)] == 0  # normal day (EXPIRY.NONE)


# ---------------------------------------------------------------------------
# Reference data and adjustment factors
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("ticker,reported,expected", [
    ("SPY", date(1993, 1, 29), date(1993, 1, 29)),
    ("VXX", date(2023, 8, 1), date(2019, 5, 1)),      # re-listed product: the earlier manual date applies
    ("VXX", date(2010, 1, 2), date(2010, 1, 2)),      # min(), although the docstring promises the later date
])
def test_get_listing_date_applies_manual_override(ticker, reported, expected) -> None:
    from openqdata.massive.tickers.basics import MANUAL_LISTING_DATES, get_listing_date

    assert MANUAL_LISTING_DATES["VXX"] == date(2019, 5, 1)
    client = SimpleNamespace(ticker_reference_data=lambda t: dict(active=True, list_date=reported, ticker=t))
    assert get_listing_date(ticker, client=client) == expected


def test_get_listing_date_rejects_inactive_ticker() -> None:
    from openqdata.massive.tickers.basics import get_listing_date

    client = SimpleNamespace(ticker_reference_data=lambda t: dict(active=False, list_date=date(1993, 1, 29)))
    with pytest.raises(RuntimeError, match="not currently active"):
        get_listing_date("SPY", client=client)


def test_adjustment_factors_aapl(monkeypatch) -> None:
    from openqdata.massive import MassiveClient

    client = MassiveClient()
    df = client.adjustment_factors("AAPL", date(2020, 1, 1), date(2021, 1, 1))

    assert df.columns == ["date", "adjfactor"]
    before = df.filter(pl.col("date").is_in([date(2020, 8, 27), date(2020, 8, 28)]))
    after = df.filter(pl.col("date").is_in([date(2020, 8, 31), date(2020, 9, 1)]))
    assert before["date"].to_list() == [date(2020, 8, 27), date(2020, 8, 28)]
    assert after["date"].to_list() == [date(2020, 8, 31), date(2020, 9, 1)]
    assert before["adjfactor"].to_list() == pytest.approx([0.25, 0.25])
    assert after["adjfactor"].to_list() == pytest.approx([1., 1.])


# ---------------------------------------------------------------------------
# Filtered daily history (mirrors test_filters.ipynb)
# ---------------------------------------------------------------------------

# Adjusted daily bars (open, close, volume, vwap, num_trades). Cash volume is vwap * volume.
HISTORY_BARS = {
    date(2022, 6, 3): (100., 102., 1e6, 20., 2000),
    date(2022, 6, 6): (103., 104., 1e6, 20., 2000),
    date(2022, 6, 7): (105., 106., 1e6, 20., 999),    # below MIN_NUM_TRADES
    date(2022, 6, 8): (107., 104., 1e5, 50., 2000),   # 5m USD, below MIN_CASH_VOLUME_M
    date(2022, 6, 9): (110., 109., 1e6, 20., 2000),
    date(2022, 6, 10): (108., 112., 1e6, 30., 3000),
}


def _history(monkeypatch, start: date, end: date) -> tuple[pl.DataFrame, list[tuple]]:
    from openqdata.biz_calendar import TZ_NY
    from openqdata.massive import MassiveClient
    from openqdata.massive.tickers.filtered_history import ticker_filtered_history

    calls = []
    def fetch_bars(self, ticker, range_start, range_end, adjusted, timespan):
        calls.append((ticker, range_start, range_end, adjusted, timespan))
        days = [d for d in HISTORY_BARS if range_start <= d <= range_end]
        o, c, v, vw, n = zip(*(HISTORY_BARS[d] for d in days), strict=True)
        ts = [datetime.combine(d, time(12), TZ_NY) for d in days]
        return pl.DataFrame(dict(ts_ms=ts, close=c, open=o, high=c, low=o, volume=v, vwap=vw, num_trades=n),
                            schema=MassiveClient.SCHEMA_BARS)
    monkeypatch.setattr(MassiveClient, "fetch_bars", fetch_bars)
    # The synthetic events endpoint renames FB to META on 2022-06-09.
    df = ticker_filtered_history("META", start, end, num_workers=0, override_cache_mode="off")
    return df, sorted(calls)


def test_ticker_filtered_history_follows_ticker_change_and_liquidity(monkeypatch) -> None:
    # Saturday start: bars are fetched from Friday 2022-06-03 so that the first returned day has an overnight return.
    df, calls = _history(monkeypatch, date(2022, 6, 4), date(2022, 6, 10))
    assert calls == [("FB", date(2022, 6, 3), date(2022, 6, 8), True, "day"),
                     ("META", date(2022, 6, 9), date(2022, 6, 10), True, "day")]
    assert df.columns == ["date", "ticker", "cash_vol", "n_trades", "return_open_prev_close", "return_close_open"]
    assert df.select("date", "ticker", "n_trades").rows() == [
        (date(2022, 6, 6), "FB", 2000), (date(2022, 6, 9), "META", 2000), (date(2022, 6, 10), "META", 3000)]
    # 06-07 and 06-08 are dropped before returns are taken, so 06-09 opens against the 06-06 close.
    assert df["return_open_prev_close"].to_list() == pytest.approx(
        [math.log(103 / 102), math.log(110 / 104), math.log(108 / 109)], rel=1e-5)
    assert df["return_close_open"].to_list() == pytest.approx(
        [math.log(104 / 103), math.log(109 / 110), math.log(112 / 108)], rel=1e-5)
    assert df["cash_vol"].to_list() == pytest.approx([math.log10(2e7 + 1), math.log10(2e7 + 1), math.log10(3e7 + 1)], rel=1e-6)


def test_ticker_filtered_history_first_business_day_has_overnight_return(monkeypatch) -> None:
    df, calls = _history(monkeypatch, date(2022, 6, 6), date(2022, 6, 10))
    assert calls[0][1] == date(2022, 6, 3)
    assert df["return_open_prev_close"][0] == pytest.approx(math.log(103 / 102), rel=1e-5)


# ---------------------------------------------------------------------------
# Option expiry flags (mirrors test_expiries.ipynb — short window to stay fast)
# ---------------------------------------------------------------------------


def test_ticker_expiries_short_window() -> None:
    from openqdata.biz_calendar import get_business_days
    from openqdata.massive.expiries import ticker_expiries

    # The synthetic contracts endpoint lists an expiry on every requested day.
    days = get_business_days(date(2024, 1, 2), date(2024, 1, 19))
    df = ticker_expiries("SPY", days, num_workers=4, threading=True)
    assert df.schema == {"date": pl.Date, "has_expiry": pl.Int8}
    assert dict(df.rows()) == {d: 3 if d == date(2024, 1, 19) else 1 for d in days}   # MONTHLY, else STANDARD


# ---------------------------------------------------------------------------
# Tick-level trade data (mirrors test_fetch.ipynb)
# ---------------------------------------------------------------------------

DAY = date(2024, 1, 2)


def _at(hh: int, mm: int, ss: int = 0, us: int = 0, day: date = DAY) -> int:
    return synthetic["at"](day, hh, mm, ss, us)


def test_build_unadjusted_trades_keeps_closing_prints_and_drops_out_of_session(monkeypatch) -> None:
    from openqdata.massive import MassiveClient
    from openqdata.massive.tickers.data import build_unadjusted_trades
    from openqdata.massive.trade_conds import pack_conditions

    rows = [(_at(9, 29, 59, 999_999), 100., 1., 0, 1),               # before the open
            (_at(9, 30), 100., 1., pack_conditions([25]), 2),        # opening print at the open
            (_at(12, 0), 100., 1., pack_conditions([19]), 3),
            (_at(15, 59, 59), 100., 1., pack_conditions([8]), 4),
            (_at(16, 0), 100., 1., pack_conditions([15]), 5),        # official close at the close
            (_at(16, 0, 0, 1), 100., 1., pack_conditions([38]), 6),  # one microsecond after the close
            (_at(17, 0), 100., 1., 0, 7)]
    sample = synthetic["trade_frame"](DAY, rows)
    monkeypatch.setattr(MassiveClient, "fetch_trades", lambda self, ticker, d: sample)
    df = build_unadjusted_trades.__wrapped__("SPY", DAY)
    assert df.schema == MassiveClient.SCHEMA_TRADES
    assert df["sequence_number"].to_list() == [2, 3, 4, 5]


def test_build_1s_trade_bars_conventions() -> None:
    from openqdata.massive.tickers.data import build_1s_trade_bars

    rows = [(_at(9, 30), 100., 1., 0, 1),
            (_at(10, 0, 0, 100_000), 101., 1., 0, 2),
            (_at(10, 0, 0, 200_000), 103., 2., 0, 3),
            (_at(10, 0, 0, 300_000), 100., 3., 0, 4),
            (_at(10, 0, 0, 900_000), 102., 4., 0, 5),
            (_at(10, 0, 2, 500_000), 105., 1., 0, 6),
            (_at(15, 59, 59, 500_000), 98., 1., 0, 7),
            (_at(16, 0), 99., 5., 0, 8),             # the close belongs to the last bin [15:59:59, 16:00:00]
            (_at(16, 0, 1), 97., 1., 0, 9)]          # outside the grid
    df = build_1s_trade_bars("SPY", DAY, trades=synthetic["trade_frame"](DAY, rows))
    assert df.height == 23400
    assert (df["dt_ns"][0], df["dt_ns"][-1]) == (datetime(2024, 1, 2, 9, 30, tzinfo=TZ_NY), datetime(2024, 1, 2, 15, 59, 59, tzinfo=TZ_NY))
    assert df["bin_type"].to_list()[:2] + df["bin_type"].to_list()[-2:] == [1, 0, 0, 2]
    assert df["num_trades"].sum() == 8
    columns = ["second_bin_ix", "open", "high", "low", "close", "num_trades", "vwap", "last_trade"]
    bars = {row[0]: row[1:] for row in df.select(columns).rows()}
    # 101@1, 103@2, 100@3, 102@4 in one second; vwap = 1015 / 10.
    assert bars[1800] == (101., 103., 100., 102., 4, 101.5, 102.)
    assert bars[1801] == (None, None, None, None, 0, None, 102.)     # last_trade is forward filled
    assert bars[1802] == (105., 105., 105., 105., 1, 105., 105.)
    assert bars[0] == (100., 100., 100., 100., 1, 100., 100.)
    assert bars[23399] == (98., 99., 98., 99., 2, pytest.approx(593 / 6), 99.)
    assert bars[1799][-1] == 100. and bars[23398][-1] == 105.
    vol = df.filter(pl.col("second_bin_ix") == 1800).select("log_volume", "log_cash_volume").row(0)
    assert vol == pytest.approx((math.log10(11.), math.log10(1016.)), rel=1e-6)


def test_build_1s_trade_bars_half_day() -> None:
    from openqdata.massive.tickers.data import build_1s_trade_bars

    day = date(2024, 11, 29)        # closes at 13:00
    df = build_1s_trade_bars("SPY", day, trades=synthetic["trade_frame"](day, [(_at(12, 59, 59, day=day), 100., 1., 0, 1)]))
    assert df.height == 12600
    assert df["dt_ns"][-1] == datetime(2024, 11, 29, 12, 59, 59, tzinfo=TZ_NY)
    assert df["is_half_day"].unique().to_list() == [True]
    assert df.filter(pl.col("num_trades") > 0)["second_bin_ix"].to_list() == [12599]


def test_supplied_trades_bypass_the_cache(monkeypatch) -> None:
    from openqdata.massive.tickers import data

    def cached(*args, **kwargs):
        raise AssertionError("caller-supplied trades must not read or write the default cache")
    monkeypatch.setattr(data, "_build_1s_trade_bars_cached", cached)
    sample = synthetic["trades"](date(2024, 1, 2))
    full = data.build_1s_trade_bars("SPY", date(2024, 1, 2), trades=sample)
    half = data.build_1s_trade_bars("SPY", date(2024, 1, 2), trades=sample.head(sample.height // 2))
    assert full["num_trades"].sum() == sample.height
    assert half["num_trades"].sum() == sample.height // 2
    with pytest.raises(AssertionError, match="default cache"):
        data.build_1s_trade_bars("SPY", date(2024, 1, 2))


def test_spot_wmid_ignores_invalid_quotes(monkeypatch) -> None:
    from openqdata.massive import MassiveClient
    from openqdata.massive.tickers.data import build_unadjusted_spot_wmid

    payload = synthetic["quote_validity_payload"](DAY)
    quotes = pl.DataFrame(dict(ts_ns=pl.Series([q["sip_timestamp"] for q in payload], dtype=pl.Int64).cast(pl.Datetime("ns"))
                                    .dt.replace_time_zone("UTC").dt.convert_time_zone(TZ_NY.key),
                               **{c: [float(q[c]) for q in payload] for c in ("bid_price", "bid_size", "ask_price", "ask_size")},
                               sequence_number=[q["sequence_number"] for q in payload]),
                          schema=MassiveClient.SCHEMA_QUOTES)
    monkeypatch.setattr(MassiveClient, "fetch_quotes", lambda self, ticker, d: quotes)
    monkeypatch.setattr(MassiveClient, "fetch_day_summary", lambda self, ticker, d, adjusted: dict(open=100., close=101.))
    tape = build_unadjusted_spot_wmid("SPY", DAY, trades=synthetic["trade_frame"](DAY, [(_at(12, 0), 100.5, 1., 0, 1)]))
    # Valid in-session quotes 1, 5, 10/11 and 8; crossed (2, 12), locked (3), zero-bid (4) and zero-size (6) quotes are ignored.
    assert tape.filter(~pl.col("is_trade") & (pl.col("u_ts_ns").dt.hour() == 10)).height == 2
    assert tape["spot"].min() >= 100. and tape["spot"].max() <= 101.5
    assert tape.filter(pl.col("is_trade"))["spot"].to_list() == [100.5]


def test_spot_wmid_trades_win_collisions_only_with_valid_prices(monkeypatch) -> None:
    from openqdata.massive import MassiveClient
    from openqdata.massive.tickers.data import build_unadjusted_spot_wmid

    t1, t2, t3 = _at(10, 0), _at(11, 0), _at(12, 0)
    quotes = pl.DataFrame(dict(ts_ns=pl.Series([t1, t2, t3], dtype=pl.Int64).cast(pl.Datetime("ns")).dt.replace_time_zone("UTC").dt.convert_time_zone(TZ_NY.key),
                               bid_price=[100., 100., 100.], bid_size=[10., 10., 10.], ask_price=[101., 101., 101.], ask_size=[10., 10., 10.],
                               sequence_number=[1, 2, 3]), schema=MassiveClient.SCHEMA_QUOTES)
    monkeypatch.setattr(MassiveClient, "fetch_quotes", lambda self, ticker, d: quotes)
    monkeypatch.setattr(MassiveClient, "fetch_day_summary", lambda self, ticker, d, adjusted: dict(open=100., close=101.))
    # at t1 a valid trade, at t2 a zero-price trade, at t3 a non-finite trade: only the first replaces the quote
    trades = synthetic["trade_frame"](DAY, [(t1, 100.8, 1., 0, 1), (t2, 0., 1., 0, 2), (t3, float("nan"), 1., 0, 3)])
    tape = build_unadjusted_spot_wmid("SPY", DAY, trades=trades)
    at = {ts: (spot, is_trade) for ts, spot, is_trade in tape.select(pl.col("u_ts_ns").dt.hour(), "spot", "is_trade").rows()}
    assert at[10] == (pytest.approx(100.8), True)
    assert at[11] == (pytest.approx(100.5), False) and at[12] == (pytest.approx(100.5), False)   # quote mid kept
    assert tape["spot"].is_finite().all() and (tape["spot"] > 0).all()
