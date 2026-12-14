# Interpolation quality

The [WIDB benchmark data](pipeline.md) pair cleaned option quotes with an arbitrage-free SANOS interpolation. This page defines how closely that interpolation matches the quotes and reports the results of the current method (0.4.0: full books cleaned by open interest) for SPX, the Russell 2000 (RUT) and the Nasdaq-100 (NDX) from 2005-01-03 to 2025-08-29, NYSE early-close days included. All three use the same pipeline and the same [settings per smoothness](pipeline.md#default-settings-per-smoothness).

## Two option sets

A model is fitted to one of two sets of a day's options:

- **Full book (`all`):** every paired quote that passes the [pipeline](pipeline.md), which keeps expiries with enough strikes with open interest. This is the reference set, published for SPX, RUT and NDX.
- **Reduced set (`flt`):** the setting of the SANOS paper: expiries cleaned by the trade rule (enough strikes where an option traded), then at most 1,000 liquid, near-the-money options. It shows how much faster fitting gets with fewer options, and is published for SPX only.

The code calls the set a model is fitted to its `population`.

The share of quotes within bid/ask depends on the quotes it is measured on, so a figure for a model fitted to one set cannot be compared with a figure for a model fitted to the other. For SPX each model is therefore evaluated on both sets, and the results are reported **per set**. Compare numbers within a table, not across the two tables.

## Measures

A daily observation is a paired call and put at one strike and expiry. All measures use the observation's **call quote `call_bid` / `call_ask`**, which is the quote the fit is calibrated to. It combines the call and the put market of the strike through the implied forward and discount factor; see [forwards and data issues](forwards.md).

- **Within bid/ask:** the share of a day's observations whose fitted call lies inside `call_bid` / `call_ask`.
- **Excess:** for observations outside, the distance to the nearer of bid and ask in half-spreads, with a half-spread floor of `1e-4` in normalized price units. A day with nothing outside records zero.
- **Fit time:** solver time of one day's fit, excluding data preparation.

Daily values are averaged with each day counting once, whatever its size.

## Results for SPX

All 5,195 days from 2005-01-03 to 2025-08-29 have a fit for both sets at every level; no day failed.

### Measured on the full book

| Smoothness | Model fitted to the full book | Model fitted to the reduced set |
|---:|---:|---:|
| 0 (linear) | 98.29% | 48.55% |
| 0.1 | 98.81% | 54.23% |
| 0.25 | 93.93% | 52.65% |

Mean daily share of the full book's quotes within bid/ask. A model fitted to the reduced set has not seen most of these quotes, so its figures here measure extrapolation, not fit. About 28% of the full book's quotes lie in expiries the reduced set does not contain, mostly long maturities: the full-book pipeline, by open interest, keeps expiries out to 2.6 years at the median day, the trade rule to 1.0 year. On the expiries both sets contain, the reduced-set model at 0.1 fits 68.6% of the full book's quotes.

### Measured on the reduced set

| Smoothness | Model fitted to the full book | Model fitted to the reduced set |
|---:|---:|---:|
| 0 (linear) | 98.93% | 99.38% |
| 0.1 | 99.49% | 99.61% |
| 0.25 | 93.96% | 95.21% |

Mean daily share of the reduced set's quotes within bid/ask. On the same quotes, fitting only the reduced set gains 0.5 points at linear, 0.1 at 0.1 and 1.3 at 0.25.

### Each fit on the quotes it was fitted to

| Fitted to | Smoothness | Days | Reweighted | Days under 90% | Days under 75% | Worst day | Mean excess (half-spreads) | Median of daily median excess | Median options |
|---|---:|---:|---:|---:|---:|---|---:|---:|---:|
| full book | 0 | 5,195 | 0 | 1 | 0 | 2006-01-31, 84.1% | 0.419 | 0.139 | 2,490 |
| full book | 0.1 | 5,195 | 5 | 4 | 0 | 2020-03-16, 79.4% | 0.198 | 0.112 | 2,490 |
| full book | 0.25 | 5,195 | 155 | 885 | 96 | 2020-03-16, 50.0% | 0.709 | 0.250 | 2,490 |
| reduced set | 0 | 5,195 | 0 | 2 | 0 | 2018-02-05, 87.3% | 0.343 | 0.040 | 569 |
| reduced set | 0.1 | 5,195 | 3 | 3 | 0 | 2006-01-31, 84.2% | 0.289 | 0.000 | 569 |
| reduced set | 0.25 | 5,195 | 173 | 613 | 153 | 2019-10-09, 42.7% | 0.794 | 0.353 | 569 |

### Run time

| Fitted to | Smoothness | Median fit time per day | Total fit time | Wall time, 12 workers |
|---|---:|---:|---:|---:|
| full book | 0 | 1.3 s | 9 h | 0.8 h |
| full book | 0.1 | 9.5 s | 267 h | 22.5 h |
| full book | 0.25 | 22.7 s | 237 h | 19.9 h |
| reduced set | 0 | 0.4 s | 0.5 h | 0.08 h |
| reduced set | 0.1 | 1.0 s | 1.9 h | 0.22 h |
| reduced set | 0.25 | 0.9 s | 1.9 h | 0.22 h |

Fit time is the solver time of the per-expiry and surface fits; wall time is the batch command's elapsed time for the whole history, including data loading, with 12 workers of two threads each. The reduced set takes minutes for all 21 years against about a day for the full book.

- **Linear and 0.1** fit 98.3–99.6% of quotes within bid/ask on either set. The weak days are 2006-01-31 and 12, 13 and 16 March 2020; on the March 2020 days the surface at 0.1 cannot follow the steep upside skew.
- **Reweighting at 0.1** ran on five full-book days: 2006-01-31, 2018-02-05, and 12, 13 and 16 March 2020.
- **0.25.** The surface often cannot follow the near-the-money skew in stressed markets, so the share within bid/ask falls in 2019–2022 and April 2025. 96 full-book days are under 75%, 85 of them in 2020–2022, and none under 50%. Reweighting ran on 155 days, nearly all in 2019–2022, and raised the share within bid/ask by 3.6 points on average (at most 17.2) over the day's first fit.
- **The reduced set is harder at 0.25.** Its quotes are concentrated near the money, where the smooth surface misses the skew. 153 days are under 75% and 3 under 50%.
- **Excess.** A few days have one far miss: 2013-02-01 in the reduced set, where a single quote of 333 misses by 38 (linear) and 136 (0.1) half-spreads while the share within bid/ask is above 98%.
- **Fit time** at 0.1 rises with the size of the book: seconds before 2015, a median of 20 minutes per day in 2024–2025.

### Time series

**Each fit on the quotes it was fitted to.** The full-book models measured on the full book (blue), the reduced-set models measured on the reduced set (green). Days whose fit was reweighted are marked in orange.

![Each fit on the quotes it was fitted to](../figures/spx-fit-statistics-scope.png)

The detailed figures below have one column per smoothness. Their first two rows show the same model measured on the full book and on the reduced set; the remaining rows refer to the quotes the model was fitted to.

**Models fitted to the full book**

![Daily fits to the full book](../figures/spx-fit-statistics-all.png)

**Models fitted to the reduced set**

![Daily fits to the reduced set](../figures/spx-fit-statistics-flt.png)

## Results for RUT and NDX

For RUT and NDX only the full book is published. Their books are smaller than SPX books: the median day has 803 (RUT) and 1,204 (NDX) quotes, against 2,490 for SPX. The [pipeline](pipeline.md) keeps 80% (RUT) and 82% (NDX) of the OptionMetrics options at the median day, against 87% for SPX.

**Days.** Of the 5,197 business days, 2009-02-20 is excluded for RUT (no forward for one expiry; see [excluded dates](#excluded-dates)). On 2006-11-07 no RUT expiry can be fitted; that day is counted in no table below. Every other day is fitted.

### Within bid/ask

| Smoothness | RUT | NDX |
|---:|---:|---:|
| 0 (linear) | 99.51% | 99.28% |
| 0.1 | 99.75% | 99.55% |
| 0.25 | 99.08% | 98.36% |

### Each fit

| Index | Smoothness | Days | Reweighted | Days under 90% | Days under 75% | Worst day | Mean excess (half-spreads) | Median of daily median excess | Median options |
|---|---:|---:|---:|---:|---:|---|---:|---:|---:|
| RUT | 0 | 5,195 | 0 | 0 | 0 | 2024-11-07, 95.0% | 0.773 | 0.229 | 803 |
| RUT | 0.1 | 5,195 | 0 | 0 | 0 | 2005-08-11, 95.5% | 0.234 | 0.094 | 803 |
| RUT | 0.25 | 5,195 | 3 | 54 | 2 | 2020-04-16, 73.6% | 0.254 | 0.159 | 803 |
| NDX | 0 | 5,197 | 0 | 0 | 0 | 2005-05-19, 93.2% | 0.780 | 0.108 | 1,204 |
| NDX | 0.1 | 5,197 | 5 | 1 | 0 | 2007-07-17, 88.8% | 0.271 | 0.057 | 1,204 |
| NDX | 0.25 | 5,197 | 3 | 88 | 3 | 2020-03-19, 69.3% | 0.280 | 0.121 | 1,204 |

### Run time

| Index | Smoothness | Median fit time per day | Total fit time | Wall time, 12 workers |
|---|---:|---:|---:|---:|
| RUT | 0 | 0.41 s | 1.3 h | 0.16 h |
| RUT | 0.1 | 1.36 s | 13.8 h | 1.23 h |
| RUT | 0.25 | 1.56 s | 13.7 h | 1.23 h |
| NDX | 0 | 1.16 s | 8.1 h | 0.77 h |
| NDX | 0.1 | 9.42 s | 80.2 h | 6.76 h |
| NDX | 0.25 | 3.86 s | 58.5 h | 4.91 h |

- **Linear and 0.1** fit 99.3–99.8% of quotes within bid/ask; only one day (NDX, 2007-07-17 at 0.1) is under 90%.
- **0.25** misses more in stressed markets, as for SPX: RUT and NDX in March–April 2020. At most three days per index fall under 75%.

### Time series

One column per smoothness; days whose fit was reweighted are marked in orange.

![RUT: daily fits to the full book](../figures/rut-fit-statistics-all.png)

![NDX: daily fits to the full book](../figures/ndx-fit-statistics-all.png)

## Reproducing the results

The batch command stores each day's model and statistics. `openqdata.widb.fitstats` reads them back, evaluates every model on the sets given by `--population` (or `--evaluate`), and writes the tables, one CSV of daily statistics per configuration, and the figures (one per option set, and the fit-scope figure when both sets are read):

```sh
python -m openqdata.widb.fitstats SPX --period 2005-01-03 2025-08-29 --out /path/outside/git --workers 12   # RUT, NDX: --population all
```

Nothing is fitted by this command. A day without a cached fit is an error unless `--skip-missing` is given, so the tables always state how many days they cover. `--population` and `--smoothness` restrict it to some configurations. Only the figures are kept in Git, in `docs/figures`; the tables are copied into this page by hand.

In the tables, "Without fit" counts days with a stored fit in which no expiry could be fitted, and "Reweighted" the days whose fit was [reweighted](../arbfree.md#reweighting).

For one day in Python:

```python
from datetime import date

from openqdata.widb.arbfree import fit_config
from openqdata.widb.fitstats import fit_statistics_day

stats = fit_statistics_day("SPX", date(2025, 8, 28), population="all", mk_arb_free=fit_config(0.1))
print(stats["within_all_percent"], stats["within_flt_percent"], stats["mean_excess"], stats["fit_seconds"])
```

## Excluded dates

Dates in [`BAD.DAYS_ALL` and `BAD.DAYS_TICKER`](../../src/openqdata/widb/bad.py) are excluded from both sets, and expiries in `IRREGULAR_EXPIRES` are removed from every day. The batch command skips the dates in `BAD.DAYS_ALL`; a date in `BAD.DAYS_TICKER` is stored as an empty fit for that ticker and left out of the statistics.
