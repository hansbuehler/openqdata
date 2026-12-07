from __future__ import annotations

import cvxpy as cp
import numpy as np
import pytest

from openqdata.arbfree.sanos_tools import (
    repair_density_nonnegative,
    warn_and_fix_density,
)


def _solve_projection_with_cvxpy(
    p: np.ndarray,
    x: np.ndarray,
    *,
    target_sum: float = 1.0,
    target_xmoment: float = 1.0,
    floor: float = 0.0,
) -> np.ndarray:
    y = cp.Variable(p.size)
    problem = cp.Problem(
        cp.Minimize(0.5 * cp.sum_squares(y - p)),
        [
            y >= floor,
            cp.sum(y) == target_sum,
            x @ y == target_xmoment,
        ],
    )
    problem.solve(solver="CLARABEL")

    assert problem.status in {"optimal", "optimal_inaccurate"}
    assert y.value is not None
    return np.asarray(y.value, dtype=np.float64)


def test_repair_density_nonnegative_keeps_feasible_density_unchanged() -> None:
    x = np.array([0.5, 1.0, 1.5], dtype=np.float64)
    p = np.array([0.25, 0.5, 0.25], dtype=np.float64)

    repaired = repair_density_nonnegative(p=p, x=x)

    np.testing.assert_allclose(repaired, p, rtol=0.0, atol=1e-12)
    assert np.all(repaired >= 0.0)
    assert abs(np.sum(repaired) - 1.0) <= 1e-12
    assert abs(repaired @ x - 1.0) <= 1e-12


def test_repair_density_nonnegative_matches_cvxpy_projection() -> None:
    x = np.array([0.45, 0.8, 1.1, 1.65], dtype=np.float64)
    p = np.array([-0.08, 0.52, 0.41, 0.16], dtype=np.float64)

    repaired = repair_density_nonnegative(p=p, x=x)
    expected = _solve_projection_with_cvxpy(p=p, x=x)

    np.testing.assert_allclose(repaired, expected, rtol=0.0, atol=1e-7)
    assert np.all(repaired >= -1e-10)
    assert abs(np.sum(repaired) - 1.0) <= 1e-10
    assert abs(repaired @ x - 1.0) <= 1e-10


def test_repair_density_nonnegative_respects_floor_and_custom_targets() -> None:
    x = np.array([0.7, 0.95, 1.25, 1.8], dtype=np.float64)
    p = np.array([0.01, 0.72, 0.18, 0.09], dtype=np.float64)
    floor = 0.03
    target_sum = 1.2
    target_xmoment = 1.32

    repaired = repair_density_nonnegative(
        p=p,
        x=x,
        target_sum=target_sum,
        target_xmoment=target_xmoment,
        floor=floor,
    )
    expected = _solve_projection_with_cvxpy(
        p=p,
        x=x,
        target_sum=target_sum,
        target_xmoment=target_xmoment,
        floor=floor,
    )

    np.testing.assert_allclose(repaired, expected, rtol=0.0, atol=1e-7)
    assert np.min(repaired) >= floor - 1e-10
    assert abs(np.sum(repaired) - target_sum) <= 1e-10
    assert abs(repaired @ x - target_xmoment) <= 1e-10

def test_repair_density_nonnegative_moves_mean_down_beyond_initial_bracket() -> None:
    # Nonnegative density with mean 1.08: beta = 1 still leaves the mean above 1, so the
    # upper bracket must be doubled before the root is found.
    x = np.array([0.9, 1.0, 1.1], dtype=np.float64)
    p = np.array([0.0, 0.2, 0.8], dtype=np.float64)

    repaired = repair_density_nonnegative(p=p, x=x)
    expected = _solve_projection_with_cvxpy(p=p, x=x)

    np.testing.assert_allclose(repaired, expected, rtol=0.0, atol=1e-7)
    assert np.min(repaired) >= 0.0
    assert abs(np.sum(repaired) - 1.0) <= 1e-12
    assert abs(repaired @ x - 1.0) <= 1e-12


def test_repair_density_nonnegative_moves_mean_up_beyond_initial_bracket() -> None:
    x = np.array([0.9, 1.0, 1.1], dtype=np.float64)
    p = np.array([0.8, 0.2, 0.0], dtype=np.float64)

    repaired = repair_density_nonnegative(p=p, x=x)

    np.testing.assert_allclose(repaired, _solve_projection_with_cvxpy(p=p, x=x), rtol=0.0, atol=1e-7)
    np.testing.assert_allclose(repaired, repaired[::-1], rtol=0.0, atol=1e-12)  # mirror image of the case above


def test_repair_density_nonnegative_rejects_mean_outside_support() -> None:
    x = np.array([0.5, 1.0, 1.5], dtype=np.float64)
    with pytest.raises(RuntimeError, match=r"no nonnegative solution: target mean 2.0 is outside \[0.5, 1.5\]"):
        repair_density_nonnegative(p=np.array([0.25, 0.5, 0.25]), x=x, target_xmoment=2.0)


def test_repair_density_nonnegative_rejects_floor_exhausting_mass() -> None:
    x = np.array([0.5, 1.0, 1.5], dtype=np.float64)
    with pytest.raises(ValueError, match="floor too large: target_sum - n\\*floor = -0.2"):
        repair_density_nonnegative(p=np.array([0.25, 0.5, 0.25]), x=x, floor=0.4)


def test_warn_and_fix_density_repairs_small_violations_only() -> None:
    x = np.array([0.5, 1.0, 1.5], dtype=np.float64)

    untouched = np.array([0.25, 0.5, 0.25])
    np.testing.assert_array_equal(warn_and_fix_density(x, untouched, eps=1e-7, message=lambda: "ctx"), untouched)

    # Mass and mean hold; the -5e-4 wings are projected onto the point mass at 1.
    slightly_negative = np.array([-5e-4, 1.001, -5e-4])
    repaired = warn_and_fix_density(x, slightly_negative, eps=1e-7, message=lambda: "ctx")
    np.testing.assert_allclose(repaired, [0.0, 1.0, 0.0], rtol=0.0, atol=1e-12)

    with pytest.raises(AssertionError, match=r"^ctx: density has minimum -0.002 < -1E-3, which is too negative to be repaired."):
        warn_and_fix_density(x, np.array([-2e-3, 1.004, -2e-3]), eps=1e-7, message=lambda: "ctx")
    with pytest.raises(AssertionError, match="^ctx: density sums to 1.02"):
        warn_and_fix_density(x, np.array([0.26, 0.5, 0.26]), eps=1e-7, message=lambda: "ctx")
