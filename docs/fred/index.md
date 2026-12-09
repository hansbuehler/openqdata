# FRED

`openqdata.fred` downloads short-term US rates from [FRED](https://fred.stlouisfed.org).

**Access:**

1. [Configure the storage locations](../getting-started.md#storage-locations).
2. Request a free [FRED API key](https://fred.stlouisfed.org/docs/api/api_key.html).
3. Set `FRED_API_KEY` to it.
4. Check access with the example below.

```python
from datetime import date
from openqdata.fred import FREDClient

client = FREDClient()
rates = client.load_rates("2024-01-02", "2024-03-28")                       # cached
sofr = client.fetch_series("SOFR", date(2024, 1, 2), date(2024, 3, 28))     # one series, uncached
```

`load_rates` is cached: it downloads only what is not stored yet. `fetch_series` is not cached and downloads on every call.

**Units differ between the two calls.** `fetch_series` returns FRED's values unchanged, in percent (`5.31` means 5.31%), as a Polars frame with columns `date` and the series name. `load_rates` returns decimals.

`load_rates` (also available as `openqdata.fred.load_fred_rates`) returns these columns:

- `date`;
- `sofr`, `effr`, `dgs1mo`, `dgs3mo` and `dgs6mo`, as `Float32` decimals (`0.05` means 5%);
- `on`, the overnight rate: SOFR when available, otherwise EFFR, otherwise the one-month Treasury rate.

Dates without any observed rate are dropped; observed zero and negative rates are kept. The rate columns are then forward-filled.

FRED accepts the API key only as a URL parameter. openqdata removes it from request error messages.
