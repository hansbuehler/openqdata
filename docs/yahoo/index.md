# Yahoo Finance

`openqdata.yahoo` uses [yfinance](https://ranaroussi.github.io/yfinance/) for price history, dividends and earnings dates. Coverage is intentionally small.

**Access:** no account or credentials. [Configure the storage locations](../getting-started.md#storage-locations); the example below then downloads and caches the data, which also checks access.

```python
from datetime import date
from openqdata.yahoo import YFClient

client = YFClient()
prices = client.prices("^DJI", date(2024, 1, 2), date(2024, 3, 28))   # Open, High, Low, Close, Volume, Dividends, Stock Splits
earnings = client.has_earnings("AAPL", date(2024, 1, 1), date(2024, 12, 31))
```

**Output.** `prices` returns a pandas data frame indexed by date, `start` to `end` inclusive. `Open`, `High`, `Low` and `Close` are **adjusted for splits and dividends** (yfinance `auto_adjust=True`); `Dividends` and `Stock Splits` are the corporate actions of each day. Rows with missing values are removed. `has_earnings` returns a Polars data frame of the earnings announcement dates in the period, with columns `date` and `is_earnings`.

`openqdata.yahoo.client.YFConnectionConfig` controls retries and timeouts. Inconsistent or insufficient responses raise `openqdata.yahoo.client.DataError`, which carries the request context.
