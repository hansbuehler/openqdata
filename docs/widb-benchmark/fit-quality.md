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

> **Status, 2 December 2026.** Full book at all three smoothness levels: final, from the refit with the corrected objective and the [settings per smoothness](pipeline.md#default-settings-per-smoothness). The reduced set is being refitted; its results follow.

All 5,193 days from 2005-01-03 to 2025-08-29 have a fit at every level; no day failed.

### Within bid/ask

| Smoothness | Measured on the full book | Measured on the reduced set | Days under 90% | Days under 75% | Worst day |
|---:|---:|---:|---:|---:|---|
| 0 (linear) | 97.74% | 98.95% | 2 | 0 | 2006-01-31, 86.8% |
| 0.1 | 98.46% | 99.66% | 4 | 0 | 2020-03-16, 79.4% |
| 0.25 | 94.21% | 93.94% | 727 | 84 | 2020-03-16, 50.2% |

Mean daily share of quotes within bid/ask, for the models fitted to the full book. The reduced-set column measures the same models on the reduced set's quotes.

### Each fit on the quotes it was fitted to

| Smoothness | Days | Reweighted | Mean excess (half-spreads) | Median of daily median excess | Median fit time (s) | Total fit time | Median options |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 0 (linear) | 5,193 | 0 | 0.384 | 0.132 | 1.3 | 12 h | 1,473 |
| 0.1 | 5,193 | 5 | 0.189 | 0.107 | 26.1 | 440 h | 1,473 |
| 0.25 | 5,193 | 133 | 0.594 | 0.200 | 4.3 | 287 h | 1,473 |

- **Linear.** The share within bid/ask is the same as with the previous objective (97.74%). The shortfall from 100% is mostly the strikes masked in the per-expiry stage, not the surface fit. The two days under 90% are 2006-01-31 (114 quotes) and 2015-11-27.
- **0.1.** On the 2,389 days since 2016-02-29 that can be compared with the previous fits, the share within bid/ask rose from 98.30% to 98.55%, and only one day lost more than a point (2020-03-17, 91.8% against 93.4%).
- **Reweighting at 0.1** ran on five days: 2006-01-31, 2018-02-05, and 12, 13 and 16 March 2020. On the March 2020 days it raised the share within bid/ask by 3.4 to 4.2 points over the previous fits, to 79–88%. At this smoothness the surface cannot follow the steep upside skew of those days; the linear surface fits 99.9% of the same quotes.
- **0.25.** The surface often cannot follow the near-the-money skew in stressed markets, so the share within bid/ask falls in 2015–2016, 2019–2022 and April 2025. Compared with the previous fits it rose from 94.11% to 94.21% on average, the days under 75% fell from 133 to 84, and no day is below 50% (the previous worst was 37.0%). 22 days, all in 2005–2008 with books of 79 to 309 quotes, are 1 to 2 points lower, which is one to four quotes.
- **Reweighting at 0.25** ran on 133 days, nearly all in 2019–2022, and raised the share within bid/ask by 3.8 points on average (at most 17.8) over the day's first fit. Most of these days stay below 75%. On them the quotes still outside miss by more: the price of raising the count.
- **The reduced set is harder at 0.25.** Its quotes are concentrated near the money, where the smooth surface misses the skew, so measured on the reduced set the share within bid/ask (93.94%) is below the full book's, unlike at the other levels.
- **Fit time** at 0.1 rises with the size of the book: seconds before 2015, 25 to 45 minutes per day in 2024–2025. Most of the refit ran while other jobs shared the machine, so the times are on the high side.

### Time series

Each column is one smoothness. The first two rows show the same model measured on the full book and on the reduced set; the remaining rows refer to the full book. Days whose fit was reweighted are marked in orange.

![Daily fits to the full book](../figures/spx-fit-statistics-all.png)

## Reproducing the results

The batch command stores each day's model and statistics. `openqdata.widb.fitstats` reads them back, evaluates every model on both sets, and writes the tables, one CSV of daily statistics per configuration and the two figures:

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
