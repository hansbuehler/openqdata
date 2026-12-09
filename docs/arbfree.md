# Arbitrage-free surfaces: MkArbFree and SANOS

`openqdata.arbfree` fits arbitrage-free option surfaces to bid/ask quotes. It works on its own: it takes plain arrays and needs no data source and no credentials. The [WIDB benchmark data](widb/index.md) use it to interpolate SPX option quotes.

This page explains the method briefly, walks through a fit with figures, and then describes the settings, the implementation and its speed. Source: [arbfree.py](../src/openqdata/arbfree/arbfree.py) (`MkArbFree`, `ArbFreePricer`), [sanos_tools.py](../src/openqdata/arbfree/sanos_tools.py) (LP solver), [sanos.py](../src/openqdata/arbfree/sanos.py) (stand-alone SANOS fitter).

## Method

The fitter represents each expiry by discrete probability masses on a strike grid. The no-arbitrage conditions are:

- non-negative masses with total mass one;
- mean equal to the forward;
- a calendar ordering across expiries.

All three are linear constraints, so finding a surface inside the bid/ask spread is a linear program. For the linear surface, a fit inside bid/ask exists, up to numerical precision, if and only if the quotes are free of arbitrage. A smooth surface is more restrictive and can miss quotes that are free of arbitrage.

- **Linear (DLV, discrete local volatility) surface:** `smoothness=None` or `0`. See [SSRN 2642630](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=2642630) and [arXiv:2211.13227](https://arxiv.org/abs/2211.13227).
- **SANOS surface:** `smoothness > 0`. A smooth, arbitrage-free, non-parametric option surface, following [SANOS](https://arxiv.org/abs/2601.11209). The strike range is extended per remark 2.7 of that paper.

All inputs use forward-normalized, undiscounted coordinates: the strike is `k = K/F` and the call price is `c = C/(DF·F)`. Maturities are year fractions.

## Guided walk: fit and visualize

The steps below run as one script; the tests execute it. Start with the imports:

```python
import time

import matplotlib.pyplot as plt
import numpy as np
from cdxcore.bs import bs
from cdxcore.verbose import Context

from openqdata.arbfree.arbfree import ArbFreePricer, MkArbFree
```

### 1. Quotes

All inputs are normalized: strike `k = K/F`, call price `c = C/(DF·F)`, maturity in years. Each expiry has its own array of strikes, bids and asks; this example builds a skewed Black–Scholes market with noisy mids.

```python
# 1. Quotes: Black–Scholes calls with a skew. Mids get noise of 0.5% and the half-spread is 2% of the
#    out-of-the-money option's price (the put below the forward: by put-call parity c - (1 - k)).
#    Coordinates are normalized: strike k = K/F, call price c = C/(DF·F), maturity in years.
rng = np.random.default_rng(1)
expiries = np.array([0.02, 0.08, 0.25, 0.5, 1.0, 2.0])
strikes, bids, asks = [], [], []
for t in expiries:
    k = np.exp(0.2 * np.sqrt(t) * np.linspace(-2.5, 1.5, 41))
    call = bs.price(k=k, vol=0.2 - 0.15 * np.log(k), sqrtT=np.sqrt(t))
    otm = np.minimum(call, call - (1. - k))
    mid = call + 0.005 * otm * rng.standard_normal(len(k))
    half = np.maximum(0.02 * otm, 1e-5)
    strikes.append(k); bids.append(mid - half); asks.append(mid + half)
quotes = dict(expiries=expiries, strikes=strikes, bids=bids, asks=asks)
```

### 2. Fit

`MkArbFree` is a frozen configuration. Calling it fits and returns an `ArbFreePricer`. `smoothness=None` fits the linear surface, `smoothness=0.1` or `0.25` a SANOS surface.

```python
# 2. Fit the linear surface and two SANOS surfaces.
models, seconds = {}, {}
for eta in (None, 0.1, 0.25):
    start = time.perf_counter()
    models[eta] = MkArbFree(smoothness=eta)(**quotes, verbose=Context.quiet)
    seconds[eta] = time.perf_counter() - start
```

### 3. Check the fit

`compute_market_fit` prices every quote. Despite its name, `pcnt_fit` is the **fraction of quotes outside** bid/ask; `mean_err` and `median_err` give the excess of those outside, in half-spreads. This prints

```text
     linear: 100.0% within bid/ask, 0.08 s
  SANOS 0.1: 100.0% within bid/ask, 0.16 s
 SANOS 0.25:  96.7% within bid/ask, 0.17 s
```

The linear surface reaches every quote whenever the quotes are free of arbitrage. A smoother surface is more constrained: at 0.25 it misses a few noisy quotes.

```python
# 3. Check the fits. pcnt_fit is the fraction of quotes OUTSIDE bid/ask.
for eta, model in models.items():
    fit = model.compute_market_fit(**quotes, and_vols=False)
    print(f"{'linear' if eta is None else f'SANOS {eta}':>11}: {100 * (1 - fit.pcnt_fit):5.1f}% within bid/ask, {seconds[eta]:.2f} s")
```

### 4. Plot smile and density

`price(t, strikes, mode="surface", and_vols=True)` returns prices and implied volatilities. The density is the second strike derivative of the call price.

```python
# 4. Smile and density of one expiry across its quoted strikes.
j = 2                                                      # the 0.25-year expiry
t, k = expiries[j], strikes[j]
grid = np.exp(np.linspace(np.log(k[0]), np.log(k[-1]), 400))
fig, (ax_vol, ax_density) = plt.subplots(1, 2, figsize=(11, 3.8))
ax_vol.fill_between(np.log(k), 100 * bs.implied(k=k, prices=bids[j], sqrtT=np.sqrt(t)),
                    100 * bs.implied(k=k, prices=asks[j], sqrtT=np.sqrt(t)), color="#cde2fb", lw=0, label="bid/ask")
colors = {None: "#eb6834", 0.1: "#2a78d6", 0.25: "#1baf7a"}
for eta, model in models.items():
    label = "linear" if eta is None else f"SANOS {eta}"
    calls, vols = model.price(t, grid, mode="surface", and_vols=True)
    density = np.gradient(np.gradient(calls, grid), grid)       # risk-neutral density: second strike derivative
    ax_vol.plot(np.log(grid), 100 * vols, color=colors[eta], lw=1.2, label=label)
    if eta is not None:                                         # the linear surface has point masses, not a density
        ax_density.plot(np.log(grid[2:-2]), density[2:-2], color=colors[eta], lw=1.2, label=label)
ax_vol.set(xlabel="log(strike / forward)", ylabel="implied volatility (%)", title=f"Smile at {t} years")
ax_density.set(xlabel="log(strike / forward)", ylabel="density", title="Implied density")
for ax in (ax_vol, ax_density):
    ax.grid(color="#e8e7e2", lw=0.6)
    ax.spines[["top", "right"]].set_visible(False)
    ax.legend(frameon=False, fontsize=8)
fig.tight_layout()
```

![Smile and density of a linear and two SANOS fits](figures/arbfree-walkthrough.png)

The linear surface (orange) passes through every bid/ask interval but bends at each quoted strike: its density is a set of point masses, so it is not drawn on the right. SANOS spreads the mass with a kernel: at 0.1 the density still shows some of the noise in the quotes, at 0.25 it is smooth but misses a few quotes.

### 5. Price anywhere

Maturities between and beyond the fitted expiries are priced on the same arbitrage-free surface. Pass maturities as a column `(M, 1)` and strikes as `(M, N)` or `(1, N)`.

```python
# 5. Price anywhere: a matrix of maturities (M, 1) and strikes (M, N), including maturities between expiries.
t_grid = np.array([[0.1], [0.75], [1.5]])
k_grid = np.tile(np.linspace(0.8, 1.2, 5), (3, 1))
prices, vols = models[0.1].price(t_grid, strikes=k_grid, mode="surface", and_vols=True)
```

### 6. Save and reload

`to_dict()` returns plain NumPy data, which can be written as HDF5 (for example with `SubDir.PYTREE_HDF5`); `from_dict()` restores the pricer without refitting.

```python
# 6. Save and reload without refitting.
restored = ArbFreePricer.from_dict(models[0.1].to_dict())
assert np.allclose(restored.price(t_grid, strikes=k_grid, mode="surface"), prices)
```

## Your own quotes

`MkArbFree(...)(expiries, strikes, bids, asks)` expects:

- `expiries`: maturities in years, positive and strictly increasing;
- `strikes`, `bids`, `asks`: one array per expiry, of equal length; strikes positive and strictly increasing;
- all values finite and every ask above its bid. Invalid input raises `ValueError` before any fitting.

Only **calls** are fitted, in normalized coordinates: `k = K/F` and `c = C/(DF·F)`, with `F` the forward and `DF` the discount factor to the expiry. A put quote converts by put-call parity: `c = P/(DF·F) + 1 − k`. If you have calls and puts at the same strikes, parity also gives `F` and `DF`; [forwards and discount factors](widb/forwards.md) shows how the WIDB pipeline does it, including the data problems to expect.

The SANOS kernel scales with each expiry's at-the-money volatility. By default it is estimated from the quotes; pass `vols=` (one value per expiry, or a single float) to set it.

**Settings to start from.** The defaults of `MkArbFree` are generic. The settings used for the SPX benchmark data are a good start for liquid index options: `openqdata.widb.arbfree.fit_config(smoothness)` returns them, and it needs no WRDS access.

| Smoothness | `mid_fit_weight` | Reweighting | Why |
|---|---:|---|---|
| linear | 1 | none | The linear surface reaches nearly every arbitrage-free quote anyway; fitting the mids is fastest. |
| 0.1 | 0.01 | up to 4 fits, until 90% are within | Fits to the bid/ask, the best share within bid/ask. |
| 0.25 | 1 | up to 4 fits, until 75% are within | Mid fit is faster; reweighting recovers quotes the smoother surface misses. |

Smaller smoothness follows the quotes more closely; larger smoothness gives a smoother density and misses more quotes. 0.06 to 0.25 is the range used in the [SANOS paper](https://arxiv.org/abs/2601.11209).

## Classes

| Object | Role |
|---|---|
| `arbfree.MkArbFree` | Frozen configuration and fitter. Calling it with `expiries, strikes, bids, asks` returns an `ArbFreePricer`. |
| `arbfree.ArbFreePricer` | The fitted surface. `price(t, k, mode=...)` prices with the final surface (`"surface"`, the default when there is one) or with the separate per-expiry fits (`"expiry"`, no calendar condition between them). `compute_market_fit(...)` measures the fit, `interpolate_atm_vols(t)` returns the reference ATM volatilities that scale the kernel (not the fitted ATM volatilities), `to_dict()` / `from_dict()` save and restore. |
| `sanos.SanosFitter`, `sanos_tools.SanosPricer` | Lower-level SANOS fit of mid prices on a model strike grid you supply, without bid/ask handling, masking or reweighting. Use `MkArbFree` unless you need control of the grid. |
| `sanos_tools.SanosLPSolver` | LP backend with time limits and density repair. It runs HiGHS (simplex for linear fits, interior point for smooth surfaces) and falls back to Clarabel if HiGHS returns no usable point. An early-stopped iterate is accepted only when it verifiably satisfies every constraint. |
| `tridiag.solve_sanos_tridiagonal` | Banded solver for SANOS transition operators. |

`MkArbFree` works in two modes:

- **`no_arb_mode="expiry"`** fits each expiry on its own. Strikes that cannot be fitted inside bid/ask are masked; an expiry is dropped if fewer than half of its strikes can be fitted.
- **`no_arb_mode="surface"`** (the default) then fits a globally arbitrage-free surface.

Before fitting it adds one strike below and one above the quotes, where the call is at intrinsic value, by extending the outermost prices; boundary strikes whose slope does not allow this are trimmed, and the fit fails with an error if none does. Expiries with fewer than `min_strikes_per_expiry` strikes are dropped.

In the surface fit, if the first solver stops early with fewer than 90% of quotes inside bid/ask, `MkArbFree` runs Clarabel as well. It keeps the Clarabel result if that is optimal or has more quotes inside bid/ask, and the first result otherwise.

### Objective

The surface fit minimizes `(1 − w) · Σᵢ eᵢ + w · Σᵢ |fitᵢ − midᵢ| / hᵢ` over all quotes, with `w = mid_fit_weight`. `eᵢ` is the distance of quote `i` outside bid/ask divided by `hᵢ`, the half-spread floored at `min_half_spread`. The first term keeps the fit inside bid/ask; the second pulls it towards the mid.

| Parameter | Default | Meaning |
|---|---|---|
| `smoothness` | `None` | SANOS smoothness η: the smoothing kernel has volatility `√η` times the at-the-money volatility. `None` for linear (`0` is converted to `None`); for example `0.1` or `0.25`. |
| `surface_expiry_linear` | `True` | Keep the per-expiry step linear when fitting a smooth surface. |
| `mid_fit_weight` | `0.1` | Weight `w` of the objective, which selects the method: 1 fits the mids only, has fewer variables and is the fastest; a small value fits to the bid/ask. |
| `reweight_max_iter` | `1` | Maximum number of surface fits. Above 1, the fit is repeated with reweighted quotes; see below. |
| `reweight_min_within` | `0.9` | Reweighting stops once this share of quotes is within bid/ask. |
| `min_half_spread` | `1e-4` | Spread floor for weighting and error statistics, in normalized units. |
| `min_dlv`, `max_dlv` | `None` | Optional bounds on discrete local volatility. |
| `timeout_seconds` | `300` | Solver time limit per fit, in seconds. It is excluded from the cache key. |

`no_arb_mode`, `min_atm_vol`, `min_strikes_per_expiry`, `min_density` and `min_dC_eps` are expert settings described in the class. All fields except `timeout_seconds` are part of the cache key. For the WIDB benchmark data use `openqdata.widb.arbfree.fit_config(smoothness)`, not the defaults of this class; see [default settings per smoothness](widb/pipeline.md#default-settings-per-smoothness).

### Reweighting

A single fit minimizes summed distances, not the number of quotes outside bid/ask. When the surface cannot reach every quote, it spreads the shortfall over many small misses. Reweighting targets the count instead:

1. Fit once with all quotes weighted equally.
2. Weight each quote by `1 / (excess + 0.1)`, with its excess from the previous fit in half-spreads, and fit again. Quotes that are inside or nearly inside become expensive to miss; quotes far outside become cheap.
3. Repeat until `reweight_min_within` of the quotes are within bid/ask, a fit gains less than 0.25 points, or `reweight_max_iter` fits are done. The fit with the highest share within bid/ask is kept.

The weights multiply the distance outside bid/ask, or the distance from the mid when `mid_fit_weight` is 1. Reweighting raises the share within bid/ask and worsens the fit of the quotes that stay outside, so the mean excess of those quotes rises. Each further fit costs about as much as the first.

## Implementation and speed

A fit runs in four steps:

1. **Strike grid.** Each expiry's strikes are extended by one strike below and one above, where the call is at intrinsic value ([SANOS](https://arxiv.org/abs/2601.11209), remark 2.7).
2. **Per-expiry fits.** Each expiry is fitted on its own as a linear program. Strikes that cannot be fitted inside bid/ask are masked, and an expiry with fewer than half of its strikes left is dropped.
3. **Surface fit.** One linear program over all expiries: probability masses per grid strike and expiry, linked by the calendar condition, with one slack per quote for the distance outside bid/ask (none when `mid_fit_weight` is 1). For SANOS a price is a mixture of Black–Scholes calls struck at the grid strikes, with the kernel volatility `√η` times the ATM volatility, weighted by the masses; prices therefore stay linear in the masses.
4. **Reweighting**, if `reweight_max_iter` is above 1.

[HiGHS](https://highs.dev/) solves the programs, with the simplex method for linear fits and the interior-point method for smooth ones; [Clarabel](https://clarabel.org/) is the fallback. Problems are passed through [CVXPY](https://www.cvxpy.org/).

The cost grows with the number of quotes and expiries and with the smoothness. Typical solver times:

| Problem | Linear | SANOS 0.1 | SANOS 0.25 |
|---|---:|---:|---:|
| Walk above: 6 expiries × 41 strikes | 0.08 s | 0.16 s | 0.17 s |
| SPX reduced set, about 570 quotes (median day) | 0.2 s | 0.9 s | 0.5 s |
| SPX full book, about 1,500 quotes (median day) | 1.3 s | 26 s | 4.3 s |

The walk ran with the default thread settings on one machine. The SPX rows are medians over 2005–2025 from the [benchmark fits](widb/fit-quality.md#run-time), with two threads per fit. Full books of 2024–2025 have about 10,000 quotes and take 25 to 45 minutes at smoothness 0.1. To keep fits fast, fit fewer quotes: the WIDB reduced set keeps at most 1,000 liquid options near the money, and its fits are as good on those quotes as the full-book fits.

`timeout_seconds` bounds each solver call. An early-stopped solution is accepted only if it satisfies every constraint, so a fit is either arbitrage-free or fails.
