# Fitting thin names

> **Version 1.1, work in progress** (branch `v1_1`). Results for 2 January to 29 August 2025.

The benchmark data cover SPX, RUT and NDX. This page tests the pipeline on thinly traded index options. OptionMetrics IvyDB US covers US-listed options only; the indices below have European-exercise options listed in the US (OptionMetrics marks all their contracts as European-exercise):

| Ticker | Index |
|---|---|
| XSP | Mini S&P 500 (1/10 of SPX) |
| XND | Micro Nasdaq-100 (1/100 of NDX) |
| DJX | Dow Jones Industrial Average (1/100) |
| MRUT | Mini Russell 2000 (1/10 of RUT) |
| MXEA | MSCI EAFE |
| MXEF | MSCI Emerging Markets |
| XEO | S&P 100, European exercise |

## Cleaning by trades or by open interest

The [expiry filter](pipeline.md#2-validation-and-enrichment-expiryfilter-and-enrich_day) keeps an expiry only if at least ten of its strikes have a call or put that is *live*, and at least four have both. Version 1 counts a contract as live if it **traded** that day. Version 1.1 offers `ExpiryFilter(liquidity="open_interest")`: a contract is live if it has **open interest**; and `liquidity="quotes"`: every strike whose call and put are both quoted counts. The same strikes then also carry the weights of the implied forward, here with the kernel weighting around the money (`forward_weighting="kernel"`). An expiry whose forward cannot be computed is dropped, and so is an expiry for which no strike at intrinsic value can be placed below or above its quotes.

## Results

164 business days per ticker. "Days fitted" counts days with at least one fitted expiry. The other columns refer to the open-interest rule and to fitted days: the median share of OptionMetrics' quotes kept, the median call/put pairs, expiries and longest maturity, the mean share of quotes within bid/ask for the linear surface, SANOS 0.1 and SANOS 0.25, the worst day at 0.1, and the median SANOS 0.1 fit time.

| Ticker | OptionMetrics quotes per day | Days fitted, trades | Days fitted, open interest | Kept | Pairs | Expiries | Longest maturity | Within bid/ask, linear / 0.1 / 0.25 | Worst day, 0.1 | Fit time, 0.1 |
|---|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|
| XSP | 12,838 | 164 | 164 | 74% | 4,654 | 43 | 2.5 y | 99.5 / 99.7 / 98.3% | 98.7% | 188 s |
| XND | 3,775 | 1 | 164 | 24% | 364 | 6 | 1.6 y | 99.9 / 100.0 / 99.9% | 99.6% | 0.5 s |
| DJX | 830 | 35 | 164 | 62% | 262 | 7 | 2.4 y | 99.6 / 99.7 / 99.7% | 85.8% | 0.2 s |
| MRUT | 3,082 | 13 | 163 | 15% | 235 | 3 | 0.3 y | 99.9 / 99.9 / 99.9% | 97.6% | 0.3 s |
| MXEA | 2,469 | 0 | 29 | 6% | 63 | 1 | 0.1 y | 99.6 / 100.0 / 99.9% | 100.0% | 0.03 s |
| MXEF | 1,695 | 0 | 24 | 5% | 49 | 1 | 0.1 y | 99.4 / 100.0 / 99.8% | 100.0% | 0.02 s |
| XEO | 5,136 | 0 | 0 | – | – | – | – | – | – | – |

- **Requiring trades leaves the thin names almost unusable:** XND has one fitted day, MRUT 13, DJX 35, the MSCI indices and XEO none.
- **Requiring open interest** gives XND, DJX and MRUT a fit on every day, or every day but one for MRUT, with up to 2.4 years of maturities, and the fits reach the bid/ask as closely as for SPX. XSP, which also passes the trade rule, keeps more than twice as many quotes and reaches 2.5 instead of 0.4 years.
- **MXEA, MXEF and XEO are quoted but hardly held.** On 2025-06-16, for example, XEO has 4,706 quotes, 17 with open interest and none traded; MXEA has 2,566 quotes and 162 with open interest. Open interest therefore covers only some MXEA and MXEF days, with one short expiry, and no XEO day. Fitting them would need a rule based on the quotes alone.

## Quotes only

With `liquidity="quotes"` every paired strike counts; neither trades nor open interest are required. Same days and statistics as above (XSP on one day per week, 33 days). The last column is the median gap, per day, between the implied forwards and OptionMetrics' forward (in basis points), for the three rules; see [forwards](forwards.md) for why OptionMetrics' forward differs by a few basis points.

| Ticker | Days fitted | Pairs | Expiries | Longest maturity | Within bid/ask, linear / 0.1 / 0.25 | Worst day, 0.1 | Forward gap: trades / open interest / quotes |
|---|---:|---:|---:|---:|---|---:|---|
| XSP | 33 of 33 | 4,900 | 47 | 2.5 y | 99.6 / 99.8 / 98.3% | 99.4% | 4 / 5 / 5 bp |
| XND | 164 | 1,204 | 25 | 2.5 y | 100.0 / 100.0 / 99.9% | 98.8% | 13 / 11 / 7 bp |
| DJX | 164 | 316 | 9 | 2.6 y | 99.6 / 99.8 / 99.7% | 87.8% | 4 / 13 / 14 bp |
| MRUT | 163 | 1,056 | 18 | 0.4 y | 99.7 / 98.9 / 98.1% | 31.8% | 4 / 6 / 5 bp |
| MXEA | 164 | 917 | 13 | 0.9 y | 99.8 / 99.9 / 99.7% | 97.6% | – / 32 / 30 bp |
| MXEF | 164 | 664 | 19 | 1.0 y | 99.9 / 100.0 / 99.9% | 99.0% | – / 43 / 60 bp |
| XEO | 164 | 965 | 17 | 2.6 y | 100.0 / 99.8 / 97.0% | 96.9% | – / – / 216 bp |

- **Every index now has a fit on every day**, MXEA, MXEF and XEO included.
- **The forwards of the books without open interest are doubtful.** XEO's forwards differ from OptionMetrics' by a median of 216 bp, and MXEA's and MXEF's by 30 to 60 bp, against a few basis points for the indices that are held. The quotes are consistent with each other, so the fit reaches them, but they need not reflect a market.
- **Stale long-dated quotes defeat the smooth surfaces.** On MRUT 2025-04-09, the quotes rule keeps 17 expiries; the linear surface reaches all quotes, SANOS 0.1 only 32% and 0.25 37%. The open-interest rule keeps 5 expiries on that day and SANOS reaches all quotes. MRUT 2025-06-03 and 2025-06-17 are similar.
- **Recommendation:** clean by open interest; use quotes only as a fallback for days on which open interest leaves no expiry, and flag those days.

## Reproducing

[`experiments/v1_1/thin_names.py`](../../experiments/v1_1/thin_names.py) produces the daily statistics (`thin_names.py quotes` for the quotes-only fits); the WIDB days are downloaded and cleaned first with `python -m openqdata.widb.day MXEA MXEF XEO DJX MRUT XND XSP --period 2025-01-02 2025-08-29 --workers 4`. Fits are not stored.
