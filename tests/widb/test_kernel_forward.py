"""The kernel-weighted forward (v1.1): localized around the money, with a fallback when one side is too thin."""

import numpy as np

from openqdata.widb.day import kernel_forward


def _quotes(true_dffwd=100., df=.99):
    strikes = np.linspace(60., 160., 41)
    mids = np.full_like(strikes, true_dffwd)
    weights = np.full_like(strikes, 1.)
    return strikes, mids, weights, df


def test_kernel_ignores_biased_far_wings():
    strikes, mids, weights, df = _quotes()
    wings = np.abs(np.log(strikes / (100. / df))) > .25
    mids[wings] += 2.                                    # wide, biased far-wing quotes, e.g. stale long-dated wings
    plain = float(np.sum(mids * weights) / np.sum(weights))
    kernel = kernel_forward(mids, weights, strikes, df, tte_y=.1)
    assert abs(plain - 100.) > .5 and abs(kernel - 100.) < .05


def test_kernel_falls_back_when_one_side_is_thin():
    strikes, mids, weights, df = _quotes()
    weights[strikes > 100.] = 0.                         # nothing counts above the money
    weights[np.argmax(strikes > 100.)] = 1.              # one strike above: fewer than two per side
    plain = float(np.sum(mids * weights) / np.sum(weights))
    assert kernel_forward(mids, weights, strikes, df, tte_y=.1) == plain


def test_kernel_forward_is_undefined_without_counting_strikes():
    strikes, mids, weights, df = _quotes()
    assert np.isnan(kernel_forward(mids, weights * 0., strikes, df, tte_y=.1))
