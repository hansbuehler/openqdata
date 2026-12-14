"""
Fit statistics of the WIDB benchmark data
=========================================

Collects the daily fits cached by ``python -m openqdata.widb.arbfree`` and produces the summary tables and the
time-series figures shown in the documentation::

    python -m openqdata.widb.fitstats SPX --period 2005-01-03 2025-08-29 --out docs/figures

Nothing is fitted here: every model is read from the cache, and a day without a cached fit is an error unless
``--skip-missing`` is given.

A model is fitted to one of two option sets, the full cleaned book (``all``) or the reduced selection of at most
1,000 options (``flt``). The share of quotes within bid/ask depends on the set it is measured on, so every model
is evaluated on both sets and the two are reported separately.
"""
from __future__ import annotations

import datetime as dt
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
from cdxcore.subdir import CacheMustExistError
from cdxcore.util import verify_inp
from cdxcore.verbose import Context

from openqdata.arbfree.arbfree import ArbFreePricer, MkArbFree
from openqdata.biz_calendar import DateRange
from openqdata.widb.arbfree import _market_groups, arb_free_model_day, fit_config
from openqdata.widb.bad import BAD
from openqdata.widb.day import (
    REDUCED_SET_FILTER,
    ExpiryFilter,
    RawDayFilter,
    enrich_day,
)
from openqdata.widb.options_filter import OptionsFilter, filter_options_day
from openqdata.widb.sanos import fit_sanos_model_day

#: Option sets: a model is fitted to one of them and evaluated on both.
SETS = {"all": "full book", "flt": "reduced set"}

#: Columns of :func:`fit_statistics`.
COLUMNS = ["num_options", "num_input_expiries", "num_expiries", "num_dropped_expiries",
           "within_all_percent", "within_flt_percent", "mean_excess", "median_excess", "fit_seconds", "num_surface_fits", "within_first_fit_percent"]


def _within_percent(model: ArbFreePricer, ticker: str, d: dt.date, rows: pd.DataFrame | None) -> float:
    """Percentage of the quotes in ``rows`` whose fitted call lies within the fitted call bid/ask."""
    if rows is None or rows.empty:
        return np.nan
    _, _, expiries, strikes, bids, asks = _market_groups(ticker, d, rows)
    return 100. * (1. - float(model.compute_market_fit(expiries=expiries, strikes=strikes, bids=bids, asks=asks, and_vols=False).pcnt_fit))


def fit_statistics_day(ticker: str, d: dt.date, *,
                       population: str = "all",
                       mk_arb_free: MkArbFree = fit_config(),
                       raw_day_filter: RawDayFilter = RawDayFilter(),
                       expiry_filter: ExpiryFilter | None = None,
                       options_filter: OptionsFilter = OptionsFilter(normalize=False),
                       evaluate: tuple[str, ...] = tuple(SETS)) -> dict:
    """
    Fit statistics of the cached model of one day; see :func:`fit_statistics` for the fields.

    The model is evaluated on the option sets in ``evaluate``; the ``within_*_percent`` of the other sets is NaN.

    Raises :class:`cdxcore.subdir.CacheMustExistError` if the fit is not cached. If the quotes of one option set are
    not cached, the model is not evaluated on that set and its ``within_*_percent`` is NaN. The reduced set in
    particular is selected from the linear full-book fit ``fit_config(0)``, which a smooth-only build may not have.
    Without ``expiry_filter``, each set is read with its own cleaning: ``ExpiryFilter()`` for the full book and
    :data:`REDUCED_SET_FILTER` for the reduced set.
    """
    filters = dict(all=ExpiryFilter(), flt=REDUCED_SET_FILTER) if expiry_filter is None else dict(all=expiry_filter, flt=expiry_filter)
    kw = lambda name: dict(raw_day_filter=raw_day_filter, expiry_filter=filters[name], override_cache_mode="cacheonly")
    if population == "all":
        fitted = arb_free_model_day(ticker, d, mk_arb_free=mk_arb_free, **kw("all"))
    else:
        fitted = fit_sanos_model_day(ticker, d, mk_arb_free, options_filter=options_filter, **kw("flt"))
    stats, empty = fitted["stats"], bool(fitted["empty"])
    within = dict(all=np.nan, flt=np.nan)
    if not empty:
        model = ArbFreePricer.from_dict(fitted["model"])
        def quotes(name):
            try:
                if name == "all":
                    return enrich_day(ticker, d, **kw("all"))
                return filter_options_day(ticker, d, mk_arb_free=fit_config(), options_filter=options_filter, verbose=Context.quiet, **kw("flt"))
            except CacheMustExistError:
                return None         # the quotes of this set are not cached: no evaluation on it
        within.update({name: _within_percent(model, ticker, d, quotes(name)) for name in evaluate})
    return dict(
        num_options=int(stats["num_options"]),
        num_input_expiries=int(stats["num_input_expiries"]),
        num_expiries=int(stats["num_expiries"]),
        num_dropped_expiries=int(len(stats["dropped_expiry_ids"])),
        within_all_percent=within["all"],
        within_flt_percent=within["flt"],
        mean_excess=np.nan if empty else float(stats["mean_excess"]),
        median_excess=np.nan if empty else float(stats["median_excess"]),
        fit_seconds=np.nan if empty else float(stats["run_time_expiry"]) + float(stats["run_time_surface"]),
        num_surface_fits=int(stats.get("num_surface_fits", 1)),         # fits stored before the field existed count as a single fit
        within_first_fit_percent=100. * float(stats.get("within_first_fit", np.nan)),
    )


def fit_statistics(ticker: str, date_range: DateRange, *,
                   population: str = "all",
                   mk_arb_free: MkArbFree = fit_config(),
                   raw_day_filter: RawDayFilter = RawDayFilter(),
                   expiry_filter: ExpiryFilter | None = None,
                   options_filter: OptionsFilter = OptionsFilter(normalize=False),
                   skip_missing: bool = False,
                   workers: int = 1,
                   evaluate: tuple[str, ...] = tuple(SETS)) -> pd.DataFrame:
    """
    Daily fit statistics from the cached fits to one option set (``population``) with one configuration.

    Returns one row per business day in ``date_range`` (bad days excluded), indexed by date:

    * ``num_options``: paired call/put observations fitted.
    * ``num_input_expiries``, ``num_expiries``, ``num_dropped_expiries``: expiries offered, fitted and dropped.
    * ``within_all_percent``, ``within_flt_percent``: percentage of the observations of the full book and of the
      reduced set whose fitted call lies within the fitted call bid/ask. The model is the same in both columns;
      only the quotes it is measured on differ. Only the sets in ``evaluate`` are measured; the others are NaN.
    * ``mean_excess``, ``median_excess``: distance outside bid/ask in half-spreads, over the fitted observations
      which are outside (zero if there are none).
    * ``fit_seconds``: solver time of the per-expiry and surface fits.
    * ``num_surface_fits``: number of surface fits; above 1 if the fit was reweighted to raise the share within bid/ask.
    * ``within_first_fit_percent``: percentage of the quotes of the retained expiries within bid/ask after the first surface fit, so
      before any reweighting (NaN for fits stored before it was recorded).

    Days without any fitted expiry have ``num_expiries == 0`` and NaN statistics. A day without a cached
    fit raises :class:`LookupError` unless ``skip_missing`` is set, in which case it is left out. A day whose fit is
    cached but whose quotes of one option set are not is kept, with NaN for that set and a warning.
    """
    verify_inp(population in SETS, lambda: f"'population' must be one of {list(SETS)}, found {population!r}")
    days = sorted(set(date_range.get_business_days()) - set(BAD.DAYS_ALL) - BAD.DAYS_TICKER.get(ticker, set()))

    def day(d):
        try:
            return fit_statistics_day(ticker, d, population=population, mk_arb_free=mk_arb_free, raw_day_filter=raw_day_filter,
                                      expiry_filter=expiry_filter, options_filter=options_filter, evaluate=evaluate)
        except CacheMustExistError:
            return None

    if workers > 1:
        from cdxcore.jcpool import JCPool
        pool = JCPool(num_workers=workers)
        rows = dict(pool.parallel({d: pool.delayed(day)(d) for d in days}))
    else:
        rows = {d: day(d) for d in days}
    missing = [d for d in days if rows[d] is None]
    if missing and not skip_missing:
        raise LookupError(f"{ticker} {population} {mk_arb_free}: {len(missing)} of {len(days)} days have no cached fit, "
                          f"first {missing[0]}, last {missing[-1]}. Run 'python -m openqdata.widb.arbfree' for them first.")
    frame = pd.DataFrame.from_dict({d: rows[d] for d in days if rows[d] is not None}, orient="index", columns=COLUMNS)
    frame.index.name = "date"
    fitted = frame[frame.num_expiries > 0]
    for evaluated in evaluate:
        name, column = SETS[evaluated], f"within_{evaluated}_percent"
        unevaluated = int(fitted[column].isna().sum())
        if unevaluated:
            warnings.warn(f"{ticker} {population} {mk_arb_free}: {unevaluated} of {len(fitted)} fitted days are not evaluated on the "
                          f"{name} because its quotes are not cached" + (": the reduced set is selected from the linear full-book fit, "
                          "fit_config(0)" if name == "reduced set" else ""))
    return frame


def summarize(stats: pd.DataFrame) -> dict:
    """Summary of :func:`fit_statistics` over days with a fit: each day counts once, whatever its size."""
    fitted = stats.loc[stats.num_expiries > 0]
    return dict(
        dates=int(len(stats)),
        dates_without_fit=int(len(stats) - len(fitted)),
        mean_within_all_percent=float(fitted.within_all_percent.mean()),
        mean_within_flt_percent=float(fitted.within_flt_percent.mean()),
        mean_excess=float(fitted.mean_excess.mean()),
        median_of_median_excess=float(fitted.median_excess.median()),
        median_fit_seconds=float(fitted.fit_seconds.median()),
        median_options=float(fitted.num_options.median()),
        dates_reweighted=int((fitted.num_surface_fits > 1).sum()),
    )


def _eta(smoothness: float | None) -> str:
    return f"{0 if smoothness is None else smoothness:g}"


def summary_table(summaries: dict[tuple[str, float | None], dict]) -> str:
    """
    Markdown tables of :func:`summarize` results keyed by ``(population, smoothness)``.

    The share within bid/ask gets one table per option set it is measured on, with the models fitted to the full
    book and to the reduced set side by side. A last table has the statistics of each fit on its own input.
    """
    populations = [p for p in SETS if any(key[0] == p for key in summaries)]
    smoothnesses = list(dict.fromkeys(key[1] for key in summaries))
    lines = []
    for evaluated in SETS:
        if not any(not np.isnan(s[f"mean_within_{evaluated}_percent"]) for s in summaries.values()):
            continue
        lines += [f"**Quotes of the {SETS[evaluated]} within bid/ask (mean daily)**", "",
                  "| Smoothness | " + " | ".join(f"Model fitted to the {SETS[p]}" for p in populations) + " |",
                  "|---:|" + "---:|" * len(populations)]
        for smoothness in smoothnesses:
            cells = [f"{summaries[(p, smoothness)][f'mean_within_{evaluated}_percent']:.2f}%" if (p, smoothness) in summaries else ""
                     for p in populations]
            lines.append(f"| {_eta(smoothness)} | " + " | ".join(cells) + " |")
        lines.append("")
    lines += ["**Each fit on the quotes it was fitted to**", "",
              "| Fitted to | Smoothness | Dates | Without fit | Reweighted | Excess outside, half-spreads (mean daily) | Median daily median excess "
              "| Median fit time (s) | Median options |",
              "|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for (population, smoothness), s in summaries.items():
        lines.append(f"| {SETS[population]} | {_eta(smoothness)} | {s['dates']:,} | {s['dates_without_fit']:,} | {s['dates_reweighted']:,} | {s['mean_excess']:.3f} | "
                     f"{s['median_of_median_excess']:.3f} | {s['median_fit_seconds']:.2f} | {s['median_options']:,.0f} |")
    return "\n".join(lines) + "\n"


#: Colours of the time series: days fitted once, and days where the reweighted fits ran.
COLOR_SINGLE_FIT, COLOR_REWEIGHTED = "#2a78d6", "#eb6834"

#: Upper limit of the excess axis in :func:`plot_fit_scope`, in half-spreads.
EXCESS_AXIS_CAP = 10.

#: Colours of the two option sets in :func:`plot_fit_scope`.
COLOR_SET = {"all": "#2a78d6", "flt": "#1baf7a"}


def plot_fit_scope(stats: dict[str, dict[float | None, pd.DataFrame]], title: str, path: Path, *, with_excess: bool = True) -> None:
    """
    Each fit measured on the quotes it was fitted to: the full-book models on the full book, the reduced-set models on
    the reduced set. One column per smoothness; rows: within bid/ask and, if ``with_excess``, mean excess. Reweighted
    days are marked.

    ``stats`` maps the option set ("all", "flt") to the :func:`fit_statistics` frames by smoothness.
    """
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.lines import Line2D

    smoothnesses = list(dict.fromkeys(s for frames in stats.values() for s in frames))
    columns = ("within", "mean_excess") if with_excess else ("within",)
    fig, axs = plt.subplots(len(columns), len(smoothnesses), figsize=(6 * len(smoothnesses), 3.5 * len(columns) + .5), sharex=True, sharey="row", squeeze=False)
    for c, smoothness in enumerate(smoothnesses):
        axs[0, c].set_title(f"Smoothness {_eta(smoothness)}")
        for population, frames in stats.items():
            if smoothness not in frames:
                continue
            frame      = frames[smoothness]
            dates      = pd.to_datetime(frame.index)
            reweighted = (frame["num_surface_fits"] > 1).to_numpy()
            for r, column in enumerate(f"within_{population}_percent" if name == "within" else name for name in columns):
                axs[r, c].plot(dates, frame[column], linewidth=.6, color=COLOR_SET[population], zorder=2)
                if reweighted.any():
                    axs[r, c].scatter(dates[reweighted], frame[column].to_numpy()[reweighted], s=5, color=COLOR_REWEIGHTED, linewidths=0, zorder=3)
        for r in range(len(columns)):
            axs[r, c].grid(alpha=.3)
    axs[0, 0].set_ylabel("Within bid/ask, own quotes (%)")
    axs[0, 0].set_ylim(0, 100)
    if with_excess:
        axs[1, 0].set_ylabel(f"Mean excess, own quotes\n(half-spreads, axis capped at {EXCESS_AXIS_CAP:g})")
        axs[1, 0].set_ylim(0, EXCESS_AXIS_CAP)      # a handful of days with one or two far misses would flatten everything else
    fig.suptitle(title, fontsize=14)
    fig.legend(handles=[Line2D([], [], color=COLOR_SET[p], linewidth=1.5, label=f"fitted to and measured on the {SETS[p]}") for p in stats] +
                       [Line2D([], [], color=COLOR_REWEIGHTED, marker="o", markersize=5, linestyle="", label="days with reweighted fits")],
               loc="lower center", ncols=len(stats) + 1, frameon=False)
    fig.autofmt_xdate()
    fig.tight_layout(rect=(0., .05 if with_excess else .09, 1., .97 if with_excess else .96))
    fig.savefig(path, dpi=150)
    plt.close(fig)


def plot_time_series(stats_by_smoothness: dict[float | None, pd.DataFrame], title: str, path: Path) -> None:
    """
    One column per smoothness; rows: within bid/ask on each option set, mean and median excess, fit time, options.

    Days whose surface fit was reweighted are marked in a second colour.
    """
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.lines import Line2D

    panels = [("within_all_percent", "Within bid/ask: full book (%)"), ("within_flt_percent", "Within bid/ask: reduced set (%)"),
              ("mean_excess", "Mean excess (half-spreads)"), ("median_excess", "Median excess (half-spreads)"),
              ("fit_seconds", "Fit time (seconds)"), ("num_options", "Paired options fitted")]
    panels = [(column, label) for column, label in panels           # sets that were not evaluated have no within panel
              if any(stats[column].notna().any() for stats in stats_by_smoothness.values())]
    columns = list(stats_by_smoothness.items())
    fig, axs = plt.subplots(len(panels), len(columns), figsize=(6 * len(columns), 3 * len(panels)),
                            sharex=True, sharey="row", squeeze=False)
    any_reweighted = False
    for c, (smoothness, stats) in enumerate(columns):
        dates      = pd.to_datetime(stats.index)
        reweighted = (stats["num_surface_fits"] > 1).to_numpy()
        any_reweighted |= bool(reweighted.any())
        axs[0, c].set_title(f"Smoothness {_eta(smoothness)}" + (f": {int(reweighted.sum()):,} of {len(stats):,} days reweighted" if reweighted.any() else ""))
        for r, (column, label) in enumerate(panels):
            axs[r, c].plot(dates, stats[column], linewidth=.6, color=COLOR_SINGLE_FIT, zorder=2)
            if reweighted.any():
                axs[r, c].scatter(dates[reweighted], stats[column].to_numpy()[reweighted], s=5, color=COLOR_REWEIGHTED, linewidths=0, zorder=3)
            axs[r, c].grid(alpha=.3)
            if c == 0:
                axs[r, c].set_ylabel(label)
    for r, (column, _) in enumerate(panels):
        if column.startswith("within_"):
            axs[r, 0].set_ylim(0, 100)
    fig.suptitle(title, fontsize=14)
    if any_reweighted:
        fig.legend(handles=[Line2D([], [], color=COLOR_SINGLE_FIT, linewidth=1.5, label="daily fits"),
                            Line2D([], [], color=COLOR_REWEIGHTED, marker="o", markersize=5, linestyle="", label="days with reweighted fits")],
                   loc="upper right", ncols=2, frameon=False)
    fig.autofmt_xdate()
    fig.tight_layout(rect=(0., 0., 1., .98))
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
@click.option("--out", type=click.Path(file_okay=False, path_type=Path), required=True, help="Directory for the tables and figures")
@click.option("--smoothness", "smoothnesses", type=float, multiple=True, default=(0., .1, .25), show_default=True, help="Smoothness levels; 0 is the linear surface")
@click.option("--population", "populations", type=click.Choice(list(SETS)), multiple=True, default=tuple(SETS), show_default=True, help="Option sets whose fits are read; repeat for both")
@click.option("--exclude-halfdays", "exclude_halfdays", is_flag=True, help="Exclude NYSE early-close days (included by default)")
@click.option("--skip-missing", is_flag=True, help="Leave out days without a cached fit instead of failing")
@click.option("--evaluate", "evaluate", type=click.Choice(list(SETS)), multiple=True, help="Option sets the models are measured on; default: the sets in --population")
@click.option("--within-only", is_flag=True, help="Leave the mean-excess row out of the fit-scope figure")
@click.option("--workers", default=_cli_defaults.workers, type=int, help="Number of workers")
def main(ticker: str, period: list[dt.datetime], out: Path, smoothnesses: tuple[float, ...], populations: tuple[str, ...], exclude_halfdays: bool, skip_missing: bool, evaluate: tuple[str, ...], within_only: bool, workers: int):
    """Write the fit-statistics tables and time-series figures of TICKER from the cached fits."""
    date_range = DateRange(start=period[0].date(), end=period[1].date(), exclude_half_days=exclude_halfdays)
    out.mkdir(parents=True, exist_ok=True)
    summaries, all_stats = {}, {}
    for population in populations:
        by_smoothness = all_stats.setdefault(population, {})
        for smoothness in smoothnesses:
            config = fit_config(smoothness)
            stats = fit_statistics(ticker, date_range, population=population, mk_arb_free=config, skip_missing=skip_missing, workers=workers,
                                   evaluate=evaluate or populations)
            stats.to_csv(out / f"{ticker.lower()}-fit-statistics-{population}-{_eta(config.smoothness)}.csv")
            by_smoothness[config.smoothness] = stats
            summaries[(population, config.smoothness)] = summarize(stats)
        plot_time_series(by_smoothness, f"{ticker}: daily fits to the {SETS[population]}", out / f"{ticker.lower()}-fit-statistics-{population}.png")
    if len(all_stats) > 1:
        plot_fit_scope(all_stats, f"{ticker}: each fit on the quotes it was fitted to", out / f"{ticker.lower()}-fit-statistics-scope.png",
                       with_excess=not within_only)
    table = summary_table(summaries)
    (out / f"{ticker.lower()}-fit-statistics.md").write_text(table)
    click.echo(table)


if __name__ == "__main__":
    main()
