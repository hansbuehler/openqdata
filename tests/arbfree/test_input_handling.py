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
