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

`openqdata.yahoo.client.YFConnectionConfig` controls retries and timeouts. Inconsistent or insufficient responses raise `openqdata.yahoo.client.DataError`, which carries the request context.
