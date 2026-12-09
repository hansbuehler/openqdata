"""Discrete local volatilities: the tridiagonal operator and the density <-> DLV round trip."""
from __future__ import annotations

import numpy as np
import pytest
from cdxcore.bs import bs

from openqdata.arbfree.sanos_tools import SanosPricer, repair_density_nonnegative
from openqdata.arbfree.tridiag import solve_sanos_tridiagonal


def dense_operator(w_minus: np.ndarray, w_plus: np.ndarray) -> np.ndarray:
    """The SANOS transition matrix A with A @ q_t = q_{t-1}; boundary strikes absorb."""
    n = len(w_minus) + 2
    a = np.eye(n)
    for j in range(1, n - 1):
        a[j, j] += w_minus[j - 1] + w_plus[j - 1]
        a[j - 1, j] -= w_minus[j - 1]
        a[j + 1, j] -= w_plus[j - 1]
    return a


@pytest.mark.parametrize("n", [3, 8, 25])
def test_tridiagonal_solver_matches_dense_solve(n):
    rng = np.random.default_rng(n)
    w_minus, w_plus = rng.uniform(0.05, 2., n - 2), rng.uniform(0.05, 2., n - 2)
    rhs = rng.uniform(size=n)
    a = dense_operator(w_minus, w_plus)
    np.testing.assert_allclose(solve_sanos_tridiagonal(w_minus=w_minus, w_plus=w_plus, rhs=rhs),
                               np.linalg.solve(a, rhs), rtol=0, atol=1e-12)
    # columns sum to one: the operator conserves probability mass
    np.testing.assert_allclose(a.sum(axis=0), 1., rtol=0, atol=1e-14)


def test_tridiagonal_solver_broadcasts_leading_dimensions():
    rng = np.random.default_rng(1)
    w_minus, w_plus, rhs = rng.uniform(0.1, 1., (3, 6)), rng.uniform(0.1, 1., (3, 6)), rng.uniform(size=(3, 8))
    batched = solve_sanos_tridiagonal(w_minus=w_minus, w_plus=w_plus, rhs=rhs)
    for i in range(3):
        np.testing.assert_allclose(batched[i], np.linalg.solve(dense_operator(w_minus[i], w_plus[i]), rhs[i]), atol=1e-12)


def black_scholes_density(x: np.ndarray, expiry: float, vol: float = 0.2) -> np.ndarray:
    calls = bs.price(k=x, vol=vol, sqrtT=np.sqrt(expiry))
    calls[0], calls[-1] = 1. - x[0], 0.
    q = np.diff(np.diff(calls, prepend=1.) / np.diff(x, prepend=0.), append=0.)
    return repair_density_nonnegative(np.maximum(q, 0.), x)


def test_dlv_round_trip_on_non_uniform_grid():
    # Irregular spacing distinguishes the up and down weights; on a uniform grid they coincide.
    rng = np.random.default_rng(0)
    x = np.unique(np.r_[0.2, 1.0, rng.uniform(0.5, 1.6, 20), 3.0])
    expiries = np.array([0.25, 1.0])
    densities = [black_scholes_density(x, t) for t in expiries]
    pricer = SanosPricer(smoothness=None, expiries=expiries, variances=0.04 * expiries,
                         xstrikes=[x, x], xdensities=densities, max_dlv=50.)
    recovered = pricer.densities_from_dlvsqs(pricer.dlvsqs())
    for q, back in zip(densities, recovered):
        np.testing.assert_allclose(back, q, rtol=0, atol=1e-10)
        assert back.sum() == pytest.approx(1., abs=1e-12)
        assert x @ back == pytest.approx(1., abs=1e-12)


def test_tridiagonal_solver_returns_floats_for_integer_inputs():
    # unit weights: rows (1, -1, 0), (-1, 3, -1), (0, -1, 1); right-hand side (0, 1, 0) has the solution (1/3, 1/3, 1/3)
    solution = solve_sanos_tridiagonal(w_minus=np.ones(1), w_plus=np.ones(1), rhs=np.array([0, 1, 0]))
    np.testing.assert_allclose(solution, [1 / 3, 1 / 3, 1 / 3])
    assert solution.dtype == np.float64
    single = solve_sanos_tridiagonal(w_minus=np.ones(1, np.float32), w_plus=np.ones(1, np.float32), rhs=np.array([0., 1., 0.], np.float32))
    assert single.dtype == np.float32
