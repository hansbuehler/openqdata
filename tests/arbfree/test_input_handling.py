from __future__ import annotations

import runpy
from pathlib import Path

import numpy as np
import pytest
from cdxcore.verbose import Context

from openqdata.arbfree.arbfree import MkArbFree

surface_sample = runpy.run_path(str(Path(__file__).resolve().parents[1] / "stored_data/synthetic_widb.py"))["surface_sample"]


def _model():
    expiries, strikes, bids, asks = surface_sample(False)
    return MkArbFree(smoothness=.1)(expiries, strikes, bids, asks, verbose=Context.quiet), expiries


@pytest.mark.parametrize("shape", ["vector", "matrix"])
def test_integer_strikes_price_like_float_strikes(shape) -> None:
    """Prices were written into an array of the strikes' dtype, so integer strikes returned zeros."""
    model, expiries = _model()
    t = float(expiries[1])
    if shape == "vector":
        exp, k_int, k_float = np.array([t, t]), np.array([1, 1]), np.array([1., 1.])
    else:
        exp, k_int, k_float = np.array([[t], [t]]), np.array([[1, 1]]), np.array([[1., 1.]])
    p_int, v_int = model.price(exp, k_int, and_vols=True, mode="surface")
    p_float, v_float = model.price(exp, k_float, and_vols=True, mode="surface")
    assert np.all(p_float > 0.) and np.all(v_float > 0.)
    np.testing.assert_allclose(p_int, p_float, rtol=0., atol=0.)
    np.testing.assert_allclose(v_int, v_float, rtol=0., atol=0.)


@pytest.mark.parametrize("bad", ["nan_bid", "inf_ask", "crossed", "shape"])
def test_fitter_rejects_invalid_quotes_up_front(bad) -> None:
    expiries, strikes, bids, asks = surface_sample(False)
    bids, asks = [np.array(b, dtype=float) for b in bids], [np.array(a, dtype=float) for a in asks]
    if bad == "nan_bid":
        bids[0][3] = np.nan
    elif bad == "inf_ask":
        asks[1][2] = np.inf
    elif bad == "crossed":
        bids[0][3] = asks[0][3] + 1e-3
    else:
        asks[0] = asks[0][:-1]
    message = {"nan_bid": "finite", "inf_ask": "finite", "crossed": "above its bid", "shape": "same shape"}[bad]
    with pytest.raises(ValueError, match=message):
        MkArbFree(smoothness=None)(expiries, strikes, bids, asks, verbose=Context.quiet)


def test_hard_fit_marginally_outside_bid_ask_masks_the_quote(monkeypatch) -> None:
    """The per-expiry hard fit can end just outside bid/ask on a tiny spread: the quote is masked, the fit does not fail."""
    expiries, strikes, bids, asks = surface_sample(False)
    expiries, strikes, bids, asks = expiries[:1], strikes[:1], bids[:1], asks[:1]
    baseline = MkArbFree(smoothness=None, no_arb_mode="expiry")(expiries, strikes, bids, asks, verbose=Context.quiet).masks[0]
    original = MkArbFree.surface_densities

    def perturbed(self, **kwargs):
        result = original(self, **kwargs)
        if result is not None and len(kwargs["expiries"]) == 1:
            fit, j = result.fits[0].copy(), len(result.fits[0]) // 2
            # the soft fit misses a quote, so the hard fit runs; the hard fit then ends 2e-6 below that bid
            fit[j] = kwargs["asks"][0][j] + 1e-3 if not kwargs["hard_fit"] else kwargs["bids"][0][j] - 2e-6
            result.fits[0] = fit
        return result
    monkeypatch.setattr(MkArbFree, "surface_densities", perturbed)
    model = MkArbFree(smoothness=None, no_arb_mode="expiry")(expiries, strikes, bids, asks, verbose=Context.quiet)
    j = len(strikes[0]) // 2
    assert baseline[j] and not model.masks[0][j]                  # only the missed quote is masked in addition
    assert np.array_equal(np.delete(model.masks[0], j), np.delete(baseline, j))


def test_expiry_without_a_boundary_strike_is_dropped_not_fatal() -> None:
    """An expiry quoted only deep in the money, at intrinsic value, admits no boundary strike: drop it, fit the rest."""
    expiries, strikes, bids, asks = surface_sample(False)
    k = np.linspace(.79, .90, 8)
    t_new = float(expiries[-1]) * 1.5
    deep_bid, deep_ask = (1. - k) + 1e-5, (1. - k) + 1.1e-2
    model = MkArbFree(smoothness=None)(np.append(expiries, t_new), list(strikes) + [k], list(bids) + [deep_bid], list(asks) + [deep_ask],
                                       verbose=Context.quiet)
    assert len(model.expiries) == len(expiries) and t_new not in set(model.expiries.tolist())
