# The arbfree toolkit

`openqdata.arbfree` fits arbitrage-free option surfaces to bid/ask quotes. The toolkit works on its own: it takes plain arrays and has no dependency on any data source. The [WIDB benchmark data](widb-benchmark/pipeline.md) use it to interpolate cleaned option quotes without arbitrage.

## Method

The fitter represents each expiry by discrete probability masses on a strike grid. The no-arbitrage conditions are:

- non-negative masses with total mass one;
- mean equal to the forward;
- a calendar ordering across expiries.

All three are linear constraints, so finding a surface inside the bid/ask spread is a linear program. For the linear surface, a fit inside bid/ask exists, up to numerical precision, if and only if the quotes are free of arbitrage. A smooth surface is more restrictive and can miss quotes that are free of arbitrage.

- **Linear (DLV, discrete local volatility) surface:** `smoothness=None` or `0`. See [SSRN 2642630](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=2642630) and [arXiv:2211.13227](https://arxiv.org/abs/2211.13227).
- **SANOS surface:** `smoothness > 0`. A smooth, arbitrage-free, non-parametric option surface, following [SANOS](https://arxiv.org/abs/2601.11209). The strike range is extended per remark 2.7 of that paper.

All inputs use forward-normalized, undiscounted coordinates: the strike is `k = K/F` and the call price is `c = C/(DF·F)`. Maturities are year fractions.

## Classes

| Object | Role |
|---|---|
| `arbfree.MkArbFree` | Frozen configuration and fitter. Calling it with `expiries, strikes, bids, asks` returns an `ArbFreePricer`. |
| `arbfree.ArbFreePricer` | The fitted surface: `price(...)`, `compute_market_fit(...)`, `interpolate_atm_vols(...)`, `to_dict()` / `from_dict()`. |
| `sanos.SanosFitter`, `sanos_tools.SanosPricer` | Stand-alone SANOS fitter and pricer on a fixed model grid. |
| `sanos_tools.SanosLPSolver` | LP backend with time limits and density repair. It runs HiGHS (simplex for linear fits, interior point for smooth surfaces) and falls back to Clarabel if HiGHS returns no usable point. An early-stopped iterate is accepted only when it verifiably satisfies every constraint. |
| `sanos_jax.fit_dlvsqs` | Optional JAX fitter (install `openqdata[jax]`; see `openqdata.jax`). |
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

`no_arb_mode`, `min_atm_vol`, `min_strikes_per_expiry`, `min_density` and `min_dC_eps` are expert settings described in the class. All fields except `timeout_seconds` are part of the cache key. For the WIDB benchmark data use `openqdata.widb.arbfree.fit_config(smoothness)`, not the defaults of this class; see [default settings per smoothness](widb-benchmark/pipeline.md#default-settings-per-smoothness).

### Reweighting

A single fit minimizes summed distances, not the number of quotes outside bid/ask. When the surface cannot reach every quote, it spreads the shortfall over many small misses. Reweighting targets the count instead:

1. Fit once with all quotes weighted equally.
2. Weight each quote by `1 / (excess + 0.1)`, with its excess from the previous fit in half-spreads, and fit again. Quotes that are inside or nearly inside become expensive to miss; quotes far outside become cheap.
3. Repeat until `reweight_min_within` of the quotes are within bid/ask, a fit gains less than 0.25 points, or `reweight_max_iter` fits are done. The fit with the highest share within bid/ask is kept.

The weights multiply the distance outside bid/ask, or the distance from the mid when `mid_fit_weight` is 1. Reweighting raises the share within bid/ask and worsens the fit of the quotes that stay outside, so the mean excess of those quotes rises. Each further fit costs about as much as the first.

## Example

```python
import numpy as np
from scipy.stats import norm
from cdxcore.verbose import Context
from openqdata.arbfree.arbfree import ArbFreePricer, MkArbFree

def bs_call(k, vol, t):                     # undiscounted call on a unit forward
    sd = vol * np.sqrt(t)
    d1 = -np.log(k) / sd + 0.5 * sd
    return norm.cdf(d1) - k * norm.cdf(d1 - sd)

expiries = np.array([0.1, 0.25, 0.5, 1.0])
strikes, bids, asks = [], [], []
for t in expiries:
    k = np.linspace(0.8, 1.2, 21)
    mid = bs_call(k, 0.2 - 0.1 * np.log(k), t)   # a simple skew
    half = np.maximum(0.02 * mid, 2e-4)
    strikes.append(k); bids.append(mid - half); asks.append(mid + half)

model = MkArbFree(smoothness=0.1)(expiries=expiries, strikes=strikes, bids=bids, asks=asks,
                                  verbose=Context.quiet)
fit = model.compute_market_fit(expiries=expiries, strikes=strikes, bids=bids, asks=asks, and_vols=False)
prices, vols = model.price(np.array([[0.3]]), strikes=np.array([[0.9, 1.0, 1.1]]),
                           mode="surface", and_vols=True)
```

`compute_market_fit` reports `pcnt_fit`, which despite its name is the **fraction of quotes outside** bid/ask. It also reports `mean_err` and `median_err`, the excess outside bid/ask in half-spread units, conditional on being outside. In this example `pcnt_fit` is `0.0`.

## Saving and reloading

`to_dict()` returns plain NumPy data that can be written as HDF5. `from_dict()` restores the pricer without recalibrating:

```python
from cdxcore.subdir import SubDir
from openqdata import env

store = env.locations.processed("examples/arbfree", fmt=SubDir.PYTREE_HDF5)
store.write("model", model.to_dict())
restored = ArbFreePricer.from_dict(store.read("model"))
```

The [field reference](widb-benchmark/fields.md#saved-model-parameters) describes every saved field.
