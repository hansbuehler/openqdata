# Clients

Each data source is a subpackage with a `Client` class. They all follow the same pattern:

| Element | Convention |
|---|---|
| Authentication | Read lazily from the provider's own environment variable by a static helper (`credentials()`, `get_token()`, `api_key()`). It is called only when the client first needs network access. |
| Live-access guard | Every network entry point calls `env.require_live(...)`. It refuses to run in [test mode](caching.md#test-mode). |
| Storage | `Client.locations` gives the source's `raw` and `processed` subdirectories below the configured roots. |
| Caching | Fetch and processing methods are cached and versioned by scope and configuration. See [caching](caching.md). |
| Commands | Public client methods run from the command line as `python -m openqdata.<package> <Client.method> --params '{...}'`, for example `python -m openqdata.vixdata CboeClient.load_vix --params '{"start": "2025-01-02", "end": "2025-01-31"}'`. Packages: `widb`, `massive`, `yahoo`, `fred`, `vixdata`; `--help` lists the methods. Credential helpers are never exposed. |

| Source | Client | Data | Credentials |
|---|---|---|---|
| [WIDB](widb/client.md) | `openqdata.widb.WIDBClient` | WRDS OptionMetrics IvyDB: option quotes, spot, forwards, zero curves | `WRDS_USERNAME`, `.pgpass` |
| [Massive](massive/index.md) | `openqdata.massive.MassiveClient` | Stock and option trades, quotes, bars, contracts, corporate actions | `MASSIVE_TOKEN` |
| [Yahoo Finance](yahoo/index.md) | `openqdata.yahoo.YFClient` | Price history, dividends, earnings dates | none |
| [FRED](fred/index.md) | `openqdata.fred.FREDClient` | SOFR, EFFR and short Treasury rates | `FRED_API_KEY` |
| [Cboe VIX](cboe/index.md) | `openqdata.vixdata.CboeClient` | Official daily VIX history; discrete VIX formula | none |

Some modules derive data from these connectors:

- **Ticker calendars.** `openqdata.tickers.ticker_calendar.build_ticker_calendar` combines Massive and Yahoo data into standard expiries, dividend and split flags, and earnings dates. (`openqdata.massive.tickers` is different: Massive tick data per underlying.)
- **Business-day calendar.** `openqdata.biz_calendar` provides NYSE business days, half days and two normalized-moneyness scales, both with log-strike scale `log(1.1)`: `NMS`, regularized over about one hour (1/8 of a business day), and `NMS5`, regularized over five business days. The Massive contract filter uses `NMS`; the WIDB pipeline's `nms` and `nms_atm` fields use `NMS5`.
