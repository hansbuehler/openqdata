from __future__ import annotations

import runpy
from dataclasses import fields
from pathlib import Path

import numpy as np
import pytest
from cdxcore.uniquehash import named_unique_filename48_8
from cdxcore.verbose import Context

from openqdata.arbfree.arbfree import MkArbFree

surface_sample = runpy.run_path(str(Path(__file__).resolve().parents[1] / "stored_data/synthetic_widb.py"))["surface_sample"]


def test_mk_arbfree_to_linear_preserves_all_other_settings() -> None:
    original = MkArbFree(
        no_arb_mode="surface",
        smoothness=0.37,
        surface_expiry_linear=False,
        min_half_spread=2.0e-4,
        mid_fit_weight=0.25,
        min_atm_vol=0.07,
        min_dlv=0.03,
        max_dlv=0.8,
        timeout_seconds=123.0,
        min_strikes_per_expiry=7,
        min_density=2.0e-4,
        min_dC_eps=2.0e-3,
        _remove_no_arb_strikes=False,
    )

    linear = original.to_linear()

    assert linear is not original
    assert linear.is_linear()
    assert linear.smoothness is None
    for field in fields(MkArbFree):
        if field.name != "smoothness":
            assert getattr(linear, field.name) == getattr(original, field.name)


def _assert_density(strikes: np.ndarray, density: np.ndarray) -> None:
    assert density.shape == strikes.shape
    assert density.min() >= -1e-9
    assert density.sum() == pytest.approx(1.0, abs=1e-8)
    assert strikes @ density == pytest.approx(1.0, abs=1e-8)


def _assert_within_quotes(fit: np.ndarray, bids: np.ndarray, asks: np.ndarray, mask: np.ndarray) -> None:
    assert np.all(fit[mask] >= bids[mask] - 1e-7)
    assert np.all(fit[mask] <= asks[mask] + 1e-7)


def _assert_expiry_result_invariants(
    result,
    input_expiries: np.ndarray,
    input_strikes: list[np.ndarray],
    input_bids: list[np.ndarray],
    input_asks: list[np.ndarray],
) -> None:
    count = len(result.expiries)
    assert count > 0
    for name in ("xstrikes", "xdensities", "masks", "fits1", "strikes", "bids", "asks", "input_index", "variances"):
        assert len(result[name]) == count, name
    assert np.all(np.diff(result.expiries) > 0.0)

    input_index = np.asarray(result.input_index, dtype=np.int32)
    assert np.all(np.diff(input_index) > 0)
    np.testing.assert_array_equal(result.expiries, input_expiries[input_index])

    for output_index, source_index in enumerate(input_index):
        xstrikes_t = result.xstrikes[output_index]
        mask_t     = np.asarray(result.masks[output_index], dtype=bool)
        fit1_t     = result.fits1[output_index]
        assert mask_t.shape == fit1_t.shape == input_strikes[source_index].shape
        assert np.all(np.diff(xstrikes_t) > 0.0)
        assert np.array_equal(input_strikes[source_index][mask_t], xstrikes_t[1:-1])
        assert np.all(np.isfinite(fit1_t))
        _assert_within_quotes(fit1_t, input_bids[source_index], input_asks[source_index], mask_t)
        _assert_density(xstrikes_t, result.xdensities[output_index])
        # Boundary strikes widen in time (arXiv:2601.11209 remark 2.7).
        if output_index > 0:
            assert xstrikes_t[0] <= result.xstrikes[output_index - 1][0]
            assert xstrikes_t[-1] >= result.xstrikes[output_index - 1][-1]


def _assert_surface_result_invariants(
    result,
    input_expiries: np.ndarray,
    input_strikes: list[np.ndarray],
    input_bids: list[np.ndarray],
    input_asks: list[np.ndarray],
    *,
    fitsx_within_quotes: bool,
    calendar_tolerance: float = 1e-12,
) -> None:
    _assert_expiry_result_invariants(result, input_expiries, input_strikes, input_bids, input_asks)
    count = len(result.expiries)
    for name in ("fitsX", "mstrikes", "mdensities", "xix_to_mix"):
        assert len(result[name]) == count, name

    for output_index, source_index in enumerate(result.input_index):
        xstrikes_t   = result.xstrikes[output_index]
        mask_t       = np.asarray(result.masks[output_index], dtype=bool)
        fitx_t       = result.fitsX[output_index]
        mstrikes_t   = result.mstrikes[output_index]
        xix_to_mix_t = result.xix_to_mix[output_index]

        assert fitx_t.shape == mask_t.shape
        assert np.all(np.isfinite(fitx_t))
        if fitsx_within_quotes:
            _assert_within_quotes(fitx_t, input_bids[source_index], input_asks[source_index], mask_t)
        assert np.all(np.diff(mstrikes_t) > 0.0)
        if xix_to_mix_t is None:
            assert np.array_equal(mstrikes_t, xstrikes_t)
        else:
            assert np.array_equal(mstrikes_t[xix_to_mix_t], xstrikes_t)
        _assert_density(mstrikes_t, result.mdensities[output_index])

    # Calendar no-arbitrage: model call prices do not decrease in expiry on each later model grid.
    for t in range(1, count):
        strikes_t = result.mstrikes[t]
        earlier   = np.maximum(0.0, result.mstrikes[t - 1][None, :] - strikes_t[:, None]) @ result.mdensities[t - 1]
        later     = np.maximum(0.0, strikes_t[None, :] - strikes_t[:, None]) @ result.mdensities[t]
        assert np.min(later - earlier) >= -calendar_tolerance


@pytest.mark.parametrize("expect_drop", [False, True])
def test_mk_arbfree_surface_on_synthetic_samples(expect_drop: bool) -> None:
    expiries, strikes, bids, asks = surface_sample(expect_drop)

    result = MkArbFree("surface")(expiries, strikes, bids, asks, verbose=Context.quiet)

    # The concave middle expiry carries butterfly arbitrage and must be dropped.
    assert list(result.input_index) == ([0, 2] if expect_drop else [0, 1, 2])
    assert result.expiry_linear is False
    _assert_surface_result_invariants(result, expiries, strikes, bids, asks, fitsx_within_quotes=True)


@pytest.mark.parametrize("expect_drop", [False, True])
def test_mk_arbfree_expiry_mode_skips_surface_fit(expect_drop: bool) -> None:
    expiries, strikes, bids, asks = surface_sample(expect_drop)

    result = MkArbFree("expiry")(expiries, strikes, bids, asks, verbose=Context.quiet)

    assert list(result.input_index) == ([0, 2] if expect_drop else [0, 1, 2])
    assert result.fitsX is None and result.mstrikes is None and result.mdensities is None and result.xix_to_mix is None
    assert result.run_time_surface is None
    _assert_expiry_result_invariants(result, expiries, strikes, bids, asks)
    with pytest.raises(ValueError, match='Cannot use \'mode\' "surface"'):
        result.price(.5, np.array([1.0]), mode="surface")
    np.testing.assert_array_equal(result.price(.5, np.array([.9, 1.1])), result.price(.5, np.array([.9, 1.1]), mode="expiry"))


def test_mk_arbfree_smooth_surface_keeps_linear_expiry_fit() -> None:
    expiries, strikes, bids, asks = surface_sample(False)

    result = MkArbFree("surface", smoothness=.25)(expiries, strikes, bids, asks, verbose=Context.quiet)

    assert result.smoothness == .25
    assert result.expiry_linear is True
    assert list(result.input_index) == [0, 1, 2]
    # the smooth surface comes from an interior-point solver, which is accurate to its tolerance, not to a vertex
    _assert_surface_result_invariants(result, expiries, strikes, bids, asks, fitsx_within_quotes=True, calendar_tolerance=1e-8)


@pytest.mark.parametrize("smoothness,expected", [(None, {"HIGHS simplex"}), (.25, {"HIGHS ipm"})])
def test_mk_arbfree_surface_solver_choice(monkeypatch, smoothness, expected) -> None:
    """Both start with HiGHS: smooth surface fits with its interior-point method, linear ones with simplex."""
    import cvxpy as cp
    expiries, strikes, bids, asks = surface_sample(False)
    used, solve = [], cp.Problem.solve

    def recording_solve(self, *args, **kwargs):
        used.append((len(self.variables()), f"{kwargs['solver']} {kwargs['highs_options']['solver']}"))
        return solve(self, *args, **kwargs)

    monkeypatch.setattr(cp.Problem, "solve", recording_solve)
    MkArbFree("surface", smoothness=smoothness)(expiries, strikes, bids, asks, verbose=Context.quiet)

    # the surface problem is the one with a density variable per expiry
    most = max(n for n, _ in used)
    assert most >= len(expiries)
    assert {solver for n, solver in used if n == most} == expected
    # per-expiry fits stay linear and therefore on simplex
    assert {solver for n, solver in used if n < most} <= {"HIGHS simplex"}


@pytest.mark.parametrize("smoothness", [None, .25])
def test_mk_arbfree_price_modes_reproduce_stored_fits(smoothness) -> None:
    expiries, strikes, bids, asks = surface_sample(False)
    result = MkArbFree("surface", smoothness=smoothness)(expiries, strikes, bids, asks, verbose=Context.quiet)

    for t, expiry in enumerate(result.expiries):
        # "expiry" prices the (linear) per-expiry density, "surface" the smoothed surface density.
        np.testing.assert_allclose(result.price(expiry, result.strikes[t], mode="expiry"), result.fits1[t], rtol=0.0, atol=1e-12)
        np.testing.assert_allclose(result.price(expiry, result.strikes[t], mode="surface"), result.fitsX[t], rtol=0.0, atol=1e-12)
        np.testing.assert_array_equal(result.price(expiry, result.strikes[t]), result.price(expiry, result.strikes[t], mode="surface"))

    # Both kernels collapse to intrinsic value below one minute.
    strikes_0 = np.array([.8, 1.0, 1.2])
    for mode in ("expiry", "surface"):
        np.testing.assert_allclose(result.price(0.0, strikes_0, mode=mode), [.2, 0.0, 0.0], rtol=0.0, atol=1e-15)


def test_mk_arbfree_cache_key_ignores_operational_fields() -> None:
    def key(config: MkArbFree) -> str:
        return named_unique_filename48_8("arbfree", config)

    base = key(MkArbFree())
    assert key(MkArbFree(timeout_seconds=1.0)) == base
    assert key(MkArbFree(timeout_seconds=None)) == base
    assert key(MkArbFree(_eps_no_arb=.5, _debug_verbose_cvxpy={"surface"}, _remove_no_arb_strikes=False)) == base
    # surface_expiry_linear only matters for a smooth surface fit.
    assert key(MkArbFree(surface_expiry_linear=False)) == base
    assert key(MkArbFree("expiry", smoothness=.2, surface_expiry_linear=False)) == key(MkArbFree("expiry", smoothness=.2))
    assert key(MkArbFree(smoothness=.2, surface_expiry_linear=False)) != key(MkArbFree(smoothness=.2))
    assert key(MkArbFree(smoothness=.2)) != base
    assert key(MkArbFree(smoothness=.2)) != key(MkArbFree(smoothness=.3))
    assert key(MkArbFree("expiry")) != base
    assert key(MkArbFree(min_half_spread=2e-4)) != base


def test_make_extended_strikes_trims_invalid_boundary_slopes() -> None:
    arbfree = MkArbFree(no_arb_mode="expiry")
    strikes = np.array([0.60, 0.75, 0.90, 1.00, 1.10, 1.20, 1.30, 1.45], dtype=np.float64)
    mids = np.array([0.50, 0.32, 0.20, 0.13, 0.08, 0.04, 0.03995, 0.03990], dtype=np.float64)
    bids = mids - 0.01
    asks = mids + 0.01

    xstrikes, mask, notice = arbfree.make_extended_strikes(strikes, bids, asks)

    expected_mask = np.array([False, True, True, True, True, False, False, False])
    np.testing.assert_array_equal(mask, expected_mask)
    np.testing.assert_allclose(xstrikes[1:-1], strikes[mask], rtol=0.0, atol=0.0)
    np.testing.assert_allclose(xstrikes[[0, -1]], np.array([0.2, 1.5]), rtol=0.0, atol=1e-12)
    assert notice is not None
    assert notice() == "removed 4 out of 8 strikes to ensure -1 < dC/dK[0] and dC/dK[-1] < 0"


def test_make_extended_strikes_respects_previous_boundaries() -> None:
    arbfree = MkArbFree(no_arb_mode="expiry", min_strikes_per_expiry=3)
    strikes = np.array([0.80, 0.90, 1.00, 1.10, 1.20], dtype=np.float64)
    mids = np.array([0.22, 0.13, 0.06, 0.02, 0.005], dtype=np.float64)
    bids = mids - 0.002
    asks = mids + 0.002

    xstrikes, mask, notice = arbfree.make_extended_strikes(
        strikes,
        bids,
        asks,
        prev_lower=0.25,
        prev_upper=1.5,
    )

    np.testing.assert_array_equal(mask, np.ones_like(strikes, dtype=bool))
    np.testing.assert_allclose(xstrikes[1:-1], strikes, rtol=0.0, atol=0.0)
    np.testing.assert_allclose(xstrikes[[0, -1]], np.array([0.25, 1.5]), rtol=0.0, atol=1e-12)
    assert notice is None


@pytest.mark.parametrize("threshold,second,expected_calls", [
    (.9, None, ["ipm"]),                                   # an early stop with a good fit is kept
    (1.01, (True, "optimal"), ["ipm", "clarabel"]),             # a poor early stop runs the other solver
    (1.01, (False, "user_limit"), ["ipm", "clarabel"]),         # the other solver fails: the first result is kept
])
def test_surface_fit_runs_other_solver_after_poor_early_stop(monkeypatch, threshold, second, expected_calls) -> None:
    """The toy surface fits every quote, so the threshold decides whether its early stop counts as poor."""
    import openqdata.arbfree.arbfree as module
    expiries, strikes, bids, asks = surface_sample(False)
    real, calls = module.SanosLPSolver, []

    class Solver:
        def __init__(self, **kwargs):
            self.kwargs = kwargs

        def __call__(self, **kwargs):
            if self.kwargs["algorithm"] == "simplex":           # the linear per-expiry fits
                return real(**self.kwargs)(**kwargs)
            calls.append(self.kwargs["algorithm"])
            if len(calls) == 1:
                assert real(**{**self.kwargs, "algorithm": "simplex"})(**kwargs)[0]
                return True, "user_limit", False
            assert self.kwargs["no_fallback"] is True
            if not second[0]:
                for variable, _ in kwargs["variables"]:         # a failed solver leaves no usable values
                    variable.value = None
                return False, second[1], False
            assert real(**{**self.kwargs, "algorithm": "simplex", "no_fallback": False})(**kwargs)[0]
            return True, second[1], False

    monkeypatch.setattr(module, "SanosLPSolver", Solver)
    monkeypatch.setattr(module, "EARLY_STOP_MIN_WITHIN", threshold)
    import warnings
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        result = MkArbFree("surface", smoothness=.25)(expiries, strikes, bids, asks, verbose=Context.quiet)

    assert calls == expected_calls
    messages = [str(w.message) for w in caught]
    assert any("running the other solver" in m for m in messages) == (len(expected_calls) == 2)
    _assert_surface_result_invariants(result, expiries, strikes, bids, asks, fitsx_within_quotes=True, calendar_tolerance=1e-8)


def test_method_and_reweighting_are_part_of_the_cache_identity() -> None:
    key = lambda config: named_unique_filename48_8("x", config)
    base = MkArbFree(smoothness=.1)
    assert key(MkArbFree(smoothness=.1, mid_fit_weight=1.)) != key(base) != key(MkArbFree(smoothness=.1, mid_fit_weight=.01))
    assert key(MkArbFree(smoothness=.1, reweight_max_iter=4)) != key(base)
    assert key(MkArbFree(smoothness=.1, reweight_max_iter=4, reweight_min_within=.75)) != key(MkArbFree(smoothness=.1, reweight_max_iter=4))
    assert key(MkArbFree(smoothness=.1, reweight_min_within=.5)) == key(base)                # one fit: the threshold is not used
    # the readable part of the identity names the method and the reweighting
    assert ",mw=0.1," in str(base) and str(base).endswith(",rw=1")
    assert ",mw=0.01," in str(MkArbFree(smoothness=.1, mid_fit_weight=.01)) and ",mw=1," in str(MkArbFree(smoothness=.1, mid_fit_weight=1.))
    assert str(MkArbFree(smoothness=.1, reweight_max_iter=4, reweight_min_within=.75)).endswith(",rw=4@0.75")


@pytest.mark.parametrize("mid_fit_weight", [.01, 1.])
def test_reweighting_repeats_the_surface_fit_and_keeps_the_best(monkeypatch, mid_fit_weight) -> None:
    """The weights go on the bid/ask penalty, or on the mid distance of a pure mid fit; the share within bid/ask never falls."""
    expiries, strikes, bids, asks = surface_sample(False)
    tight = bids, asks                                           # at this smoothness the surface cannot reach most of the quotes
    calls, fit = [], MkArbFree.surface_densities

    def recording(self, **kwargs):
        if len(kwargs["expiries"]) > 1:
            calls.append(kwargs.get("quote_weights"))
        return fit(self, **kwargs)

    monkeypatch.setattr(MkArbFree, "surface_densities", recording)
    def within(model):
        return np.mean(np.concatenate([(f >= b) & (f <= a) for f, b, a in zip(model.fitsX, model.bids, model.asks)]))
    config = dict(smoothness=1.1, mid_fit_weight=mid_fit_weight)
    once = MkArbFree(**config)(expiries, strikes, *tight, verbose=Context.quiet)
    assert len(calls) == 1 and calls[0] is None and within(once) < 1.
    calls.clear()
    info = {}
    again = MkArbFree(**config, reweight_max_iter=3, reweight_min_within=1.)(expiries, strikes, *tight, info=info, verbose=Context.quiet)
    assert info["num_surface_fits"] == len(calls) and info["within_kept_fit"] >= info["within_first_fit"] > 0.
    assert 2 <= len(calls) <= 3 and calls[0] is None
    weights = np.concatenate(calls[1])
    assert np.mean(weights) == pytest.approx(1.) and weights.min() > 0. and weights.max() > weights.min()
    assert within(again) >= within(once)
    # the threshold is already met: no further fit
    calls.clear()
    MkArbFree(**config, reweight_max_iter=3, reweight_min_within=.01)(expiries, strikes, *tight, verbose=Context.quiet)
    assert len(calls) == 1
