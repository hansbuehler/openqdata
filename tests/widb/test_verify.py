"""The check of a local copy of the WIDB benchmark data against the published reference counts."""

import datetime as dt

import pandas as pd
import pytest

from openqdata.widb.verify import COLUMNS, compare, read_reference


def _frame(rows: dict) -> pd.DataFrame:
    frame = pd.DataFrame.from_dict(rows, orient="index", columns=COLUMNS)
    frame.index.name = "date"
    return frame


D1, D2, D3 = dt.date(2025, 1, 2), dt.date(2025, 1, 3), dt.date(2025, 1, 6)
REFERENCE = _frame({D1: (100, 10, 2), D2: (200, 12, 4), D3: (0, 0, 0)})


def test_identical_copy_passes():
    result = compare(REFERENCE.copy(), REFERENCE)
    assert (result["found"], result["missing"], result["count_mismatch"], result["within_mismatch"]) == (3, [], [], [])
    assert result["max_within_difference"] == 0.


def test_missing_days_and_count_differences_are_reported():
    local = _frame({D1: (101, 10, 2), D3: (0, 0, 0)})
    result = compare(local, REFERENCE)
    assert result["missing"] == [D2] and result["count_mismatch"] == [D1]


def test_share_within_bid_ask_uses_the_tolerance():
    local = _frame({D1: (100, 10, 3), D2: (200, 12, 4), D3: (0, 0, 0)})          # 98% within against 97%
    assert compare(local, REFERENCE, tolerance=1.)["within_mismatch"] == []
    assert compare(local, REFERENCE, tolerance=.5)["within_mismatch"] == [D1]
    assert compare(local, REFERENCE)["max_within_difference"] == pytest.approx(1.)


@pytest.mark.parametrize("ticker,days", [("SPX", 5193), ("RUT", 5194), ("NDX", 5195)])
@pytest.mark.parametrize("population", ["all", "flt"])
@pytest.mark.parametrize("smoothness", [None, .1, .25])
def test_published_reference_covers_the_period(ticker, days, population, smoothness):
    reference = read_reference(ticker, population, smoothness)
    assert list(reference.columns) == COLUMNS
    assert len(reference) == days
    assert (min(reference.index), max(reference.index)) == (dt.date(2005, 1, 3), dt.date(2025, 8, 29))
    assert (reference["num_outside"] <= reference["num_options"]).all()


def test_check_can_be_restricted_to_some_days():
    from openqdata.widb.verify import restrict
    assert list(restrict(REFERENCE, dates=[D2]).index) == [D2]
    assert list(restrict(REFERENCE, period=(D2, D3)).index) == [D2, D3]
    assert list(restrict(REFERENCE, period=(D1, D2), dates=[D2, D3]).index) == [D2]
    with pytest.raises(ValueError, match="No reference days"):
        restrict(REFERENCE, dates=[dt.date(2024, 1, 1)])
