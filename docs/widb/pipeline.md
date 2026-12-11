# WIDB pipeline

**To get the data:** set `WRDS_USERNAME` (with a WRDS `.pgpass` file) and `OQ_DATA_ROOT`, then run

```sh
python -m openqdata.widb.day SPX --period 2005-01-03 2025-08-29 --workers 4         # download and clean
python -m openqdata.widb.arbfree SPX --period 2005-01-03 2025-08-29 --smoothness 0.1 \
    --timeout-seconds 1800 --timeout-seconds 3600 --timeout-seconds 7200 --workers 12 --threads 2   # fit
python -m openqdata.widb.verify SPX --smoothness 0.1                                # check against the reference
```

[Download and build](index.md#download-and-build) has the details, [using the data](index.md#using-the-data) shows how to read and plot it. This page documents what the commands do.

The WIDB benchmark data are **cleaned option quotes with an arbitrage-free interpolation**. For each day the pipeline produces:

- **Cleaned quotes.** Daily [WIDB](client.md) option books with bad data removed, calls and puts paired, implied forwards estimated and expiries validated.
- **An arbitrage-free interpolation.** A linear or SANOS surface, fitted with the [arbfree toolkit](../arbfree.md), that stays inside bid/ask wherever possible and prices any strike and maturity without static arbitrage.

Related pages: [interpolation quality](fit-quality.md), [forwards and WRDS data issues](forwards.md), [field reference](fields.md).

WRDS/OptionMetrics observations and every cache derived from them are **licensed data**: their use is subject to WRDS access rights. They are written to the configured [data locations](../getting-started.md) and stay outside Git.

## Option sets

One row is a **paired call and put** at one strike, expiry and settlement. Fits are made to one of two sets of a day's rows:

| Set | Content | Purpose |
|---|---|---|
| `all` (full book) | Every row that passes cleaning and expiry validation | The reference data |
| `flt` (reduced set) | At most 1,000 liquid, near-the-money rows selected from the full book | Fast fitting only; it is not a data-quality filter |

## Stages

| Stage | Function | Configuration | Output |
|---|---|---|---|
| 1. Collect and clean | `collect_raw_day` | `RawDayFilter`, `BAD` | Paired quotes, spot, discount factors, provider forwards |
| 2. Validate and enrich | `enrich_day` | `ExpiryFilter` | Implied forwards, call quotes `call_bid` / `call_ask`, implied volatilities, Greeks |
| 3. Fit the full book | `arb_free_model_day`, `mk_arb_free_day` | `MkArbFree` | Model, fit statistics and fitted rows of the `all` set |
| 4. Select and fit the reduced set | `fit_sanos_model_day`, `fit_sanos_day` | `MkArbFree`, `OptionsFilter` | Model, fit statistics and fitted rows of the `flt` set |
| 5. Pack time series | `build_time_series` | `TimeSeriesDefinition` | Padded daily arrays with an `is_valid` mask |

Every stage is cached by ticker, date and configuration. Stages 3 and 4 run for a whole period with the [batch command](#batch-command).

## 1. Cleaning: `RawDayFilter` and `collect_raw_day`

| Rule | Action |
|---|---|
| Known bad inputs | Exclude dates in `BAD.DAYS_ALL` / `BAD.DAYS_TICKER` and symbols in `BAD.OPTIONS` / `BAD.OPTIONS_BY_DATE`. A bad day raises; `raise_if_bad_day=False` returns an empty frame instead. |
| Same-day expiry | Remove quotes expiring on the observation date. |
| Irregular expiry | Remove expiry dates in `IRREGULAR_EXPIRES`, on every day: market closures on an expiry date (2018-12-05, 2025-01-09). The days before such a closure are fitted without those expiries. |
| Missing, locked or crossed quotes | Remove rows with a missing bid or ask, or `bid >= ask`. |
| Bid floor | Keep `bid > 0.011` in cash-price units, separately for calls and puts, before pairing. |
| Settlement flag | Keep provider `ss_flag == "0"`. AM-settled options are kept. |
| Pairing | Inner-join calls and puts on expiry, AM/PM settlement, exercise style and strike. |

Spot, previous-day spot, a zero curve and provider forwards are required. Maturity is counted in NYSE business days, less 0.8 for AM settlement and floored at zero; `tte_y = bdte / 252`. The original quotes stay available as `mkt_call_*` and `mkt_put_*`.

## 2. Validation and enrichment: `ExpiryFilter` and `enrich_day`

| Rule | Default |
|---|---|
| Traded strikes per expiry | At least 10 strikes where the call or the put traded, and at least 4 where both traded. Checked before and after the price cleaning below. |
| Discount factor and implied forward | From the zero curve and put-call parity, corrected so that one forward reconciles every strike where the quotes allow it. See [forwards and WRDS data issues](forwards.md). |
| Call quotes | Each row's call market and parity-converted put market are combined into one call quote, `call_bid` / `call_ask`. Rows with a nonpositive quote or a spread below `1e-6` in normalized units are removed. |
| Implied volatility | Bid and ask must invert to a volatility between 1% and 500%; rows that cannot be repriced within tolerance are removed. |

The traded-strike rules apply to expiries: an untraded strike of a valid expiry is kept. There is no volume, open-interest, maturity or moneyness selection at this stage.

Enrichment normalizes by the forward: `pure_strike = strike / fwd` and `pure_*_price = price / (df · fwd)`. These dimensionless fields are the fitting inputs. **`call_bid` and `call_ask` are the same quotes in cash units; use them, not the `mkt_*` quotes, as the market of a row.**

Source: [day.py](../../src/openqdata/widb/day.py), [bad.py](../../src/openqdata/widb/bad.py), [calendar and NMS5](../../src/openqdata/biz_calendar.py).

## 3. Fitting: `MkArbFree`

`MkArbFree` first fits each expiry on its own with a linear model, then fits one arbitrage-free surface across expiries:

- **Per expiry.** The fitter adds a strike below and above the quotes where the call is at intrinsic value, trimming boundary strikes whose slope does not allow it. It masks strikes that cannot be fitted within bid/ask, drops an expiry if fewer than half of its strikes can be fitted, and drops expiries with fewer than 5 strikes.
- **Surface.** `smoothness=None` (or `0`) gives the linear surface; `0.1` and `0.25` give SANOS surfaces, where the smoothness η sets the smoothing kernel's volatility to `√η` times the at-the-money volatility. The [objective](../arbfree.md#objective) penalizes the distance outside bid/ask in half-spreads, plus a small weight on the distance from the mid.

`mk_arb_free_day` returns **all rows of the retained expiries**: `mask_arb_free` marks the strikes active in the per-expiry fit, `pure_fit1_*` is the per-expiry fit and `pure_fitX_*` the surface fit. The calibration quotes `pure_bid_price` / `pure_ask_price` are never replaced by fitted values.

### Default settings per smoothness

The benchmark data use a different fit method at each smoothness. `openqdata.widb.arbfree.fit_config(smoothness)` returns the configuration; the batch command, the fit statistics and every reader use it, because a stored fit is identified by its configuration.

| Smoothness | Method (`mid_fit_weight`) | Reweighting | `fit_config` |
|---:|---|---|---|
| 0 (linear) | `1`: fit to the mids | none | `fit_config(0)` |
| 0.1 | `0.01`: fit to the bid/ask | up to 4 fits, until 90% of quotes are within bid/ask | `fit_config(0.1)` |
| 0.25 | `1`: fit to the mids | up to 4 fits, until 75% of quotes are within bid/ask | `fit_config(0.25)` |

The aim is the highest share of quotes within bid/ask at an acceptable run time. The [toolkit page](../arbfree.md#objective) defines the objective and the [reweighting](../arbfree.md#reweighting).

- **Linear.** The linear surface reaches almost every quote whatever the method: the mid fit and the bid/ask fit were within 0.2 points of each other on all 27 test days (99.80% against 99.85% on average). The mid fit has fewer variables and takes about half the time, so it is used.
- **0.1.** The bid/ask fit is ahead on almost every day: by 0.1 to 0.8 points on normal days and by 2.0 to 3.5 points on the three stressed days of the test, after reweighting. Its misses are also much smaller. It takes about 2.5 times as long as the mid fit. Reweighting only runs on the few days below 90%.
- **0.25.** At this smoothness the surface often cannot reach a large part of the book. The reweighted mid fit then has more quotes within bid/ask than the reweighted bid/ask fit: 2.9 points more on the 18 test days that needed reweighting, at less than half the time. The threshold is 75% because many days at this smoothness lie between 75% and 90% and a fit that already reaches 75% gains little.

**What reweighting costs.** It raises the share within bid/ask by giving up on quotes it cannot reach. On the reweighted 0.25 days of the test the share rose from 61% to 69%, the summed excess of the quotes outside rose by 21%, and the quotes missed by more than five half-spreads by 36%. The mean and median excess of the quotes outside rise for a second reason too: the small misses are the ones pulled inside, so the remaining misses are the large ones.

The test covered March 2020 and 4 to 10 April 2025 (27 days), plus five further days in a first round. A day's fit does not depend on other days, but a day that is reweighted is fitted by a slightly different program than its neighbours, which can show as a step in a time series at the threshold.

### Solvers

Both solvers are run with the time limit `timeout_seconds` (300 s by default; the batch command sets it with `--timeout-seconds`).

1. **HiGHS first:** simplex for linear fits, its interior-point method for smooth surfaces.
2. **Clarabel second:** if HiGHS fails, or if it stops early with fewer than 90% of quotes within bid/ask. The better result is kept.

A solver that stops early contributes its last iterate only if that point satisfies every constraint within numerical tolerance. Such a point is arbitrage-free but need not be optimal.

### Fit failures

A day's fit **fails**, raises an error and is not stored, if after both solvers:

- no point satisfies the constraints within numerical tolerance, or no boundary strike can be found for an expiry, or
- fewer than **25%** of the day's quotes are within bid/ask, that is, 75% or more are outside.

The 90% threshold above only decides whether the second solver runs; it never fails a fit.

Source: [WIDB fit adapter](../../src/openqdata/widb/arbfree.py), [MkArbFree and ArbFreePricer](../../src/openqdata/arbfree/arbfree.py).

## 4. The reduced set: `OptionsFilter`

**Setting of the SANOS paper.** The reduced set reproduces the setting of the [SANOS paper](https://arxiv.org/abs/2601.11209): at most 1,000 options per day, from expiries whose strikes traded on the day. Its cleaning is `REDUCED_SET_FILTER = ExpiryFilter(liquidity="traded", forward_weighting="spread")`, not the open-interest default of the full book, and every reduced-set function uses it by default. Reduced-set data are published for SPX only; they show how much faster a fit to fewer options is.

`fit_sanos_day` selects the reduced set from the benchmark linear fit of the full book with that cleaning, `fit_config(0)`, and fits it:

```python
from datetime import date
from openqdata.widb.arbfree import fit_config
from openqdata.widb.sanos import fit_sanos_day

rows = fit_sanos_day("SPX", date(2025, 1, 3), fit_config(0.1), override_cache_mode="cacheonly")   # read; drop cacheonly to compute
```

The filters, in the order of the table (the output normalization does not affect the selection):

| Parameter | Default | Effect |
|---|---|---|
| `max_business_days_to_expiry` | 756 | Maturity cap, inclusive. |
| `max_nms`, `nms_use_atm` | `(-5, 2)`, `True` | Normalized moneyness window, applied to `nms_atm`. |
| `min_log_volume` | 1.0 | `log10(1 + call volume + put volume) >= 1`: combined volume of at least 9. |
| `min_log_open_interest` | 1.0 | The same for open interest. |
| `remove_am` | `False` | AM-settled options are kept. |
| `min_opt_per_expiry` | 10 | Expiries with fewer remaining rows are dropped. |
| `max_num_options` | 1,000 | Cap on the day's rows; see below. |
| `normalize` | `True` | Divide cash-price fields by spot in the output. The fits use `normalize=False`. |

**The cap.** If more than 1,000 rows remain, ten per expiry are reserved, including the nearest strike on each side of the money, and the remaining slots are filled with the smallest `abs(nms)` across all expiries. The window uses `nms_atm`; the ranking uses the fixed-scale `nms`.

`NMS5` is log-moneyness divided by a volatility scale and the square root of maturity, with five business days added to the maturity so that it stays finite at short expiries.

Source: [options_filter.py](../../src/openqdata/widb/options_filter.py), [sanos.py](../../src/openqdata/widb/sanos.py).

## Batch command

`python -m openqdata.widb.arbfree` fits every business day of a period and caches the model, its fit statistics and the fitted rows:

```sh
python -m openqdata.widb.arbfree SPX --period 2005-01-03 2025-08-29 \
    --population all --population flt --smoothness 0.1 --smoothness 0 --smoothness 0.25 \
    --timeout-seconds 1800 --timeout-seconds 3600 --timeout-seconds 7200 \
    --workers 12 --threads 2 --report /path/outside/git/spx-timing.md
```

This is the run that produces the results on the [interpolation quality](fit-quality.md) page: six passes, one per option set and smoothness, in the order given. It takes about three days on 24 cores. Try settings on a few days with `--date` first.

The command fits with cached raw and enriched days, and downloads a day from WRDS if it is missing. Download and enrich first with `python -m openqdata.widb.day SPX --period ... --workers 4`: WRDS allows at most four concurrent connections. More fitting workers are safe once the days are cached.

| Option | Meaning |
|---|---|
| `--period START END` | The dates to fit, `YYYY-MM-DD`. Default 2005-01-01 to 2025-09-01, the whole history. |
| `--date` | Fit only this date instead of a period; repeat for several. |
| `--population` | The option set to fit: `all` (default) or `flt`; repeat for both. |
| `--smoothness` | SANOS smoothness, 0 (default) for the linear surface; repeat for several. |
| `--mid-fit-weight`, `--reweight-max-iter`, `--reweight-min-within` | Override the [default settings](#default-settings-per-smoothness) of the smoothness. They are part of the fit's configuration, so each combination has its own cache entries. |
| `--timeout-seconds` | Solver time limit per fit. Repeat with longer limits: the days which failed are fitted again with the next limit. |
| `--workers`, `--threads` | Worker processes (4 by default) and numerical threads per worker (2 by default). Keep workers × threads within the number of cores. |
| `--report` | Write the timing table to this file, outside the Git tree: days, failures, wall time and worker time per pass. It is rewritten after every pass. |
| `--exclude-halfdays` | Leave out NYSE early-close days, which are included by default. |
| `--newest-first` | Fit the most recent days first. |
| `--refresh` | Recompute and overwrite existing fits. Their inputs, the cleaned days and the reduced-set selection's linear fit, are read from the cache: refresh cleaned days first with `python -m openqdata.widb.day ... --refresh`. |
| `--refresh-selection` | With `--refresh` and `--population flt`: first refit the linear full-book fit the reduced set is selected from, so that the selection is made again. |
| `--threading` | Use threads instead of worker processes. |

Completed days are read from the cache, so an interrupted run resumes where it stopped. A failed day does not stop the run: every day that still fails at the longest limit is listed at the end, and the command exits with status 1.

The thread limit matters: without it every worker starts one thread per core, and the fits slow each other down.

Read the results back through the same cached functions, always with `fit_config` and `override_cache_mode="cacheonly"`. With another configuration nothing is found; without `cacheonly` a missing day is fitted, or downloaded, instead of raising:

```python
from datetime import date
from openqdata.arbfree.arbfree import ArbFreePricer
from openqdata.widb.arbfree import arb_free_model_day, fit_config, mk_arb_free_day
from openqdata.widb.sanos import fit_sanos_day, fit_sanos_model_day

config, d = fit_config(0.1), date(2025, 8, 28)
fitted = arb_free_model_day("SPX", d, mk_arb_free=config, override_cache_mode="cacheonly")     # all
model = ArbFreePricer.from_dict(fitted["model"])
stats = fitted["stats"]            # see the field reference for every statistic
rows = mk_arb_free_day("SPX", d, mk_arb_free=config, override_cache_mode="cacheonly")

fitted_flt = fit_sanos_model_day("SPX", d, config, override_cache_mode="cacheonly")            # flt
rows_flt = fit_sanos_day("SPX", d, config, override_cache_mode="cacheonly")
```

`stats` refers to the quotes the model was fitted to; the [field reference](fields.md#fit-statistics) lists every entry. `python -m openqdata.widb.fitstats` collects the statistics of a period and evaluates every model on both sets; see [interpolation quality](fit-quality.md#reproducing-the-results).

### Where the fits are stored

Below the configured `processed` location:

| What | Path |
|---|---|
| Raw and enriched days | `widb/day/raw/<filter label>/<ticker>/<date>`, `widb/day/enrich/<filter label>/<ticker>/<date>` |
| Full book: model and statistics, fitted rows | `widb/day/model/<label>/<ticker>/<date>.h5`, `widb/day/arbfree/<label>/<ticker>/<date>` |
| Reduced set | `arbfree/fit_sanos_model_day/<filters>/<fit configuration>/<ticker>/<date>.h5`, and `fit_sanos_day` likewise |

The label ends in a hash of the full configuration, so each configuration has its own folder. To see which days of a configuration are fitted, read the statistics with `skip_missing=True`:

```python
from datetime import date
from openqdata.biz_calendar import DateRange
from openqdata.widb.arbfree import fit_config
from openqdata.widb.fitstats import fit_statistics

stats = fit_statistics("SPX", DateRange(date(2005, 1, 3), date(2025, 8, 29), exclude_half_days=False),
                       mk_arb_free=fit_config(0.25), skip_missing=True, workers=8)
print(len(stats), "days fitted, latest", stats.index.max())
```

## Step by step in Python

This example runs the stages one at a time for one day. It **computes**: it uses cached data where available, writes what it computes to the cache, and downloads missing observations from WRDS. To only read, pass `override_cache_mode="cacheonly"` to each call.

`enrich_day` and `mk_arb_free_day` identify cached results by ticker, date and configuration, not by the contents of a frame passed in. If you modify `raw` or `enriched`, pass `override_cache_mode="off"` to the consuming calls.

```python
from datetime import date

import numpy as np
from cdxcore.verbose import Context

from openqdata.widb.arbfree import fit_config, mk_arb_free_day
from openqdata.widb.day import ExpiryFilter, RawDayFilter, collect_raw_day, enrich_day
from openqdata.widb.options_filter import OptionsFilter, filter_options_day

ticker, day, quiet = "SPX", date(2025, 1, 3), Context.quiet
raw_filter, expiry_filter, linear = RawDayFilter(), ExpiryFilter(), fit_config(0)   # the benchmark linear fit
selection = OptionsFilter(normalize=False)

raw = collect_raw_day(ticker, day, raw_filter, verbose=quiet)
enriched = enrich_day(ticker, day, raw_data=raw, raw_day_filter=raw_filter, expiry_filter=expiry_filter, verbose=quiet)
full = mk_arb_free_day(ticker, day, enriched_data=enriched, raw_day_filter=raw_filter, expiry_filter=expiry_filter,
                       mk_arb_free=linear, verbose=quiet)
reduced = filter_options_day(ticker, day, source_data=full, raw_day_filter=raw_filter, expiry_filter=expiry_filter,
                             mk_arb_free=linear, options_filter=selection, verbose=quiet)
print({"raw": len(raw), "enriched": len(enriched), "full book": len(full), "reduced set": len(reduced)})


def fit(frame, smoothness):
    groups = [g.sort_values("pure_strike", kind="stable") for _, g in frame.groupby("expiry_id", sort=True)]
    market = dict(expiries=np.array([float(g.tte_y.iloc[0]) for g in groups]),
                  strikes=[g.pure_strike.to_numpy(float) for g in groups],
                  bids=[g.pure_bid_price.to_numpy(float) for g in groups],
                  asks=[g.pure_ask_price.to_numpy(float) for g in groups])
    model = fit_config(smoothness)(**market, verbose=quiet)     # fitted in memory, not cached
    return model, model.compute_market_fit(**market, and_vols=False)


for eta in (0.0, 0.1, 0.25):
    model, result = fit(reduced, eta)             # fit(enriched, eta) fits the full book
    print(eta, {"within_percent": 100 * (1 - result.pcnt_fit), "mean_excess": result.mean_err})
```

`pcnt_fit` is the fraction of quotes **outside** bid/ask, despite its name. A model is saved with `to_dict()` and restored with `ArbFreePricer.from_dict()`; see [the toolkit](../arbfree.md#6-save-and-reload).

## Time series

`build_time_series` packs the daily rows of a period into arrays. `TimeSeriesDefinition` carries the four configurations; `DateRange` sets the calendar and excludes early-close days unless `exclude_half_days=False`.

```python
from openqdata.biz_calendar import DateRange
from openqdata.pool import PoolConfig
from openqdata.widb.timeseries import TimeSeriesDefinition, build_time_series

definition = TimeSeriesDefinition(raw_day_filter=raw_filter, expiry_filter=expiry_filter,
                                  mk_arb_free=linear, options_filter=selection)
series = build_time_series(ticker, DateRange(day, day, exclude_half_days=False),
                           include_fields=None, exclude_fields=None,
                           time_series_def=definition, pool_config=PoolConfig.off(), verbose=quiet)
```

- The series holds the rows selected by `options_filter` from the full-book fit of `mk_arb_free`. With a smooth `mk_arb_free` the smooth surface is fitted to the full book **before** selection; this is not the reduced-set fit of stage 4.
- The array width is the largest day of the period. `series["is_valid"]` marks real rows; it is a padding mask, distinct from `mask_arb_free`.
- `table_of_time_series(series)` prints shape, dtype, size and simple statistics of every field.
- Use at most four workers when the pool downloads from WRDS.
- `TimeSeriesDefinition()` uses the benchmark linear fit, `fit_config(0)`, by default.

Source: [timeseries.py](../../src/openqdata/widb/timeseries.py), [field reference](fields.md).

## Upgrading a copy built before 0.3.4

Release 0.3.4 changed the cleaning without changing a cache version: expiries on the market closures 2018-12-05 and 2025-01-09 are dropped on every day, and 2018-12-04 and 2025-01-08 are no longer excluded. A copy built with an earlier release keeps its old results for the affected days until they are refreshed, and `widb.verify` reports them as different option or expiry counts. Refresh them in this order, since each step reads the previous one from the cache:

```sh
# 1. cleaned days (recomputed from the cached downloads; the two new days are downloaded)
python -m openqdata.widb.day SPX --period 2018-10-30 2018-12-04 --refresh
python -m openqdata.widb.day NDX --period 2018-11-07 2018-12-04 --refresh
python -m openqdata.widb.day SPX RUT NDX --period 2018-12-04 2018-12-04
python -m openqdata.widb.day SPX RUT NDX --period 2025-01-08 2025-01-08
# 2. full-book fits, including the linear fit the reduced set is selected from
python -m openqdata.widb.arbfree SPX --period 2018-10-30 2018-12-04 --population all --smoothness 0 --smoothness 0.1 --smoothness 0.25 --refresh
python -m openqdata.widb.arbfree NDX --period 2018-11-07 2018-12-04 --population all --smoothness 0 --smoothness 0.1 --smoothness 0.25 --refresh
python -m openqdata.widb.arbfree SPX RUT NDX --date 2025-01-08 --population all --smoothness 0 --smoothness 0.1 --smoothness 0.25 --refresh
# 3. reduced-set fits, with a new selection
python -m openqdata.widb.arbfree SPX --period 2018-10-30 2018-12-04 --population flt --smoothness 0 --smoothness 0.1 --smoothness 0.25 --refresh --refresh-selection
python -m openqdata.widb.arbfree NDX --period 2018-11-07 2018-12-04 --population flt --smoothness 0 --smoothness 0.1 --smoothness 0.25 --refresh --refresh-selection
python -m openqdata.widb.arbfree SPX RUT NDX --date 2025-01-08 --population flt --smoothness 0 --smoothness 0.1 --smoothness 0.25 --refresh --refresh-selection
# 4. check
python -m openqdata.widb.verify SPX --period 2018-10-30 2018-12-04 --smoothness 0.1
```

Add the `--timeout-seconds`, `--workers` and `--threads` options of the [batch command](#batch-command) as for a full build. `--refresh` alone refits only the fits and reads their inputs from the cache; for the reduced set, `--refresh-selection` first refits the linear full-book fit from the cached cleaned day, so that the selection follows it. Days in the periods that had no closure-day expiry are recomputed unchanged.

## Version 1.0 and its shortcomings

The method on this page is **version 1.0**. It is the reference: all published results, the [interpolation quality](fit-quality.md) and the `widb.verify` reference counts are produced with it.

**The liquidity rule removes most long-dated expiries.** The [expiry filter](#2-validation-and-enrichment-expiryfilter-and-enrich_day) keeps an expiry only if at least ten of its strikes have a call or put that *traded* on the day, and at least four have both. The implied forward is also estimated from those traded strikes only. Long-dated index options are quoted by market makers every day but rarely trade, so the rule removes them even when their quotes are sound:

| Maturity (2016–2025, one day per month) | up to 1 week | 1 week–1 month | 1–3 months | 3–6 months | 6–12 months | over 1 year |
|---|---:|---:|---:|---:|---:|---:|
| Expiries removed, SPX | 0% | 1% | 9% | 35% | 42% | 62% |
| Expiries removed, RUT | 2% | 18% | 36% | 94% | 99% | 100% |
| Expiries removed, NDX | 6% | 62% | 69% | 94% | 100% | 100% |

As a result the cleaning keeps a median 52% of OptionMetrics' SPX quotes but only 29% for RUT and 27% for NDX, and RUT and NDX surfaces are fitted to quotes of at most a few months. Days on which almost nothing trades lose every expiry and are [not fitted](fit-quality.md#results-for-rut-and-ndx): 102 RUT days in 2005–2006 and 2 NDX days in 2005. Thinly traded indices such as the Nasdaq-100 micro index (XND) or the Russell 2000 mini index (MRUT) are fitted on very few days.

**Large fits are slow.** A SANOS full-book fit of a 2024–2025 SPX day (about 10,000 quotes) takes 10 to 45 minutes with smoothness 0.1. Most of the time is spent in the linear-programming solver.

**Version 1.1 (experimental, not released) addresses the filtering, at a cost in speed.** It counts a strike as live if its options have *open interest* instead of having traded that day, and estimates the forward from the same strikes. Open interest shows that a contract is held, without requiring a trade on the day. Measured so far only on ten test days of SPX, RUT and NDX and on seven thinly traded indices in 2025, this keeps about twice as many RUT and NDX quotes, extends their surfaces from at most 0.6 years to 2.3 to 4.3 years, and fits XND and the Dow Jones index options (DJX) on every day of 2025 and MRUT on all but one; SPX changes little because nearly all its expiries already pass the trade rule. The fits reach the quotes as closely as in version 1.0. The cost is speed: with more and longer expiries, SANOS fits of RUT and NDX take two to four times as long. SPX fits take as long as before, except on days where the added long-dated expiries make the solver's crossover step fail and a slower fallback solver takes over, about four times as long. Version 1.1 will become a release once the solver settings recover that time; until then version 1.0 remains the reference.
