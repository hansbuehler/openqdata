# Interpolation quality

The [WIDB benchmark data](pipeline.md) pair cleaned option quotes with an arbitrage-free SANOS interpolation. This page defines how closely that interpolation matches the quotes, shows how to compute it from the cached fits, and reports results for SPX.

## Measures

A daily observation is a paired call and put at one strike and expiry. The fitter calibrates to a **reference call quote** per pair: put quotes are converted to calls with the implied forward and discount factor, the midpoint lies between the higher bid and the lower ask, and the spread is the smaller of the call and put spreads (see [quote construction](../../src/openqdata/widb/day.py)).

- **Within bid/ask:** the share of a day's observations whose fitted call lies inside the reference bid/ask. Its complement is `fraction_outside`.
- **Conditional excess:** for observations outside, the distance to the nearer of bid and ask in half-spreads, with a half-spread floor of `1e-4` in normalized price units. `mean_excess` and `median_excess` are its daily mean and median; a day with nothing outside records zero.
- **Fit time:** `run_time_expiry + run_time_surface`, the solver time of one day's fit, excluding data preparation.

Statistics are computed on every input quote of the fitted population, including strikes the fitter masked. The populations are `all`, the full cleaned book, and `flt`, the selection of at most 1,000 options, which exists only to make fitting fast.

A stricter check asks whether the fitted call `Cfit` and its parity-derived put both lie inside their **original** markets: `L <= Cfit <= U` with `L = max(call_bid, put_bid + DF*(F-K))` and `U = min(call_ask, put_ask + DF*(F-K))`. Pairs with `L > U` cannot be fitted by any model. The forward and discount-factor rules of the [pipeline](pipeline.md#expiry-validity-and-enrichment-expiryfilter-and-enrich_day) exist to make such pairs rare.

## Computing the statistics

The batch command stores each day's statistics with its model. `openqdata.widb.fitstats.fit_statistics` collects them into one row per day; the cached entries can also be read directly:

```python
from datetime import date

import pandas as pd

from openqdata.arbfree.arbfree import MkArbFree
from openqdata.biz_calendar import DateRange
from openqdata.widb.arbfree import arb_free_model_day
from openqdata.widb.bad import BAD

config = MkArbFree(smoothness=0.1)
days = sorted(set(DateRange(start=date(2025, 1, 2), end=date(2025, 8, 29), exclude_half_days=False).get_business_days()) - set(BAD.DAYS_ALL))
stats = pd.DataFrame([
    arb_free_model_day("SPX", d, mk_arb_free=config, override_cache_mode="cacheonly")["stats"] | {"date": d}
    for d in days
]).set_index("date")
print(100 * (1 - stats.fraction_outside).mean(), stats.mean_excess.mean(), (stats.run_time_expiry + stats.run_time_surface).median())
```

Use `fit_sanos_model_day("SPX", d, config, ...)` from `openqdata.widb.sanos` for the `flt` population.

## Results

The summary table and the time series of daily fits are written by:

```sh
python -m openqdata.widb.fitstats SPX --period 2005-01-03 2025-08-29 --out docs/figures
```

It produces `spx-fit-statistics.md` (the table), one CSV of daily statistics per population and smoothness, and `spx-fit-statistics-all.png` / `spx-fit-statistics-flt.png` (one column per smoothness; rows: within bid/ask, mean and median excess, fit time, options fitted). A day without a cached fit is an error unless `--skip-missing` is given, so the table always states how many dates it covers.

## Excluded dates

Dates in [`BAD.DAYS_ALL` and `BAD.DAYS_TICKER`](../../src/openqdata/widb/bad.py) are excluded from every population, and expiries in `IRREGULAR_EXPIRES` are removed from every day. The batch commands skip these dates.
