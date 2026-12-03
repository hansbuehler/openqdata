# Getting started

openqdata gives you code, not data. It downloads and caches market data from providers you have access to (WRDS, Massive, Yahoo Finance, FRED, Cboe), cleans WRDS option books, and fits arbitrage-free option surfaces. **Installing it includes no market data.** The first example below needs none; everything after it needs your own provider access or data you have already built.

Terms such as forward, normalized strike, smoothness or half-spread are explained in the [glossary](glossary.md).

## Installation

```sh
python -m pip install openqdata            # release
```

To develop from a clone:

```sh
git clone https://github.com/hansbuehler/openqdata.git
cd openqdata
python -m pip install -e '.[test]'
```

## A first example, without any data

This fits an arbitrage-free surface to synthetic quotes from a Black–Scholes market with a skew. It runs offline in a few seconds.

```python
import numpy as np
from scipy.stats import norm
from cdxcore.verbose import Context
from openqdata.arbfree.arbfree import MkArbFree

def bs_call(k, vol, t):                     # undiscounted call on a unit forward, at normalized strike k
    sd = vol * np.sqrt(t)
    d1 = -np.log(k) / sd + 0.5 * sd
    return norm.cdf(d1) - k * norm.cdf(d1 - sd)

expiries = np.array([0.1, 0.25, 0.5, 1.0])                 # in years
strikes, bids, asks = [], [], []
for t in expiries:
    k = np.linspace(0.8, 1.2, 21)
    mid = bs_call(k, 0.2 - 0.1 * np.log(k), t)
    half = np.maximum(0.02 * mid, 2e-4)                    # half bid/ask spread
    strikes.append(k); bids.append(mid - half); asks.append(mid + half)

model = MkArbFree(smoothness=0.1)(expiries=expiries, strikes=strikes, bids=bids, asks=asks, verbose=Context.quiet)
fit = model.compute_market_fit(expiries=expiries, strikes=strikes, bids=bids, asks=asks, and_vols=False)
print(f"{100 * (1 - fit.pcnt_fit):.1f}% of quotes within bid/ask")       # 100.0% of quotes within bid/ask

prices, vols = model.price(np.array([[0.3]]), strikes=np.array([[0.9, 1.0, 1.1]]), mode="surface", and_vols=True)
print(vols.round(3))                                                      # implied vols at 0.3 years
```

The [arbfree toolkit](arbfree.md) explains the fitter. To continue with real data: install provider credentials (below), pick a [data connector](connectors/index.md), read about [caching](caching.md), then the [WIDB benchmark data](widb-benchmark/pipeline.md). The [notebooks](notebooks.md) are examples by topic, each listing what it needs.

## Storage locations

openqdata stores data in two locations. They are read once, when `openqdata` is first imported, so set them before the import:

- **`raw`** holds provider observations exactly as downloaded.
- **`processed`** holds derived, reusable data products.

There are no separate locations for training, experiments or temporary files. Massive's optional session cache lives inside `processed`.

Environment variables take precedence over a TOML file. `OQ_DATA_CONFIG` names a config file that must exist. Without it, the first file found is used: `./openqdata.toml`, `$XDG_CONFIG_HOME/openqdata/config.toml` (where `XDG_CONFIG_HOME` defaults to `~/.config`), then `~/.openqdata.toml`. Relative paths in a TOML file resolve against that file's directory. A clone has an example in `openqdata.example.toml`.

```toml
[data]
root = "/data/openqdata"
# Optional individual overrides:
# raw = "/data/openqdata/raw"
# processed = "/data/openqdata/processed"
cache_mode = "on"
```

| Variable | Meaning |
|---|---|
| `OQ_DATA_ROOT` | Root of both locations. Defaults to `~/.local/share/openqdata`. |
| `OQ_DATA_RAW`, `OQ_DATA_PROCESSED` | Override the individual locations. |
| `OQ_DATA_CACHE_MODE` | Default cache mode; see [caching](caching.md). |
| `OQ_DATA_TEST_MODE`, `OQ_DATA_TEST_ROOT` | Offline fixture mode; see [caching](caching.md#test-mode). |

```python
from openqdata import env
print(env.locations.raw.path, env.locations.processed.path)
```

Settings are read once, when `openqdata` is first imported. Restart the interpreter after changing them.

## Provider credentials

Credentials keep their providers' own names. Never commit them.

| Source | Client | Credentials | Provider setup |
|---|---|---|---|
| WIDB (WRDS OptionMetrics IvyDB) | `WIDBClient` | `WRDS_USERNAME` and a libpq `.pgpass` file (or `PGPASSFILE`) | [WIDB](connectors/widb.md#access) |
| Massive | `MassiveClient` | `MASSIVE_TOKEN` | [Massive](connectors/massive.md#access) |
| Yahoo Finance | `YFClient` | none | |
| FRED | `FREDClient` | `FRED_API_KEY` | [FRED API keys](https://fred.stlouisfed.org/docs/api/api_key.html) |
| Cboe VIX | `CboeClient` | none | |

## Reading existing data

*Needs the WIDB fits already built in your data locations; see [the batch command](widb-benchmark/pipeline.md#batch-command).*

To analyse data that are already fitted, set `cache_mode = "cacheonly"` in the TOML file or `OQ_DATA_CACHE_MODE=cacheonly`. Every read then either finds its entry or raises; nothing is downloaded or recomputed by accident.

The WIDB fits are read with the configuration from `fit_config(smoothness)`:

```python
from datetime import date
from openqdata.arbfree.arbfree import ArbFreePricer
from openqdata.widb.arbfree import arb_free_model_day, fit_config

fitted = arb_free_model_day("SPX", date(2025, 8, 28), mk_arb_free=fit_config(0.1), override_cache_mode="cacheonly")
model = ArbFreePricer.from_dict(fitted["model"])
```

Next: [caching](caching.md), the [WIDB benchmark data](widb-benchmark/pipeline.md), then the [field reference](widb-benchmark/fields.md).
