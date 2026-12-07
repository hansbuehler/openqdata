from __future__ import annotations

from datetime import date

import polars as pl
from cdxcore.verbose import Context

from openqdata.biz_calendar import DateRange
from openqdata.massive import MassiveClient
from openqdata.tickers.ticker_calendar import (
    EXPIRY,
    SCHEMA_TICKER_CALENDAR,
    build_ticker_calendar,
    get_standard_expiries,
)
from openqdata.yahoo import YFClient


def _expiry_codes_by_date(date_range: DateRange) -> dict[date, int]:
    expiries = get_standard_expiries(date_range)
    return dict(zip(expiries["date"].to_list(), expiries["expiry_code"].to_list(), strict=True))


def test_get_standard_expiries_marks_quarter_end_month_end_as_quarterly() -> None:
    codes_by_date = _expiry_codes_by_date(DateRange(date(2024, 3, 1), date(2024, 3, 28)))

    assert codes_by_date[date(2024, 3, 15)] == int(EXPIRY.QUAD_WITCHING)
    assert codes_by_date[date(2024, 3, 28)] == int(EXPIRY.QUARTERLY)


def test_get_standard_expiries_keeps_non_quarter_month_end_as_eom() -> None:
    codes_by_date = _expiry_codes_by_date(DateRange(date(2024, 1, 2), date(2024, 1, 31)))

    assert codes_by_date[date(2024, 1, 19)] == int(EXPIRY.MONTHLY)
    assert codes_by_date[date(2024, 1, 31)] == int(EXPIRY.EOM)


def test_build_ticker_calendar_clips_provider_rows_and_fills_expiry_none(monkeypatch) -> None:
    # Regression: corporate actions outside the range leaked into the calendar, and dates
    # contributed only by dividends/splits/earnings had a null expiry_code.
    def frame(column: str, days: list[date], flag: str) -> pl.DataFrame:
        return pl.DataFrame({column: pl.Series(days, dtype=pl.Date), flag: [True] * len(days)})

    monkeypatch.setattr(MassiveClient, "get_dividends", lambda *a, **k: frame(
        "ex_dividend_date", [date(2023, 12, 15), date(2024, 1, 10), date(2024, 2, 5)], "cash_amount"))
    monkeypatch.setattr(MassiveClient, "get_splits", lambda *a, **k: frame(
        "execution_date", [date(2024, 1, 19), date(2024, 2, 16)], "split_from"))
    monkeypatch.setattr(MassiveClient, "has_ticker_changes", lambda *a, **k: frame(
        "date", [date(2023, 12, 29)], "has_ticker_change"))
    monkeypatch.setattr(YFClient, "has_earnings", lambda *a, **k: frame(
        "date", [date(2024, 1, 25), date(2024, 2, 1)], "is_earnings"))
    calendar = build_ticker_calendar.__wrapped__("FIXTURE", DateRange(date(2024, 1, 2), date(2024, 1, 31)),
                                                 verbose=Context.quiet)
    assert calendar.schema == SCHEMA_TICKER_CALENDAR
    columns = ["date", "expiry_code", "is_ex_div", "is_split", "has_ticker_change", "is_earnings", "is_half_day"]
    assert calendar.select(columns).rows() == [
        (date(2024, 1, 10), int(EXPIRY.NONE), True, False, False, False, False),
        (date(2024, 1, 19), int(EXPIRY.MONTHLY), False, True, False, False, False),
        (date(2024, 1, 25), int(EXPIRY.NONE), False, False, False, True, False),
        (date(2024, 1, 31), int(EXPIRY.EOM), False, False, False, False, False),
    ]
