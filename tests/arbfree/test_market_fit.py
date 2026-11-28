"""Fit diagnostics use selected quotes and the configured half-spread floor."""

import numpy as np
import pytest

from openqdata.arbfree.arbfree import ArbFreePricer


@pytest.mark.parametrize("and_vols", [False, True])
@pytest.mark.parametrize("masked", [False, True])
def test_array_market_fit_reports_selected_quotes(monkeypatch, and_vols, masked):
    strikes = np.array([0.8, 0.9, 1., 1.1, 1.2])
    bids = np.array([.20, .15, .10, .05, .01])
    asks = np.array([.24, .19, .14, .09, .01002])
    prices = np.array([.28, .13, .12, .07, .01022])
    mask = np.array([True, False, True, False, True]) if masked else None
    model = ArbFreePricer()

    def price(self, *, expiries, strikes, and_vols):
        assert expiries.shape == strikes.shape
        fits = np.interp(strikes, [0.8, 0.9, 1., 1.1, 1.2], prices)
        return (fits, np.full_like(fits, .2)) if and_vols else fits

    monkeypatch.setattr(ArbFreePricer, "price", price)
    result = model.compute_market_fit(np.full_like(strikes, .5), strikes, bids, asks,
                                      masks=mask, and_vols=and_vols)

    np.testing.assert_allclose(result.fits, np.where(mask, prices, 0.) if masked else prices)
    np.testing.assert_allclose(result.fit_err, [2., 0., 0., 0., 2.] if masked else [2., 1., 0., 0., 2.])
    assert result.pcnt_fit == pytest.approx(2 / 3 if masked else 3 / 5)
    assert result.mean_err == pytest.approx(2. if masked else 5 / 3)
    assert result.median_err == pytest.approx(2.)
    assert result.mean_total_err == pytest.approx(4 / 3 if masked else 1.)
    assert result.median_total_err == pytest.approx(2. if masked else 1.)
    if and_vols:
        np.testing.assert_allclose(result.fit_vols, np.where(mask, .2, 0.) if masked else .2)
    else:
        assert "fit_vols" not in result


# Real pricers on one hand-made linear density, xstrikes [.5, 1, 1.5] with mass [.25, .5, .25].
# Model calls at strikes [.7, .9, 1., 1.1, 1.3] are [.35, .2, .125, .1, .05]; quotes put the
# fit inside the spread, 0.005 / 2 half spreads outside it, masked out, and 1e-4 above an ask
# whose 1e-5 half spread is floored to min_half_spread = 1e-4.
EXPIRY      = .5
FIT_STRIKES = np.array([.7, .9, 1., 1.1, 1.3])
FIT_PRICES  = np.array([.35, .2, .125, .1, .05])
FIT_BIDS    = np.array([.34, .17995, .145, .3, .04988])
FIT_ASKS    = np.array([.36, .19995, .165, .4, .0499])
FIT_MASK    = np.array([True, True, True, False, True])
FIT_ERRS    = np.array([0., .005, 2., 0., 1.])


def _pricer(kind):
    from openqdata.arbfree.sanos_tools import SanosPricer
    xstrikes, density = np.array([.5, 1., 1.5]), np.array([.25, .5, .25])
    if kind == "sanos":
        return SanosPricer(smoothness=None, expiries=np.array([EXPIRY]), variances=np.array([.02]),
                           xstrikes=[xstrikes], xdensities=[density])
    pricer = ArbFreePricer()
    pricer.expiries, pricer.variances = np.array([EXPIRY]), np.array([.02])
    pricer.xstrikes, pricer.xdensities = [xstrikes], [density]
    return pricer


@pytest.mark.parametrize("kind", ["arbfree", "sanos"])
def test_block_market_fit_counts_any_positive_error_as_miss(kind):
    from cdxcore.bs import bs
    pricer = _pricer(kind)
    assert pricer.min_half_spread == 1e-4
    result = pricer.compute_market_fit([EXPIRY], [FIT_STRIKES], [FIT_BIDS], [FIT_ASKS], masks=[FIT_MASK])

    assert "fit_errs" in result and "fit_err" not in result
    assert len(result.fits) == len(result.fit_errs) == len(result.fit_vols) == 1
    np.testing.assert_allclose(result.fits[0], np.where(FIT_MASK, FIT_PRICES, 0.), rtol=0., atol=1e-15)
    np.testing.assert_allclose(result.fit_errs[0], FIT_ERRS, rtol=1e-6, atol=1e-12)
    assert result.fit_vols[0][~FIT_MASK] == 0.
    np.testing.assert_allclose(bs.price(k=FIT_STRIKES[FIT_MASK], vol=result.fit_vols[0][FIT_MASK], sqrtT=np.sqrt(EXPIRY)),
                               FIT_PRICES[FIT_MASK], rtol=0., atol=1e-6)  # implied vols use eps 1e-6
    # Block statistics use 'error > 0' over the four selected quotes [0, .005, 2, 1].
    assert result.pcnt_fit == pytest.approx(3 / 4)
    assert result.mean_err == pytest.approx(3.005 / 3, rel=1e-6)
    assert result.median_err == pytest.approx(1., rel=1e-6)
    assert result.mean_total_err == pytest.approx(3.005 / 4, rel=1e-6)
    assert result.median_total_err == pytest.approx(.5025, rel=1e-6)


@pytest.mark.parametrize("kind", ["arbfree", "sanos"])
def test_vector_market_fit_counts_every_price_outside_bid_ask(kind):
    pricer = _pricer(kind)
    result = pricer.compute_market_fit(np.full_like(FIT_STRIKES, EXPIRY), FIT_STRIKES, FIT_BIDS, FIT_ASKS,
                                       masks=FIT_MASK, and_vols=False)

    assert "fit_err" in result and "fit_errs" not in result and "fit_vols" not in result
    np.testing.assert_allclose(result.fits, np.where(FIT_MASK, FIT_PRICES, 0.), rtol=0., atol=1e-15)
    np.testing.assert_allclose(result.fit_err, FIT_ERRS, rtol=1e-6, atol=1e-12)
    # Statistics use the actual bid/ask: the miss of 0.005 half spreads counts as outside.
    assert result.pcnt_fit == pytest.approx(3 / 4)
    assert result.mean_err == pytest.approx(3.005 / 3, rel=1e-6)
    assert result.median_err == pytest.approx(1., rel=1e-6)
    assert result.mean_total_err == pytest.approx(3.005 / 4, rel=1e-6)
    assert result.median_total_err == pytest.approx(.5025, rel=1e-6)


def test_block_market_fit_without_masks_uses_all_quotes():
    pricer = _pricer("sanos")
    bids, asks = FIT_BIDS.copy(), FIT_ASKS.copy()
    bids[3], asks[3] = .09, .11  # the formerly masked quote now fits
    result = pricer.compute_market_fit([EXPIRY], [FIT_STRIKES], [bids], [asks], and_vols=False)

    np.testing.assert_allclose(result.fits[0], FIT_PRICES, rtol=0., atol=1e-15)
    np.testing.assert_allclose(result.fit_errs[0], FIT_ERRS, rtol=1e-6, atol=1e-12)
    assert result.pcnt_fit == pytest.approx(3 / 5)
    assert result.median_total_err == pytest.approx(.005, rel=1e-6)
