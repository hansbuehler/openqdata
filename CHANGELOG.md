# Changelog

## Unreleased

- Documentation: 0.4.0 is the baseline. The README update section, the pipeline page's notes on data built before 0.4.0 and the upgrade recipe for copies built before 0.3.4 are removed; the README and the pipeline page link to the 0.4.0 changes. The README's SPX day count is 5,195.

## 0.4.0

- **Not backward compatible:** the full book is cleaned by open interest. `ExpiryFilter` counts strikes with open interest instead of traded strikes (`liquidity="open_interest"`) and weights the implied forward with a kernel around the money (`forward_weighting="kernel"`). The new setting has new cache keys; data built with earlier releases remain valid under `ExpiryFilter(liquidity="traded", forward_weighting="spread")`. `widb.day` and `widb.arbfree` take `--liquidity` and `--forward-weighting`. `liquidity="quotes"` counts every strike with a call and a put quoted.
- The reduced set keeps the cleaning used for the SANOS paper, `REDUCED_SET_FILTER`: an expiry needs strikes where options traded, and the forward is weighted by parity spread. It is selected from the linear full-book fit with that cleaning. `fit_sanos_day`, `filter_options_day`, `TimeSeriesDefinition` and the batch command's reduced set use it; `fit_statistics` reads each option set with its own cleaning. Reduced-set data are published for SPX only.
- Fixed: the SANOS surface fit converted HiGHS's interior-point solution to a vertex solution; on large days this step ended imprecise, HiGHS reported an unknown status and the fit restarted in Clarabel, taking two to three times as long. The interior-point solution is now used directly, and each quote's model price enters the linear program once. Results change within the solver's tolerance; the cache version is unchanged, and `--refresh` refits stored fits.
- Fixed: an expiry for which no strike at intrinsic value can be placed below or above its quotes, or which the volatility checks leave without quotes, is dropped instead of failing the day.
- Fixed: with `--refresh` and several time limits, the batch command retried a day whose refresh had failed, for example in the selection refit of `--refresh-selection`, in cache mode "on", and could accept the old fits. Retries now refresh as well.
- Fixed: `MassiveClient.adjustment_factors` let a date with only an adjusted or only an unadjusted close through as a null factor; it now raises. Cache version 0.2. Its docstring lists the columns it returns, `date` and `adjfactor`.
- The source distribution includes the documentation images, the package images, the synthetic notebook the tests run and the thin-names script, so its tests pass and its documentation builds; the release workflow checks both from the unpacked archive.
- Documentation: the upgrade recipe for copies built before 0.3.4 also fits RUT on 2018-12-04, uses the trade-rule settings of such copies, and checks every reduced-set level that has a reference; the notebooks page says which notebook the tests run.

## 0.3.6

## 0.3.6

- Fixed: `MassiveClient.get_splits` stored `split_from` and `split_to` as integers, which truncated ratios that are not whole numbers (1 to 1.05 for a stock dividend became 1 to 1). They are now floats; cache version 0.2, so stored splits are fetched again. Ticker calendars use only the split dates and are unaffected.

## 0.3.5

- Batch command: `--refresh-selection` refits the linear full-book fit before refreshing reduced-set fits, so that the selection is made again; `--refresh` alone keeps reading the selection's input from the cache. Upgrade instructions for copies built before 0.3.4 on the pipeline page.
- `widb.verify` reports how many reference days have a fit.
- Fixed: the command line's JSON output dropped a meaningful pandas index, such as the dates of a Yahoo price history.
- Fixed: `solve_sanos_tridiagonal` truncated the solution to integers for integer inputs; it now computes in floating point.
- Fixed: the Massive weighted-mid tape let a trade with a non-finite or non-positive price replace the quote at the same timestamp; cache version 0.3.
- Dependencies: the declared minimums are now ones the tests pass with: NumPy 2.0, SciPy 1.13, pandas 2.2.2, Polars 1.30, PyArrow 16, Matplotlib 3.9, CVXPY 1.9.1 (the first with the solution recovery openqdata uses; it requires NumPy 2), HiGHS 1.11, psycopg2-binary 2.9.9 (first with Python 3.12 wheels), and floors for requests, urllib3 and prettytable. Polars time zones are given by name. A CI job runs the tests with every direct dependency at its minimum.
- Documentation: SANOS explained where it first appears; glossary linked from the start pages; the arbitrage-free surfaces walk-through before the settings; WIDB coverage limits before the build instructions; package, method and cache versions distinguished; day counts per index; `has_earnings` and FRED caching corrected.

## 0.3.4

- WIDB: 2018-12-04 and 2025-01-08 are no longer excluded. Expiries on the market closures 2018-12-05 and 2025-01-09 are dropped on every day instead, so the days before the closures are fitted. SPX, RUT and NDX fits, `widb.verify` references and the interpolation-quality page include both days.
- WIDB: dropping the 2018-12-05 expiries changes 21 SPX days (2018-10-30 to 2018-12-03) and 15 NDX days (2018-11-07 to 2018-11-28). The cache version is unchanged; copies built with an earlier release should refit those days (`python -m openqdata.widb.day` and `python -m openqdata.widb.arbfree` with `--refresh`), which `widb.verify` otherwise reports as different option or expiry counts.

## 0.3.3

- `fitstats --within-only` leaves the mean-excess row out of the fit-scope figure.
- WIDB benchmark data for RUT and NDX, 2005–2025, at smoothness 0, 0.1 and 0.25 for both option sets: results on the interpolation-quality page and `widb.verify` reference counts in the package.
- Fixed: `BAD.DAYS_TICKER['NDX']` was an empty dict, not a set, so `fit_statistics` and `widb.verify` failed for NDX.
- Fixed: a per-expiry hard fit that ends marginally outside bid/ask (beyond the solver's tolerance, on quotes with a tiny spread) raised an internal error and lost the day's fit. The quotes it misses are now masked, as for any other quote outside bid/ask. Fits that succeeded before are unchanged. Found on NDX 2025-08-18.

## 0.3.2

- `widb.verify` takes `--date` and `--period` to check part of a copy, such as the one-day trial.
- Massive access example and `viz_trades_quotes` notebook: use an SPY option that traded on the example day; the previous one has no day summary, so the example raised.
- SANOS paper script: the hint for the 1249-day expiry no longer asks for `--live`.

## 0.3.1

- Fixed: `--refresh` of the batch command fitted each model twice, recomputed the cleaned day, and for the reduced set also refitted the linear full-book fit it is selected from. It now refits each model once and reads its inputs from the cache. `fit_sanos_day` accepts a precomputed `selected`.
- Fixed: `fit_statistics` reported days as missing when the model was stored but the quotes of one option set were not (in particular the reduced set without the linear full-book fit). Such days are kept, with NaN for that set and a warning.
- Fixed: the command adapter did not convert ISO strings for optional date parameters (`date | None`), and wrote data frames to JSON as display strings. Data frames are now written as JSON records.
- Documentation: a one-day trial before the full WIDB build; output conventions of the Yahoo and FRED clients (adjusted prices; percent versus decimal rates).
- `matplotlib` is a regular dependency; the `plot` extra is removed.
- `python -m openqdata.widb.verify` checks a local copy of the WIDB benchmark fits against published reference counts (days fitted; per day options, expiries and quotes outside bid/ask), shipped with the package for SPX, both option sets and the three smoothness levels.
- Documentation reorganized by data source: generic pages at the top of `docs/` (getting started with the list of providers, caching, clients, arbitrage-free surfaces), one directory per source (`widb/`, `massive/`, `yahoo/`, `fred/`, `cboe/`). The WIDB page starts with downloading, building and checking the benchmark data and shows how to read and plot it. The arbitrage-free surfaces page has a guided walk with figures, executed by the tests, and notes on implementation and speed.
- SANOS paper scripts: results of a current run, including the 1249-DTE expiry rebuilt from the cached raw day.
- README: links to the data providers, how credentials are set, and the steps to build and check the SANOS 2005–2025 data set. Reading a day's fits moved to the WIDB connector page.

## 0.3.0

- The WIDB pipeline's defaults (`mk_arb_free_day`, `arb_free_model_day`, `filter_options_day`, `TimeSeriesDefinition`, fit statistics) are the benchmark linear fit `fit_config(0)`, so a default call reads the stored data instead of computing a second data set. The reduced set is always selected from that fit.
- `fitstats` takes `--population`.
- Fit quality: final SPX results for the full book and the reduced set at all three smoothness levels, with run times.
- Documentation: a "read one day" example in the README and getting started, expanded `AGENTS.md` (with `CLAUDE.md` pointing to it), cache-version behaviour, storage layout, fit statistics reference, batch-command defaults; examples read with `cacheonly`.
- Fit objective corrected: the slack of a quote now measures the distance outside bid/ask. It measured the distance from the mid, which also made the per-expiry bid/ask fit infeasible. The mid term is the sum over quotes of the distance from the mid; it was the largest distance per expiry. All fits change; fitter data version 0.58. Every reported statistic counts a price as outside when it is outside the actual bid/ask, with no tolerance.
- Each stored day fit records how many surface fits it took (`num_surface_fits`) and the share within bid/ask after the first and in the kept fit (`within_first_fit`, `within_kept_fit`); the fit-statistics table counts the reweighted days and the time-series figures mark them in a second colour.
- `MkArbFree` has reweighting parameters, `reweight_max_iter` and `reweight_min_within`: the surface fit can be repeated with reweighted quotes to raise the share within bid/ask. Off by default.
- `openqdata.widb.arbfree.fit_config(smoothness)` gives the fit configuration of the benchmark data: mid fit for linear, bid/ask fit with reweighting for 0.1, mid fit with reweighting for 0.25. The batch command and the fit statistics use it.
- Batch command `openqdata.widb.arbfree`: several option sets, smoothness levels and time limits per call, retries of failed days with longer limits, thread limit per worker, and a timing report.
- WIDB fits: HiGHS runs first and Clarabel second. A day fit fails, and is not stored, if no point satisfies the constraints or fewer than 25% of quotes are within bid/ask.
- Fit statistics (`openqdata.widb.fitstats`) evaluate every model on the full book and on the reduced set and report the two separately.
- Documentation: rewritten pipeline and interpolation-quality pages with SPX results for 2005–2025; new page on forwards, discount factors and WRDS data issues; `call_bid` / `call_ask` are the recommended market quotes.
- Removed: the experimental JAX backend (`openqdata.jax`, `openqdata.arbfree.sanos_jax`, `openqdata.utils.backbone`, the `backbone` argument of `NormalizedStrikes`) and the `jax` extra. Nothing used it.
- Dependencies: dropped `h5py` and `sortedcontainers` (not imported; `cdxcore` requires them) and the upper bounds on SQLAlchemy and psycopg2 (the WRDS SDK sets its own).
- Fixed: `ArbFreePricer.price` truncated prices to integers when given integer strikes.
- `MkArbFree` checks all quotes before fitting: equal shapes, finite strikes, bids and asks, ask above bid. Infinite quotes were passed to the solver, and NaN quotes failed with a misleading message. Valid inputs fit as before; no version change.
- Fixed: option cash volume (`approx_cash_vol_prev_k`, `approx_cash_vol_today_k`, and the `min_opt_vol_k` filter of `filter_contracts`) omitted the contract multiplier and was 100 times too small. It is now contracts × `shares_per_contract` × mean of open and close; cache version 0.27.
- Fixed: the Massive weighted-mid spot tape (`build_unadjusted_spot_wmid`) used crossed, locked, zero-price and non-finite quotes. It now applies the same quote validity rule as `filter_valid_quotes` (`valid_quote_mask`); cache version 0.2.
- Documentation: getting started opens with what the package provides and a first example without data (executed by the tests); new glossary and notebook index with each notebook's prerequisites; FRED example and zero-rate handling corrected; Sphinx math enabled; CI builds the documentation strictly.
- Removed: the `--no-arb-mode` batch option, `ArbFreePricer.atm_volatilities`, `SanosLPSolver.simplex_strategy`, `openqdata.utils.testing`, and unused quantile fields of the market-fit result.

## 0.2.0

First public release of openqdata.

- Storage and caching: two configured locations, `raw` and `processed`; versioned caches keyed by scope and configuration; an offline test mode.
- Connectors, each with a `Client` class: WRDS OptionMetrics IvyDB (`WIDBClient`), Massive (`MassiveClient`), Yahoo Finance (`YFClient`), FRED (`FREDClient`) and Cboe VIX (`CboeClient`).
- WIDB benchmark data: cleaned daily option quotes with an arbitrage-free SANOS interpolation (`openqdata.widb.sanos.fit_sanos_day`).
- The `arbfree` toolkit for linear (DLV) and SANOS arbitrage-free option surfaces.
- Array-based fit diagnostics support masked quotes with or without implied-volatility output.
- Namespaces for extension packages: `openqdata.models` and `openqdata.benchmark`.
