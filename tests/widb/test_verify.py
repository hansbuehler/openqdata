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


# The full book is published for all three indices, the reduced set (the SANOS paper setting) for SPX only.
@pytest.mark.parametrize("ticker,days,population", [("SPX", 5195, "all"), ("RUT", 5196, "all"), ("NDX", 5197, "all"), ("SPX", 5195, "flt")])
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


def test_verify_command_reports_and_exits(monkeypatch):
    from click.testing import CliRunner

    from openqdata.widb import verify
    monkeypatch.setattr(verify, "read_reference", lambda ticker, population, smoothness: REFERENCE)
    stored = {"local": REFERENCE.copy()}
    monkeypatch.setattr(verify, "stored_days", lambda *a, **k: stored["local"])
    run = lambda *args: CliRunner().invoke(verify.main, ["SPX", "--workers", "1", *args])
    ok = run()
    assert ok.exit_code == 0 and "3 of 3 reference days found (2 of them with a fit, 1 on which the cleaning leaves no quotes)" in ok.output
    assert "OK: matches the reference" in ok.output
    stored["local"] = _frame({D1: (101, 10, 2), D3: (0, 0, 0)})            # D2 missing, D1 with another option count
    bad = run()
    assert bad.exit_code == 1 and "missing locally: 1: 2025-01-03" in bad.output and "different option or expiry counts: 1: 2025-01-02" in bad.output
    only = run("--date", "2025-01-06")                                     # restricted to a day that matches
    assert only.exit_code == 0 and "1 of 1 reference days found" in only.output


@pytest.mark.parametrize("ticker", ["RUT", "NDX"])
def test_reduced_set_reference_is_spx_only(ticker):
    with pytest.raises(Exception, match="No reference"):
        read_reference(ticker, "flt", .1)
