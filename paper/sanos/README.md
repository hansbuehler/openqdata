# SANOS paper: fit figures

Scripts that reproduce the market-fit figures of the SANOS paper (Buehler, "SANOS: Smooth strictly Arbitrage-free Non-parametric Option Surfaces", [arXiv:2601.11209v4](https://arxiv.org/abs/2601.11209v4)) with the current fitter, [`MkArbFree`](../../src/openqdata/arbfree/arbfree.py), described in [arbitrage-free surfaces](../../docs/arbfree.md). The paper's illustrative figures (linear interpolation, extrapolation, inhomogeneous volatility, and the mass/smoothness sketch) are not included.

| Script | Paper figures | Output |
|---|---|---|
| [`fig_expiry_fits.py`](fig_expiry_fits.py) | "initialexample", "example1DTE", "example35DTE", "example1249DTE": calls, vols and density of one SPX expiry, for the linear model and η = 0.06 and 0.25 | `linearvol_<date>_dte-<n>DTE.pdf`, `smoothvol_<date>_dte-<n>DTE_eta-<η>.pdf` |
| [`fig_full_fit.py`](fig_full_fit.py) | "fullfit" (1/6–6/6): η = 0.25 surface on SPX, 2025-05-06, one panel per expiry | `all-1.png`, `all-2.png`, … |

## Running

The scripts read the cleaned WIDB days of SPX on 2023-03-29, 2023-07-18, 2023-08-04 and 2025-05-06 from your data location; see [WIDB](../../docs/widb/index.md) for building them.

```sh
python paper/sanos/fig_full_fit.py
python paper/sanos/fig_expiry_fits.py
python paper/sanos/fig_expiry_fits.py --only 2023-07-18:1249 --relax-expiry-filter
```

- Every cached call runs in `cacheonly` mode, so nothing is downloaded. `--live` downloads missing days from WRDS.
- Figures go to `<processed>/paper/sanos-figures`, or to `--out DIR` outside the Git checkout. `--only 2023-08-04:35` restricts `fig_expiry_fits.py` to one case; `--format` changes the image format.

## Settings

Both scripts fit `MkArbFree(no_arb_mode="surface", mid_fit_weight=0.1)` to the cleaned and enriched WIDB book, with the default [`RawDayFilter`](../../docs/widb/pipeline.md#1-cleaning-rawdayfilter-and-collect_raw_day) and `REDUCED_SET_FILTER`, the expiry cleaning used for the paper: an [`ExpiryFilter`](../../docs/widb/pipeline.md#2-validation-and-enrichment-expiryfilter-and-enrich_day) that keeps expiries with traded strikes (`liquidity="traded"`) and weights the forward by parity spread (`forward_weighting="spread"`). The package default cleans by open interest instead. The smoothness η is the `smoothness` parameter; `None` is the linear model. The objective and its weight are described under [objective](../../docs/arbfree.md#objective).

**Per-expiry figures.**
- "DTE" in the paper's labels counts calendar days. The PM-settled expiry is used where both exist.
- Quotes are restricted to `|nms_atm| <= 4` (four ATM-volatility standard deviations; `--max-nms`; see [the field reference](../../docs/widb/fields.md)). This reproduces the paper's 1-DTE strike window. Without it, the deep wings get zero fitted mass and their model vols fall to zero.
- Each surface is fitted to the quotes of all expiries up to and including the plotted one, so it is free of calendar and strike arbitrage on every fitted expiry. Later expiries are left out only for speed.
- The model density is the second strike derivative of the fitted calls. The "market" density is the discrete butterfly of mid prices at the quoted strikes; red marks show where it is negative, which means the mids contain arbitrage.

**Full-surface figure.** This follows the original analysis. It cleans the day, fits the linear arbitrage-free surface `MkArbFree()`, selects options with [`OptionsFilter`](../../docs/widb/pipeline.md#4-the-reduced-set-optionsfilter) capped at 1,000 (`--max-options`), and fits η = 0.25 to the selection.

## Results

Run on 3 December 2026 with openqdata 0.3.0. "Within" is the share of fitted quotes inside bid/ask; "median miss" is the median distance outside bid/ask of the others, as a share of the half-spread; times are solver times on 4 threads.

**Full surface, 2025-05-06:** 1,000 options in 48 expiries, 1 to 657 business days.

| Model | Within | Median miss | Fit time |
|---|---:|---:|---:|
| η = 0.25 | 93.8% | 37% | 2.2 s |

The paper reports 91.4%, 21% and a sub-second fit for the same day.

**Single expiries.**

| Day, expiry | Fitted | Model | Within | Median miss | Fit time |
|---|---|---|---:|---:|---:|
| 2023-03-29, 1 DTE (2023-03-30 PM) | 61 options, 1 expiry | linear | 91.8% | 5% | 0.02 s |
| | | η = 0.06 | 91.8% | 4% | 0.03 s |
| | | η = 0.25 | 91.8% | 3% | 0.02 s |
| 2023-08-04, 35 DTE (2023-09-08 PM) | 2,153 options, 23 expiries | linear | 99.2% | 5% | 1.5 s |
| | | η = 0.06 | 99.3% | 5% | 9.8 s |
| | | η = 0.25 | 99.3% | 5% | 11.5 s |
| 2023-07-18, 1249 DTE (2026-12-18 AM) | 5,863 options, 53 expiries | linear | 99.5% | 5% | 11.5 s |
| | | η = 0.06 | 99.5% | 4% | 93 s |
| | | η = 0.25 | 98.7% | 12% | 537 s |

On 2023-03-29 the five quotes outside bid/ask of the 1-DTE expiry are the same for all three models.

**The 1249-DTE expiry.** The raw OptionMetrics book of 2023-07-18 contains the 2026-12-18 AM expiry with 62 strikes, but only 3 traded calls and 2 traded puts. `REDUCED_SET_FILTER` requires 10 strikes with a traded call or put and 4 with both, so it drops the expiry. `--relax-expiry-filter` sets both requirements to zero and cleans the cached raw day again, without storing the result. The fit then includes all 53 expiries up to it. At η = 0.25 HiGHS stopped with a solver error and the fitter's fallback took over, hence the long fit time.

## Differences from the paper

The paper's figures were produced with an earlier implementation of the fitter and an earlier data cleaning. The scripts reproduce the method and the figure layouts; the numbers above differ from the paper's.

The paper describes its option selection but not how expiries or forwards were cleaned:

- Section 1: out-of-the-money options with at least 100 lots traded, Vega/√T of at least 0.1%, expiries with at least 20 options.
- Section 5: 1,000 options within 2 ATM-volatility standard deviations, Vega·√T of at least 0.1%.

The scripts use the WIDB pipeline instead: `REDUCED_SET_FILTER` for expiries and forwards and, for the full-surface figures, `OptionsFilter` (moneyness from −5 to 2 ATM-volatility standard deviations, log volume and log open interest of at least 1).
