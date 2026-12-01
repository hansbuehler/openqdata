# openqdata

Data connectors and processing pipelines with simple, versioned caching, for academic research in quantitative finance. openqdata is not a trading system and provides no investment advice.

The package has four parts:

1. **Caching and configuration.** Every result is cached under two storage locations, `raw` and `processed`, keyed by its scope and configuration.
2. **Data connectors.** WRDS OptionMetrics IvyDB (WIDB), Massive, Yahoo Finance, FRED and Cboe VIX. Each source has a `Client` class that holds its authentication and basic access methods.
3. **The WIDB benchmark data.** Cleaned daily option data from WRDS OptionMetrics IvyDB, together with an arbitrage-free interpolation of each day's quotes. The interpolation is a linear or SANOS surface that prices any strike and maturity.
4. **The `arbfree` toolkit.** It fits arbitrage-free option surfaces to bid/ask quotes from any source.

Targets Python 3.13 and supports Python 3.12–3.14.

```sh
python -m pip install openqdata          # or: pip install -e '.[test]' from a clone
export OQ_DATA_ROOT=/path/to/your/data   # optional; the default is ~/.local/share/openqdata
```

### Reading one day of the WIDB benchmark data

Stored fits are identified by their full configuration. **Always build it with `fit_config(smoothness)`**: `MkArbFree(smoothness=0.1)` has different settings and finds nothing. Read with `override_cache_mode="cacheonly"`, so that a missing day raises instead of being fitted or downloaded.

```python
from datetime import date
from openqdata.arbfree.arbfree import ArbFreePricer
from openqdata.widb.arbfree import arb_free_model_day, fit_config
from openqdata.widb.sanos import fit_sanos_model_day

fitted = arb_free_model_day("SPX", date(2025, 8, 28), mk_arb_free=fit_config(0.1), override_cache_mode="cacheonly")  # full book
model, stats = ArbFreePricer.from_dict(fitted["model"]), fitted["stats"]
reduced = fit_sanos_model_day("SPX", date(2025, 8, 28), fit_config(0.1), override_cache_mode="cacheonly")              # reduced set
```

Smoothness is `0` (linear), `0.1` or `0.25`. The data are licensed: you need your own WRDS access, and the fits live in your configured data locations, never in Git.

### Clients

```python
from openqdata.widb import WIDBClient
from openqdata.massive import MassiveClient
from openqdata.yahoo import YFClient
from openqdata.fred import FREDClient
from openqdata.vixdata import CboeClient
```

## Documentation

- [Getting started](https://github.com/hansbuehler/openqdata/blob/main/docs/getting-started.md): installation, storage and credentials
- [Caching, test mode and commands](https://github.com/hansbuehler/openqdata/blob/main/docs/caching.md)
- [Data connectors](https://github.com/hansbuehler/openqdata/blob/main/docs/connectors/index.md)
- [WIDB benchmark data](https://github.com/hansbuehler/openqdata/blob/main/docs/widb-benchmark/pipeline.md), [interpolation quality](https://github.com/hansbuehler/openqdata/blob/main/docs/widb-benchmark/fit-quality.md), [forwards and WRDS data issues](https://github.com/hansbuehler/openqdata/blob/main/docs/widb-benchmark/forwards.md) and [field reference](https://github.com/hansbuehler/openqdata/blob/main/docs/widb-benchmark/fields.md)
- [The arbfree toolkit](https://github.com/hansbuehler/openqdata/blob/main/docs/arbfree.md)
- [Extension packages](https://github.com/hansbuehler/openqdata/blob/main/docs/extensions.md)
- [Development and testing](https://github.com/hansbuehler/openqdata/blob/main/docs/development.md), [releasing](https://github.com/hansbuehler/openqdata/blob/main/docs/releasing.md) and the [changelog](https://github.com/hansbuehler/openqdata/blob/main/CHANGELOG.md)

## Licensing and data

The code is licensed under [PolyForm Noncommercial 1.0.0](https://github.com/hansbuehler/openqdata/blob/main/LICENSE), with the attribution in [NOTICE](https://github.com/hansbuehler/openqdata/blob/main/NOTICE). Dependency and provider-data licenses are separate. This software license grants no rights to redistribute licensed observations or derived datasets.

This repository contains no licensed observations or datasets. Offline tests use synthetic inputs. To run the examples you need your own access to each provider.
