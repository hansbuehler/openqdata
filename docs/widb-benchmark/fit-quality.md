# Interpolation quality

The [WIDB benchmark data](pipeline.md) pair cleaned option quotes with an arbitrage-free SANOS interpolation. This page defines how closely that interpolation matches the quotes and reports the results for SPX from 2005-01-03 to 2025-08-29 (5,193 days, NYSE early-close days included).

## Two option sets

A model is fitted to one of two sets of a day's options:

- **Full book (`all`):** every paired quote that passes the cleaning. This is the reference set.
- **Reduced set (`flt`):** a selection of at most 1,000 liquid, near-the-money options from the full book. It exists only to make fitting fast.

The share of quotes within bid/ask depends on the quotes it is measured on. The reduced set is the easier target: it has fewer strikes, and they are the liquid ones. Each model is therefore evaluated on both sets, and the results are reported **per set**. Compare numbers within a table, not across the two tables.

## Measures

A daily observation is a paired call and put at one strike and expiry. All measures use the observation's **call quote `call_bid` / `call_ask`**, which is the quote the fit is calibrated to. It combines the call and the put market of the strike through the implied forward and discount factor; see [forwards and data issues](forwards.md).

- **Within bid/ask:** the share of a day's observations whose fitted call lies inside `call_bid` / `call_ask`.
- **Excess:** for observations outside, the distance to the nearer of bid and ask in half-spreads, with a half-spread floor of `1e-4` in normalized price units. A day with nothing outside records zero.
- **Fit time:** solver time of one day's fit, excluding data preparation.

Daily values are averaged with each day counting once, whatever its size.

## Results for SPX

### Measured on the full book

| Smoothness | Model fitted to the full book | Model fitted to the reduced set |
|---:|---:|---:|
| 0 | 97.74% | 61.78% |
| 0.1 | 97.72% | 67.39% |
| 0.25 | 94.11% | 65.69% |

Mean daily share of the full book's quotes within bid/ask. A model fitted to the reduced set has not seen most of these quotes, so its figures here measure extrapolation, not fit.

### Measured on the reduced set

| Smoothness | Model fitted to the full book | Model fitted to the reduced set |
|---:|---:|---:|
| 0 | 98.97% | 99.40% |
| 0.1 | 98.99% | 99.10% |
| 0.25 | 93.67% | 95.05% |

Mean daily share of the reduced set's quotes within bid/ask. On the same quotes, fitting only the reduced set gains 0.1 to 1.4 points over the full-book model.

### Each fit on the quotes it was fitted to

| Fitted to | Smoothness | Days | Mean excess (half-spreads) | Median of daily median excess | Median fit time (s) | Median options | Days under 90% within | Days under 60% within |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| full book | 0 | 5,193 | 0.408 | 0.144 | 1.47 | 1,473 | 2 | 0 |
| full book | 0.1 | 5,193 | 0.202 | 0.115 | 22.04 | 1,473 | 6 | 0 |
| full book | 0.25 | 5,193 | 0.571 | 0.207 | 10.68 | 1,473 | 730 | 15 |
| reduced set | 0 | 5,193 | 0.370 | 0.049 | 0.29 | 568 | 2 | 0 |
| reduced set | 0.1 | 5,193 | 0.336 | 0.116 | 0.82 | 568 | 5 | 0 |
| reduced set | 0.25 | 5,193 | 0.763 | 0.355 | 0.87 | 568 | 615 | 60 |

Every day has a fit in all six configurations. Fit times are medians over 21 years; on the large books of 2024–2025 a smooth full-book fit takes 15 to 40 minutes.

No stored fit is below the pipeline's [failure threshold](pipeline.md#fit-failures) of 25% within bid/ask; the lowest is 37.0%.

### The worst days

All days under 60% are at smoothness 0.25. For the full book they are eight days in March–April 2020 and seven in March–April 2022:

| Day | Index return | One-month ATM volatility | Skew (vol points) | Within: linear | Within: 0.1 | Within: 0.25 | Upside calls outside at 0.25 |
|---|---:|---:|---:|---:|---:|---:|---:|
| 2020-02-14 (normal day) | +0.2% | 11% | 6 | 98.5% | 98.7% | 97.0% | 11% |
| 2020-03-09 | −7.6% | 55% | 24 | 100.0% | 99.2% | 54.0% | 71% |
| 2020-03-12 | −9.5% | 84% | 35 | 99.9% | 82.2% | 40.8% | 95% |
| 2020-03-16 | −12.0% | 92% | 41 | 99.9% | 75.2% | 37.0% | 93% |
| 2020-03-19 | +0.5% | 77% | 38 | 99.9% | 90.6% | 46.7% | 83% |
| 2022-03-08 | −0.7% | 31% | 15 | 99.6% | 99.6% | 51.9% | 85% |
| 2022-04-26 | −2.8% | 29% | 14 | 99.6% | 99.7% | 53.6% | 86% |

Skew is the implied volatility one unit of normalized moneyness below the forward minus that one unit above, for expiries of one to three months. Upside calls are quotes more than half a unit above the forward.

- **The data are sound on these days.** The linear surface fits 99.6% or more of the quotes, so the quotes are free of arbitrage and the forwards are consistent.
- **They are not solver failures.** On each of these days the fit is within one point of the previous run, which used the other solver order, or better.
- **The misses are on the upside, and the fit is too high.** 71% to 95% of the calls above the forward are outside, nearly all above the ask. On 2020-03-16, for one to three months, the at-the-money volatility is 71%, the upside quotes are at 51% and the fit is at 57%.
- **The cause is the skew, not the level of volatility.** Smoothing spreads probability mass over a width set by the at-the-money volatility. With a skew of 14 to 41 volatility points, that width is too large for the upside, where volatility is far lower, and the surface cannot fall as fast as the quotes. Smoothness 0.1 has a narrower width and stays above 75% on every day.

Smoothness 0.25 is therefore a poor description of the upside in steep-skew markets. Use the linear or the 0.1 surface on such days.

### Time series

Each column is one smoothness. The first two rows show the same model measured on the full book and on the reduced set; the remaining rows refer to the quotes the model was fitted to.

**Models fitted to the full book**

![Daily fits to the full book](../figures/spx-fit-statistics-all.png)

**Models fitted to the reduced set**

![Daily fits to the reduced set](../figures/spx-fit-statistics-flt.png)

## Reproducing the results

The batch command stores each day's model and statistics. `openqdata.widb.fitstats` reads them back, evaluates every model on both sets, and writes the tables, one CSV of daily statistics per configuration and the two figures:

```sh
python -m openqdata.widb.fitstats SPX --period 2005-01-03 2025-08-29 --out docs/figures --workers 12
```

Nothing is fitted by this command. A day without a cached fit is an error unless `--skip-missing` is given, so the tables always state how many days they cover.

For one day in Python:

```python
from datetime import date

from openqdata.arbfree.arbfree import MkArbFree
from openqdata.widb.fitstats import fit_statistics_day

stats = fit_statistics_day("SPX", date(2025, 8, 28), population="all", mk_arb_free=MkArbFree(smoothness=0.1))
print(stats["within_all_percent"], stats["within_flt_percent"], stats["mean_excess"], stats["fit_seconds"])
```

## Excluded dates

Dates in [`BAD.DAYS_ALL` and `BAD.DAYS_TICKER`](../../src/openqdata/widb/bad.py) are excluded from both sets, and expiries in `IRREGULAR_EXPIRES` are removed from every day. The batch commands skip these dates.
