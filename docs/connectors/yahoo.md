# Yahoo Finance

`openqdata.yahoo` uses [yfinance](https://ranaroussi.github.io/yfinance/) for price history, dividends and earnings dates. No credentials are needed. Coverage is intentionally small.

```python
from datetime import date
from openqdata.yahoo import YFClient

client = YFClient()
prices = client.prices("^DJI", date(2024, 1, 2), date(2024, 3, 28))   # Open, High, Low, Close, Volume, Dividends, Stock Splits
earnings = client.has_earnings("AAPL", date(2024, 1, 1), date(2024, 12, 31))
```

`YFConnectionConfig` controls retries and timeouts. Inconsistent or insufficient responses raise `DataError`, which carries the request context.
