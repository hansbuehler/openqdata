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
