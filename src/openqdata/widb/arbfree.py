"""
Daily arbitrage-free fits of WIDB option books
==============================================

:func:`arb_free_model_day` fits an arbitrage-free surface to the full cleaned book of one day and caches the model
with its fit statistics; :func:`mk_arb_free_day` returns the day's rows with the fitted prices. The fitter removes
strikes, and whole expiries, where no arbitrage-free price exists within bid/ask.

Example
-------
    >>> import datetime as dt
    >>> from openqdata.widb.arbfree import fit_config, mk_arb_free_day
    >>>
    >>> rows = mk_arb_free_day("SPX", dt.date(2023, 1, 17), mk_arb_free=fit_config(0.1), override_cache_mode="cacheonly")
    >>> print(rows[["pure_strike", "mask_arb_free", "pure_fit1_price", "pure_fitX_price"]])

The batch command fits every business day of a period::

    python -m openqdata.widb.arbfree SPX --period 2020-05-01 2022-01-31 --smoothness 0.1
"""
from __future__ import annotations

import datetime as dt
import math
import warnings

import numpy as np
import pandas as pd
from cdxcore.bs import bs
from cdxcore.subdir import CacheMode, SubDir
from cdxcore.uniquehash import named_unique_filename48_8
from cdxcore.util import fmt_date, fmt_list, verify_inp
from cdxcore.verbose import Context

from openqdata.arbfree.arbfree import ArbFreePricer, MkArbFree
from openqdata.utils.pd import create_empty_df, restore_object_strings, verify_schema
from openqdata.widb.day import (
    _GREEK_CALC_EPS,
    _IMPLIED_VOL_CALC_EPS,
    ENRICHED_PER_DAY_FIELDS,
    ENRICHED_PER_EXPIRY_FIELDS,
    REDUCED_SET_FILTER,
    SCHEMA_ENRICHED_DAY,
    ExpiryFilter,
    RawDayFilter,
    _processing,
    enrich_day,
)

SCHEMA_ARB_FREE_DAY_EXPIRY = SCHEMA_ENRICHED_DAY | {
    "mask_arb_free": np.dtype("bool"),
    "fit1_vol": np.dtype("float32"),
    "pure_fit1_price": np.dtype("float32"),
    "pure_fit1_delta": np.dtype("float32"),
    "pure_fit1_gamma": np.dtype("float32"),
    "pure_fit1_vega": np.dtype("float32"),
    "pure_fit1_theta": np.dtype("float32"),
    "pure_fit1_dk": np.dtype("float32"),
}
""" Fields and their types when arbitrage mode is ``"expiry"``. """

SCHEMA_ARB_FREE_DAY_SURFACE = SCHEMA_ARB_FREE_DAY_EXPIRY | {
    "fitX_vol": np.dtype("float32"),
    "pure_fitX_price": np.dtype("float32"),
    "pure_fitX_delta": np.dtype("float32"),
    "pure_fitX_gamma": np.dtype("float32"),
    "pure_fitX_vega": np.dtype("float32"),
    "pure_fitX_theta": np.dtype("float32"),
    "pure_fitX_dk": np.dtype("float32"),
}
""" Fields and their types when arbitrage mode is ``"surface"``. """



def _market_groups(ticker: str, d: dt.date, data: pd.DataFrame):
    """Split enriched rows into per-expiry frames and pure quote arrays, sorted by expiry id."""
    expiry_ids        = data["expiry_id"].to_numpy()
    unique_expiry_ids = np.unique(expiry_ids)
    grouped_frames: list[pd.DataFrame] = []
    expiries_d : list[dt.date] = []
    is_ams : list[bool] = []
    expiries: list[float] = []
    strikes: list[np.ndarray] = []
    bids: list[np.ndarray] = []
    asks: list[np.ndarray] = []

    assert data[data['pure_ask_price']<=data['pure_bid_price']].empty, f"{ticker} {d}: found {len(data[data['pure_ask_price']<=data['pure_bid_price']])} options with ask price below or equal to bid price. These options should have been filtered out by the expiry filter. Please check the enriched day data for details."

    for expiry_id in unique_expiry_ids:
        group = data.loc[expiry_ids == expiry_id].sort_values("pure_strike", kind="stable").reset_index(drop=True)
        grouped_frames.append(group)
        expiries.append(float(group["tte_y"].iloc[0]))
        expiries_d.append(group["expiry"].iloc[0])
        is_ams.append(group["is_am"].iloc[0])
        strikes.append(group["pure_strike"].to_numpy(dtype=np.float64))
        bids.append(group["pure_bid_price"].to_numpy(dtype=np.float64))
        asks.append(group["pure_ask_price"].to_numpy(dtype=np.float64))

    if len(expiries) > 1 and np.min( np.diff(expiries) ) <= 0:
        text = ""
        for xid, expiry, date, is_am, ks in zip(unique_expiry_ids, expiries, expiries_d, is_ams, strikes, strict=True):
            text += f"Expiry ID {xid} has expiry {expiry} on date {date} (AM: {is_am}) with {len(ks)} strikes\n"
        warnings.warn("*** Error:\n"+text)
        assert np.min( np.diff(expiries) ) > 0, f"{ticker} {d}: expiries are expected to be strictly increasing."
    return unique_expiry_ids, grouped_frames, np.asarray(expiries, dtype=np.float64), strikes, bids, asks


#: Fit settings of the WIDB benchmark data per smoothness (None is the linear surface); see :func:`fit_config`.
FIT_SETTINGS = {
    None: dict(mid_fit_weight=1.),                                                      # mid fit: as good as the bid/ask fit here, and faster
    0.1:  dict(mid_fit_weight=0.01, reweight_max_iter=4, reweight_min_within=0.9),      # bid/ask fit, reweighted on the few days below 90%
    0.25: dict(mid_fit_weight=1., reweight_max_iter=4, reweight_min_within=0.75),       # mid fit, reweighted on days below 75%
}


def fit_config(smoothness: float | None = None, **overrides) -> MkArbFree:
    """
    The fit configuration of the WIDB benchmark data for a smoothness level.

    The stored fits are identified by their configuration, so the batch command, the fit statistics and any reader
    must use the same one: ``arb_free_model_day("SPX", d, mk_arb_free=fit_config(0.1))``. The settings per smoothness
    are in :data:`FIT_SETTINGS`; a smoothness not listed there uses the settings of 0.1. ``overrides`` replace
    individual :class:`MkArbFree` fields, for example ``timeout_seconds``.
    """
    smoothness = None if smoothness is None or smoothness == 0. else float(smoothness)
    settings   = FIT_SETTINGS.get(smoothness, FIT_SETTINGS[0.1])
    return MkArbFree(**( dict(smoothness=smoothness) | settings | { k: v for k, v in overrides.items() if v is not None } ))


#: A day fit with fewer than this share of quotes within bid/ask is a failure: it raises and is not stored.
FAIL_MIN_WITHIN = 0.25


def fit_model(ticker: str, d: dt.date, data: pd.DataFrame, mk_arb_free: MkArbFree, verbose: Context = Context.quiet) -> dict:
    """Fit ``mk_arb_free`` to enriched rows and return the model with its fit statistics.

    Returns a dictionary suitable for HDF5 storage:

    * ``empty``: whether no expiry could be fitted (then ``model`` is absent).
    * ``model``: :meth:`ArbFreePricer.to_dict`; restore with :meth:`ArbFreePricer.from_dict`.
    * ``stats``: fit statistics on all input quotes, including strikes the fitter masked:
      ``num_options``, ``num_input_expiries``, ``num_expiries``, ``dropped_expiry_ids``,
      ``num_outside`` and ``fraction_outside`` (outside bid/ask), ``mean_excess`` and ``median_excess``
      (conditional on being outside, in half-spreads), ``run_time_expiry`` and ``run_time_surface`` (seconds),
      ``num_surface_fits`` (above 1 if the surface fit was reweighted), ``within_first_fit`` and ``within_kept_fit`` (share of the quotes of the
      retained expiries within bid/ask after the first surface fit and in the fit kept; the gain of the reweighting is their difference).
      Fits stored before these fields existed lack them.

    The fit fails with :class:`RuntimeError` if the fitter finds no point which satisfies its constraints within
    numerical tolerance, or if fewer than ``FAIL_MIN_WITHIN`` of the quotes end up within bid/ask.
    """
    unique_expiry_ids, _, expiries, strikes, bids, asks = _market_groups(ticker, d, data)
    info  = {}
    model = mk_arb_free(expiries=expiries, strikes=strikes, bids=bids, asks=asks,
                        message_context=lambda: f"{ticker} {d}", info=info, verbose=verbose)
    kept = [] if model.input_index is None else [int(i) for i in model.input_index]
    stats = dict(
        num_options        = int(sum(len(k) for k in strikes)),
        num_input_expiries = int(len(expiries)),
        num_expiries       = int(len(model.expiries)),
        dropped_expiry_ids = np.asarray([unique_expiry_ids[i] for i in range(len(expiries)) if i not in kept], dtype=np.int64),
        run_time_expiry    = float(model.run_time_expiry or 0.),
        run_time_surface   = float(model.run_time_surface or 0.),
        num_surface_fits   = int(info.get("num_surface_fits", 0)),
        within_first_fit   = float(info.get("within_first_fit", np.nan)),
        within_kept_fit    = float(info.get("within_kept_fit", np.nan)),
    )
    if len(model.expiries) == 0:
        return dict(empty=True, stats=stats | dict(num_outside=0, fraction_outside=0., mean_excess=0., median_excess=0.))
    fit = model.compute_market_fit(expiries=expiries, strikes=strikes, bids=bids, asks=asks, and_vols=False)
    errors = np.concatenate(fit.fit_errs)
    stats |= dict(num_outside=int((errors > 0.).sum()), fraction_outside=float(fit.pcnt_fit),
                  mean_excess=float(fit.mean_err), median_excess=float(fit.median_err))
    within = 1. - stats["fraction_outside"]
    if within < FAIL_MIN_WITHIN:
        raise RuntimeError(f"{ticker} {d}: fit failed: only {within*100.:.1f}% of quotes are within bid/ask, below the minimum of {FAIL_MIN_WITHIN*100.:g}%.")
    return dict(empty=False, model=model.to_dict(), stats=stats)


def _model_uid(ticker, d, raw_day_filter, expiry_filter, mk_arb_free) -> str:
    return (
        f"model/{named_unique_filename48_8(f'{str(expiry_filter)},{str(raw_day_filter)},{str(mk_arb_free)}', expiry_filter, raw_day_filter, mk_arb_free)}"
        f"/{ticker}/{fmt_date(d)}"
    )

@_processing(fmt=SubDir.PYTREE_HDF5).cache(
    "0.1",
    dependencies=[enrich_day, MkArbFree],
    uid=_model_uid,
    exclude_args=["verbose", "enriched_data", "raise_if_bad_day", "refresh_cache"],
)
def arb_free_model_day(
    ticker: str,
    d: dt.date,
    enriched_data: pd.DataFrame | None = None,
    *,
    raw_day_filter: RawDayFilter = RawDayFilter(),
    expiry_filter: ExpiryFilter = ExpiryFilter(),
    mk_arb_free: MkArbFree = fit_config(),
    override_cache_mode: CacheMode | None = None,
    raise_if_bad_day: bool = True,
    verbose: Context = Context.all,
) -> dict:
    """
    Fitted arbitrage-free model and fit statistics for the full cleaned book of one WIDB day.

    This is the cached fit behind :func:`mk_arb_free_day`. See :func:`fit_model` for the returned
    dictionary; ``ArbFreePricer.from_dict(result["model"])`` restores the pricer.
    """
    if enriched_data is None:
        enriched_data = enrich_day(ticker, d, raw_day_filter=raw_day_filter, expiry_filter=expiry_filter,
                                   override_cache_mode=override_cache_mode, raise_if_bad_day=raise_if_bad_day, verbose=verbose)
    if enriched_data is None or enriched_data.empty:
        return dict(empty=True, stats=dict(num_options=0, num_input_expiries=0, num_expiries=0,
                                           dropped_expiry_ids=np.zeros((0,), dtype=np.int64), run_time_expiry=0., run_time_surface=0.,
                                           num_outside=0, fraction_outside=0., mean_excess=0., median_excess=0.))
    return fit_model(ticker, d, restore_object_strings(enriched_data, SCHEMA_ENRICHED_DAY), mk_arb_free, verbose)


def _uid(ticker, d, raw_day_filter, expiry_filter, mk_arb_free) -> str:
    return (
        f"arbfree/{named_unique_filename48_8(f'{str(expiry_filter)},{str(raw_day_filter)},{str(mk_arb_free)}', expiry_filter, raw_day_filter, mk_arb_free)}"
        f"/{ticker}/{fmt_date(d)}"
    )

@_processing(fmt=SubDir.PANDAS_PARQUET).cache(
    "0.63",
    dependencies=[enrich_day, MkArbFree],
    uid=_uid,
    exclude_args=["verbose", "enriched_data", "raise_if_bad_day", "refresh_cache"],
)
def mk_arb_free_day(
    ticker: str,
    d: dt.date,
    enriched_data: pd.DataFrame | None = None,
    *,
    raw_day_filter: RawDayFilter = RawDayFilter(),
    expiry_filter: ExpiryFilter = ExpiryFilter(),
    mk_arb_free: MkArbFree|None = fit_config(),
    override_cache_mode: CacheMode | None = None,
    raise_if_bad_day: bool = True,
    verbose: Context = Context.all,
) -> pd.DataFrame:
    """
    Generate an arbitrage-free fit for a single enriched WIDB day.

    The returned DataFrame keeps the full input-strike rows for retained expiries
    and adds mask/fitted-price/Greek columns aligned to those input strikes.
    Expiries dropped by MkArbFree are removed from the returned frame; masked strikes of retained expiries are kept
    and marked by ``mask_arb_free``.
    The underlying mechanism is described in detail in :class:`MkArbFree`.

    The schema of the data frame returned depend on the settings in ``mk_arb_free.no_arb_mode``.
    
    * ``expiry``: the dataframe has schema :data:`SCHEMA_ARB_FREE_DAY_EXPIRY`. which includes all columns :data:`SCHEMA_ENRICHED_DAY` plus the following additional columns:

      - ``mask_arb_free``: boolean mask indicating which strikes are active in the fit (True) or were masked (False).
      - ``pure_fit1_price``: fitted arbitrage-free price within bid/ask where ``mask_arb_free`` is True.
      - ``pure_fit1_delta``, ``pure_fit1_gamma``, ``pure_fit1_vega``, ``pure_fit1_theta``, ``pure_fit1_dk``: Greeks corresponding to ``pure_fit1_price``.
    
    * ``surface``: the dataframe has schema :data:`SCHEMA_ARB_FREE_DAY_SURFACE`, which includes all columns from ``SCHEMA_ARB_FREE_DAY_EXPIRY`` plus:
      
      - ``pure_fitX_price``: price of the arbitrage-free surface. For the linear surface, existence of a ``fitX`` within bid/ask is, up to machine precision, equivalent to the market being free of arbitrage.
      - ``pure_fitX_delta``, ``pure_fitX_gamma``, ``pure_fitX_vega``, ``pure_fitX_theta``, ``pure_fitX_dk``: Greeks corresponding to ``pure_fitX_price``.
    
    Returns
    -------
    Result: :class:`pandas.DataFrame`
        The frame is empty if ``raise_if_bad_day`` is False and the day is listed in :data:`bad.BAD`.
    """
    if not enriched_data is None:
        verify_inp( isinstance(enriched_data, pd.DataFrame), f"{ticker} {d}: expected 'enriched_data' to be a pandas DataFrame or None, got {type(enriched_data)}.")
        data = enriched_data
    else:
        data = enrich_day(
                    ticker,
                    d,
                    raw_day_filter=raw_day_filter,
                    expiry_filter=expiry_filter,
                    override_cache_mode=override_cache_mode,
                    raise_if_bad_day=raise_if_bad_day,
                    verbose=verbose,
                )
        if data is None:
            assert raise_if_bad_day, "Internal error: empty data should only be returned when 'raise_if_bad_day' is False. Please check the enriched day data for details."
            return None
        del enriched_data

    if mk_arb_free is None:
        return data

    verify_inp( mk_arb_free.no_arb_mode in ['expiry', 'surface'], lambda: f"{ticker} {d}: arb_free_day.no_arb_mode must be 'surface' or 'expiry'; found no_arb_mode '{mk_arb_free.no_arb_mode}'." )
    mode_surface = mk_arb_free.no_arb_mode == 'surface'
    expected_schema = SCHEMA_ARB_FREE_DAY_SURFACE if mode_surface else SCHEMA_ARB_FREE_DAY_EXPIRY

    if data.empty:
        return create_empty_df(expected_schema)
    data = restore_object_strings(data, SCHEMA_ENRICHED_DAY)
    verify_schema(data, SCHEMA_ENRICHED_DAY, lambda: f"{ticker} {d}")

    fitted = arb_free_model_day(ticker, d, enriched_data=data, raw_day_filter=raw_day_filter, expiry_filter=expiry_filter,
                                mk_arb_free=mk_arb_free, override_cache_mode=override_cache_mode,
                                raise_if_bad_day=raise_if_bad_day, verbose=verbose(1))
    return fitted_rows(ticker, d, data, fitted, mode_surface=mode_surface, verbose=verbose)


def fitted_rows(ticker: str, d: dt.date, data: pd.DataFrame, fitted: dict, *, mode_surface: bool, verbose: Context = Context.quiet) -> pd.DataFrame:
    """Align a fitted model (see :func:`fit_model`) to the enriched rows it was fitted to."""
    tme = verbose.timer()
    expected_schema = SCHEMA_ARB_FREE_DAY_SURFACE if mode_surface else SCHEMA_ARB_FREE_DAY_EXPIRY
    if fitted["empty"]:
        return create_empty_df(expected_schema)
    arb_result = ArbFreePricer.from_dict(fitted["model"])
    unique_expiry_ids, grouped_frames, _, _, _, _ = _market_groups(ticker, d, data)

    if len(arb_result.expiries) == 0:
        verbose.write(lambda: f"{ticker} {d}: MkArbFree dropped all expiries. This took {tme}.")
        return create_empty_df(expected_schema)

    fit1_all = arb_result.fits1
    assert not fit1_all is None, f"Internal error: {ticker} {d}: MkArbFree returned None for fits; expected arrays of shape (num_expiries, num_strikes_per_expiry)."

    if mode_surface:
        fitx_all = arb_result.fitsX
        assert not fitx_all is None, f"Internal error: {ticker} {d}: MkArbFree returned None for fitsX; expected arrays of shape (num_expiries, num_strikes_per_expiry)."
    else:
        fitx_all = None

    result_frames: list[pd.DataFrame] = []
    dropped_strikes = 0
    output_indices = list(arb_result.input_index) if arb_result.input_index is not None else slice(None)

    for output_index, source_index in enumerate(output_indices):
        group = grouped_frames[source_index].copy()
        pure_strike = group["pure_strike"].to_numpy(dtype=np.float64)
        mask_t = np.asarray(arb_result.masks[output_index], dtype=bool)
        fit1_t = np.asarray(fit1_all[output_index], dtype=np.float64)
        fitx_t = np.asarray(fitx_all[output_index], dtype=np.float64) if mode_surface else None

        assert mask_t.shape == pure_strike.shape,  f"Internal error: {ticker} {d}: arb mask shape {mask_t.shape} does not match strike shape {pure_strike.shape}."
        assert fit1_t.shape == pure_strike.shape, f"Internal error: {ticker} {d}: fit1 shape {fit1_t.shape} does not match strike shape {pure_strike.shape}."
        if mode_surface:
            assert fitx_t.shape == pure_strike.shape, f"Internal error: {ticker} {d}: fitX shape {fitx_t.shape} does not match strike shape {pure_strike.shape}."

        sqrt_t    = math.sqrt(float(arb_result.expiries[output_index]))
        fit1_vols = bs.implied(pure_strike, fit1_t, sqrtT=sqrt_t, eps=_IMPLIED_VOL_CALC_EPS)
        fitx_vols = bs.implied(pure_strike, fitx_t, sqrtT=sqrt_t, eps=_IMPLIED_VOL_CALC_EPS) if mode_surface else None
        fit1_greeks = bs(
            k=pure_strike   ,
            vol=fit1_vols,
            sqrtT=sqrt_t,
            eps=_GREEK_CALC_EPS,
            what=bs.PRICE | bs.DELTA | bs.GAMMA | bs.VEGA | bs.THETA | bs.DK,
        )
        fitx_greeks = bs(
            k=pure_strike,
            vol=fitx_vols,
            sqrtT=sqrt_t,
            eps=_GREEK_CALC_EPS,
            what=bs.PRICE | bs.DELTA | bs.GAMMA | bs.VEGA | bs.THETA | bs.DK,
        ) if mode_surface else None

        group["mask_arb_free"] = mask_t.astype(bool)
        group["fit1_vol"] = fit1_vols.astype(np.float32, copy=False)
        group["pure_fit1_price"] = fit1_t.astype(np.float32, copy=False)
        for greek_name, values in fit1_greeks.items():
            group[f"pure_fit1_{greek_name}"] = np.asarray(values, dtype=np.float32)

        if mode_surface:
            group["fitX_vol"] = fitx_vols.astype(np.float32, copy=False)
            group["pure_fitX_price"] = fitx_t.astype(np.float32, copy=False)
            for greek_name, values in fitx_greeks.items():
                group[f"pure_fitX_{greek_name}"] = np.asarray(values, dtype=np.float32)

        dropped_strikes += int((~mask_t).sum())
        result_frames.append(group)

    result = pd.concat(result_frames, axis=0, ignore_index=True)
    result = result.sort_values(["expiry_id", "pure_strike"], kind="stable", ignore_index=True)

    for column, dtype in expected_schema.items():
        if result[column].dtype != dtype:
            result[column] = result[column].astype(dtype)

    verify_schema(result, expected_schema, lambda: f"{ticker} {d}")

    for column in ENRICHED_PER_DAY_FIELDS:
        if result[column].nunique() != 1:
            raise RuntimeError(
                f"Internal error: {ticker} {d}: arb-free DataFrame column '{column}' is expected to have exactly one unique value. Found values: {fmt_list(result[column].unique())}."
            )

    for column in ENRICHED_PER_EXPIRY_FIELDS:
        values_per_expiry = result.groupby("expiry_id")[column].nunique()
        if (values_per_expiry != 1).any():
            raise RuntimeError(
                f"Internal error: {ticker} {d}: arb-free DataFrame column '{column}' is expected to have exactly one unique value per expiry. Found expiries with multiple values: {fmt_list(values_per_expiry[values_per_expiry != 1].index.tolist())}."
            )


    remaining_expiries = sorted( result['expiry'].unique() )
    dropped_expiries   = len(unique_expiry_ids) - len(output_indices)
    verbose.write( lambda: f"{ticker} {d}: generated arbitrage-free price surface. Dropped {dropped_expiries} expiries and {dropped_strikes} strikes of the remaining expiries from "+\
                           f"{remaining_expiries[0]} to {remaining_expiries[-1]}. This took {tme}.")
    result.attrs['arb_free_timing'] = tme.seconds
    return result


# ================================================================
# Command-line interface
# ================================================================

import click

from openqdata.widb import _cli_defaults

#: Environment variables which limit the numerical threads of a worker process.
THREAD_VARIABLES = ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "RAYON_NUM_THREADS")


def timing_table(passes: list[dict]) -> str:
    """Markdown table of the passes of one batch run: one row per option set, smoothness and time limit."""
    lines = ["| Ticker | Option set | Smoothness | Time limit (s) | Days | Failed | Wall time | Worker time |",
             "|---|---|---:|---:|---:|---:|---:|---:|"]
    for r in passes:
        lines.append(f"| {r['ticker']} | {r['population']} | {0 if r['smoothness'] is None else r['smoothness']:g} | {r['timeout_seconds']:g} | "
                     f"{r['days']:,} | {r['failed']:,} | {r['wall_seconds']/3600.:.2f} h | {r['worker_seconds']/3600.:.2f} h |")
    return "\n".join(lines) + "\n"


@click.command()
@click.argument("tickers", nargs=-1, required=True)
@click.option("--period",nargs=2, type=click.DateTime(formats=["%Y-%m-%d"]), default=_cli_defaults.period, metavar="START END", help="Period YYYY-MM-DD YYYY-MM-DD")
@click.option("--date", "only_dates", type=click.DateTime(formats=["%Y-%m-%d"]), multiple=True, help="Fit only this date instead of a period; repeat for several")
@click.option('--population', 'populations', type=click.Choice(["all", "flt"]), multiple=True, default=("all",), show_default=True,
              help="Option set to fit; repeat for several. 'all': the full book. 'flt': the reduced set (at most 1,000 options; much faster)")
@click.option('--smoothness', 'smoothnesses', type=float, multiple=True, default=(0.,), show_default=True,
              help="SANOS smoothness eta (e.g. 0.1, 0.25), 0 for the linear surface; repeat for several")
@click.option('--mid-fit-weight', 'mid_fit_weight', type=float, default=None,
              help="Weight w of the distance from the mid in the fit; 1 is a pure mid fit, a small value fits to the bid/ask  [default: the benchmark setting of the smoothness]")
@click.option('--reweight-max-iter', 'reweight_max_iter', type=int, default=None,
              help="Maximum number of surface fits per day; above 1 the fit is repeated with reweighted quotes  [default: the benchmark setting of the smoothness]")
@click.option('--reweight-min-within', 'reweight_min_within', type=float, default=None,
              help="Reweighting stops once this share of quotes is within bid/ask  [default: the benchmark setting of the smoothness]")
@click.option('--timeout-seconds', 'timeouts', type=float, multiple=True, default=(MkArbFree.timeout_seconds,), show_default=True,
              help="Solver time limit per fit; repeat with longer limits to retry the days which failed")
@click.option('--exclude-halfdays', 'exclude_halfdays', is_flag=True, help="Exclude NYSE early-close days (included by default)")
@click.option('--newest-first', 'newest_first', is_flag=True, help="Fit the most recent days first")
@click.option('--workers', default=_cli_defaults.workers, help='Number of workers', type=int)
@click.option('--threads', default=2, show_default=True, type=int, help="Numerical threads per worker; workers x threads should not exceed the number of cores")
@click.option('--threading', is_flag=True, help="Use only threading, no multiprocessing")
@click.option('--refresh', is_flag=True, help="Recompute and overwrite existing fits; their inputs (cleaned days, the reduced-set selection) are read from the cache")
@click.option('--refresh-selection', 'refresh_selection', is_flag=True, help="With --refresh and the reduced set: first refit the linear full-book fit the selection is made from")
@click.option('--liquidity', type=click.Choice(["open_interest", "traded", "quotes"]), default="open_interest", show_default=True,
              help="Expiry filter of the full book: what makes a strike count as live; 'traded' counts traded strikes. The reduced set always uses REDUCED_SET_FILTER")
@click.option('--forward-weighting', 'forward_weighting', type=click.Choice(["kernel", "spread"]), default="kernel", show_default=True,
              help="Expiry filter: weights of the implied forward; 'spread' weights by the parity spread alone")
@click.option('--report', type=click.Path(dir_okay=False), default=None, help="Write the timing table of this run to this Markdown file")
def main(tickers : list[str],
        period : list[dt.datetime],
        only_dates : tuple[dt.datetime, ...],
        populations : tuple[str, ...],
        smoothnesses : tuple[float, ...],
        mid_fit_weight : float | None,
        reweight_max_iter : int | None,
        reweight_min_within : float | None,
        timeouts : tuple[float, ...],
        exclude_halfdays : bool,
        newest_first : bool,
        workers : int,
        threads : int,
        threading : bool,
        refresh : bool,
        refresh_selection : bool,
        liquidity : str,
        forward_weighting : str,
        report : str | None,
        ):
    """
    Fit arbitrage-free surfaces for every business day of a period, or for given dates, and store fitted rows, models and fit statistics.

    Every combination of ticker, option set and smoothness is one pass over the period, in the order given.
    Completed days are read from the cache, so an interrupted run resumes where it stopped.
    A day that fails does not stop the run. With several time limits, the days which failed are fitted again with
    the next limit. Every remaining failure is reported at the end and the command exits with status 1.
    """
    verify_inp( len(tickers) > 0, "At least one ticker must be specified")
    verify_inp( period is not None and len(period) == 2, "A start and end date must be specified")
    verify_inp( all( t > 0. for t in timeouts ), lambda: f"Time limits must be positive, found {fmt_list(timeouts)}")
    verify_inp( threads > 0, lambda: f"'threads' must be positive, found {threads}")
    verify_inp( refresh or not refresh_selection, lambda: "--refresh-selection requires --refresh")

    import os
    import sys
    import time
    import traceback
    from pathlib import Path

    from cdxcore.jcpool import JCPool

    from openqdata.biz_calendar import DateRange, to_date
    from openqdata.pool import PoolConfig
    from openqdata.widb.bad import BAD
    from openqdata.widb.options_filter import OptionsFilter
    from openqdata.widb.sanos import _selected, fit_sanos_day, fit_sanos_model_day

    # worker processes inherit the environment: without a limit each one starts a thread per core
    for name in THREAD_VARIABLES:
        os.environ[name] = str(threads)

    start, end         = period
    date_range         = DateRange(start=to_date(start), end=to_date(end), exclude_half_days=exclude_halfdays)
    pool_config        = PoolConfig(num_workers=workers, threading=threading)
    raw_day_filter     = RawDayFilter()
    expiry_filter      = ExpiryFilter(liquidity=liquidity, forward_weighting=forward_weighting)
    if only_dates:
        start, end     = min(only_dates), max(only_dates)
        date_range     = DateRange(start=to_date(start), end=to_date(end), exclude_half_days=False)
        dates          = sorted( ( set(to_date(d) for d in only_dates) & set(date_range.get_business_days()) ) - set(BAD.DAYS_ALL) )
    else:
        dates          = sorted( set(date_range.get_business_days()) - set(BAD.DAYS_ALL) )

    verbose = Context.all
    verbose.write(lambda: f"Fitting {fmt_list(tickers)} from {fmt_date(start)} to {fmt_date(end)} {'excluding' if date_range.exclude_half_days else 'including'} half days: {len(dates)} business days.")
    verbose.report(1,lambda: f"Option sets {fmt_list(populations)}; smoothness {fmt_list(smoothnesses)}; solver time limits {fmt_list(timeouts)}s")
    verbose.report(1,lambda: f"Raw Day Filter: {raw_day_filter}")
    verbose.report(1,lambda: f"Expiry filter: {expiry_filter}")
    verbose.report(1,lambda: f"Pool config: {pool_config}, {threads} numerical threads per worker")

    pool   = JCPool(num_workers=pool_config.num_workers, threading=pool_config.threading)
    passes : list[dict] = []
    failures : list[tuple[str, str, float, dt.date, str]] = []

    def processing( *, ticker, d, population, mk_arb_free, cache_mode ):
        # Returns the time taken and the error, None on success: one bad day must not stop the run.
        t0 = time.time()
        try:
            # the reduced set keeps the cleaning of the SANOS paper; --liquidity and --forward-weighting apply to the full book
            common = dict(raw_day_filter=raw_day_filter, expiry_filter=expiry_filter if population == "all" else REDUCED_SET_FILTER,
                          raise_if_bad_day=False, verbose=Context.quiet)
            if cache_mode != "update":
                kwargs = dict(override_cache_mode=cache_mode, cache_generate_only=True, **common)
                if population == "all":
                    arb_free_model_day( ticker, d, mk_arb_free=mk_arb_free, **kwargs )
                    mk_arb_free_day( ticker, d, mk_arb_free=mk_arb_free, **kwargs )
                else:
                    fit_sanos_model_day( ticker, d, mk_arb_free, **kwargs )
                    fit_sanos_day( ticker, d, mk_arb_free, **kwargs )
            else:
                # A refresh recomputes the fit only, once: the inputs are read from the cache and passed in, so that
                # "update" does not reach them, and the rows function refits and stores the model it uses.
                if population == "all":
                    enriched = enrich_day( ticker, d, override_cache_mode="on", **common )
                    mk_arb_free_day( ticker, d, enriched_data=enriched, mk_arb_free=mk_arb_free, override_cache_mode="update",
                                     cache_generate_only=True, **common )
                else:
                    if refresh_selection:
                        # the reduced set is selected from the linear full-book fit: refit it first, from the cached cleaned day
                        enriched = enrich_day( ticker, d, override_cache_mode="on", **common )
                        mk_arb_free_day( ticker, d, enriched_data=enriched, mk_arb_free=fit_config(timeout_seconds=mk_arb_free.timeout_seconds),
                                         override_cache_mode="update", cache_generate_only=True, **common )
                    selected = _selected( ticker, d, mk_arb_free, raw_day_filter, REDUCED_SET_FILTER, OptionsFilter(normalize=False),
                                          False, "on", Context.quiet )
                    fit_sanos_day( ticker, d, mk_arb_free, selected=selected, override_cache_mode="update",
                                   cache_generate_only=True, **common )
            return dict(seconds=time.time() - t0, error=None)
        except Exception as error:
            return dict(seconds=time.time() - t0, error=f"{type(error).__name__}: {error}\n{traceback.format_exc()}")

    for ticker in tickers:
        for population in populations:
            for smoothness in smoothnesses:
                todo, failed = sorted(dates, reverse=newest_first), {}
                for attempt, timeout_seconds in enumerate(timeouts):
                    mk_arb_free = fit_config(smoothness, timeout_seconds=timeout_seconds, mid_fit_weight=mid_fit_weight,
                                             reweight_max_iter=reweight_max_iter, reweight_min_within=reweight_min_within)
                    # the retries take only the failed days; a refresh stays a refresh, so that a day whose refresh failed part-way
                    # (for example in the selection refit) is not accepted from the old caches
                    cache_mode  = "update" if refresh else "on"
                    label       = f"{ticker} '{population}' smoothness {0 if mk_arb_free.smoothness is None else mk_arb_free.smoothness:g}, time limit {timeout_seconds:g}s"
                    failed, worker_seconds = {}, 0.
                    with verbose.write_t(lambda: f"\r{label}: {len(todo)} days:", end='') as tme:
                        cnt = 0
                        jobs = { d: pool.delayed(processing)(ticker=ticker, d=d, population=population, mk_arb_free=mk_arb_free, cache_mode=cache_mode) for d in todo }
                        for d, result in pool.parallel( jobs ):
                            cnt += 1
                            worker_seconds += result['seconds']
                            error = result['error']
                            if error is not None:
                                failed[d] = error
                                verbose.write(f"\r*** FAILED {ticker} {fmt_date(d)}: {error.splitlines()[0]}")
                            if tme.interval_test(1.):
                                verbose.write(f"\r{label}: day {cnt}/{len(todo)} {fmt_date(d)}; {len(failed)} failed. So far this took {tme}...", end='')
                        verbose.write(f"\r{label}: {len(todo)} days, {len(failed)} failed. This took {tme}.")
                        passes.append(dict(ticker=ticker, population=population, smoothness=mk_arb_free.smoothness, timeout_seconds=timeout_seconds,
                                           days=len(todo), failed=len(failed), wall_seconds=tme.seconds, worker_seconds=worker_seconds))
                    if report is not None:
                        Path(report).write_text(timing_table(passes))      # kept up to date: a long run can be read while it runs
                    if not failed:
                        break
                    todo = sorted(failed, reverse=newest_first)
                failures += [ (ticker, population, smoothness, d, error) for d, error in failed.items() ]

    verbose.write(timing_table(passes))
    if failures:
        verbose.write(f"*** {len(failures)} day(s) FAILED and have no fit:")
        for ticker, population, smoothness, d, error in failures:
            verbose.write(f"*** {ticker} '{population}' smoothness {smoothness:g} {fmt_date(d)}: {error}")
        sys.exit(1)
    verbose.write("All passes completed without failures.")

if __name__ == "__main__":
    main()
