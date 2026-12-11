"""Daily fits, linear or SANOS, to the reduced set: at most 1,000 options selected from the linearly fitted full book."""
from __future__ import annotations

import datetime as dt

import pandas as pd
from cdxcore.subdir import CacheMode, SubDir
from cdxcore.uniquehash import named_unique_filename48_8
from cdxcore.util import verify_inp
from cdxcore.verbose import Context

from openqdata import env
from openqdata.arbfree.arbfree import MkArbFree
from openqdata.widb.arbfree import (
    arb_free_model_day,
    fit_config,
    fit_model,
    fitted_rows,
    mk_arb_free_day,
)
from openqdata.widb.day import (
    REDUCED_SET_FILTER,
    SCHEMA_ENRICHED_DAY,
    ExpiryFilter,
    RawDayFilter,
)
from openqdata.widb.options_filter import OptionsFilter, filter_options_day

_processing = env.locations("arbfree").processed


def _uid(kind):
    return lambda ticker, d, raw_day_filter, expiry_filter, sanos, options_filter: (
        f"{kind}/{named_unique_filename48_8(f'{raw_day_filter},{expiry_filter},{options_filter}', raw_day_filter, expiry_filter, options_filter)}/"
        f"{named_unique_filename48_8(str(sanos), sanos)}/{ticker}/{d}")


def _selected(ticker, d, sanos, raw_day_filter, expiry_filter, options_filter, raise_if_bad_day, override_cache_mode, verbose):
    """The reduced set: the benchmark linear fit of the full book (:func:`fit_config`), filtered by ``options_filter``."""
    verify_inp(not options_filter.normalize, lambda: "Fits to the reduced set require native coordinates: use OptionsFilter(normalize=False)")
    return filter_options_day(ticker, d, raw_day_filter=raw_day_filter,
                              expiry_filter=expiry_filter, mk_arb_free=fit_config(timeout_seconds=sanos.timeout_seconds),
                              options_filter=options_filter, raise_if_bad_day=raise_if_bad_day,
                              override_cache_mode=override_cache_mode, verbose=verbose)


@_processing(fmt=SubDir.PYTREE_HDF5).cache(
    "0.1", dependencies=[mk_arb_free_day, filter_options_day, MkArbFree],
    uid=_uid("fit_sanos_model_day"), exclude_args=["verbose", "raise_if_bad_day", "selected"],
)
def fit_sanos_model_day(ticker: str, d: dt.date, sanos: MkArbFree, *,
                        selected: pd.DataFrame | None = None,
                        raw_day_filter: RawDayFilter = RawDayFilter(),
                        expiry_filter: ExpiryFilter = REDUCED_SET_FILTER,
                        options_filter: OptionsFilter = OptionsFilter(normalize=False),
                        raise_if_bad_day: bool = True,
                        override_cache_mode: CacheMode | None = None,
                        verbose: Context = Context.all) -> dict:
    """Fitted model and fit statistics for the reduced set of one WIDB day.

    This is the cached fit behind :func:`fit_sanos_day`; see :func:`openqdata.widb.arbfree.fit_model`
    for the returned dictionary. ``selected`` optionally supplies the already computed selection.
    """
    if selected is None:
        selected = _selected(ticker, d, sanos, raw_day_filter, expiry_filter, options_filter, raise_if_bad_day, override_cache_mode, verbose)
    if selected is None or selected.empty:
        return arb_free_model_day.__wrapped__(ticker, d, enriched_data=pd.DataFrame(columns=list(SCHEMA_ENRICHED_DAY)), verbose=verbose)
    return fit_model(ticker, d, selected.loc[:, list(SCHEMA_ENRICHED_DAY)], sanos, verbose)


@_processing(fmt=SubDir.PANDAS_PARQUET).cache(
    "0.2", dependencies=[mk_arb_free_day, filter_options_day, MkArbFree],
    uid=_uid("fit_sanos_day"), exclude_args=["verbose", "raise_if_bad_day", "selected"],
)
def fit_sanos_day(ticker: str, d: dt.date, sanos: MkArbFree, *,
                  selected: pd.DataFrame | None = None,
                  raw_day_filter: RawDayFilter = RawDayFilter(),
                  expiry_filter: ExpiryFilter = REDUCED_SET_FILTER,
                  options_filter: OptionsFilter = OptionsFilter(normalize=False),
                  raise_if_bad_day: bool = True,
                  override_cache_mode: CacheMode | None = None,
                  verbose: Context = Context.all) -> pd.DataFrame:
    """Fitted rows of the reduced set of one WIDB day.

    The output has the standard daily fitted-row schema. Its cache includes the
    selection configuration, separately from full-book mk_arb_free_day entries.
    With cacheonly a missing entry raises before any processing or fitting.
    The fitted model itself is cached by :func:`fit_sanos_model_day`. ``selected`` optionally supplies the already
    computed selection, so that ``override_cache_mode`` does not reach the selection.
    """
    if selected is None:
        selected = _selected(ticker, d, sanos, raw_day_filter, expiry_filter, options_filter, raise_if_bad_day, override_cache_mode, verbose)
    if selected is None or selected.empty:
        return selected
    fitted = fit_sanos_model_day(ticker, d, sanos, selected=selected, raw_day_filter=raw_day_filter, expiry_filter=expiry_filter,
                                 options_filter=options_filter, raise_if_bad_day=raise_if_bad_day,
                                 override_cache_mode=override_cache_mode, verbose=verbose)
    return fitted_rows(ticker, d, selected.loc[:, list(SCHEMA_ENRICHED_DAY)], fitted,
                       mode_surface=sanos.no_arb_mode == "surface", verbose=verbose)


if __name__ == "__main__":
    from openqdata.cli import run_module
    run_module(globals())
