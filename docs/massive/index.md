# Massive

`openqdata.massive` wraps the [Massive](https://massive.com) REST API for stock and option trades, quotes, bars, contracts and corporate actions. Which data you can download depends on your Massive plan. Option tickers carry the `O:` prefix, for example `O:SPY240624C00462000`.

```python
from datetime import date
from openqdata.massive import MassiveClient

client = MassiveClient()
summary = client.fetch_day_summary("AAPL", date(2024, 6, 17), adjusted=True)     # open, close, volume of one day
```

## Access

1. [Configure the storage locations](../getting-started.md#storage-locations).
2. Create an account. The [Massive quickstart](https://massive.com/docs/rest/quickstart) explains API tokens.
3. Set `MASSIVE_TOKEN` to your token.
4. Check access by downloading one day for an underlying and one of its options:

```python
from datetime import date
from openqdata.massive import MassiveClient

client = MassiveClient()
d = date(2024, 6, 17)
for ticker in ("SPY", "O:SPY240624C00462000"):
    summary = client.fetch_day_summary(ticker, d, adjusted=True)
    trades = client.fetch_trades(ticker, d)
    quotes = client.fetch_quotes(ticker, d)
    print(ticker, summary, f"{trades.height} trades, {quotes.height} quotes")

has_quotes, has_trades = client.has_any_quotes_or_trades("O:SPY240624C00524000", d)
```

`MassiveClient("work")` adds an optional in-session cache below `processed`. It is meant to speed up an interactive session, not to store data long term.

## Client and endpoints

`MassiveClient` handles paging, retries on transient HTTP errors and caching. It returns raw observations; the only transformation is that trade-condition IDs are packed into a `trade_code` per row.

| Endpoint | Entry points |
|---|---|
| `/v3/trades/{ticker}` | `fetch_trades`, trade-availability helpers |
| `/v3/quotes/{ticker}` | `fetch_quotes`, quote-availability helpers |
| `/v2/aggs/ticker/{ticker}/range/1/{timespan}/{start}/{end}` | `fetch_bars`, `adjustment_factors` |
| `/v1/open-close/{ticker}/{date}` | `fetch_day_summary`, `consistent_prev_close` |
| `/v3/reference/options/contracts` | Contract lists, expiry discovery |
| `/v3/reference/options/contracts/{ticker}` | `option_contract_overview` |
| `/v3/reference/tickers/{ticker}` | `ticker_reference_data` |
| `/stocks/v1/dividends`, `/stocks/v1/splits` | `get_dividends`, `get_splits` |
| `/vX/reference/tickers/{ticker}/events` | `has_ticker_changes`, through the Massive SDK |

The table covers the endpoints this package uses, not Massive's full product. Expired contracts are requested with `as_of`. Option quotes and trades start on 2022-03-07 (`MassiveClient.START_DATE`).

## Trade and quote schema

`fetch_trades` and `fetch_quotes` return one Polars row per SIP record for a ticker and day, sorted by `(ts_ns, sequence_number)`. An empty day returns an empty frame with the same schema. The schemas are `MassiveClient.SCHEMA_TRADES` and `MassiveClient.SCHEMA_QUOTES`.

**Trades** (`fetch_trades`, endpoint `/v3/trades/{ticker}`):

| Column | Type | Meaning |
|---|---|---|
| `ts_ns` | `Datetime[ns, America/New_York]` | SIP timestamp, nanosecond resolution, in New York time. |
| `price` | `Float64` | Trade price in USD; per share for options (premium), as quoted. |
| `size` | `Float64` | Shares for stocks, contracts for options. |
| `trade_code` | `UInt32` | Bitmask of `ConditionFlag`s packed from the vendor condition IDs by `trade_conds.pack_conditions`. Unknown condition IDs raise an error. |
| `sequence_number` | `UInt64` | Vendor sequence number; orders records with the same timestamp. |

**Quotes** (`fetch_quotes`, endpoint `/v3/quotes/{ticker}`):

| Column | Type | Meaning |
|---|---|---|
| `ts_ns` | `Datetime[ns, America/New_York]` | SIP timestamp, nanosecond resolution, in New York time. |
| `bid_price`, `ask_price` | `Float64` | Best bid and ask in USD, as quoted. |
| `bid_size`, `ask_size` | `Float64` | Size at the bid and ask: shares for stocks, contracts for options. |
| `sequence_number` | `UInt64` | Vendor sequence number; orders records with the same timestamp. |

Both are raw tapes: they cover the whole day including extended hours, keep crossed or locked quotes, and apply no condition filter. To test a trade condition yourself:

```python
import polars as pl
from openqdata.massive.trade_conds import NORMAL_TRADE_EXCLUDE_FLAGS, ConditionFlag

regular = trades.filter((pl.col("trade_code") & int(NORMAL_TRADE_EXCLUDE_FLAGS)) == 0)
closing = trades.filter((pl.col("trade_code") & int(ConditionFlag.CLOSING_PRINT)) != 0)
```

`openqdata.massive.processing.filter_valid_quotes(ticker, d)` returns the quote tape restricted to the session, with invalid timestamps, prices or sizes and crossed or locked markets removed.

## Trades, quotes and conditions

Use `openqdata.massive.processing.filter_valid_trades` rather than the raw `fetch_trades`. It removes trades with these conditions:

- opening prints and official opens;
- closing prints (condition IDs **8** and **19**), official closes (**15**) and corrected consolidated closes (**38**);
- crosses, contingent trades and the other `NORMAL_TRADE_EXCLUDE_FLAGS`.

Odd lots are kept. Passing `within_session=False` changes only the time window; closing conditions are still removed.

| Function | Closing-condition records |
|---|---|
| `MassiveClient.fetch_trades()` | Kept; condition IDs packed into `trade_code` |
| `filter_valid_trades()` | Removed |
| `align_quotes_to_trades()` / `align_trades_to_quotes()` | Removed, through `filter_valid_trades()` |
| `tickers.data.build_unadjusted_trades()` | Kept; only session timestamps are filtered |
| `tickers.data.build_1s_trade_bars()` | Kept by default |

To build bars from the filtered stream:

```python
from openqdata.massive.processing import filter_valid_trades
from openqdata.massive.tickers.data import build_1s_trade_bars

bars = build_1s_trade_bars(ticker, d, trades=filter_valid_trades(ticker, d))
```

## Option contracts

For Massive, options are tickers. `openqdata.massive.options.contracts` lists and filters the contracts available for an underlying on a given date:

```python
from datetime import date
from openqdata.biz_calendar import DateRange
from openqdata.pool import PoolConfig
from openqdata.massive.options.contracts import ContractsFilter, filter_contracts_between

contracts = filter_contracts_between(
    "SPY",
    DateRange(start=date(2024, 1, 2), end=date(2024, 1, 12), exclude_half_days=True),
    contracts_filter=ContractsFilter(max_dte=25, max_mns=3.0, min_opt_vol_k=1),
    pool_config=PoolConfig(num_workers=8, threading=False),
)
```

| Filter | Meaning |
|---|---|
| `max_dte` | Maximum business days to expiry. |
| `max_mns` | Maximum absolute normalized strike, $\lvert \log(K/S_\mathrm{prev}) \rvert / (\log(1.1)\sqrt{T})$ with about one hour of regularization (`NMS`, 1/8 of a business day). $S_\mathrm{prev}$ is the previous close adjusted to today's unadjusted price. `max_mns5` applies the same bound with five-day regularization (`NMS5`). |
| `min_opt_vol_k` | Minimum previous-day cash volume, in thousands of USD. |

`filter_contracts` returns every listed contract with a `reject_code`; `REJECTED.USED` marks the selected ones. It checks today's quote availability, and `drop_no_trades_today=False` keeps options that were quoted but not traded.

The following example selects one underlying and date, filters its contracts, and downloads the quote and trade tapes of **every selected contract**. Both fetch methods page automatically and cache each option separately, so a rerun only retries what failed. A full chain can be large; the loop keeps only row counts in memory.

```python
from datetime import date
from time import monotonic

import polars as pl

from openqdata.massive import MassiveClient
from openqdata.massive.options.contracts import REJECTED, ContractsFilter, filter_contracts
from openqdata.pool import PoolConfig

underlying, d = "SPY", date(2024, 1, 2)
client = MassiveClient()
contracts = filter_contracts(
    underlying, d,
    contracts_filter=ContractsFilter(max_dte=7, max_mns=2.0, min_opt_vol_k=1.0),
    exclude_half_days=True,
    drop_no_trades_today=False,
    pool_config=PoolConfig.off(),
)
selected = contracts.filter(pl.col("reject_code") == REJECTED.USED)["ticker"].to_list()
print(f"{len(selected)} of {contracts.height} contracts selected")

rows, started = [], monotonic()
for i, option in enumerate(selected, 1):
    row = {"ticker": option, "quote_rows": None, "trade_rows": None, "error": ""}
    errors = []
    for column, fetch in (("quote_rows", client.fetch_quotes), ("trade_rows", client.fetch_trades)):
        try:
            row[column] = fetch(option, d).height
        except Exception as error:   # record and continue with the next option
            errors.append(f"{column}: {type(error).__name__}: {error}")
    row["error"] = "; ".join(errors)
    rows.append(row)
    print(f"{i}/{len(selected)} {option}: {row['quote_rows']} quotes, {row['trade_rows']} trades, "
          f"{monotonic() - started:.0f}s {row['error']}", flush=True)

summary = pl.DataFrame(rows, schema={"ticker": pl.String, "quote_rows": pl.Int64,
                                     "trade_rows": pl.Int64, "error": pl.String})
print(summary.filter(pl.col("error") != ""))
```

The trade tapes are raw. For the standard condition and session filter, use `filter_valid_trades(option, d)` from `openqdata.massive.processing`.

`openqdata.massive.tickers` builds ticker-level series: unadjusted trades, weighted mids, one-second bars, listing dates and filtered histories. `openqdata.massive.expiries` classifies listed expiries.
