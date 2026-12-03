# WIDB: WRDS OptionMetrics IvyDB

`openqdata.widb` gives cached access to OptionMetrics IvyDB US through WRDS. The OptionMetrics observations, and every cache derived from them, are **licensed data**. Keep them outside Git.

```python
from openqdata.widb import WIDBClient
client = WIDBClient()
```

## Access

1. [Configure the storage locations](../getting-started.md#storage-locations).
2. [Create a WRDS account](https://wrds-www.wharton.upenn.edu/pages/support/getting-started/) and [enable MFA](https://wrds-www.wharton.upenn.edu/pages/about/log-in-to-wrds-using-two-factor-authentication/).
3. Create the libpq `.pgpass` file, following the [WRDS Python instructions](https://wrds-www.wharton.upenn.edu/pages/support/programming-wrds/programming-python/python-from-your-computer/). On Python 3.12 and 3.13, running `import wrds; wrds.Connection()` once guides you through it:

   ![Creating the pgpass file](../../src/openqdata/widb/images/widb-login.png)

4. Set `WRDS_USERNAME` to your account name. Setting `WRDS_OFF=1` disables live access.
5. Check the connection by loading one day:

```python
from datetime import date
from openqdata.widb import WIDBClient

client = WIDBClient()
secid = client.lookup_secid("SPX")
d = date(2024, 12, 24)
zero_curve = client.zero_curve(d)
spot = client.spot_price(secid, d)
forwards = client.forwards(secid, d)
options = client.options(secid, d)
print(f"SPX ({secid}) spot {spot}: {len(options)} option quotes, "
      f"{len(forwards)} forwards, {len(zero_curve)} zero-curve points")
```

WRDS allows a limited number of concurrent connections per account. **Use at most four download processes.**

### Python 3.14

The vendor `wrds` SDK pins a pandas release that does not work on Python 3.14. On 3.14, `WIDBClient` instead uses a small SQLAlchemy/PostgreSQL transport (`connection.py`) with the same `raw_sql`, `list_libraries` and `list_tables` methods.

- Authentication uses `.pgpass` or `PGPASSFILE`.
- Connections use TLS and the standard WRDS endpoint. `PGHOST`, `PGPORT` and `PGDATABASE` can override the endpoint.
- The SDK's interactive password wizard isn't available, so create `.pgpass` beforehand.

## Client

| Method | Returns |
|---|---|
| `credentials()`, `connect()` | WRDS credentials from the environment, and a lazily opened, shared connection. The connection resolves the account's OptionMetrics library and table names. |
| `ticker_to_secid_map()`, `lookup_secid()`, `lookup_ticker()` | Mappings between tickers such as `SPX` and OptionMetrics security IDs. |
| `options(secid, date)` | Raw option quotes for one security and date. |
| `spot_price(secid, date)` | Underlying close. |
| `forwards(secid, date)` | OptionMetrics forward prices. |
| `zero_curve(date)` | USD zero-coupon curve. Use `interpolate_zero_curve(curve, days)` for discount factors at given expiries. |

Every fetch is cached in the `widb` raw location, so later stages run from local copies. See the [IvyDB reference manual](https://wrds-www.wharton.upenn.edu/documents/1995/IvyDB_US_v6.0_Reference_Manual.pdf) for table definitions.

## Processing

The daily pipeline is built on this client:

- `collect_raw_day` cleans one day of quotes.
- `enrich_day` adds implied forwards, normalized prices and Greeks.
- `mk_arb_free_day` fits an arbitrage-free surface to the full book: linear, or SANOS with `smoothness > 0`.
- `filter_options_day` selects the reduced set of at most 1,000 options, and `fit_sanos_day` fits it.
- `build_time_series` packs many days into arrays.

The [WIDB benchmark data](../widb-benchmark/pipeline.md) page documents each stage, its defaults and Python examples. The result is cleaned quotes with an arbitrage-free interpolation.

Batch commands download and process a date range:

```sh
python -m openqdata.widb.day SPX --period 2025-06-01 2025-09-01 --workers 4
python -m openqdata.widb.arbfree SPX --period 2025-06-01 2025-09-01 --workers 4
```

Both include NYSE early-close days unless `--exclude-halfdays` is given, and both resume from the cache after an interruption. `widb.arbfree` also takes `--population all|flt`, `--smoothness` and `--timeout-seconds`; it reports every failed day at the end and then exits with status 1. See [the batch command](../widb-benchmark/pipeline.md#batch-command).

![Arbitrage-free processing](../../src/openqdata/widb/images/mkarbfree-process.png)

## Reading the benchmark fits

Once the fits are built (see the [README](https://github.com/hansbuehler/openqdata#building-the-sanos-benchmark-data-set-20052025) or [the batch command](../widb-benchmark/pipeline.md#batch-command)), load a day's surface through the same cached functions. Stored fits are identified by their full configuration, so **always build it with `fit_config(smoothness)`**: `MkArbFree(smoothness=0.1)` has different settings and starts a second data set. `override_cache_mode="cacheonly"` makes a missing day raise instead of being downloaded and fitted.

```python
from datetime import date

import numpy as np
from openqdata.arbfree.arbfree import ArbFreePricer
from openqdata.widb.arbfree import arb_free_model_day, fit_config
from openqdata.widb.sanos import fit_sanos_model_day

d = date(2025, 8, 28)
fitted = arb_free_model_day("SPX", d, mk_arb_free=fit_config(0.1), override_cache_mode="cacheonly")    # full book
model, stats = ArbFreePricer.from_dict(fitted["model"]), fitted["stats"]
reduced = fit_sanos_model_day("SPX", d, fit_config(0.1), override_cache_mode="cacheonly")             # reduced set

# normalized call prices and implied vols at 0.25 years for strikes 90%, 100% and 110% of the forward
prices, vols = model.price(np.array([[0.25]]), strikes=np.array([[0.9, 1.0, 1.1]]), mode="surface", and_vols=True)
```

Smoothness is `0` (linear), `0.1` or `0.25`. The [field reference](../widb-benchmark/fields.md#fit-statistics) lists the statistics in `stats`, and the [step-by-step example](../widb-benchmark/pipeline.md#step-by-step-in-python) shows the quotes and fitted rows. `python -m openqdata.widb.verify SPX --population all --smoothness 0.1` checks a local copy against the published reference counts.
