# SANOS paper: fit figures

Scripts that reproduce the market-fit figures of the SANOS paper (Buehler, "SANOS: Smooth strictly Arbitrage-free Non-parametric Option Surfaces", [arXiv:2601.11209v4](https://arxiv.org/abs/2601.11209v4)) with the current `openqdata.arbfree` toolkit. The paper's illustrative figures (linear interpolation, extrapolation, inhomogeneous volatility, and the mass/smoothness sketch) are not included.

| Script | Paper figures | Output |
|---|---|---|
| `fig_expiry_fits.py` | "initialexample", "example1DTE", "example35DTE", "example1249DTE": calls, vols and density of one SPX expiry, for the linear model and η = 0.06 and 0.25 | `linearvol_<date>_dte-<n>DTE.pdf`, `smoothvol_<date>_dte-<n>DTE_eta-<η>.pdf` |
| `fig_full_fit.py` | "fullfit" (1/6–6/6): η = 0.25 surface on SPX, 2025-05-06, one panel per expiry | `all-1.png`, `all-2.png`, … |

## Running

The scripts need licensed WRDS OptionMetrics IvyDB data for SPX on 2023-03-29, 2023-07-18, 2023-08-04 and 2025-05-06. Point the data locations at a root containing the cached WIDB days; see [getting started](../../docs/getting-started.md).

```sh
export OQ_DATA_ROOT=/path/to/widb/data       # or OQ_DATA_RAW / OQ_DATA_PROCESSED
python paper/sanos/fig_full_fit.py
python paper/sanos/fig_expiry_fits.py
```

- By default every cached call runs in `cacheonly` mode, so nothing is downloaded. Pass `--live` to download missing days (requires `WRDS_USERNAME` and `.pgpass`).
- Figures go to `<processed>/paper/sanos-figures`, or to `--out DIR`. The output must be outside the Git checkout.
- `--only 2023-08-04:35` restricts `fig_expiry_fits.py` to one case. `--format` changes the image format.

## Settings

Both scripts fit `MkArbFree(no_arb_mode="surface", mid_fit_weight=0.1)` to the cleaned and enriched WIDB book (default `RawDayFilter` and `ExpiryFilter`). The smoothness `η` is the `smoothness` parameter; `None` is the linear model.

**Per-expiry figures.**
- "DTE" in the paper's labels counts calendar days. The PM-settled expiry is used.
- Quotes are restricted to `|nms_atm| <= 4` (four ATM-volatility standard deviations; `--max-nms`). This reproduces the paper's 1-DTE strike window. Without it, the deep wings get zero fitted mass and their model vols fall to zero.
- Each surface is fitted to the quotes of all expiries up to and including the plotted one. That surface has no calendar or strike arbitrage on every fitted expiry. Later expiries are left out only for speed.
- The model density is the second strike derivative of the fitted calls. The "market" density is the discrete butterfly of mid prices at the quoted strikes; red marks show where it is negative, which means the mids contain arbitrage.

**Full-surface figure.** This follows the notebook that produced it (`assess_fit` in `viz_sanos_strikes_issue.ipynb`). It cleans the day, fits the linear arbitrage-free surface `MkArbFree()`, selects options with `OptionsFilter` capped at 1,000 (`--max-options`), and fits η = 0.25 to the selection.

## Differences from the paper

The paper's figures were produced with an earlier implementation of the fitter and an earlier data cleaning. The scripts reproduce the method and the figure layout, not the exact numbers.

| | Paper | This reproduction |
|---|---|---|
| 2025-05-06 options and expiries | 1,000 in 48, 1–657 business days | 1,000 in 48, 1–657 business days |
| Within bid/ask (η = 0.25) | 91.4% | 93.5% |
| Median miss, in half-spreads | 21% | 73% |
| Fit time | under 1 s | under 1 s |

The 1249-day expiry on 2023-07-18 (2026-12-18) has fewer traded strikes than the default `ExpiryFilter` requires, so it is not in the default cleaned book. `--relax-expiry-filter --live` rebuilds that day with the traded-strike requirements turned off. This needs WRDS access and is untested.
