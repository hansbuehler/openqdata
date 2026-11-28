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

Smoothness 0.25 cannot follow the quotes in stressed markets: its days under 60% are in March–April 2020 and March–April 2022 for the full book. These fits were stored before the pipeline's [failure rule](pipeline.md#fit-failures) existed; a new fit below 60% is rejected.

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
