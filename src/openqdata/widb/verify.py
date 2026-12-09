"""
Check a local copy of the WIDB benchmark data
=============================================

Compares the fits stored in your data locations with the published reference: the list of fitted days and, per day,
the number of options and expiries fitted and the number of quotes outside bid/ask::

    python -m openqdata.widb.verify SPX --population all --smoothness 0.1

Nothing is downloaded or fitted; every day is read with ``cacheonly``. ``--period`` or ``--date`` restrict the check to
some reference days, for a partial copy such as the one-day trial. The command reports days missing locally, days
whose option or expiry counts differ (which points to different input data or pipeline versions), and days whose share
of quotes within bid/ask differs by more than ``--tolerance`` percentage points. Small differences in that share are
expected: the solvers' optimum depends slightly on solver versions and thread counts. It exits with status 1 if any
check fails.

The reference files hold daily counts only, no observations. Maintainers write them from their own fits with ``--write``.
"""
from __future__ import annotations

import datetime as dt
from pathlib import Path

import pandas as pd
from cdxcore.subdir import CacheMustExistError
from cdxcore.util import verify_inp

from openqdata.arbfree.arbfree import MkArbFree
from openqdata.biz_calendar import DateRange
from openqdata.widb.arbfree import arb_free_model_day, fit_config
from openqdata.widb.bad import BAD
from openqdata.widb.sanos import fit_sanos_model_day

#: Directory of the reference files, shipped with the package.
REFERENCE_DIR = Path(__file__).resolve().parent / "reference"

#: Columns of a reference file besides ``date``.
COLUMNS = ["num_options", "num_expiries", "num_outside"]

#: Period of the published fits.
PERIOD = (dt.date(2005, 1, 3), dt.date(2025, 8, 29))


def reference_path(ticker: str, population: str, smoothness: float | None) -> Path:
    """Path of the reference file of one ticker, option set and smoothness, e.g. ``spx-all-0.1.csv``."""
    return REFERENCE_DIR / f"{ticker.lower()}-{population}-{0 if smoothness is None else smoothness:g}.csv"


def read_reference(ticker: str, population: str, smoothness: float | None) -> pd.DataFrame:
    """The reference counts, indexed by date."""
    path = reference_path(ticker, population, smoothness)
    verify_inp(path.exists(), lambda: f"No reference for {ticker} {population} smoothness {smoothness}: {path} does not exist")
    frame = pd.read_csv(path, parse_dates=["date"])
    frame["date"] = frame["date"].dt.date
    return frame.set_index("date")


def stored_day(ticker: str, d: dt.date, *, population: str, mk_arb_free: MkArbFree) -> dict | None:
    """The counts of one stored fit, or ``None`` if the day is not in the cache."""
    try:
        if population == "all":
            fitted = arb_free_model_day(ticker, d, mk_arb_free=mk_arb_free, override_cache_mode="cacheonly")
        else:
            fitted = fit_sanos_model_day(ticker, d, mk_arb_free, override_cache_mode="cacheonly")
    except CacheMustExistError:
        return None
    stats = fitted["stats"]
    return {column: int(stats[column]) for column in COLUMNS}


def stored_days(ticker: str, date_range: DateRange, *, population: str, smoothness: float | None, workers: int = 1) -> pd.DataFrame:
    """The counts of all stored fits in ``date_range``, indexed by date; days without a fit are left out."""
    verify_inp(population in ("all", "flt"), lambda: f"'population' must be 'all' or 'flt', found {population!r}")
    config = fit_config(smoothness)
    days = sorted(set(date_range.get_business_days()) - set(BAD.DAYS_ALL) - BAD.DAYS_TICKER.get(ticker, set()))
    if workers > 1:
        from cdxcore.jcpool import JCPool
        pool = JCPool(num_workers=workers)
        rows = dict(pool.parallel({d: pool.delayed(stored_day)(ticker, d, population=population, mk_arb_free=config) for d in days}))
    else:
        rows = {d: stored_day(ticker, d, population=population, mk_arb_free=config) for d in days}
    frame = pd.DataFrame.from_dict({d: r for d, r in rows.items() if r is not None}, orient="index", columns=COLUMNS)
    frame.index.name = "date"
    return frame.sort_index()


def _within_percent(frame: pd.DataFrame) -> pd.Series:
    return 100. * (1. - frame["num_outside"] / frame["num_options"].where(frame["num_options"] > 0))


def restrict(reference: pd.DataFrame, *, period: tuple[dt.date, dt.date] | None = None, dates: list[dt.date] | None = None) -> pd.DataFrame:
    """The reference days within ``period`` (inclusive) and, if given, among ``dates``: to check part of a copy."""
    keep = pd.Series(True, index=reference.index)
    if period is not None:
        keep &= (reference.index >= period[0]) & (reference.index <= period[1])
    if dates:
        keep &= reference.index.isin(set(dates))
    verify_inp(keep.any(), lambda: "No reference days in the requested dates")
    return reference[keep.to_numpy()]


def compare(local: pd.DataFrame, reference: pd.DataFrame, *, tolerance: float = 1.) -> dict:
    """
    Compare local counts with the reference over the reference's days.

    Returns the dates missing locally, the dates whose option or expiry counts differ, the dates whose share within
    bid/ask differs by more than ``tolerance`` percentage points, and the largest difference of that share.
    """
    missing = sorted(set(reference.index) - set(local.index))
    common = reference.index.intersection(local.index)
    ref, loc = reference.loc[common], local.loc[common]
    counts = ((ref["num_options"] != loc["num_options"]) | (ref["num_expiries"] != loc["num_expiries"]))
    within = (_within_percent(loc) - _within_percent(ref)).abs().fillna(0.)
    return dict(days=len(reference), found=len(common), missing=missing,
                count_mismatch=sorted(common[counts.to_numpy()]),
                within_mismatch=sorted(common[(within > tolerance).to_numpy()]),
                max_within_difference=float(within.max()) if len(within) else 0.)


# ================================================================

import click

from openqdata.widb import _cli_defaults


def _dates(dates: list[dt.date]) -> str:
    return ", ".join(str(d) for d in dates[:5]) + (f" and {len(dates) - 5} more" if len(dates) > 5 else "")


@click.command()
@click.argument("ticker")
@click.option("--population", type=click.Choice(["all", "flt"]), default="all", show_default=True, help="Option set: full book or reduced set")
@click.option("--smoothness", type=float, default=0.1, show_default=True, help="Smoothness; 0 is the linear surface")
@click.option("--tolerance", type=float, default=1., show_default=True, help="Allowed difference of the daily share within bid/ask, in percentage points")
@click.option("--workers", default=_cli_defaults.workers, type=int, help="Number of workers")
@click.option("--period", nargs=2, type=click.DateTime(formats=["%Y-%m-%d"]), default=None, metavar="START END", help="Check only the reference days in this period")
@click.option("--date", "dates", multiple=True, type=click.DateTime(formats=["%Y-%m-%d"]), help="Check only this date; repeat for several")
@click.option("--write", type=click.Path(dir_okay=False, path_type=Path), default=None, help="Write the local counts of the published period to this file instead of checking")
def main(ticker: str, population: str, smoothness: float, tolerance: float, workers: int, period, dates, write: Path | None):
    """Check the stored WIDB fits of TICKER against the published reference counts."""
    smoothness = None if smoothness == 0. else smoothness
    if write is not None:
        local = stored_days(ticker, DateRange(*PERIOD, exclude_half_days=False), population=population, smoothness=smoothness, workers=workers)
        local.to_csv(write)
        click.echo(f"Wrote {len(local)} days to {write}")
        return
    reference = read_reference(ticker, population, smoothness)
    if period or dates:
        reference = restrict(reference, period=(period[0].date(), period[1].date()) if period else None, dates=[d.date() for d in dates])
    local = stored_days(ticker, DateRange(min(reference.index), max(reference.index), exclude_half_days=False),
                        population=population, smoothness=smoothness, workers=workers)
    result = compare(local, reference, tolerance=tolerance)
    fitted = int((reference["num_expiries"] > 0).sum())
    click.echo(f"{ticker} {population} smoothness {0 if smoothness is None else smoothness:g}: {result['found']} of {result['days']} reference days found "
               f"({fitted} of them with a fit, {result['days'] - fitted} on which the cleaning leaves no quotes)")
    if result["missing"]:
        click.echo(f"  missing locally: {len(result['missing'])}: {_dates(result['missing'])}")
    if result["count_mismatch"]:
        click.echo(f"  different option or expiry counts: {len(result['count_mismatch'])}: {_dates(result['count_mismatch'])}")
    if result["within_mismatch"]:
        click.echo(f"  share within bid/ask differs by more than {tolerance:g} points: {len(result['within_mismatch'])}: {_dates(result['within_mismatch'])}")
    click.echo(f"  largest difference of the share within bid/ask: {result['max_within_difference']:.2f} points")
    ok = not (result["missing"] or result["count_mismatch"] or result["within_mismatch"])
    click.echo("OK: matches the reference" if ok else "FAILED")
    raise SystemExit(0 if ok else 1)


if __name__ == "__main__":
    main()
