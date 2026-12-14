"""Exercise real cleaning, selection, fitting and packing from synthetic observations.

Only provider retrieval is replaced. No processing function or optimizer is mocked.
"""
from __future__ import annotations

import os
import runpy
import subprocess
import sys
from dataclasses import replace
from datetime import date
from pathlib import Path
from textwrap import dedent

import numpy as np
import pandas as pd
import pytest
from cdxcore.subdir import SubDir
from cdxcore.uniquehash import named_unique_filename48_8
from cdxcore.verbose import Context

from openqdata.arbfree.arbfree import ArbFreePricer, MkArbFree
from openqdata.biz_calendar import DAYS_PER_YEAR, DateRange, count_business_days_between
from openqdata.pool import PoolConfig
from openqdata.widb import WIDBClient, arbfree, day, interpolate_zero_curve, timeseries
from openqdata.widb.arbfree import mk_arb_free_day
from openqdata.widb.day import (
    REDUCED_SET_FILTER,
    ExpiryFilter,
    RawDayFilter,
    collect_raw_day,
    enrich_day,
)
from openqdata.widb.options_filter import OptionsFilter, filter_options_day
from openqdata.widb.timeseries import TimeSeriesDefinition, build_time_series

_synthetic = runpy.run_path(str(Path(__file__).resolve().parents[1] / "stored_data/synthetic_widb.py"))
synthetic_day, call_price = _synthetic["provider_day"], _synthetic["call_price"]
TRADED_FILTER = ExpiryFilter(liquidity="traded", forward_weighting="spread")   # the trade rule, as for the reduced set
DAY = date(2005, 11, 21)
QUIET = Context.quiet


def test_options_filter_ids_follow_current_configuration():
    normalized = OptionsFilter()
    native = OptionsFilter(normalize=False)
    assert named_unique_filename48_8(str(normalized), normalized) != named_unique_filename48_8(str(native), native)


@pytest.fixture
def provider_inputs(monkeypatch, request: pytest.FixtureRequest) -> dict:
    """Replace provider retrieval with independently constructed analytic markets."""
    day = getattr(request, "param", DAY)
    inputs = synthetic_day(day)
    monkeypatch.setattr(WIDBClient, "lookup_secid", lambda self, ticker: 1)
    monkeypatch.setattr(WIDBClient, "options", lambda self, secid, d, **kw: synthetic_day(d)["quotes"])
    monkeypatch.setattr(WIDBClient, "forwards", lambda self, secid, d, **kw: synthetic_day(d)["forwards"])
    monkeypatch.setattr(WIDBClient, "zero_curve", lambda self, d, **kw: synthetic_day(d)["curve"])
    monkeypatch.setattr(WIDBClient, "spot_price", lambda self, secid, d, **kw: 200.)
    return inputs


# Deterministic fixture results, computed once per session; tests receive deep copies.
_computed: dict[str, tuple[pd.DataFrame, pd.DataFrame]] = {}


def _copies(frames: tuple[pd.DataFrame, pd.DataFrame]) -> tuple[pd.DataFrame, pd.DataFrame]:
    return tuple(frame.copy(deep=True) for frame in frames)


@pytest.fixture
def market_day(provider_inputs) -> tuple[pd.DataFrame, pd.DataFrame]:
    if "market" not in _computed:
        raw = collect_raw_day("SPX", DAY, RawDayFilter(), override_cache_mode="off", verbose=Context.quiet)
        enriched = enrich_day("SPX", DAY, raw_data=raw, override_cache_mode="off", verbose=Context.quiet)
        assert not raw.empty and not enriched.empty
        _computed["market"] = raw, enriched
    return _copies(_computed["market"])


def test_enrichment_of_fully_valid_day_drops_working_column(market_day) -> None:
    raw, enriched = market_day
    keys = ["expiry_id", "strike"]
    clean = raw[raw.set_index(keys).index.isin(enriched.set_index(keys).index)]
    assert len(clean) < len(raw)  # the synthetic day contains deliberately invalid quotes
    result = enrich_day("SPX", DAY, raw_data=clean, override_cache_mode="off", verbose=Context.quiet)
    # The rejected rows were untraded, so they did not enter the forward estimate either.
    pd.testing.assert_frame_equal(result, enriched)


def test_enrichment_recovers_synthetic_forward_and_discount(market_day) -> None:
    raw, enriched = market_day
    calendar_days = (raw.expiry - pd.Timestamp(DAY)).dt.days.to_numpy()
    np.testing.assert_allclose(raw.df, np.exp(-.02 * calendar_days / 365), rtol=1e-6)
    np.testing.assert_allclose(enriched.fwd, 200. * np.exp(.01 * enriched.tte_y), rtol=1e-6)
    assert len(enriched) < len(raw)  # above-IV-ceiling quotes are rejected
    assert not enriched.call_symbol.str.contains("SYNTHETIC-[0-9]+-0-C").any()


def test_business_day_maturity_uses_nyse_days_and_am_offset(market_day) -> None:
    raw, _ = market_day
    maturities = raw.groupby("expiry").agg(is_am=("is_am", "unique"), bdte=("bdte", "unique"))
    assert maturities.index.tolist() == pd.to_datetime(["2006-01-18", "2006-05-16", "2006-11-08"]).tolist()
    assert [v.item() for v in maturities.is_am] == [True, False, True]
    # Weekdays in (2005-11-21, expiry] less NYSE holidays: Thanksgiving, Christmas, New Year,
    # MLK (4 by January); Presidents' Day, Good Friday (6 by May); Memorial, July 4, Labor Day (9).
    np.testing.assert_allclose([v.item() for v in maturities.bdte], [42 - 4 - .8, 126 - 6, 252 - 9 - .8], rtol=1e-7)
    # Business-year maturity, not calendar days / 365.
    np.testing.assert_array_equal(raw.tte_y.to_numpy(), raw.bdte.to_numpy() / np.float32(252))


@pytest.mark.parametrize("provider_inputs", [date(2005, 11, 18)], indirect=True)
def test_saturday_am_expiry_has_zero_maturity(provider_inputs, monkeypatch) -> None:
    friday, saturday = date(2005, 11, 18), pd.Timestamp("2005-11-19")
    quotes, forwards = provider_inputs["quotes"], provider_inputs["forwards"]
    first = quotes.loc[quotes.exdate == quotes.exdate.min()].copy()
    assert (first.am_settlement == 1).all()
    first["exdate"], first["optionid"] = saturday, first.optionid + quotes.optionid.max() + 1
    first["symbol"] = "SATURDAY-" + first.symbol
    quotes = pd.concat([quotes, first], ignore_index=True)
    forwards = pd.concat([forwards, pd.DataFrame(dict(exdate=[saturday], am_settlement=[1], forward_price=[200.]))], ignore_index=True)
    monkeypatch.setattr(WIDBClient, "options", lambda *args, **kwargs: quotes.copy(deep=True))
    monkeypatch.setattr(WIDBClient, "forwards", lambda *args, **kwargs: forwards.copy(deep=True))
    raw = collect_raw_day("SPX", friday, RawDayFilter(), override_cache_mode="off", verbose=QUIET)
    saturday_rows = raw.loc[raw.expiry == saturday]
    assert len(saturday_rows) == len(first) // 2
    # 0 business days less 0.8 for AM settlement is floored at zero.
    assert (saturday_rows.bdte == 0).all() and (saturday_rows.tte_y == 0).all()
    assert (raw.loc[raw.expiry != saturday, "bdte"] > 0).all()


def test_enriched_quotes_are_forward_normalized_reference_calls(market_day) -> None:
    _, enriched = market_day
    tte = enriched.tte_y.to_numpy(float)
    strike, fwd, scale = enriched.strike.to_numpy(float), enriched.fwd.to_numpy(float), (enriched.df * enriched.fwd).to_numpy(float)
    bid, ask = enriched.pure_bid_price.to_numpy(float), enriched.pure_ask_price.to_numpy(float)
    np.testing.assert_allclose(enriched.pure_strike, strike / fwd, rtol=1e-6)
    np.testing.assert_allclose(enriched.call_bid, scale * bid, rtol=1e-6)
    np.testing.assert_allclose(enriched.call_ask, scale * ask, rtol=1e-6)
    # The book is parity-consistent, so the reference call is the market call, repriced
    # within the implied-vol tolerance, and its mid is the generator's 25% Black–Scholes call.
    np.testing.assert_allclose(bid, enriched.mkt_call_bid / scale, rtol=0., atol=2e-6)
    np.testing.assert_allclose(ask, enriched.mkt_call_ask / scale, rtol=0., atol=2e-6)
    np.testing.assert_allclose((bid + ask) / 2, call_price(strike / (200. * np.exp(.01 * tte)), tte), rtol=0., atol=1e-5)
    assert np.all(enriched.bid_vol < .25) and np.all(enriched.ask_vol > .25)


def test_implied_forward_uses_inverse_spread_weights_on_both_traded_strikes(market_day) -> None:
    raw, baseline = market_day
    expiry = baseline.expiry_id.min()
    both_traded = raw.index[(raw.expiry_id == expiry) & (raw.mkt_call_log_volume > 0) & (raw.mkt_put_log_volume > 0)]
    wide, call_only = both_traded[5], both_traded[10]
    modified = raw.copy(deep=True)
    # A wide, shifted call quote must receive a small weight; a call-only traded strike none.
    modified.loc[wide, ["mkt_call_bid", "mkt_call_ask"]] += np.float32([.5, 1.5])
    modified.loc[call_only, ["mkt_call_bid", "mkt_call_ask"]] += np.float32(5.)
    modified.loc[call_only, "mkt_put_log_volume"] = np.float32(0.)
    group = modified.loc[modified.expiry_id == expiry].astype({c: float for c in ["df", "strike", "mkt_call_bid", "mkt_call_ask", "mkt_put_bid", "mkt_put_ask"]})
    upper = group.mkt_call_ask - group.mkt_put_bid + group.df * group.strike
    lower = group.mkt_call_bid - group.mkt_put_ask + group.df * group.strike
    weight = ((group.mkt_call_log_volume > 0) & (group.mkt_put_log_volume > 0)) / np.maximum(upper - lower, .001)
    expected = float((weight * (upper + lower) / 2).sum() / weight.sum() / group.df.iloc[0])
    enriched = enrich_day("SPX", DAY, raw_data=modified, expiry_filter=TRADED_FILTER, override_cache_mode="off", verbose=QUIET)
    fwd = enriched.groupby("expiry_id").fwd.unique().map(lambda v: float(v.item()))
    assert fwd[expiry] == pytest.approx(expected, rel=1e-6)
    assert fwd.drop(expiry).to_dict() == baseline.groupby("expiry_id").fwd.first().drop(expiry).astype(float).to_dict()
    # Equal weights or including the call-only strike would move the forward visibly.
    unweighted = float(((upper + lower) / 2)[weight > 0].mean() / group.df.iloc[0])
    with_call_only = (weight * (upper + lower) / 2).sum() + (upper + lower)[call_only] / 2 / max(upper[call_only] - lower[call_only], .001)
    with_call_only = float(with_call_only / (weight.sum() + 1 / max(upper[call_only] - lower[call_only], .001)) / group.df.iloc[0])
    assert min(abs(unweighted - expected), abs(with_call_only - expected)) > 1e-4 * expected


def test_consistent_forward_clips_into_the_common_window_only() -> None:
    lower, upper = np.array([99., 99.5, 98., 99.8]), np.array([100.2, 100.5, 101., 100.1])
    # All four bands overlap on [99.8, 100.1]: inside it the estimate is kept, outside it is clipped.
    assert day.consistent_forward(lower, upper, 100.) == 100.
    assert day.consistent_forward(lower, upper, 101.) == 100.1
    assert day.consistent_forward(lower, upper, 99.) == 99.8
    # With a strike no forward can reconcile with the others, no common window exists: keep the estimate.
    assert day.consistent_forward(np.r_[lower, 105.], np.r_[upper, 106.], 100.4) == 100.4
    assert day.consistent_forward(np.array([1., 1., 5., 5.]), np.array([2., 2., 6., 6.]), 4.) == 4.
    # Crossed or non-finite bands carry no information and are ignored.
    assert day.consistent_forward(np.r_[lower, 102., np.nan], np.r_[upper, 101., 1.], 101.) == 100.1


def test_implied_forward_reconciles_every_strike_when_possible(market_day) -> None:
    raw, baseline = market_day
    expiry = baseline.expiry_id.min()
    rows = raw.loc[raw.expiry_id == expiry]
    discount, strikes = float(rows.df.iloc[0]), rows.strike.astype(float)
    true_forward = float(baseline.loc[baseline.expiry_id == expiry, "fwd"].iloc[0]) * discount  # discounted
    put_bid, put_ask = rows.mkt_put_bid.astype(float), rows.mkt_put_ask.astype(float)
    atm = strikes.index[np.argsort(np.abs(strikes.to_numpy() - true_forward / discount))[:2]]
    # Put quotes stay as generated. Only call quotes are set, so that each strike's parity band is
    # [lower, upper] = forward + shift -+ half_width: tight and centred at the two at-the-money
    # strikes (half the put spread plus 0.005, so the call spread stays 0.01), wide (+-1) and
    # centred 0.5 higher elsewhere. Every band contains the at-the-money window, but the many
    # wide wing quotes pull the inverse-spread mean above it.
    half_width = pd.Series(1., index=rows.index)
    half_width[atm] = (put_ask - put_bid)[atm] / 2 + .005
    shift = pd.Series(.5, index=rows.index); shift[atm] = 0.
    modified = raw.copy(deep=True)
    modified.loc[rows.index, "mkt_call_bid"] = (true_forward + shift - half_width - discount * strikes + put_ask).astype(np.float32)
    modified.loc[rows.index, "mkt_call_ask"] = (true_forward + shift + half_width - discount * strikes + put_bid).astype(np.float32)
    group = modified.loc[rows.index].astype({c: float for c in ["mkt_call_bid", "mkt_call_ask", "mkt_put_bid", "mkt_put_ask"]})
    assert (group.mkt_put_bid == put_bid.astype(np.float32)).all() and (group.mkt_put_ask == put_ask.astype(np.float32)).all()
    lower = group.mkt_call_bid - group.mkt_put_ask + discount * strikes
    upper = group.mkt_call_ask - group.mkt_put_bid + discount * strikes
    assert lower.max() <= upper.min()  # one forward reconciles every strike
    weight = ((group.mkt_call_log_volume > 0) & (group.mkt_put_log_volume > 0)) / np.maximum(upper - lower, .001)
    weighted = float((weight * (upper + lower) / 2).sum() / weight.sum())
    assert weighted > upper.min()  # the weighted mean alone leaves some strike's bands disjoint
    enriched = enrich_day("SPX", DAY, raw_data=modified, expiry_filter=TRADED_FILTER, override_cache_mode="off", verbose=QUIET)
    forward = float(enriched.loc[enriched.expiry_id == expiry, "fwd"].iloc[0])
    assert forward * discount == pytest.approx(upper.min(), rel=1e-6)   # the nearest edge of the common window


def test_consistent_discount_factor_moves_only_when_no_forward_fits() -> None:
    strikes = np.linspace(80., 120., 9)
    true_discount, forward = .95, 100.
    parity = true_discount * (forward - strikes)              # C - P
    lower, upper = parity - .05, parity + .05
    assert day.consistent_discount_factor(strikes, lower, upper, .95) == .95      # consistent: unchanged
    assert day.consistent_discount_factor(strikes, lower, upper, .951) == .951    # still inside the range
    moved = day.consistent_discount_factor(strikes, lower, upper, .97)
    assert .95 < moved < .97
    # one forward reconciles every strike at the moved discount factor
    assert (lower / moved + strikes).max() <= (upper / moved + strikes).min()
    assert not (lower / .97 + strikes).max() <= (upper / .97 + strikes).min()
    # quotes no discount factor can reconcile are left alone
    bad_lower, bad_upper = lower.copy(), upper.copy(); bad_lower[4] += 5.; bad_upper[4] += 5.
    assert day.consistent_discount_factor(strikes, bad_lower, bad_upper, .97) == .97


def test_long_dated_discount_factor_is_implied_from_parity(market_day) -> None:
    raw, baseline = market_day
    groups = raw.groupby("expiry_id").bdte.first()
    short, long = groups.idxmin(), groups.idxmax()
    assert groups[short] < day.IMPLIED_DISCOUNT_MIN_BDTE <= groups[long]
    # Shift the zero-curve discount factor of both expiries by 1%; the quotes are unchanged.
    modified = raw.copy(deep=True)
    shifted = modified.expiry_id.isin([short, long])
    modified.loc[shifted, "df"] = (modified.loc[shifted, "df"].astype(float) * 1.01).astype(np.float32)
    enriched = enrich_day("SPX", DAY, raw_data=modified, expiry_filter=TRADED_FILTER, override_cache_mode="off", verbose=QUIET)
    per_expiry = enriched.groupby("expiry_id")[["df", "fwd", "tte_y"]].first().astype(float)
    true_df = raw.groupby("expiry_id").df.first().astype(float)
    # long-dated: the discount factor is moved back into the range the quotes allow, and the forward recovered
    group = modified.loc[modified.expiry_id == long].astype({c: float for c in ["strike", "mkt_call_bid", "mkt_call_ask", "mkt_put_bid", "mkt_put_ask"]})
    lower, upper = (group.mkt_call_bid - group.mkt_put_ask).to_numpy(), (group.mkt_call_ask - group.mkt_put_bid).to_numpy()
    d = per_expiry.loc[long, "df"]
    assert abs(d - true_df[long]) < abs(1.01 * true_df[long] - true_df[long])
    assert (lower / d + group.strike).max() <= (upper / d + group.strike).min() + 1e-6
    assert per_expiry.loc[long, "fwd"] == pytest.approx(200. * np.exp(.01 * per_expiry.loc[long, "tte_y"]), rel=2e-4)
    # short-dated: the zero-curve discount factor is kept even though it is off
    assert per_expiry.loc[short, "df"] == pytest.approx(1.01 * true_df[short], rel=1e-6)
    # other expiries are untouched
    other = per_expiry.index.difference([short, long])
    np.testing.assert_allclose(per_expiry.loc[other, "df"], true_df[other], rtol=1e-6)


def test_implied_vol_bounds_drop_unrepriceable_quotes(market_day) -> None:
    raw, baseline = market_day
    modified, rows = raw.copy(deep=True), {}
    cases = {"below": (.008, .009), "low": (.011, .012), "high": (4.85, 4.9), "above": (5.1, 5.2)}
    for i, (case, vols) in enumerate(cases.items()):
        # Near-ATM strikes (the nearest for the two low-vol cases) keep a usable vega.
        group = baseline.loc[baseline.expiry_id == np.sort(baseline.expiry_id.unique())[i % 2]]
        label = group.index[np.argsort(np.abs(np.log(group.pure_strike.to_numpy(float))))[i // 2]]
        fwd, df, tte, strike = (float(group.loc[label, name]) for name in ["fwd", "df", "tte_y", "strike"])
        bid, ask = (df * fwd * call_price(np.array([strike / fwd]), tte, vol).item() for vol in vols)
        # Untraded rows leave the forward unchanged; a wider put leaves the call quote as reference.
        parity = df * (fwd - strike)
        modified.loc[label, ["mkt_call_bid", "mkt_call_ask", "mkt_put_bid", "mkt_put_ask"]] = np.float32([bid, ask, bid - parity - .002, ask - parity + .002])
        modified.loc[label, ["mkt_call_log_volume", "mkt_put_log_volume"]] = np.float32(0.)
        rows[case] = label

    def enriched(config: ExpiryFilter) -> pd.DataFrame:
        return enrich_day("SPX", DAY, raw_data=modified, expiry_filter=config, override_cache_mode="off", verbose=QUIET)

    default = enriched(ExpiryFilter())
    assert {case for case, label in rows.items() if label in default.index} == {"low", "high"}
    assert default.loc[rows["low"], "bid_vol"] == pytest.approx(.011, abs=1e-5)
    assert default.loc[rows["high"], "ask_vol"] == pytest.approx(4.9, abs=1e-4)
    wide = enriched(ExpiryFilter(min_implied_vol=.005, max_implied_vol=10.))
    assert {case for case, label in rows.items() if label in wide.index} == set(cases)
    assert wide.loc[rows["below"], "bid_vol"] == pytest.approx(.008, abs=1e-5)
    assert wide.loc[rows["above"], "ask_vol"] == pytest.approx(5.2, abs=1e-4)


def test_reference_forward_checks(provider_inputs, monkeypatch) -> None:
    forwards = provider_inputs["forwards"]

    def collect(table: pd.DataFrame) -> pd.DataFrame:
        monkeypatch.setattr(WIDBClient, "forwards", lambda *args, **kwargs: table.copy(deep=True))
        return collect_raw_day("SPX", DAY, RawDayFilter(), override_cache_mode="off", verbose=QUIET)

    # The recognized spot/1e6 data error is repaired to spot; a forward for the other
    # settlement of the same expiry is a different key and is not used.
    repaired = forwards.copy()
    repaired.loc[1, "forward_price"] = 200. / 1_000_000
    other_settlement = forwards.iloc[[0]].assign(am_settlement=0, forward_price=210.)
    with pytest.warns(UserWarning, match="spot/1_000_000"):
        raw = collect(pd.concat([repaired, other_settlement], ignore_index=True))
    fwd_ref = raw.groupby("expiry").fwd_ref.unique().map(lambda v: float(v.item()))
    np.testing.assert_allclose(fwd_ref.to_numpy(), [forwards.forward_price[0], 200., forwards.forward_price[2]], rtol=1e-7)
    suspicious = forwards.copy()
    suspicious.loc[1, "forward_price"] = 3 * 200.
    with pytest.raises(RuntimeError, match="suspicious forward"):
        collect(suspicious)
    with pytest.raises(RuntimeError, match="duplicate keys"):
        collect(pd.concat([forwards, forwards.iloc[[1]]], ignore_index=True))


def test_blacklisted_day_never_reaches_provider(monkeypatch) -> None:
    def blocked(*args, **kwargs):
        raise AssertionError("provider access on a BAD.DAYS_ALL date")

    for name in ["__init__", "lookup_secid", "options", "forwards", "zero_curve", "spot_price"]:
        monkeypatch.setattr(WIDBClient, name, blocked)
    bad_day = date(2007, 11, 12)   # no zero curve: excluded
    with pytest.raises(IndexError, match="BAD.DAYS_ALL"):
        collect_raw_day("SPX", bad_day, RawDayFilter(), override_cache_mode="off", verbose=QUIET)
    empty = collect_raw_day("SPX", bad_day, RawDayFilter(), raise_if_bad_day=False, override_cache_mode="off", verbose=QUIET)
    assert empty.empty and empty.dtypes.to_dict() == {name: np.dtype(dtype) for name, dtype in day.SCHEMA_RAW_DAY.items()}


def test_discount_factors_interpolate_rates_in_calendar_days(provider_inputs, monkeypatch) -> None:
    # Rates are percent, linear in calendar days and flat beyond the curve ends.
    curve = pd.DataFrame(dict(days=[30, 90, 365], rate=[2., 4., 5.]))
    hand = [np.exp(-.02 * 10 / 365), np.exp(-.03 * 60 / 365), np.exp(-.045 * 227.5 / 365), np.exp(-.05 * 400 / 365)]
    np.testing.assert_allclose(interpolate_zero_curve(curve, np.array([10, 60, 227.5, 400])), hand, rtol=1e-12)
    monkeypatch.setattr(WIDBClient, "zero_curve", lambda *args, **kwargs: curve)
    raw = collect_raw_day("SPX", DAY, RawDayFilter(), override_cache_mode="off", verbose=QUIET)
    # 58, 176 and 352 calendar days to 2006-01-18, 2006-05-16 and 2006-11-08.
    rates = [.02 + .02 * 28 / 60, .04 + .01 * 86 / 275, .04 + .01 * 262 / 275]
    expected = [np.exp(-r * days / 365) for r, days in zip(rates, [58, 176, 352], strict=True)]
    np.testing.assert_allclose(raw.groupby("expiry").df.first().to_numpy(), expected, rtol=1e-7)


def test_expiry_filter_removal_preserves_existing_cache_ids() -> None:
    # The trade-rule IDs are those of data built before the open-interest default. The default fit is the benchmark linear fit, fit_config(); its ID includes the method and the reweighting.
    config = TRADED_FILTER
    raw = RawDayFilter()
    definition = TimeSeriesDefinition(expiry_filter=config)
    assert not hasattr(config, "normalize")
    expected = "enrich/nat,eth=10,bth=4,mps=1e-06,miv=0.01,xiv c0d81d91/SPX/2005-11-21"
    assert day._uid("SPX", DAY, raw, config) == expected
    assert arbfree._uid("SPX", DAY, raw, config, definition.mk_arb_free) == "arbfree/nat,eth=10,bth=4,mps=1e-06,miv=0.01,xiv f68bd731/SPX/2005-11-21"
    assert timeseries.build_time_series_uid("SPX", DateRange(DAY, DAY), None, None, definition) == "bid=0.011,nat,eth=10,bth=4,mps=1e-06,mi dca72d54/SPX/2005-11-21_2005-11-21x/incl_all,excl_none 95d383fa"
    for name, value in dict(num_min_either_traded=11, num_min_both_traded=5,
                            min_pure_spread=2e-6, min_implied_vol=.02, max_implied_vol=4.).items():
        assert day._uid("SPX", DAY, raw, replace(config, **{name: value})) != expected
    # the open-interest default is stored separately
    assert day._uid("SPX", DAY, raw, ExpiryFilter()) != expected


def test_raw_cleaning_rejects_bad_quotes_before_pairing(provider_inputs, monkeypatch) -> None:
    quotes = provider_inputs["quotes"]
    template = quotes.loc[quotes.cp_flag == "C"].iloc[0]
    # Each case adds one pair at its own strike with (call, put) changes. Expiry,
    # settlement and symbol cases change both legs, so pairing cannot be what removes them.
    both = lambda **changes: (changes, changes)
    cases = {
        "valid":       ({}, {}),
        "above_floor": both(best_bid=.0111),
        "floor_call":  ({"best_bid": .011}, {}),
        "floor_put":   ({}, {"best_bid": .011}),
        "missing_bid": ({"best_bid": np.nan}, {}),
        "missing_ask": ({}, {"best_offer": np.nan}),
        "locked":      ({"best_bid": .04}, {}),
        "crossed":     ({}, {"best_bid": .05}),
        "same_day":    both(exdate=pd.Timestamp(DAY)),
        "irregular":   both(exdate=pd.Timestamp("2025-01-09")),
        "settlement":  both(ss_flag="1"),
        "bad_symbol":  ({"symbol": "SPZ.CT"}, {"symbol": "SPZ.OT"}),
        "unpaired":    ({}, None),
    }
    extra = []
    for i, (reason, sides) in enumerate(cases.items()):
        for side, changes in zip("CP", sides, strict=True):
            if changes is None:
                continue
            row = template.copy()
            row["cp_flag"], row["strike_price"] = side, float(quotes.strike_price.max()) + 100 + i
            row["optionid"] = int(quotes.optionid.max()) + 2 * i + (side == "P") + 1
            row["symbol"], row["best_bid"], row["best_offer"] = f"offline-{reason}-{side}", .02, .04
            row["volume"], row["open_interest"], row["ss_flag"] = 0, 0, "0"
            for name, value in changes.items():
                row[name] = value
            extra.append(row)
    contaminated = pd.concat([quotes, pd.DataFrame(extra)], ignore_index=True)
    monkeypatch.setattr(WIDBClient, "options", lambda *args, **kwargs: contaminated.copy(deep=True))

    result = collect_raw_day("SPX", DAY, RawDayFilter(), override_cache_mode="off", verbose=QUIET)
    # bid > 0.011 strictly: 0.011 is rejected on either leg, 0.0111 is retained.
    assert set(result.call_symbol) - set(quotes.symbol) == {"offline-valid-C", "offline-above_floor-C"}
    # The irregular expiry is removed by its own switch, not by any other rule.
    irregular = collect_raw_day("SPX", DAY, RawDayFilter(drop_irregular_expiries=False), override_cache_mode="off", verbose=QUIET)
    assert set(irregular.call_symbol) - set(quotes.symbol) == {"offline-valid-C", "offline-above_floor-C", "offline-irregular-C"}
    valid = result.loc[result.call_symbol == "offline-valid-C"].iloc[0]
    assert valid.put_symbol == "offline-valid-P"
    assert valid.mkt_call_log_volume == valid.mkt_put_log_volume == 0
    assert valid.mkt_call_log_open_interest == valid.mkt_put_log_open_interest == 0
    floor = result.loc[result.call_symbol == "offline-above_floor-C"].iloc[0]
    assert floor.mkt_call_bid == floor.mkt_put_bid == np.float32(.0111)


@pytest.mark.parametrize(("either", "both", "keep"), [(10, 4, True), (9, 4, False), (10, 3, False)])
def test_enrichment_trade_requirements_are_per_expiry(market_day, either: int, both: int, keep: bool) -> None:
    raw, baseline = market_day
    expiry = baseline.expiry_id.value_counts().index[0]
    surviving = baseline.loc[baseline.expiry_id == expiry, "strike"].iloc[:10]
    assert len(surviving) == 10
    modified = raw.copy(deep=True)
    mask = modified.expiry_id == expiry
    modified.loc[mask, ["mkt_call_log_volume", "mkt_put_log_volume"]] = 0.
    modified.loc[:, ["mkt_call_log_open_interest", "mkt_put_log_open_interest"]] = 0.
    for i, strike in enumerate(surviving):
        row = mask & (modified.strike == strike)
        if i < either: modified.loc[row, "mkt_call_log_volume"] = np.float32(np.log10(2.))
        if i < both: modified.loc[row, "mkt_put_log_volume"] = np.float32(np.log10(2.))
    enriched = enrich_day("SPX", DAY, raw_data=modified, expiry_filter=TRADED_FILTER, override_cache_mode="off", verbose=Context.quiet)
    assert (expiry in set(enriched.expiry_id)) == keep
    assert set(baseline.expiry_id) - {expiry} <= set(enriched.expiry_id)
    if keep:
        same_expiry = enriched.loc[enriched.expiry_id == expiry]
        assert (same_expiry.log_volume == 0).any()  # untraded rows remain
        assert np.all(same_expiry.log_open_interest == 0)
        np.testing.assert_allclose(same_expiry.pure_strike, same_expiry.strike / same_expiry.fwd, rtol=1e-6)
        assert np.all(same_expiry.pure_ask_price > same_expiry.pure_bid_price)


def test_eligible_filter_boundaries_and_am_default(market_day) -> None:
    _, enriched = market_day
    frame = pd.concat([enriched.iloc[:1]] * 26, ignore_index=True)
    frame.index = [f"control-{i}" for i in range(16)] + ["nms-low", "nms-high", "outside-low", "outside-high", "maturity-edge", "too-long", "thin-volume", "thin-oi", "am", "rank-only"]
    for field, value in {"bdte": 20., "nms": 0., "nms_atm": 0., "log_volume": 1., "log_open_interest": 1., "is_am": False}.items():
        frame[field] = np.full(len(frame), value, dtype=enriched[field].dtype)
    frame.loc["nms-low", "nms_atm"] = -5.
    frame.loc["nms-high", "nms_atm"] = 2.
    frame.loc["outside-low", "nms_atm"] = -5.01
    frame.loc["outside-high", "nms_atm"] = 2.01
    frame.loc["maturity-edge", "bdte"] = 756.
    frame.loc["too-long", "bdte"] = 757.
    frame.loc["thin-volume", "log_volume"] = .999
    frame.loc["thin-oi", "log_open_interest"] = .999
    frame.loc["am", "is_am"] = True
    frame.loc["rank-only", "nms"] = 100.  # window uses ATM NMS, not cap ranking NMS
    config = OptionsFilter(normalize=False)
    result = filter_options_day("SPX", DAY, source_data=frame, mk_arb_free=None, options_filter=config, verbose=Context.quiet)
    rejected = {"outside-low", "outside-high", "too-long", "thin-volume", "thin-oi"}
    assert set(result.index) == set(frame.index) - rejected
    without_am = filter_options_day("SPX", DAY, source_data=frame, mk_arb_free=None, options_filter=replace(config, remove_am=True), verbose=Context.quiet)
    assert set(without_am.index) == set(result.index) - {"am"}


def test_expiry_minimum_is_checked_after_eligibility(market_day) -> None:
    _, enriched = market_day
    frame = pd.concat([enriched.iloc[:1]] * 20, ignore_index=True)
    frame["expiry_id"] = np.array([1] * 10 + [2] * 10, dtype=enriched.expiry_id.dtype)
    for field, value in {"bdte": 20., "nms": 0., "nms_atm": 0., "log_volume": 1., "log_open_interest": 1.}.items():
        frame[field] = np.full(len(frame), value, dtype=enriched[field].dtype)
    frame.loc[19, "log_volume"] = 0.
    result = filter_options_day("SPX", DAY, source_data=frame, mk_arb_free=None, options_filter=OptionsFilter(normalize=False), verbose=Context.quiet)
    assert result.index.tolist() == list(range(10))  # nine remaining rows drop the whole second expiry


def test_count_cap_reserves_nearest_signed_and_smallest_abs_nms_per_expiry(market_day) -> None:
    _, enriched = market_day
    # Expiry 1: positive nms 0.05..0.95 and one far negative; expiry 2: alternating signs.
    nms = {f"a{i}": .05 * (i + 1) for i in range(19)} | {"a-neg": -3.}
    nms |= {f"b{i}": (1 + .05 * i) * (-1) ** i for i in range(20)}
    frame = pd.concat([enriched.iloc[:1]] * len(nms), ignore_index=True)
    frame.index = list(nms)
    frame["expiry_id"] = np.array([1 if name[0] == "a" else 2 for name in nms], dtype=enriched.expiry_id.dtype)
    for field, value in {"bdte": 20., "nms_atm": 0., "log_volume": 1., "log_open_interest": 1.}.items():
        frame[field] = np.full(len(frame), value, dtype=enriched[field].dtype)
    frame["nms"] = np.array(list(nms.values()), dtype=enriched.nms.dtype)
    selected = filter_options_day("SPX", DAY, source_data=frame, mk_arb_free=None,
                                  options_filter=OptionsFilter(normalize=False, max_num_options=24), verbose=QUIET)
    # Reserved per expiry: nearest positive, nearest negative (a-neg although |nms| = 3),
    # then the smallest |nms| up to ten (a0-a8, b0-b9). The four free slots go globally
    # by smallest |nms| (a9-a12), not to expiry 2 and not by signed nms.
    expected = {f"a{i}" for i in range(13)} | {"a-neg"} | {f"b{i}" for i in range(10)}
    assert set(selected.index) == expected and len(selected) == 24
    pd.testing.assert_frame_equal(selected.sort_index(), frame.loc[sorted(expected)])


def test_empty_eligible_population_retains_the_public_schema(market_day) -> None:
    _, enriched = market_day
    frame = enriched.copy(deep=True)
    frame["log_volume"] = np.zeros(len(frame), dtype=frame.log_volume.dtype)
    selected = filter_options_day("SPX", DAY, source_data=frame, mk_arb_free=None,
                                  options_filter=OptionsFilter(normalize=False), verbose=Context.quiet)
    assert selected.empty
    assert selected.columns.tolist() == frame.columns.tolist()
    assert selected.dtypes.to_dict() == frame.dtypes.to_dict()


@pytest.mark.parametrize("provider_inputs", [date(2025, 1, 3)], indirect=True)
def test_synthetic_1000_cap_preserves_expiries_anchors_and_original_quotes(provider_inputs) -> None:
    raw = collect_raw_day("SPX", date(2025, 1, 3), RawDayFilter(), override_cache_mode="off", verbose=Context.quiet)
    frame = enrich_day("SPX", date(2025, 1, 3), raw_data=raw, override_cache_mode="off", verbose=Context.quiet)
    config = OptionsFilter(normalize=False)
    uncapped = filter_options_day("SPX", date(2025, 1, 3), source_data=frame, mk_arb_free=None,
                                  options_filter=replace(config, max_num_options=len(frame) + 1000), verbose=Context.quiet)
    capped = filter_options_day("SPX", date(2025, 1, 3), source_data=frame, mk_arb_free=None, options_filter=config, verbose=Context.quiet)
    assert len(uncapped) > 1000 and len(capped) == 1000
    assert capped.index.is_unique and set(capped.expiry_id) == set(uncapped.expiry_id)
    assert capped.groupby("expiry_id").size().min() >= 10
    pd.testing.assert_frame_equal(capped.sort_index(), frame.loc[capped.index].sort_index())
    for _, group in uncapped.groupby("expiry_id"):
        positive, negative = group[group.nms > 0], group[group.nms < 0]
        if not positive.empty: assert positive.nms.idxmin() in capped.index
        if not negative.empty: assert negative.nms.idxmax() in capped.index
    reserved = filter_options_day("SPX", date(2025, 1, 3), source_data=frame, mk_arb_free=None,
                                  options_filter=replace(config, max_num_options=10 * uncapped.expiry_id.nunique()), verbose=Context.quiet)
    assert set(reserved.index) <= set(capped.index)
    extras = capped.loc[~capped.index.isin(reserved.index)]
    excluded = uncapped.loc[~uncapped.index.isin(capped.index)]
    assert not extras.empty and not excluded.empty
    assert extras.nms.abs().max() <= excluded.nms.abs().min()


def test_spot_normalization_divides_cash_fields_by_current_spot(provider_inputs, monkeypatch) -> None:
    # 2005-11-18 is the business day before DAY (a Monday).
    spots = {DAY: 200., date(2005, 11, 18): 190.}
    monkeypatch.setattr(WIDBClient, "spot_price", lambda self, secid, d, **kw: spots[d])
    raw = collect_raw_day("SPX", DAY, RawDayFilter(), override_cache_mode="off", verbose=QUIET)
    assert (raw.spot == 200.).all() and (raw.spot_prev == 190.).all()
    enriched = enrich_day("SPX", DAY, raw_data=raw, override_cache_mode="off", verbose=QUIET)
    config = OptionsFilter(normalize=False)
    native = filter_options_day("SPX", DAY, source_data=enriched, mk_arb_free=None, options_filter=config, verbose=QUIET)
    normalized = filter_options_day("SPX", DAY, source_data=enriched, mk_arb_free=None, options_filter=replace(config, normalize=True), verbose=QUIET)
    assert not native.empty and normalized.index.tolist() == native.index.tolist()
    assert set(normalized.columns) == set(native.columns) - {"spot"} | {"spot_ref", "spot_ret"}
    np.testing.assert_allclose(normalized.spot_ret, 200. / 190. - 1., rtol=1e-6)
    assert (normalized.spot_ref == 200.).all()
    divided = ["spot_prev", "strike", "fwd", "call_bid", "call_ask", "mkt_call_bid", "mkt_call_ask", "mkt_put_bid", "mkt_put_ask"]
    for name in divided:
        np.testing.assert_allclose(normalized[name], native[name].to_numpy(float) / 200., rtol=1e-6, err_msg=name)
    # fwd_ref, the pure_* fitting inputs and every other field are unchanged.
    unchanged = [name for name in native.columns if name not in divided and name != "spot"]
    assert {"fwd_ref", "pure_strike", "pure_bid_price", "nms"} <= set(unchanged)
    pd.testing.assert_frame_equal(normalized[unchanged], native[unchanged])


@pytest.fixture
def linear_day(market_day) -> tuple[pd.DataFrame, pd.DataFrame]:
    if "linear" in _computed:
        return _copies(_computed["linear"])
    # the linear full-book fit the reduced set is selected from, with the reduced set's cleaning
    raw, _ = market_day
    enriched = enrich_day("SPX", DAY, raw_data=raw, expiry_filter=REDUCED_SET_FILTER, override_cache_mode="off", verbose=Context.quiet)
    config = MkArbFree(smoothness=None)
    linear = mk_arb_free_day("SPX", DAY, enriched_data=enriched, mk_arb_free=config,
                             override_cache_mode="off", verbose=Context.quiet)
    keys = ["expiry_id", "pure_strike", "pure_bid_price", "pure_ask_price"]
    expected = enriched.loc[enriched.expiry_id.isin(linear.expiry_id), keys].sort_values(keys[:2]).reset_index(drop=True)
    pd.testing.assert_frame_equal(linear[keys].reset_index(drop=True), expected)
    assert linear.mask_arb_free.dtype == np.dtype(bool)
    assert np.all(np.isfinite(linear.pure_fit1_price)) and np.all(np.isfinite(linear.pure_fitX_price))
    _computed["linear"] = enriched, linear
    return _copies(_computed["linear"])


def test_selected_surface_is_feasible_and_roundtrips(linear_day, tmp_path) -> None:
    _, linear = linear_day
    eta = .1  # smooth surface; the linear and per-smoothness solver paths are covered in tests/arbfree
    selected = filter_options_day("SPX", DAY, source_data=linear, options_filter=OptionsFilter(normalize=False), verbose=Context.quiet)
    groups = [g.sort_values("pure_strike", kind="stable") for _, g in selected.groupby("expiry_id", sort=True)]
    market = dict(expiries=np.array([float(g.tte_y.iloc[0]) for g in groups]),
                  strikes=[g.pure_strike.to_numpy(float) for g in groups],
                  bids=[g.pure_bid_price.to_numpy(float) for g in groups],
                  asks=[g.pure_ask_price.to_numpy(float) for g in groups])
    model = MkArbFree(smoothness=eta, surface_expiry_linear=True)(**market, verbose=Context.quiet)
    assert model.smoothness == eta and model.expiry_linear
    assert np.all(np.diff(model.variances) >= 0.)
    for i, (strikes, probabilities) in enumerate(zip(model.mstrikes, model.mdensities, strict=True)):
        assert np.isfinite(probabilities).all() and probabilities.min() >= -1e-5 and probabilities.max() <= 1 + 1e-5
        assert abs(probabilities.sum() - 1) <= 1e-5
        assert abs(strikes @ probabilities - 1) <= 1e-5
        query = np.union1d(strikes, [0.] if i == 0 else np.r_[0., model.mstrikes[i - 1]])
        earlier = np.maximum(1 - query, 0.) if i == 0 else np.maximum(model.mstrikes[i - 1][None, :] - query[:, None], 0.) @ model.mdensities[i - 1]
        later = np.maximum(strikes[None, :] - query[:, None], 0.) @ probabilities
        assert np.max(earlier - later) <= 1e-5
    fit = model.compute_market_fit(**market, and_vols=False)
    errors = np.concatenate(fit.fit_errs)
    assert len(errors) == len(selected)  # evaluate all selected rows, without active-strike masks
    for prices, bids, asks, error in zip(fit.fits, market["bids"], market["asks"], fit.fit_errs, strict=True):
        expected = (np.maximum(prices - asks, 0.) + np.maximum(bids - prices, 0.)) / np.maximum((asks - bids) / 2, 1e-4)
        np.testing.assert_allclose(error, expected, rtol=0., atol=1e-12)
    assert fit.pcnt_fit == pytest.approx(np.count_nonzero(errors > 0.) / len(errors))
    directory = SubDir(str(tmp_path), fmt=SubDir.PYTREE_HDF5)
    directory.write("model", model.to_dict())
    restored = ArbFreePricer.from_dict(directory.read("model"))
    replay = restored.compute_market_fit(**market, and_vols=False)
    np.testing.assert_array_equal(np.concatenate(replay.fit_errs), errors)
    np.testing.assert_array_equal(np.concatenate(replay.fits), np.concatenate(fit.fits))


@pytest.mark.parametrize("cache_mode", ["off", "readonly"])
def test_time_series_packs_selected_rows_and_padding(linear_day, monkeypatch, cache_mode: str) -> None:
    _, linear = linear_day
    definition = TimeSeriesDefinition(mk_arb_free=MkArbFree(smoothness=None), options_filter=OptionsFilter(normalize=False))
    selected = filter_options_day("SPX", DAY, source_data=linear, options_filter=definition.options_filter, verbose=Context.quiet)
    other_day = date(2010, 7, 7)
    other_linear = mk_arb_free_day("SPX", other_day, mk_arb_free=definition.mk_arb_free, expiry_filter=definition.expiry_filter, override_cache_mode="off", verbose=Context.quiet)
    other_selected = filter_options_day("SPX", other_day, source_data=other_linear, options_filter=definition.options_filter, verbose=Context.quiet)
    dates = DateRange(DAY, other_day, exclude_half_days=False)
    # Restrict the calendar to two synthetic observations; all market
    # processing, solvers, selection and packing still execute normally.
    monkeypatch.setattr(dates, "get_business_days", lambda: [DAY, other_day])
    backends = []
    real_pool = timeseries.JCPool

    def pool(**kwargs):
        backends.append(kwargs["threading"])
        return real_pool(**kwargs)

    monkeypatch.setattr(timeseries, "JCPool", pool)
    series = build_time_series("SPX", dates, include_fields=None, exclude_fields=None,
                               time_series_def=definition, pool_config=PoolConfig(num_workers=0, threading=False), override_cache_mode=cache_mode, verbose=Context.quiet)
    assert backends == [False]  # uncached fitting honors the configured process backend
    valid = series["is_valid"]
    counts = [len(selected), len(other_selected)]
    assert valid.shape == (2, max(counts)) and valid.dtype == np.dtype(bool)
    assert counts[0] != counts[1] and max(counts) <= 1000
    assert series["dates"] == [DAY, other_day]
    # time_y is the business-day year fraction since the first date, like tte_y
    np.testing.assert_allclose(series["time_y"][:, 0], [0., count_business_days_between(DAY, other_day) / DAYS_PER_YEAR], rtol=1e-6)
    for i, expected in enumerate([selected, other_selected]):
        assert valid[i].sum() == len(expected)
        assert valid[i, :len(expected)].all() and not valid[i, len(expected):].any()
        for field in ["pure_strike", "pure_bid_price", "pure_ask_price", "expiry_id", "mask_arb_free"]:
            np.testing.assert_array_equal(series[field][i, valid[i]], expected[field].to_numpy())
        block = timeseries.extract_day_block(series, i, "spot", "time_y", "tte_y", pure_strike="strikes", pure_bid_price="bids")
        assert float(block.spot) == pytest.approx(float(expected.spot.iloc[0]))
        assert block.time_y == series["time_y"][i, 0]
        assert set(block.tte_y) == set(expected.tte_y)
        for expiry, strikes, bids in zip(block.tte_y, block.strikes, block.bids, strict=True):
            group = expected.loc[expected.tte_y == expiry]
            np.testing.assert_array_equal(strikes, group.pure_strike)
            np.testing.assert_array_equal(bids, group.pure_bid_price)
    assert np.all(series["pure_strike"][~valid] == 0)


def test_time_series_default_writes_and_reuses_daily_cache_without_provider(tmp_path) -> None:
    # Import in an isolated process so writable caches cannot touch the retained
    # fixture tree or alter the other tests' read-only environment.
    script = dedent(f"""
        import runpy, socket
        from types import SimpleNamespace
        import numpy as np
        import pytest

        def blocked(*args, **kwargs):
            raise AssertionError("Provider/network access after initial synthetic-data collection")

        socket.socket.connect = blocked
        socket.create_connection = blocked
        checks = runpy.run_path({str(Path(__file__).resolve())!r})
        with pytest.MonkeyPatch.context() as patch:
            checks['provider_inputs'].__wrapped__(patch, SimpleNamespace())
            client = checks['WIDBClient']
            patch.setattr(client, 'connect', blocked)
            ts = checks['timeseries']
            backends = []
            real_pool = ts.JCPool
            def pool(**kwargs):
                backends.append(kwargs['threading'])
                return real_pool(**kwargs)
            patch.setattr(ts, 'JCPool', pool)
            definition = ts.TimeSeriesDefinition(options_filter=checks['OptionsFilter'](normalize=False))
            kwargs = dict(ticker='SPX', date_range=checks['DateRange'](checks['DAY'], checks['DAY']),
                          time_series_def=definition, exclude_fields=None,
                          pool_config=checks['PoolConfig'](num_workers=0, threading=False),
                          verbose=checks['Context'].quiet)
            first = ts.build_time_series(include_fields=None, **kwargs)
            assert backends == [False, True]  # configured computation, threaded cache reads
            for name in ['lookup_secid', 'options', 'forwards', 'zero_curve', 'spot_price']:
                patch.setattr(client, name, blocked)
            from cdxcore.subdir import CacheMustExistError
            enrich = checks['enrich_day']
            original = enrich('SPX', checks['DAY'], expiry_filter=definition.expiry_filter, override_cache_mode='cacheonly', verbose=checks['Context'].quiet)
            info = enrich.cache_info
            directory, filename, path = info.sub_dir, info.filename, info.full_file_name
            directory.write(filename, original, version='pre-normalize-removal')
            with pytest.raises(CacheMustExistError):
                enrich('SPX', checks['DAY'], expiry_filter=definition.expiry_filter, override_cache_mode='cacheonly', verbose=checks['Context'].quiet)
            assert directory.get_version(filename) == 'pre-normalize-removal'
            fresh = enrich('SPX', checks['DAY'], expiry_filter=definition.expiry_filter, override_cache_mode='on', verbose=checks['Context'].quiet)
            assert enrich.cache_info.full_file_name == path and not enrich.cache_info.last_cached
            # Parquet can restore object strings as pandas StringDtype.
            original = checks['day'].restore_object_strings(original, checks['day'].SCHEMA_ENRICHED_DAY)
            checks['pd'].testing.assert_frame_equal(fresh, original)
            enrich('SPX', checks['DAY'], expiry_filter=definition.expiry_filter, override_cache_mode='cacheonly', verbose=checks['Context'].quiet)
            assert enrich.cache_info.last_cached
            # A new aggregate key forces assembly from the existing daily cache.
            fields = {{'is_valid', 'pure_strike'}}
            cached = ts.build_time_series(include_fields=fields, **kwargs)
            replay = ts.build_time_series(include_fields=fields, override_cache_mode='cacheonly', **kwargs)
            readonly = ts.build_time_series(include_fields=fields | {{'expiry_id'}}, override_cache_mode='readonly', **kwargs)
            for result in [cached, replay, readonly]:
                np.testing.assert_array_equal(result['is_valid'], first['is_valid'])
                np.testing.assert_array_equal(result['pure_strike'], first['pure_strike'])
            assert backends == [False, True, True, False], backends
        """)
    environment = os.environ.copy()
    config = tmp_path / "config.toml"
    config.write_text("", encoding="utf-8")
    environment.update(OQ_DATA_ROOT=str(tmp_path),
                       OQ_DATA_CONFIG=str(config), OQ_DATA_RAW=str(tmp_path / "raw"),
                       OQ_DATA_PROCESSED=str(tmp_path / "processed"),
                       OQ_DATA_TEST_MODE="0", OQ_DATA_CACHE_MODE="on", PYTHONDONTWRITEBYTECODE="1",
                       PYTHONPATH=str(Path(__file__).resolve().parents[2] / "src"))
    result = subprocess.run([sys.executable, "-c", script], cwd=tmp_path, env=environment,
                            text=True, capture_output=True, timeout=90)
    assert result.returncode == 0, result.stdout + result.stderr
    assert any((tmp_path / "processed").rglob("*.h5"))


def test_time_series_bad_day_raises_or_skips_explicitly(provider_inputs, monkeypatch) -> None:
    bad_day = date(2015, 8, 21)
    dates = DateRange(DAY, bad_day, exclude_half_days=False)
    monkeypatch.setattr(dates, "get_business_days", lambda: [DAY, bad_day])
    kwargs = dict(ticker="SPX", date_range=dates, include_fields=None, exclude_fields=None,
                  time_series_def=TimeSeriesDefinition(), pool_config=PoolConfig.off(),
                  override_cache_mode="off", verbose=Context.quiet)
    with pytest.raises(IndexError, match="BAD.DAYS_TICKER"):
        build_time_series(**kwargs)
    with pytest.warns(UserWarning, match="no data after filtering"):
        series = build_time_series(skip_bad_days=True, **kwargs)
    assert series["dates"] == [DAY] and series["is_valid"].any()


def test_filtered_cache_fits_after_selection(linear_day, monkeypatch):
    from openqdata.widb.sanos import fit_sanos_day
    enriched, linear = linear_day
    expected = filter_options_day("SPX", DAY, source_data=linear, options_filter=OptionsFilter(normalize=False), verbose=Context.quiet)
    calls = []
    original = MkArbFree.__call__
    def record(self, *args, **kwargs):
        calls.append(sum(len(k) for k in kwargs["strikes"]))
        return original(self, *args, **kwargs)
    monkeypatch.setattr(MkArbFree, "__call__", record)
    result = fit_sanos_day("SPX", DAY, MkArbFree(smoothness=.25), override_cache_mode="off", verbose=Context.quiet)
    assert calls == [len(enriched), len(expected)]
    assert calls[1] < calls[0]
    keys = ["expiry_id", "pure_strike", "pure_bid_price", "pure_ask_price"]
    retained = expected.loc[expected.expiry_id.isin(result.expiry_id), keys].reset_index(drop=True)
    pd.testing.assert_frame_equal(result[keys].reset_index(drop=True), retained)
    assert np.isfinite(result.pure_fitX_price).all()
    # Selection uses normalize=False: strikes, forwards and quotes stay in cash units.
    native = expected.set_index(["expiry_id", "pure_strike"]).loc[list(zip(result.expiry_id, result.pure_strike, strict=True))]
    for name in ["strike", "fwd", "spot", "mkt_call_bid", "call_bid"]:
        np.testing.assert_array_equal(result[name].to_numpy(), native[name].to_numpy(), err_msg=name)
    assert result.strike.min() > 100.
    with pytest.raises(ValueError, match="native coordinates"):
        fit_sanos_day("SPX", DAY, MkArbFree(smoothness=.25), options_filter=OptionsFilter(), override_cache_mode="off", verbose=QUIET)


@pytest.mark.parametrize("skip_bad_days", [False, True])
def test_time_series_all_empty_days_raise_explicit_error(monkeypatch, skip_bad_days):
    definition = TimeSeriesDefinition()
    schema = timeseries.SCHEMA_OPTION_DAY(definition.mk_arb_free, definition.options_filter.normalize)
    empty = pd.DataFrame({name: pd.Series(dtype=dtype) for name, dtype in schema.items()})
    monkeypatch.setattr(timeseries, "filter_options_day", lambda **kwargs: empty)
    with pytest.warns(UserWarning, match="no data after filtering"):
        with pytest.raises(RuntimeError, match="No option data remains for SPX.*after filtering"):
            build_time_series("SPX", DateRange(DAY, DAY), include_fields=None, exclude_fields=None,
                              time_series_def=definition, skip_bad_days=skip_bad_days,
                              override_cache_mode="off", verbose=Context.quiet)


def test_time_series_no_eligible_dates_raise_explicit_error(monkeypatch):
    dates = DateRange(DAY, DAY)
    monkeypatch.setattr(dates, "get_business_days", lambda: [])
    with pytest.raises(RuntimeError, match="No eligible business days for SPX"):
        build_time_series("SPX", dates, include_fields=None, exclude_fields=None,
                          time_series_def=TimeSeriesDefinition(), override_cache_mode="off", verbose=Context.quiet)


def test_zero_smoothness_is_the_linear_model() -> None:
    assert MkArbFree(smoothness=0.).smoothness is None
    assert str(MkArbFree(smoothness=0.)) == str(MkArbFree())
    assert named_unique_filename48_8("x", MkArbFree(smoothness=0.)) == named_unique_filename48_8("x", MkArbFree())
    assert named_unique_filename48_8("x", MkArbFree(smoothness=.1)) != named_unique_filename48_8("x", MkArbFree())


def test_day_fit_below_the_minimum_share_within_bid_ask_fails(market_day, monkeypatch) -> None:
    """A fit is a failure, and never a stored result, if too few quotes end up within bid/ask."""
    _, enriched = market_day
    within = 1. - arbfree.fit_model("SPX", DAY, enriched, MkArbFree(smoothness=.1), QUIET)["stats"]["fraction_outside"]
    assert within >= arbfree.FAIL_MIN_WITHIN == .25
    monkeypatch.setattr(arbfree, "FAIL_MIN_WITHIN", within + 1e-6)
    with pytest.raises(RuntimeError, match="fit failed"):
        arbfree.fit_model("SPX", DAY, enriched, MkArbFree(smoothness=.1), QUIET)


def test_fitted_model_reproduces_rows_and_reports_statistics(market_day) -> None:
    _, enriched = market_day
    config = MkArbFree(smoothness=.1)
    fitted = arbfree.fit_model("SPX", DAY, enriched, config, QUIET)
    model = ArbFreePricer.from_dict(fitted["model"])
    stats = fitted["stats"]
    assert not fitted["empty"]
    assert stats["num_options"] == len(enriched) and stats["num_input_expiries"] == enriched.expiry_id.nunique()
    assert stats["num_surface_fits"] == 1                  # one surface fit: no reweighting in this configuration
    assert stats["within_first_fit"] == stats["within_kept_fit"] and 0. < stats["within_first_fit"] <= 1.
    assert stats["num_expiries"] == len(model.expiries) == stats["num_input_expiries"] - len(stats["dropped_expiry_ids"])
    # statistics are those of the model on every input quote
    groups = [g.sort_values("pure_strike") for _, g in enriched.groupby("expiry_id")]
    market = dict(expiries=np.array([float(g.tte_y.iloc[0]) for g in groups]),
                  strikes=[g.pure_strike.to_numpy(float) for g in groups],
                  bids=[g.pure_bid_price.to_numpy(float) for g in groups],
                  asks=[g.pure_ask_price.to_numpy(float) for g in groups])
    errors = np.concatenate(model.compute_market_fit(**market, and_vols=False).fit_errs)
    assert stats["num_outside"] == int((errors > 0).sum())
    assert stats["fraction_outside"] == pytest.approx((errors > 0).mean())
    # the rows derived from the stored model are the rows of the daily fit
    rows = arbfree.fitted_rows("SPX", DAY, enriched, fitted, mode_surface=True, verbose=QUIET)
    direct = mk_arb_free_day("SPX", DAY, enriched_data=enriched, mk_arb_free=config, override_cache_mode="off", verbose=QUIET)
    pd.testing.assert_frame_equal(rows, direct)
    np.testing.assert_allclose(rows.pure_fitX_price.to_numpy(float),
                               np.concatenate([model.price(t, k, mode="surface") for t, k in zip(market["expiries"], market["strikes"])
                                               if t in set(model.expiries.tolist())]), rtol=0, atol=1e-5)  # interior-point accuracy; a tenth of the spread floor


def test_batch_command_reports_failed_days_and_continues(monkeypatch) -> None:
    from click.testing import CliRunner

    import openqdata.widb.sanos  # noqa: F401  (resolve its cache dependencies before patching)
    done = []
    def model(ticker, d, **kwargs):
        if d == date(2005, 11, 22):
            raise RuntimeError("solver exploded")
        done.append(("model", d))
    monkeypatch.setattr(arbfree, "arb_free_model_day", model)
    monkeypatch.setattr(arbfree, "mk_arb_free_day", lambda ticker, d, **kwargs: done.append(("rows", d)))
    result = CliRunner().invoke(arbfree.main, ["SPX", "--period", "2005-11-21", "2005-11-23", "--workers", "1", "--threading"])
    assert result.exit_code == 1
    assert sorted(done) == [("model", date(2005, 11, 21)), ("model", date(2005, 11, 23)), ("rows", date(2005, 11, 21)), ("rows", date(2005, 11, 23))]
    assert "FAILED SPX 2005-11-22" in result.output and "solver exploded" in result.output
    assert "| SPX | all | 0 | 300 | 3 | 1 |" in result.output             # the timing table of the pass


def test_batch_command_retries_failed_days_with_longer_limits_and_writes_the_timing_report(monkeypatch, tmp_path) -> None:
    from click.testing import CliRunner

    import openqdata.widb.sanos  # noqa: F401  (resolve its cache dependencies before patching)
    calls = []
    def model(ticker, d, mk_arb_free, **kwargs):
        calls.append((mk_arb_free.smoothness, mk_arb_free.timeout_seconds, d))
        if d == date(2005, 11, 22) and mk_arb_free.timeout_seconds < 30.:
            raise RuntimeError("time limit")
    monkeypatch.setattr(arbfree, "arb_free_model_day", model)
    monkeypatch.setattr(arbfree, "mk_arb_free_day", lambda ticker, d, **kwargs: None)
    report = tmp_path / "timing.md"
    args = ["SPX", "--period", "2005-11-21", "2005-11-23", "--workers", "1", "--threading", "--smoothness", "0", "--smoothness", "0.1"]
    result = CliRunner().invoke(arbfree.main, args + ["--timeout-seconds", "10", "--timeout-seconds", "30", "--timeout-seconds", "90", "--report", str(report)])
    assert result.exit_code == 0
    # each smoothness is one pass; only the failed day is fitted again, and a limit which is not needed is not used
    days = [date(2005, 11, 21), date(2005, 11, 22), date(2005, 11, 23)]
    assert calls == [(eta, 10., d) for d in days for eta in [None]] + [(None, 30., days[1])] + [(.1, 10., d) for d in days] + [(.1, 30., days[1])]
    table = report.read_text()
    assert "| SPX | all | 0 | 10 | 3 | 1 |" in table and "| SPX | all | 0.1 | 30 | 1 | 0 |" in table and table.count("\n") == 6
    # without a longer limit the failure stands
    assert CliRunner().invoke(arbfree.main, args + ["--timeout-seconds", "10"]).exit_code == 1
    # single dates instead of a period: non-business days are ignored
    calls.clear()
    assert CliRunner().invoke(arbfree.main, ["SPX", "--date", "2005-11-23", "--date", "2005-11-21", "--date", "2005-11-20", "--workers", "1", "--threading"]).exit_code == 0
    assert [d for _, _, d in calls] == [days[0], days[2]]
    # most recent days first
    calls.clear()
    assert CliRunner().invoke(arbfree.main, ["SPX", "--period", "2005-11-21", "2005-11-23", "--newest-first", "--workers", "1", "--threading", "--timeout-seconds", "30"]).exit_code == 0
    assert [d for _, _, d in calls] == days[::-1]


def test_batch_refresh_retries_a_failed_day_as_a_refresh(monkeypatch) -> None:
    # A day whose refresh fails, here in the selection refit of the reduced set, must be refreshed again on the
    # retry with the next time limit, not accepted from the old caches.
    from click.testing import CliRunner

    from openqdata.widb import sanos
    calls = []
    def rows(ticker, d, mk_arb_free, override_cache_mode, **kwargs):
        calls.append(("selection", mk_arb_free.timeout_seconds, override_cache_mode))
        if mk_arb_free.timeout_seconds < 30.:
            raise RuntimeError("time limit")
    monkeypatch.setattr(arbfree, "enrich_day", lambda ticker, d, **kwargs: None)
    monkeypatch.setattr(arbfree, "mk_arb_free_day", rows)
    monkeypatch.setattr(sanos, "_selected", lambda *args: None)
    monkeypatch.setattr(sanos, "fit_sanos_day", lambda ticker, d, mk_arb_free, override_cache_mode, **kwargs:
                        calls.append(("reduced", mk_arb_free.timeout_seconds, override_cache_mode)))
    monkeypatch.setattr(sanos, "fit_sanos_model_day", lambda *args, **kwargs: calls.append(("cached", None, kwargs["override_cache_mode"])))
    result = CliRunner().invoke(arbfree.main, ["SPX", "--date", "2005-11-21", "--population", "flt", "--smoothness", "0", "--workers", "1", "--threading",
                                               "--refresh", "--refresh-selection", "--timeout-seconds", "10", "--timeout-seconds", "30"])
    assert result.exit_code == 0, result.output
    assert calls == [("selection", 10., "update"), ("selection", 30., "update"), ("reduced", 30., "update")]


def test_fit_statistics_evaluates_cached_daily_fits_on_both_option_sets(monkeypatch) -> None:
    from types import SimpleNamespace

    from cdxcore.subdir import CacheMustExistError

    from openqdata.widb import fitstats
    days = [date(2005, 11, 21), date(2005, 11, 22), date(2005, 11, 23)]
    def stats(within_all, within_flt, mean, median, seconds, options=100, empty=False):
        return dict(empty=empty, model=dict(within=dict(all=within_all, flt=within_flt)),
                    stats=dict(num_options=options, num_input_expiries=3, num_expiries=0 if empty else 2,
                               dropped_expiry_ids=np.array([1] if not empty else [1, 2, 3]), fraction_outside=0., mean_excess=mean,
                               median_excess=median, run_time_expiry=seconds, run_time_surface=1., num_outside=0))
    stored = {days[0]: stats(90., 95., .4, .2, 1.), days[1]: stats(70., 85., .8, .6, 3.), days[2]: stats(0., 0., 0., 0., 0., empty=True)}
    stored[days[1]]["stats"]["num_surface_fits"] = 3       # this day was reweighted; the others predate the field
    seen = []
    def model(ticker, d, **kwargs):
        seen.append(kwargs["override_cache_mode"])
        if d not in stored:
            raise CacheMustExistError("x", "missing")
        return stored[d]
    def quotes(name):
        def read(ticker, d, **kwargs):
            seen.append(kwargs["override_cache_mode"])
            return name
        return read
    monkeypatch.setattr(fitstats, "arb_free_model_day", model)
    monkeypatch.setattr(fitstats, "enrich_day", quotes("all"))
    monkeypatch.setattr(fitstats, "filter_options_day", quotes("flt"))
    monkeypatch.setattr(fitstats, "ArbFreePricer", SimpleNamespace(from_dict=lambda stored_model: stored_model))
    monkeypatch.setattr(fitstats, "_within_percent", lambda fitted_model, ticker, d, rows: np.nan if rows is None else fitted_model["within"][rows])
    frame = fitstats.fit_statistics("SPX", DateRange(start=days[0], end=days[2], exclude_half_days=False))
    assert set(seen) == {"cacheonly"}                      # models and quotes are read, never fitted
    assert frame.index.tolist() == days and frame.columns.tolist() == fitstats.COLUMNS
    # the same model is measured on the full book and on the reduced set
    assert frame.within_all_percent.tolist()[:2] == [90., 70.] and frame.within_flt_percent.tolist()[:2] == [95., 85.]
    assert np.isnan(frame.within_all_percent.iloc[2]) and np.isnan(frame.within_flt_percent.iloc[2])
    assert frame.fit_seconds.tolist()[:2] == [2., 4.] and frame.num_dropped_expiries.tolist() == [1, 1, 3]
    assert frame.num_surface_fits.tolist() == [1, 3, 1]
    assert frame.within_first_fit_percent.isna().all()     # not recorded in these stored statistics
    summary = fitstats.summarize(frame)
    assert summary == dict(dates=3, dates_without_fit=1, mean_within_all_percent=pytest.approx(80.), mean_within_flt_percent=pytest.approx(90.),
                           mean_excess=pytest.approx(.6), median_of_median_excess=pytest.approx(.4), median_fit_seconds=3., median_options=100.,
                           dates_reweighted=1)
    table = fitstats.summary_table({("all", None): summary, ("flt", None): summary | dict(mean_within_all_percent=50., mean_within_flt_percent=99.)})
    # one table per option set the fit is measured on, with both models side by side
    assert "**Quotes of the full book within bid/ask (mean daily)**" in table and "| 0 | 80.00% | 50.00% |" in table
    assert "**Quotes of the reduced set within bid/ask (mean daily)**" in table and "| 0 | 90.00% | 99.00% |" in table
    assert "| full book | 0 | 3 | 1 | 1 | 0.600 | 0.400 | 3.00 | 100 |" in table
    # a day without a cached fit is an error unless explicitly skipped
    del stored[days[1]]
    with pytest.raises(LookupError, match="1 of 3 days have no cached fit"):
        fitstats.fit_statistics("SPX", DateRange(start=days[0], end=days[2], exclude_half_days=False))
    assert fitstats.fit_statistics("SPX", DateRange(start=days[0], end=days[2], exclude_half_days=False), skip_missing=True).index.tolist() == [days[0], days[2]]
    # a fit whose reduced-set quotes are not cached (no linear full-book fit to select them from) is still a fit
    def not_cached(ticker, d, **kwargs):
        raise CacheMustExistError("x", "missing")
    monkeypatch.setattr(fitstats, "filter_options_day", not_cached)
    with pytest.warns(UserWarning, match="1 of 1 fitted days are not evaluated on the reduced set"):
        frame = fitstats.fit_statistics("SPX", DateRange(start=days[0], end=days[2], exclude_half_days=False), skip_missing=True)
    assert frame.index.tolist() == [days[0], days[2]]
    assert frame.within_all_percent.iloc[0] == 90. and frame.within_flt_percent.isna().all()

def test_fit_config_gives_the_benchmark_settings_per_smoothness() -> None:
    linear, smooth, smoother = arbfree.fit_config(0.), arbfree.fit_config(.1), arbfree.fit_config(.25)
    assert (linear.smoothness, linear.mid_fit_weight, linear.reweight_max_iter) == (None, 1., 1)
    assert (smooth.smoothness, smooth.mid_fit_weight, smooth.reweight_max_iter, smooth.reweight_min_within) == (.1, .01, 4, .9)
    assert (smoother.smoothness, smoother.mid_fit_weight, smoother.reweight_max_iter, smoother.reweight_min_within) == (.25, 1., 4, .75)
    assert arbfree.fit_config(None) == linear and arbfree.fit_config(.15).mid_fit_weight == .01      # unlisted levels use the settings of 0.1
    # overrides replace single fields; None leaves the benchmark setting
    assert arbfree.fit_config(.1, timeout_seconds=30., mid_fit_weight=None) == replace(smooth, timeout_seconds=30.)
    assert arbfree.fit_config(.1, mid_fit_weight=1.).mid_fit_weight == 1.
    # the three configurations are three different stored data sets
    assert len({named_unique_filename48_8("x", c) for c in (linear, smooth, smoother)}) == 3


def test_batch_refresh_refits_each_model_once_and_keeps_its_inputs(tmp_path) -> None:
    # Writable caches need a separate process outside test mode, as in the time-series cache test.
    script = dedent(f"""
        import runpy
        from types import SimpleNamespace
        import pytest
        from click.testing import CliRunner

        checks = runpy.run_path({str(Path(__file__).resolve())!r})
        from openqdata.widb import arbfree, sanos
        fits = []
        original = arbfree.fit_model
        def counting(ticker, d, data, mk_arb_free, verbose=None):
            fits.append(mk_arb_free.smoothness)
            return original(ticker, d, data, mk_arb_free, verbose)
        with pytest.MonkeyPatch.context() as patch:
            checks['provider_inputs'].__wrapped__(patch, SimpleNamespace())
            patch.setattr(arbfree, 'fit_model', counting)
            patch.setattr(sanos, 'fit_model', counting)
            args = ['SPX', '--date', str(checks['DAY']), '--workers', '1', '--threading', '--smoothness', '0']
            for population in ['all', 'flt']:
                assert CliRunner().invoke(arbfree.main, args + ['--population', population]).exit_code == 0
            # the linear full-book fit; for the reduced set, the linear full-book fit with its own cleaning, then the set selected from it
            assert fits == [None, None, None], fits
            fits.clear()
            for population in ['all', 'flt']:
                result = CliRunner().invoke(arbfree.main, args + ['--population', population, '--refresh'])
                assert result.exit_code == 0, result.output
            # one refit per option set; the reduced-set refresh does not refit the full book it is selected from
            assert fits == [None, None], fits
        """)
    environment = os.environ.copy()
    config = tmp_path / "config.toml"
    config.write_text("", encoding="utf-8")
    environment.update(OQ_DATA_ROOT=str(tmp_path), OQ_DATA_CONFIG=str(config), OQ_DATA_RAW=str(tmp_path / "raw"),
                       OQ_DATA_PROCESSED=str(tmp_path / "processed"), OQ_DATA_TEST_MODE="0", OQ_DATA_CACHE_MODE="on",
                       PYTHONDONTWRITEBYTECODE="1", PYTHONPATH=str(Path(__file__).resolve().parents[2] / "src"))
    result = subprocess.run([sys.executable, "-c", script], cwd=tmp_path, env=environment, text=True, capture_output=True, timeout=300)
    assert result.returncode == 0, result.stdout + result.stderr


def test_bad_days_per_ticker_are_sets() -> None:
    from openqdata.widb.bad import BAD
    # an entry with only commented-out dates must still be a set: callers subtract it from sets of days
    assert all(isinstance(days, set) for days in BAD.DAYS_TICKER.values())


def test_migration_order_refreshes_cleaning_full_book_and_selection(tmp_path) -> None:
    # A cleaning change (here: one expiry declared irregular, as for a market closure) reaches the stored fits only
    # through the documented order: widb.day --refresh for both cleanings, then the full book, then the reduced set with --refresh-selection.
    script = dedent(f"""
        import runpy
        from types import SimpleNamespace
        import pytest
        from click.testing import CliRunner

        checks = runpy.run_path({str(Path(__file__).resolve())!r})
        from openqdata.widb import arbfree, day, sanos
        DAY = checks['DAY']
        with pytest.MonkeyPatch.context() as patch:
            inputs = checks['provider_inputs'].__wrapped__(patch, SimpleNamespace())
            args = ['SPX', '--date', str(DAY), '--workers', '1', '--threading', '--smoothness', '0']
            for population in ['all', 'flt']:
                assert CliRunner().invoke(arbfree.main, args + ['--population', population]).exit_code == 0
            expiries = lambda f: int(f['stats']['num_input_expiries'])
            model_all = lambda: arbfree.arb_free_model_day('SPX', DAY, mk_arb_free=arbfree.fit_config(0), override_cache_mode='cacheonly')
            model_flt = lambda: sanos.fit_sanos_model_day('SPX', DAY, arbfree.fit_config(0), override_cache_mode='cacheonly')
            before_all, before_flt = expiries(model_all()), expiries(model_flt())
            closed = sorted(set(inputs['quotes']['exdate']))[1]
            patch.setattr(day, 'IRREGULAR_EXPIRES', set(day.IRREGULAR_EXPIRES) | {{__import__('pandas').Timestamp(closed).date()}})
            # 1. cleaned days
            assert CliRunner().invoke(day.main, ['SPX', '--period', str(DAY), str(DAY), '--workers', '1', '--threading', '--refresh']).exit_code == 0
            assert CliRunner().invoke(day.main, ['SPX', '--period', str(DAY), str(DAY), '--workers', '1', '--threading', '--refresh',
                                                 '--liquidity', 'traded', '--forward-weighting', 'spread']).exit_code == 0
            # a fit-only refresh of the reduced set still selects from the old linear fit
            assert CliRunner().invoke(arbfree.main, args + ['--population', 'flt', '--refresh']).exit_code == 0
            assert expiries(model_flt()) == before_flt
            # 2. reduced set with a new selection: --refresh-selection alone rebuilds it, the full book is not needed
            assert CliRunner().invoke(arbfree.main, args + ['--population', 'flt', '--refresh', '--refresh-selection']).exit_code == 0
            assert expiries(model_flt()) == before_flt - 1 and expiries(model_all()) == before_all, (before_all, before_flt)
            # 3. full book
            assert CliRunner().invoke(arbfree.main, args + ['--population', 'all', '--refresh']).exit_code == 0
            assert expiries(model_all()) == before_all - 1, before_all
            assert CliRunner().invoke(arbfree.main, args + ['--population', 'flt', '--refresh-selection']).exit_code != 0   # needs --refresh
        """)
    environment = os.environ.copy()
    config = tmp_path / "config.toml"
    config.write_text("", encoding="utf-8")
    environment.update(OQ_DATA_ROOT=str(tmp_path), OQ_DATA_CONFIG=str(config), OQ_DATA_RAW=str(tmp_path / "raw"),
                       OQ_DATA_PROCESSED=str(tmp_path / "processed"), OQ_DATA_TEST_MODE="0", OQ_DATA_CACHE_MODE="on",
                       PYTHONDONTWRITEBYTECODE="1", PYTHONPATH=str(Path(__file__).resolve().parents[2] / "src"))
    result = subprocess.run([sys.executable, "-c", script], cwd=tmp_path, env=environment, text=True, capture_output=True, timeout=600)
    assert result.returncode == 0, result.stdout[-3000:] + result.stderr[-3000:]


def test_widb_page_examples_run_on_a_synthetic_fit(market_day, monkeypatch) -> None:
    """The Python examples of docs/widb/index.md (reading, plotting the smiles and the surface) on a synthetic day."""
    import re

    import matplotlib
    matplotlib.use("Agg")
    _, enriched = market_day
    config = arbfree.fit_config(0.1)
    fitted = arbfree.arb_free_model_day("SPX", DAY, enriched_data=enriched, mk_arb_free=config, override_cache_mode="off", verbose=QUIET)
    rows = mk_arb_free_day("SPX", DAY, enriched_data=enriched, mk_arb_free=config, override_cache_mode="off", verbose=QUIET)
    from openqdata.widb import sanos
    # the examples read cached fits; serve the synthetic ones instead, whatever the arguments
    monkeypatch.setattr(arbfree, "arb_free_model_day", lambda *a, **k: fitted)
    monkeypatch.setattr(arbfree, "mk_arb_free_day", lambda *a, **k: rows)
    monkeypatch.setattr(sanos, "fit_sanos_model_day", lambda *a, **k: fitted)
    page = (Path(__file__).resolve().parents[2] / "docs" / "widb" / "index.md").read_text(encoding="utf-8")
    section = page.split("## Using the data", 1)[1].split("\n## ", 1)[0]
    blocks = re.findall(r"```python\n(.*?)```", section, flags=re.S)
    assert len(blocks) == 3
    for i, block in enumerate(blocks):
        namespace: dict = {}
        exec(compile(block, f"docs/widb/index.md block {i}", "exec"), namespace)
        if "fig" in namespace:
            assert namespace["fig"].axes, f"block {i} drew nothing"
    assert namespace["vols"].shape == (10, 101) and np.isfinite(namespace["vols"]).any()
