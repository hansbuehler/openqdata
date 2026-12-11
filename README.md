# openqdata

Data connectors and processing pipelines with simple, versioned caching, for academic research in quantitative finance. openqdata is not a trading system and provides no investment advice.

The package has four parts:

1. **Caching and configuration.** Every result is cached under two storage locations, `raw` and `processed`, keyed by its scope and configuration. Data are downloaded or computed when first needed and read from the cache afterwards.
2. **Data connectors** for [WRDS](https://wrds-www.wharton.upenn.edu/) [OptionMetrics IvyDB US](https://optionmetrics.com/) (WIDB), [Massive](https://massive.com/), [Yahoo Finance](https://finance.yahoo.com/), [FRED](https://fred.stlouisfed.org/) and [Cboe VIX](https://www.cboe.com/tradable_products/vix/). You need your own access to each provider. Access credentials are set in environment variables (`WRDS_USERNAME` with a WRDS `.pgpass` file, `MASSIVE_TOKEN`, `FRED_API_KEY`); Yahoo Finance and Cboe need none. See [data providers](https://github.com/hansbuehler/openqdata/blob/main/docs/getting-started.md#data-providers).
3. **The WIDB benchmark data.** Cleaned daily SPX, RUT and NDX option quotes from OptionMetrics, 2005–2025, with an arbitrage-free interpolation of each day's quotes: a linear surface or a [SANOS](https://arxiv.org/abs/2601.11209) surface (smooth, arbitrage-free, non-parametric option surface), which prices any strike and maturity. See [the benchmark data](https://github.com/hansbuehler/openqdata/blob/main/docs/widb/pipeline.md) and [how well the surfaces fit](https://github.com/hansbuehler/openqdata/blob/main/docs/widb/fit-quality.md).
4. **The `arbfree` toolkit.** It fits arbitrage-free option surfaces, linear or SANOS, to bid/ask quotes from any source. See [MkArbFree and SANOS](https://github.com/hansbuehler/openqdata/blob/main/docs/arbfree.md), with a guided walk that runs offline.

Supports Python 3.12–3.14.

```sh
python -m pip install openqdata
```

[Getting started](https://github.com/hansbuehler/openqdata/blob/main/docs/getting-started.md) lists the providers and sets up data locations; the [arbfree guided walk](https://github.com/hansbuehler/openqdata/blob/main/docs/arbfree.md#guided-walk-fit-and-visualize) runs without any data.

## Update in 0.4.0: full books cleaned by open interest (not backward compatible)

1. **Full book: open interest instead of trades (new default).** An expiry of the full book is kept if at least ten of its strikes have a call or put with open interest, and at least four have both; earlier releases required a trade on the day. The implied forward weights strikes by their parity spread and by a Gaussian kernel around the money. More expiries and strikes are kept. The new setting has its own cache keys, so the next build creates a new data set; data built with earlier releases remain valid and are read with `ExpiryFilter(liquidity="traded", forward_weighting="spread")`, or `--liquidity traded --forward-weighting spread` for `widb.day` and `widb.arbfree`.
2. **Reduced set: unchanged, the setting of the [SANOS paper](https://arxiv.org/abs/2601.11209).** At most 1,000 options per day, from expiries with traded strikes (`REDUCED_SET_FILTER`). It is published for SPX only and shows how much faster a fit to fewer options is. RUT and NDX are published for the full book only.
3. **Faster SANOS fits (bug fix).** The interior-point solution of the SANOS surface fit is used directly; the conversion to a vertex solution that followed often failed on large days and restarted the fit with a slower solver. Each quote's model price also enters the problem once instead of once per constraint. This applies to every fit and cannot be switched off. Results change within the solver's tolerance; stored fits stay valid, and `--refresh` refits them with the new solver.

See the [changelog](https://github.com/hansbuehler/openqdata/blob/main/CHANGELOG.md).

## Building the SANOS benchmark data set, 2005–2025

This builds the SANOS fits with smoothness 0.1 to the full SPX option book for every business day from 2005-01-03 to 2025-08-29 (5,193 days) in your own data location, and checks it against the published reference. The data come from OptionMetrics through your WRDS account; they are licensed and never leave your machine.

**1. Configure access and storage.**

- [WRDS access](https://github.com/hansbuehler/openqdata/blob/main/docs/widb/client.md#access) to OptionMetrics IvyDB US, with a `.pgpass` file, and `WRDS_USERNAME` set to your account name.
- A data location with about 15 GB free: set `OQ_DATA_ROOT`, or `root` in a [config file](https://github.com/hansbuehler/openqdata/blob/main/docs/getting-started.md#storage-locations).

```sh
export WRDS_USERNAME=your_wrds_account
export OQ_DATA_ROOT=/path/to/your/data
```

**Try one day first** (a few minutes): `python -m openqdata.widb.day SPX --period 2025-08-28 2025-08-28 --workers 1`, then `python -m openqdata.widb.arbfree SPX --date 2025-08-28 --population flt --smoothness 0.1 --workers 1`. [Reading it back](https://github.com/hansbuehler/openqdata/blob/main/docs/widb/index.md#download-and-build).

**2. Download and clean the days.** WRDS allows at most four connections, hence four workers. If the command stops, run it again; it continues with the missing days:

```sh
python -m openqdata.widb.day SPX --period 2005-01-03 2025-08-29 --workers 4
```

**3. Fit.** About 30 hours with 12 workers of 2 threads each (24 cores; keep workers × threads within yours). An interrupted run resumes where it stopped:

```sh
python -m openqdata.widb.arbfree SPX --period 2005-01-03 2025-08-29 --population all --smoothness 0.1 \
    --timeout-seconds 1800 --timeout-seconds 3600 --timeout-seconds 7200 --workers 12 --threads 2
```

The reduced set of at most 1,000 options per day (`--population flt`) fits in about 15 minutes, after the linear full-book fit it is selected from (about one hour, computed first if missing). Smoothness `0` gives the linear surface and `0.25` a smoother one. The [batch command](https://github.com/hansbuehler/openqdata/blob/main/docs/widb/pipeline.md#batch-command) documents every option.

**4. Check your copy.** This compares the days found and, per day, the numbers of options and expiries fitted and the share of quotes within bid/ask with the published reference:

```sh
python -m openqdata.widb.verify SPX --population all --smoothness 0.1
```

Option and expiry counts must match exactly. The share within bid/ask may differ slightly, since the solver's optimum depends on solver versions and thread counts; the default tolerance is one percentage point per day. [What to do if it fails](https://github.com/hansbuehler/openqdata/blob/main/docs/widb/index.md#download-and-build).

**5. Use it.** [Using the data](https://github.com/hansbuehler/openqdata/blob/main/docs/widb/index.md#using-the-data) shows how to load a day, plot fitted smiles against bid/ask, and evaluate the implied-volatility surface.

## Documentation

- [Getting started](https://github.com/hansbuehler/openqdata/blob/main/docs/getting-started.md): data providers, installation, data locations
- [Caching](https://github.com/hansbuehler/openqdata/blob/main/docs/caching.md) and [clients](https://github.com/hansbuehler/openqdata/blob/main/docs/connectors.md)
- [Arbitrage-free surfaces: MkArbFree and SANOS](https://github.com/hansbuehler/openqdata/blob/main/docs/arbfree.md)
- [WIDB: SANOS benchmark data](https://github.com/hansbuehler/openqdata/blob/main/docs/widb/index.md): [pipeline](https://github.com/hansbuehler/openqdata/blob/main/docs/widb/pipeline.md), [interpolation quality](https://github.com/hansbuehler/openqdata/blob/main/docs/widb/fit-quality.md), [forwards and WRDS data issues](https://github.com/hansbuehler/openqdata/blob/main/docs/widb/forwards.md), [field reference](https://github.com/hansbuehler/openqdata/blob/main/docs/widb/fields.md), [glossary](https://github.com/hansbuehler/openqdata/blob/main/docs/widb/glossary.md)
- Other data sources: [Massive](https://github.com/hansbuehler/openqdata/blob/main/docs/massive/index.md), [Yahoo Finance](https://github.com/hansbuehler/openqdata/blob/main/docs/yahoo/index.md), [FRED](https://github.com/hansbuehler/openqdata/blob/main/docs/fred/index.md), [Cboe VIX](https://github.com/hansbuehler/openqdata/blob/main/docs/cboe/index.md)
- [Notebooks](https://github.com/hansbuehler/openqdata/blob/main/docs/notebooks.md) and [extension packages](https://github.com/hansbuehler/openqdata/blob/main/docs/extensions.md)
- [Development and testing](https://github.com/hansbuehler/openqdata/blob/main/docs/development.md), [releasing](https://github.com/hansbuehler/openqdata/blob/main/docs/releasing.md) and the [changelog](https://github.com/hansbuehler/openqdata/blob/main/CHANGELOG.md)

## Licensing and data

The code is licensed under [PolyForm Noncommercial 1.0.0](https://github.com/hansbuehler/openqdata/blob/main/LICENSE), with the attribution in [NOTICE](https://github.com/hansbuehler/openqdata/blob/main/NOTICE). Dependency and provider-data licenses are separate. This software license grants no rights to redistribute licensed observations or derived datasets.

This repository contains no licensed observations or datasets; the reference used by the check holds daily counts only. Offline tests use synthetic inputs. To run the examples you need your own access to each provider.
