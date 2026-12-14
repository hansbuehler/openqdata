# Notebooks

Example notebooks live next to the code they use, under `src/openqdata/<module>/notebooks/`. The tests execute `arbfree/notebooks/viz_bs.ipynb`, which needs no data; the others are not executed. Each one needs the access listed here; "downloads" means it fetches missing data from the provider and caches it.

| Notebook | Shows | Needs |
|---|---|---|
| `arbfree/notebooks/viz_bs.ipynb` | SANOS fits of increasing smoothness to a synthetic Black–Scholes market | nothing |
| `arbfree/notebooks/viz_arb_free_show.ipynb` | A SANOS fit to one day's reduced set of SPX | WRDS (downloads) or cached WIDB days |
| `widb/notebooks/viz_client.ipynb` | One day of raw OptionMetrics data: zero curve, spot, forwards, quotes | WRDS (downloads) |
| `widb/notebooks/viz_day_arb_free_option_filter.ipynb` | The daily WIDB stages for one SPX day, stage by stage | WRDS (downloads) or cached WIDB days |
| `widb/notebooks/viz_measure_arb.ipynb` | Arbitrage in market mid prices against the linear fit | WRDS (downloads) or cached WIDB days |
| `widb/notebooks/viz_time_series.ipynb` | Packing three months of the reduced set into arrays | WRDS (downloads) or cached WIDB days |
| `widb/notebooks/viz_z_strike.ipynb` | Quoted strike range over ten years | WRDS (downloads) or cached WIDB days; long |
| `massive/notebooks/viz_trades_quotes.ipynb` | Day summary, trades and quotes of a stock | Massive (downloads) |
| `massive/notebooks/viz_bars.ipynb` | One-second bars | Massive (downloads) |
| `massive/notebooks/viz_ref_data.ipynb` | Ticker and contract reference data | Massive (downloads) |
| `massive/notebooks/viz_adj_factors.ipynb` | Split and dividend adjustment factors | Massive (downloads) |
| `massive/options/notebooks/viz_all_contracts.ipynb` | All listed option contracts of an underlying | Massive (downloads) |
| `massive/options/notebooks/viz_contracts.ipynb` | Filtering option contracts over a date range | Massive (downloads) |
| `massive/options/notebooks/download_options_quotes_trades.ipynb` | Downloading an option chain with quotes and trades | Massive (downloads); large |
| `tickers/notebooks/viz_calendar.ipynb` | A ticker's daily calendar: expiries, half days, dividends | Massive and Yahoo (downloads) |
| `yahoo/notebooks/viz_spot.ipynb` | Daily closes of the S&P 500 | Yahoo (downloads) |
| `yahoo/notebooks/viz_history.ipynb` | Prices, dividends and splits since 1980 | Yahoo (downloads) |

Run them from a clone with the package installed (`pip install -e '.[test]'`) and your [data locations and credentials](getting-started.md) configured.
