"""
Fit statistics of the WIDB benchmark data
=========================================

Collects the per-day fit statistics cached by ``python -m openqdata.widb.arbfree`` and produces the summary
table and the time-series figures shown in the documentation::

    python -m openqdata.widb.fitstats SPX --period 2005-01-03 2025-08-29 --out docs/figures

Nothing is fitted here: every statistic is read from the cache, and a day without a cached fit is an error
unless ``--skip-missing`` is given.
"""
from __future__ import annotations

import datetime as dt
from pathlib import Path

import numpy as np
import pandas as pd
from cdxcore.subdir import CacheMustExistError
from cdxcore.util import verify_inp

from openqdata.arbfree.arbfree import MkArbFree
from openqdata.biz_calendar import DateRange
from openqdata.widb.arbfree import arb_free_model_day
from openqdata.widb.bad import BAD
from openqdata.widb.day import ExpiryFilter, RawDayFilter
from openqdata.widb.options_filter import OptionsFilter
from openqdata.widb.sanos import fit_sanos_model_day

POPULATIONS = ("all", "flt")

#: Columns of :func:`fit_statistics`.
COLUMNS = ["num_options", "num_input_expiries", "num_expiries", "num_dropped_expiries",
           "within_percent", "mean_excess", "median_excess", "fit_seconds"]


def fit_statistics(ticker: str, date_range: DateRange, *,
                   population: str = "all",
                   mk_arb_free: MkArbFree = MkArbFree(),
                   raw_day_filter: RawDayFilter = RawDayFilter(),
                   expiry_filter: ExpiryFilter = ExpiryFilter(),
                   options_filter: OptionsFilter = OptionsFilter(normalize=False),
                   skip_missing: bool = False) -> pd.DataFrame:
    """
    Daily fit statistics from the cached fits of one population and configuration.

    Returns one row per business day in ``date_range`` (bad days excluded), indexed by date:

    * ``num_options``: paired call/put observations fitted.
    * ``num_input_expiries``, ``num_expiries``, ``num_dropped_expiries``: expiries offered, fitted and dropped.
    * ``within_percent``: percentage of observations whose fitted call lies within the reference bid/ask.
    * ``mean_excess``, ``median_excess``: distance outside bid/ask in half-spreads, over observations outside
      (zero if there are none).
    * ``fit_seconds``: solver time of the per-expiry and surface fits.

    Days without any fitted expiry have ``num_expiries == 0`` and NaN statistics. A day without a cached
    fit raises :class:`LookupError` unless ``skip_missing`` is set, in which case it is left out.
    """
    verify_inp(population in POPULATIONS, lambda: f"'population' must be one of {POPULATIONS}, found {population!r}")
    days = sorted(set(date_range.get_business_days()) - set(BAD.DAYS_ALL) - BAD.DAYS_TICKER.get(ticker, set()))
    rows, missing = {}, []
    for d in days:
        kwargs = dict(raw_day_filter=raw_day_filter, expiry_filter=expiry_filter, override_cache_mode="cacheonly")
        try:
            if population == "all":
                fitted = arb_free_model_day(ticker, d, mk_arb_free=mk_arb_free, **kwargs)
            else:
                fitted = fit_sanos_model_day(ticker, d, mk_arb_free, options_filter=options_filter, **kwargs)
        except CacheMustExistError:
            missing.append(d)
            continue
        stats, empty = fitted["stats"], bool(fitted["empty"])
        rows[d] = dict(
            num_options=int(stats["num_options"]),
            num_input_expiries=int(stats["num_input_expiries"]),
            num_expiries=int(stats["num_expiries"]),
            num_dropped_expiries=int(len(stats["dropped_expiry_ids"])),
            within_percent=np.nan if empty else 100. * (1. - float(stats["fraction_outside"])),
            mean_excess=np.nan if empty else float(stats["mean_excess"]),
            median_excess=np.nan if empty else float(stats["median_excess"]),
            fit_seconds=np.nan if empty else float(stats["run_time_expiry"]) + float(stats["run_time_surface"]),
        )
    if missing and not skip_missing:
        raise LookupError(f"{ticker} {population} {mk_arb_free}: {len(missing)} of {len(days)} days have no cached fit, "
                          f"first {missing[0]}, last {missing[-1]}. Run 'python -m openqdata.widb.arbfree' for them first.")
    frame = pd.DataFrame.from_dict(rows, orient="index", columns=COLUMNS)
    frame.index.name = "date"
    return frame


def summarize(stats: pd.DataFrame) -> dict:
    """Summary of :func:`fit_statistics` over days with a fit: each day counts once, whatever its size."""
    fitted = stats.loc[stats.num_expiries > 0]
    return dict(
        dates=int(len(stats)),
        dates_without_fit=int(len(stats) - len(fitted)),
        mean_within_percent=float(fitted.within_percent.mean()),
        mean_excess=float(fitted.mean_excess.mean()),
        median_of_median_excess=float(fitted.median_excess.median()),
        median_fit_seconds=float(fitted.fit_seconds.median()),
        median_options=float(fitted.num_options.median()),
    )


def summary_table(summaries: dict[tuple[str, float | None], dict]) -> str:
    """Markdown table of :func:`summarize` results keyed by ``(population, smoothness)``."""
    lines = ["| Population | Smoothness | Dates | Without fit | Within bid/ask (mean daily) | Excess outside, half-spreads (mean daily) "
             "| Median daily median excess | Median fit time (s) | Median options |",
             "|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for (population, smoothness), s in summaries.items():
        lines.append(f"| {population} | {0 if smoothness is None else smoothness:g} | {s['dates']:,} | {s['dates_without_fit']:,} | "
                     f"{s['mean_within_percent']:.2f}% | {s['mean_excess']:.3f} | {s['median_of_median_excess']:.3f} | "
                     f"{s['median_fit_seconds']:.2f} | {s['median_options']:,.0f} |")
    return "\n".join(lines) + "\n"


def plot_time_series(stats_by_smoothness: dict[float | None, pd.DataFrame], title: str, path: Path) -> None:
    """One column per smoothness; rows: within bid/ask, mean and median excess, fit time, options."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    panels = [("within_percent", "Within bid/ask (%)"), ("mean_excess", "Mean excess (half-spreads)"),
              ("median_excess", "Median excess (half-spreads)"), ("fit_seconds", "Fit time (seconds)"),
              ("num_options", "Paired options fitted")]
    columns = list(stats_by_smoothness.items())
    fig, axs = plt.subplots(len(panels), len(columns), figsize=(6 * len(columns), 3 * len(panels)),
                            sharex=True, sharey="row", squeeze=False)
    for c, (smoothness, stats) in enumerate(columns):
        axs[0, c].set_title(f"Smoothness {0 if smoothness is None else smoothness:g}")
        for r, (column, label) in enumerate(panels):
            axs[r, c].plot(pd.to_datetime(stats.index), stats[column], linewidth=.6, color=f"C{c}")
            axs[r, c].grid(alpha=.3)
            if c == 0:
                axs[r, c].set_ylabel(label)
    axs[0, 0].set_ylim(0, 100)
    fig.suptitle(title)
    fig.autofmt_xdate()
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)


# ================================================================
# Command-line interface
# ================================================================

import click

from openqdata.widb import _cli_defaults


@click.command()
@click.argument("ticker")
@click.option("--period", nargs=2, type=click.DateTime(formats=["%Y-%m-%d"]), default=_cli_defaults.period, metavar="START END", help="Period YYYY-MM-DD YYYY-MM-DD")
@click.option("--out", type=click.Path(file_okay=False, path_type=Path), required=True, help="Directory for the table and figures")
@click.option("--smoothness", "smoothnesses", type=float, multiple=True, default=(0., .1, .25), show_default=True, help="Smoothness levels; 0 is the linear surface")
@click.option("--population", "populations", type=click.Choice(POPULATIONS), multiple=True, default=POPULATIONS, show_default=True)
@click.option("--exclude-halfdays", "exclude_halfdays", is_flag=True, help="Exclude NYSE early-close days (included by default)")
@click.option("--skip-missing", is_flag=True, help="Leave out days without a cached fit instead of failing")
def main(ticker: str, period: list[dt.datetime], out: Path, smoothnesses: tuple[float, ...], populations: tuple[str, ...],
         exclude_halfdays: bool, skip_missing: bool):
    """Write the fit-statistics table and time-series figures of TICKER from the cached fits."""
    date_range = DateRange(start=period[0].date(), end=period[1].date(), exclude_half_days=exclude_halfdays)
    out.mkdir(parents=True, exist_ok=True)
    summaries = {}
    for population in populations:
        by_smoothness = {}
        for smoothness in smoothnesses:
            config = MkArbFree(smoothness=smoothness)
            stats = fit_statistics(ticker, date_range, population=population, mk_arb_free=config, skip_missing=skip_missing)
            stats.to_csv(out / f"{ticker.lower()}-fit-statistics-{population}-{0 if config.smoothness is None else config.smoothness:g}.csv")
            by_smoothness[config.smoothness] = stats
            summaries[(population, config.smoothness)] = summarize(stats)
        plot_time_series(by_smoothness, f"{ticker}: daily fits to {'all options' if population == 'all' else 'the 1,000-option selection'}",
                         out / f"{ticker.lower()}-fit-statistics-{population}.png")
    table = summary_table(summaries)
    (out / f"{ticker.lower()}-fit-statistics.md").write_text(table)
    click.echo(table)


if __name__ == "__main__":
    main()
