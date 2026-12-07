"""SanosFitter end to end and SanosPricer pricing semantics."""
from __future__ import annotations

import math
import runpy
from pathlib import Path

import numpy as np
import pytest
from cdxcore.bs import bs
from cdxcore.uniquehash import named_unique_filename48_8
from cdxcore.verbose import Context

import openqdata.arbfree.sanos as sanos
from openqdata.arbfree.sanos import SanosFitter
from openqdata.arbfree.sanos_tools import SanosPricer
from openqdata.biz_calendar import ONE_MINUTE

call_price = runpy.run_path(str(Path(__file__).resolve().parents[1] / "stored_data/synthetic_widb.py"))["call_price"]

# Unit-forward undiscounted Black-Scholes market at two expiries; the outer xstrikes widen in time.
EXPIRIES = np.array([.25, 1.])
STRIKES  = [np.linspace(.8, 1.2, 9), np.linspace(.7, 1.3, 13)]
MIDS     = [bs.price(k=k, vol=.2, sqrtT=math.sqrt(T)) for k, T in zip(STRIKES, EXPIRIES, strict=True)]
XSTRIKES = [np.concatenate(([.3], STRIKES[0], [2.])), np.concatenate(([.2], STRIKES[1], [2.5]))]


def _fit(smoothness: float | None, **kwargs) -> SanosPricer:
    return SanosFitter(smoothness=smoothness)(EXPIRIES, STRIKES, MIDS, XSTRIKES, verbose=Context.quiet, **kwargs)


@pytest.mark.parametrize("smoothness", [None, .5])
def test_sanos_fitter_returns_arbitrage_free_martingale_surface(smoothness):
    pricer = _fit(smoothness)

    assert isinstance(pricer, SanosPricer)
    assert pricer.smoothness == smoothness
    np.testing.assert_array_equal(pricer.expiries, EXPIRIES)
    # ATM mids are exact BS(0.2) prices, so the implied total variances are 0.04*T.
    np.testing.assert_allclose(pricer.variances, .04 * EXPIRIES, rtol=1e-6)
    assert (pricer.min_dlv, pricer.max_dlv) == (.01, 50.)
    for xstrikes_t, density_t, expected_xstrikes_t in zip(pricer.xstrikes, pricer.xdensities, XSTRIKES, strict=True):
        np.testing.assert_array_equal(xstrikes_t, expected_xstrikes_t)
        assert density_t.shape == xstrikes_t.shape
        assert density_t.min() >= 0.
        assert density_t.sum() == pytest.approx(1., abs=1e-7)
        assert xstrikes_t @ density_t == pytest.approx(1., abs=1e-7)

    # Calendar no-arbitrage on a grid covering both strike ranges.
    strikes = np.linspace(.3, 2., 69)
    assert np.all(pricer(1., strikes) >= pricer(.25, strikes) - 1e-12)

    # Discrete local volatilities respect the configured box up to solver accuracy.
    for dlvsq_t, xstrikes_t in zip(pricer.dlvsqs(), XSTRIKES, strict=True):
        assert dlvsq_t.shape == (len(xstrikes_t) - 2,)
        dlv_t = np.sqrt(dlvsq_t)
        assert dlv_t.min() >= .01 * (1. - 1e-6)
        assert dlv_t.max() <= 50. * (1. + 1e-6)


def test_linear_sanos_fitter_reprices_arbitrage_free_mids():
    pricer = _fit(None)
    for expiry, strikes_t, mids_t in zip(EXPIRIES, STRIKES, MIDS, strict=True):
        np.testing.assert_allclose(pricer(expiry, strikes_t), mids_t, rtol=0., atol=1e-6)


def test_smooth_sanos_fitter_prices_with_its_bs_kernel():
    pricer = _fit(.5)
    # Smoothed calls integrate BS(k/x, sqrt(smoothness * variance / T)) * x against the density.
    for expiry, variance, xstrikes_t, density_t, strikes_t in zip(
        EXPIRIES, pricer.variances, pricer.xstrikes, pricer.xdensities, STRIKES, strict=True,
    ):
        vol = math.sqrt(.5 * variance / expiry)
        kernel = call_price(strikes_t[:, None] / xstrikes_t[None, :], expiry, vol=vol) * xstrikes_t[None, :]
        np.testing.assert_allclose(pricer(expiry, strikes_t), kernel @ density_t, rtol=0., atol=1e-9)


@pytest.mark.parametrize("expiries,strikes,xstrikes,match", [
    (np.array([1., .25]), STRIKES, XSTRIKES, r"Expiries must be positive and strictly increasing, but found \[1\.\s+0\.25\]"),
    (np.array([.25, .25]), STRIKES, XSTRIKES, "Expiries must be positive and strictly increasing"),
    (EXPIRIES, [STRIKES[0][::-1], STRIKES[1]], XSTRIKES, r"Expiry #0 63\.0d: 'strikes' must be positive and increasing\."),
    (EXPIRIES, STRIKES, [XSTRIKES[0], XSTRIKES[1][::-1]], r"Expiry #1 252\.0d: 'xstrikes' must be positive and increasing\."),
])
def test_sanos_fitter_rejects_non_increasing_inputs(expiries, strikes, xstrikes, match):
    with pytest.raises(ValueError, match=match):
        SanosFitter()(expiries, strikes, MIDS, xstrikes, verbose=Context.quiet)


def test_sanos_fitter_rejects_negative_smoothness():
    with pytest.raises(ValueError, match="'smoothness' must be positive or None, but found -1"):
        SanosFitter(smoothness=-1.)


@pytest.mark.parametrize("status,match", [
    ("infeasible", r"^Spx: Cannot find no-arbitrage surface close to mid-points: problem infeasible\?\?"),
    ("infeasible_inaccurate", "problem infeasible"),
    ("unbounded", r"problem unbounded\?"),
    ("user_limit", r"^Spx: Cannot find no-arbitrage surface close to mid-points: reached timeout 12\.0 and/or iteration limit\.$"),
    ("solver_error", r"solver returned status 'solver_error'\.$"),
])
def test_sanos_fitter_reports_solver_failure(monkeypatch, status, match):
    calls = []

    def solve(self, **kwargs):
        calls.append(self.timeout_seconds)
        return False, status, False

    monkeypatch.setattr(sanos.SanosLPSolver, "__call__", solve)
    with pytest.raises(RuntimeError, match=match):
        SanosFitter(timeout_seconds=12.)(EXPIRIES, STRIKES, MIDS, XSTRIKES, message_context="spx", verbose=Context.quiet)
    assert calls == [12.]


def test_sanos_fitter_cache_key_ignores_operational_fields():
    def key(config):
        return named_unique_filename48_8("sanos", config)

    base = key(SanosFitter())
    assert key(SanosFitter(timeout_seconds=1.)) == base
    assert key(SanosFitter(timeout_seconds=None)) == base
    assert key(SanosFitter(_eps_price=1e-3, _raise_on_eps=False)) == base
    assert key(SanosFitter(smoothness=.5)) != base
    assert key(SanosFitter(smoothness=.5)) != key(SanosFitter(smoothness=.25))
    assert key(SanosFitter(min_dlv=.02)) != base
    assert key(SanosFitter(max_dlv=5.)) != base


# SanosPricer
# -----------
# Two hand-made linear densities with prices computed by hand at strikes 0.6, 0.9, 1.2:
#   C_1 = .25 (.5-k)^+ + .5 (1-k)^+ + .25 (1.5-k)^+  = [.425, .2, .075]
#   C_2 = .25 (.25-k)^+ + .5 (1-k)^+ + .25 (1.75-k)^+ = [.4875, .2625, .1375]
PRICER_STRIKES = np.array([.6, .9, 1.2])
C_1            = np.array([.425, .2, .075])
C_2            = np.array([.4875, .2625, .1375])


def _hand_pricer(smoothness: float | None = None) -> SanosPricer:
    density = np.array([.25, .5, .25])
    return SanosPricer(
        smoothness=smoothness,
        expiries=np.array([.5, 1.]),
        variances=np.array([.02, .04]),
        xstrikes=[np.array([.5, 1., 1.5]), np.array([.25, 1., 1.75])],
        xdensities=[density, density.copy()],
    )


@pytest.mark.parametrize("expiry,expected", [
    (0., np.array([.4, .1, 0.])),                 # intrinsic at time zero
    (.5 * ONE_MINUTE, np.array([.4, .1, 0.])),    # intrinsic below one minute
    (.1, C_1),                                    # before T_1 uses q_1
    (.5, C_1),
    (.5 + .5 * ONE_MINUTE, C_1),                  # snaps to the nearest expiry within one minute
    (.625, .75 * C_1 + .25 * C_2),                # linear in T between expiries
    (1., C_2),
    (2., C_2),                                    # after T_n uses q_n
])
def test_sanos_pricer_interpolates_linearly_in_expiry(expiry, expected):
    np.testing.assert_allclose(_hand_pricer()(expiry, PRICER_STRIKES), expected, rtol=0., atol=1e-15)


def test_sanos_pricer_broadcasts_expiry_column_against_strike_row():
    expected = np.stack([C_1, .75 * C_1 + .25 * C_2, C_2])
    pricer   = _hand_pricer()

    prices = pricer(np.array([[.1], [.625], [2.]]), PRICER_STRIKES[None, :])
    assert prices.shape == (3, 3)
    np.testing.assert_allclose(prices, expected, rtol=0., atol=1e-15)

    # Paired vectors price each strike at its own expiry.
    np.testing.assert_allclose(pricer(np.array([.1, .625, 2.]), PRICER_STRIKES), np.diag(expected), rtol=0., atol=1e-15)


def test_sanos_pricer_prices_single_strike_across_expiry_vector():
    prices = _hand_pricer()(np.array([.1, .625, 2.]), np.array([.9]))
    np.testing.assert_allclose(prices, [C_1[1], .75 * C_1[1] + .25 * C_2[1], C_2[1]], rtol=0., atol=1e-15)


def test_sanos_pricer_recovers_black_scholes_vol_from_discretised_density():
    # Second differences of BS(0.2) calls on a fine grid; pricing at grid nodes
    # reproduces those calls, so implied vols must return 0.2.
    xstrikes = np.arange(1, 401) * .01
    calls    = bs.price(k=xstrikes, vol=.2, sqrtT=1.)
    density  = np.diff(np.diff(calls, prepend=1.) / np.diff(xstrikes, prepend=0.), append=0.)
    assert density.min() > -1e-12
    pricer   = SanosPricer(smoothness=None, expiries=np.array([1.]), variances=np.array([.04]),
                           xstrikes=[xstrikes], xdensities=[np.maximum(density, 0.)])

    strikes      = xstrikes[[79, 99, 119]]
    prices, vols = pricer(1., strikes, and_vols=True)
    np.testing.assert_allclose(prices, calls[[79, 99, 119]], rtol=0., atol=1e-12)
    np.testing.assert_allclose(vols, .2, rtol=0., atol=1e-5)


def test_sanos_pricer_rejects_negative_density():
    with pytest.raises(ValueError, match=r"'xdensities\[1\]' must be non-negative"):
        SanosPricer(smoothness=None, expiries=np.array([.5, 1.]), variances=np.array([.02, .04]),
                    xstrikes=[np.array([.5, 1., 1.5])] * 2,
                    xdensities=[np.array([.25, .5, .25]), np.array([.3, .5, -1e-12])])
