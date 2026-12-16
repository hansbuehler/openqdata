"""Shared helpers for reproducing the fit figures of the SANOS paper.

Paper: H. Buehler, "SANOS: Smooth strictly Arbitrage-free Non-parametric Option Surfaces",
arXiv:2601.11209v4.

Data come from cached WRDS OptionMetrics IvyDB (WIDB) days. Point ``OQ_DATA_RAW`` and
``OQ_DATA_PROCESSED`` (or ``OQ_DATA_ROOT``) at a data root holding those caches *before*
running a script. By default nothing is downloaded: every cached call runs with
``cacheonly``. Pass ``--live`` to allow WRDS downloads (requires ``WRDS_USERNAME``).
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

TICKER = "SPX"
MID_FIT_WEIGHT = 0.1      # MkArbFree mid-fit weight used for these figures
TIMEOUT_SECONDS = 600.    # generous solver limit for full-book fits


def base_parser(description: str) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("--out", type=Path, default=None,
                        help="Output directory (default: <processed>/paper/sanos-figures). Must be outside Git.")
    parser.add_argument("--live", action="store_true",
                        help="Allow provider downloads for missing caches (default: cache only).")
    parser.add_argument("--format", default=None, help="Override the output image format, e.g. png or pdf.")
    return parser


def output_dir(path: Path | None) -> Path:
    """Resolve and create the output directory; refuse locations inside this Git checkout."""
    from openqdata import env
    out = Path(path) if path is not None else Path(env.locations.processed.path) / "paper" / "sanos-figures"
    out = out.expanduser().resolve()
    repo = Path(__file__).resolve().parents[2]
    if out == repo or repo in out.parents:
        raise SystemExit(f"--out must be outside the repository checkout {repo}; found {out}")
    out.mkdir(parents=True, exist_ok=True)
    return out


def load_day(d: date, *, live: bool, expiry_filter=None) -> pd.DataFrame:
    """
    Return the cleaned and enriched WIDB day (the full book) for ``TICKER``.

    The default ``expiry_filter`` is ``REDUCED_SET_FILTER``, the trade-rule cleaning of the original analysis (expiries need traded strikes;
    spread-weighted forward), not the open-interest default of ``ExpiryFilter()``. The cached day is used for
    ``REDUCED_SET_FILTER`` and ``ExpiryFilter()``; any other filter enriches the cached raw day without storing
    the result, so no further cleaned data set is written.
    """
    from cdxcore.verbose import Context

    from openqdata.widb.day import (
        REDUCED_SET_FILTER,
        ExpiryFilter,
        RawDayFilter,
        collect_raw_day,
        enrich_day,
    )
    mode = None if live else "cacheonly"
    expiry_filter = REDUCED_SET_FILTER if expiry_filter is None else expiry_filter
    if expiry_filter in (REDUCED_SET_FILTER, ExpiryFilter()):
        return enrich_day(TICKER, d, raw_day_filter=RawDayFilter(), expiry_filter=expiry_filter,
                          override_cache_mode=mode, verbose=Context.quiet)
    raw = collect_raw_day(TICKER, d, RawDayFilter(), override_cache_mode=mode, verbose=Context.quiet)
    return enrich_day(TICKER, d, raw_data=raw, raw_day_filter=RawDayFilter(), expiry_filter=expiry_filter,
                      override_cache_mode="off", verbose=Context.quiet)


@dataclass
class Market:
    """Per-expiry pure (forward-normalized, undiscounted) call quotes, sorted by maturity."""
    day       : date
    expiries  : np.ndarray                                      # year fractions (business days / 252)
    bdte      : np.ndarray                                      # business days to expiry (AM: -0.8)
    cdte      : np.ndarray                                      # calendar days to expiry
    labels    : list[str] = field(default_factory=list)         # "YYYY-MM-DD AM|PM"
    strikes   : list[np.ndarray] = field(default_factory=list)
    bids      : list[np.ndarray] = field(default_factory=list)
    asks      : list[np.ndarray] = field(default_factory=list)
    bid_vols  : list[np.ndarray] = field(default_factory=list)
    ask_vols  : list[np.ndarray] = field(default_factory=list)

    @property
    def quotes(self) -> dict:
        return dict(expiries=self.expiries, strikes=self.strikes, bids=self.bids, asks=self.asks)

    @property
    def num_options(self) -> int:
        return sum(len(k) for k in self.strikes)

    def head(self, n: int) -> Market:
        """The first ``n`` expiries. A surface fitted to them is arbitrage-free on all of them."""
        return Market(self.day, self.expiries[:n], self.bdte[:n], self.cdte[:n], self.labels[:n],
                      self.strikes[:n], self.bids[:n], self.asks[:n], self.bid_vols[:n], self.ask_vols[:n])

    def index_of_calendar_dte(self, cdte: int, *, pm: bool = True) -> int:
        """Index of the expiry with ``cdte`` calendar days, preferring PM settlement."""
        hits = [t for t in range(len(self.expiries)) if self.cdte[t] == cdte]
        if not hits:
            raise LookupError(f"{self.day}: no expiry {cdte} calendar days out; available: {sorted(set(self.cdte.tolist()))}")
        preferred = [t for t in hits if self.labels[t].endswith("PM" if pm else "AM")]
        return (preferred or hits)[0]


def to_market(d: date, frame: pd.DataFrame) -> Market:
    """Split enriched rows into per-expiry arrays, each sorted by pure strike."""
    if frame.empty:
        raise ValueError(f"{d}: no quotes")
    groups = [g.sort_values("pure_strike", kind="stable") for _, g in frame.groupby("expiry_id", sort=False)]
    groups.sort(key=lambda g: float(g.tte_y.iloc[0]))
    expiry_dates = [pd.Timestamp(g.expiry.iloc[0]).date() for g in groups]
    market = Market(
        day      = d,
        expiries = np.array([float(g.tte_y.iloc[0]) for g in groups]),
        bdte     = np.array([float(g.bdte.iloc[0]) for g in groups]),
        cdte     = np.array([(x - d).days for x in expiry_dates]),
    )
    for g, x in zip(groups, expiry_dates):
        market.labels.append(f"{x} {'AM' if bool(g.is_am.iloc[0]) else 'PM'}")
        market.strikes.append(g.pure_strike.to_numpy(np.float64))
        market.bids.append(g.pure_bid_price.to_numpy(np.float64))
        market.asks.append(g.pure_ask_price.to_numpy(np.float64))
        market.bid_vols.append(g.bid_vol.to_numpy(np.float64))
        market.ask_vols.append(g.ask_vol.to_numpy(np.float64))
    assert len(np.unique(market.expiries)) == len(market.expiries), f"{d}: duplicate maturities across expiry ids"
    return market


def fit(market: Market, smoothness: float | None):
    """Fit an arbitrage-free surface; ``smoothness=None`` is the linear (DLV) model."""
    from cdxcore.verbose import Context

    from openqdata.arbfree.arbfree import MkArbFree
    config = MkArbFree(no_arb_mode="surface", smoothness=smoothness, mid_fit_weight=MID_FIT_WEIGHT,
                       timeout_seconds=TIMEOUT_SECONDS)
    return config(**market.quotes, message_context=lambda: f"{TICKER} {market.day}", verbose=Context.quiet)


def fit_summary(model, market: Market) -> str:
    """Fraction of options within bid/ask and the conditional median error (in half-spreads)."""
    result = model.compute_market_fit(**market.quotes, and_vols=False)
    return (f"{100. * (1. - result.pcnt_fit):.1f}% within bid/ask; median error of the others "
            f"{100. * result.median_err:.0f}% of half-spread; fit time "
            f"{(model.run_time_expiry or 0.) + (model.run_time_surface or 0.):.2f}s")
