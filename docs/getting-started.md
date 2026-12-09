# Getting started

openqdata gives you code, not data. It downloads market data from providers you have access to, caches it in your own data locations, and processes it. **Installing it includes no market data**, and data from every provider are licensed to you, not to the package. Terms are explained in the [glossary](widb/glossary.md).

## Data providers

| Provider | Data | Access | Credentials | openqdata |
|---|---|---|---|---|
| [WRDS](https://wrds-www.wharton.upenn.edu/) [OptionMetrics IvyDB US](https://optionmetrics.com/) | US option quotes, forwards, zero curves; the source of the SANOS benchmark data | Institutional subscription | `WRDS_USERNAME` and a `.pgpass` file | [WIDB](widb/index.md) |
| [Massive](https://massive.com/) | Stock and option trades, quotes, bars, contracts, corporate actions | Account | `MASSIVE_TOKEN` | [Massive](massive/index.md) |
| [Yahoo Finance](https://finance.yahoo.com/) | Price history, dividends, splits, earnings dates | Free | none | [Yahoo Finance](yahoo/index.md) |
| [FRED](https://fred.stlouisfed.org/) | SOFR, EFFR and short Treasury rates | Free API key | `FRED_API_KEY` | [FRED](fred/index.md) |
| [Cboe](https://www.cboe.com/tradable_products/vix/) | Official daily VIX history | Free | none | [Cboe VIX](cboe/index.md) |

Credentials are read from environment variables under the providers' own names, only when a client first needs network access. Never commit them. Each provider page has its setup steps; [clients](connectors.md) describes what all clients have in common.

openqdata also contains a numerical toolkit that needs no provider: [arbitrage-free surfaces with MkArbFree and SANOS](arbfree.md), with a guided walk you can run offline.

## Installation

```sh
python -m pip install openqdata
```

Python 3.12–3.14. To develop from a clone:

```sh
git clone https://github.com/hansbuehler/openqdata.git
cd openqdata
python -m pip install -e '.[test]'
```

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

## Next

- [Caching](caching.md): how results are stored, reused and recomputed when the code changes.
- A provider page from the table above. Most users start with the [WIDB benchmark data](widb/index.md): download, build and use the SANOS fits of SPX options, 2005–2025.
- [Arbitrage-free surfaces](arbfree.md) to fit your own quotes.
- [Notebooks](notebooks.md) with examples by topic.
