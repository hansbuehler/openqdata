# Interpolation quality

The [WIDB benchmark data](pipeline.md) pair cleaned option quotes with an arbitrage-free SANOS interpolation. This page defines how closely that interpolation matches the quotes and reports the results for SPX from 2005-01-03 to 2025-08-29 (5,193 days, NYSE early-close days included).

## Two option sets

A model is fitted to one of two sets of a day's options:

- **Full book (`all`):** every paired quote that passes the cleaning. This is the reference set.
- **Reduced set (`flt`):** a selection of at most 1,000 liquid, near-the-money options from the full book. It exists only to make fitting fast.

The code calls the set a model is fitted to its `population`.

The share of quotes within bid/ask depends on the quotes it is measured on, so a figure for a model fitted to one set cannot be compared with a figure for a model fitted to the other. Each model is therefore evaluated on both sets, and the results are reported **per set**. Compare numbers within a table, not across the two tables.

## Measures

A daily observation is a paired call and put at one strike and expiry. All measures use the observation's **call quote `call_bid` / `call_ask`**, which is the quote the fit is calibrated to. It combines the call and the put market of the strike through the implied forward and discount factor; see [forwards and data issues](forwards.md).

- **Within bid/ask:** the share of a day's observations whose fitted call lies inside `call_bid` / `call_ask`.
- **Excess:** for observations outside, the distance to the nearer of bid and ask in half-spreads, with a half-spread floor of `1e-4` in normalized price units. A day with nothing outside records zero.
- **Fit time:** solver time of one day's fit, excluding data preparation.

Daily values are averaged with each day counting once, whatever its size.

## Results for SPX

> **Status, 2 December 2026.** Final: full book and reduced set at all three smoothness levels, from the refit with the corrected objective and the [settings per smoothness](pipeline.md#default-settings-per-smoothness).

All 5,193 days from 2005-01-03 to 2025-08-29 have a fit for both sets at every level; no day failed.

### Measured on the full book

| Smoothness | Model fitted to the full book | Model fitted to the reduced set |
|---:|---:|---:|
| 0 (linear) | 97.74% | 61.79% |
| 0.1 | 98.46% | 67.71% |
| 0.25 | 94.21% | 65.74% |

Mean daily share of the full book's quotes within bid/ask. A model fitted to the reduced set has not seen most of these quotes, so its figures here measure extrapolation, not fit.

### Measured on the reduced set

| Smoothness | Model fitted to the full book | Model fitted to the reduced set |
|---:|---:|---:|
| 0 (linear) | 98.95% | 99.38% |
| 0.1 | 99.66% | 99.61% |
| 0.25 | 93.94% | 95.21% |

Mean daily share of the reduced set's quotes within bid/ask. On the same quotes, fitting only the reduced set gains 0.4 points at linear and 1.3 at 0.25, and nothing at 0.1.

### Each fit on the quotes it was fitted to

| Fitted to | Smoothness | Days | Reweighted | Days under 90% | Days under 75% | Worst day | Mean excess (half-spreads) | Median of daily median excess | Median options |
|---|---:|---:|---:|---:|---:|---|---:|---:|---:|
| full book | 0 | 5,193 | 0 | 2 | 0 | 2006-01-31, 86.8% | 0.384 | 0.132 | 1,473 |
| full book | 0.1 | 5,193 | 5 | 4 | 0 | 2020-03-16, 79.4% | 0.189 | 0.107 | 1,473 |
| full book | 0.25 | 5,193 | 133 | 727 | 84 | 2020-03-16, 50.2% | 0.594 | 0.200 | 1,473 |
| reduced set | 0 | 5,193 | 0 | 2 | 0 | 2006-01-31, 85.5% | 0.341 | 0.041 | 568 |
| reduced set | 0.1 | 5,193 | 3 | 3 | 0 | 2006-01-31, 85.5% | 0.290 | 0.000 | 568 |
| reduced set | 0.25 | 5,193 | 173 | 613 | 153 | 2019-10-09, 42.7% | 0.794 | 0.353 | 568 |

### Run time

| Fitted to | Smoothness | Median fit time per day | Total fit time | Wall time, 12 workers |
|---|---:|---:|---:|---:|
| full book | 0 | 1.3 s | 12 h | 1.0 h |
| full book | 0.1 | 26.1 s | 440 h | 29.6 h |
| full book | 0.25 | 4.3 s | 287 h | 24.0 h |
| reduced set | 0 | 0.2 s | 0.4 h | 0.05 h |
| reduced set | 0.1 | 0.9 s | 2.4 h | 0.23 h |
| reduced set | 0.25 | 0.5 s | 1.3 h | 0.13 h |

Fit time is the solver time of the per-expiry and surface fits; wall time is the batch command's elapsed time for the whole history, including data loading. The full-book fits at 0.1 and 0.25 ran while other jobs shared the machine for long stretches, so their times are on the high side. The reduced set takes minutes for all 21 years against one to thirty hours for the full book.

- **Linear.** The share within bid/ask is the same as with the previous objective (97.74%). The shortfall from 100% is mostly the strikes masked in the per-expiry stage, not the surface fit. The two days under 90% are 2006-01-31 (114 quotes) and 2015-11-27.
- **0.1.** On the 2,389 days since 2016-02-29 that can be compared with the previous fits, the share within bid/ask rose from 98.30% to 98.55%, and only one day lost more than a point (2020-03-17, 91.8% against 93.4%).
- **Reweighting at 0.1** ran on five days: 2006-01-31, 2018-02-05, and 12, 13 and 16 March 2020. On the March 2020 days it raised the share within bid/ask by 3.4 to 4.2 points over the previous fits, to 79–88%. At this smoothness the surface cannot follow the steep upside skew of those days; the linear surface fits 99.9% of the same quotes.
- **0.25.** The surface often cannot follow the near-the-money skew in stressed markets, so the share within bid/ask falls in 2015–2016, 2019–2022 and April 2025. Compared with the previous fits it rose from 94.11% to 94.21% on average, the days under 75% fell from 133 to 84, and no day is below 50% (the previous worst was 37.0%). 22 days, all in 2005–2008 with books of 79 to 309 quotes, are 1 to 2 points lower, which is one to four quotes.
- **Reweighting at 0.25** ran on 133 days, nearly all in 2019–2022, and raised the share within bid/ask by 3.8 points on average (at most 17.8) over the day's first fit. Most of these days stay below 75%. On them the quotes still outside miss by more: the price of raising the count.
- **The reduced set is harder at 0.25.** Its quotes are concentrated near the money, where the smooth surface misses the skew, so measured on the reduced set the share within bid/ask (93.94%) is below the full book's, unlike at the other levels.
- **Reduced set.** Its fits are as good as or better than the full-book fits on its own quotes, at a fraction of the time. At 0.25 its weak days are 2019–2022, as for the full book, and 173 days were reweighted. One day stands out on the excess: 2013-02-01 at linear and 0.1, where a single quote of 333 misses by 38 and 136 half-spreads respectively; the share within bid/ask that day is above 98%.
- **Fit time** at 0.1 rises with the size of the book: seconds before 2015, 25 to 45 minutes per day in 2024–2025. Most of the refit ran while other jobs shared the machine, so the times are on the high side.

### Time series

**Each fit on the quotes it was fitted to.** The full-book models measured on the full book (blue), the reduced-set models measured on the reduced set (green). Days whose fit was reweighted are marked in orange. The excess axis is capped at 10 half-spreads; a few days with one or two far misses go beyond it.

![Each fit on the quotes it was fitted to](../figures/spx-fit-statistics-scope.png)

The detailed figures below have one column per smoothness. Their first two rows show the same model measured on the full book and on the reduced set; the remaining rows refer to the quotes the model was fitted to.

**Models fitted to the full book**

![Daily fits to the full book](../figures/spx-fit-statistics-all.png)

**Models fitted to the reduced set**

![Daily fits to the reduced set](../figures/spx-fit-statistics-flt.png)

## Reproducing the results

The batch command stores each day's model and statistics. `openqdata.widb.fitstats` reads them back, evaluates every model on both sets, and writes the tables, one CSV of daily statistics per configuration, and the figures (one per option set, and the fit-scope figure when both sets are read):

```sh
python -m openqdata.widb.fitstats SPX --period 2005-01-03 2025-08-29 --out /path/outside/git --workers 12
```

Nothing is fitted by this command. A day without a cached fit is an error unless `--skip-missing` is given, so the tables always state how many days they cover. `--population` and `--smoothness` restrict it to some configurations. Only the two figures are kept in Git, in `docs/figures`; the tables are copied into this page by hand.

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
