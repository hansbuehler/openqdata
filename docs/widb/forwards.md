# Forwards, discount factors and WRDS data issues

The [pipeline](pipeline.md) fits calls only. Every put quote is converted into a call quote by put-call parity, `C − P = DF·(F − K)`, so the implied forward `F` and the discount factor `DF` decide where the put market sits relative to the call market. This page explains how both are estimated, shows what goes wrong otherwise, and lists the issues in the WRDS/OptionMetrics inputs that the pipeline works around.

All figures are measured on the cached SPX days from 2005-01-03 to 2025-08-29: 5,193 days, 105,936 expiries and 17.0 million paired quotes.

## Recommendation: use `call_bid` and `call_ask`

Use **`call_bid` and `call_ask`** (or their forward-normalized forms `pure_bid_price` and `pure_ask_price`) as the market quotes of a strike.

- They are the quotes SANOS is fitted to.
- They are the quotes every "within bid/ask" figure in the [interpolation quality](fit-quality.md) is measured against.
- They combine the call and the put market of the strike with the forward and discount factor described below, so they are consistent across strikes of an expiry wherever the quotes allow it.

`mkt_call_bid`, `mkt_call_ask`, `mkt_put_bid` and `mkt_put_ask` are the original WRDS quotes. They are kept for reference and are not consistent with each other at every strike. Likewise, use `fwd` and `df`, not the provider forward `fwd_ref` and not `spot`; see [the issues below](#wrds-data-issues).

## How the forward is estimated

For one expiry, each strike `K` bounds the discounted forward `DF·F` by put-call parity:

```text
lower_K = C_bid − P_ask + DF·K
upper_K = C_ask − P_bid + DF·K
```

1. **Weighted estimate.** Take the mean of the band midpoints over the strikes where both the call and the put have open interest, weighted by `1 / max(upper_K − lower_K, 0.001)` times a Gaussian kernel in normalized moneyness around a first forward, the weighted median of the midpoints (`kernel_forward`). The kernel widens until at least two such strikes lie on each side of the money. Tight at-the-money quotes dominate and wide wing quotes carry little weight. With `ExpiryFilter(forward_weighting="spread")` (the reduced set, and data built before 0.4.0) the kernel is left out and only traded strikes count.
2. **Common window.** If all bands overlap, the forwards consistent with every strike form the window `[max lower_K, min upper_K]`. The estimate is clipped into it (`consistent_forward`). This is the weighted least-squares forward under the constraint that no strike is inconsistent.
3. **No window.** If the bands do not all overlap, no forward reconciles every strike, and the weighted estimate is kept. Moving the forward to wherever most strikes agree was tested on every day and rejected: sparse long-dated wing quotes moved forwards by up to 2%.

Implying the forward for each day and expiry from the option quotes themselves is the standard approach in the literature; see [Wallmeier (2024)](https://doi.org/10.1002/fut.22495), *Quality issues of implied volatilities of index and stock options in the OptionMetrics IvyDB database*, Journal of Futures Markets. OptionMetrics' own forward is not implied this way: it is the last closing index price plus interest less projected dividends ([IvyDB US reference manual](https://wrds-www.wharton.upenn.edu/documents/1995/IvyDB_US_v6.0_Reference_Manual.pdf), Forward_Price file). For US indices the dividend yield is estimated by a put-call parity regression over three months of option data and all expiries, so it is one smoothed yield for all maturities, and the index close (4:00 pm ET) is one minute later than the option quotes (3:59 pm ET). Wallmeier shows that these two features explain most of the put/call implied-volatility differences in OptionMetrics data for S&P 500 options, and that a forward implied per expiry from at-the-money parity removes them.

The call quote of a strike, `call_bid` / `call_ask`, then has its midpoint halfway between the higher of the call bid and the parity-converted put bid and the lower of the two asks, and the smaller of the two spreads.

## How the discount factor is chosen

The discount factor comes from the OptionMetrics zero curve. For expiries at least 126 business days out, that value is often inconsistent with the quotes: at the zero-curve rate no forward reconciles all strikes, because the parity bands are tilted in strike.

For those expiries the discount factor is moved just inside the range for which a common forward exists (`consistent_discount_factor`), and no further. Shorter expiries keep the zero-curve value: there the tilt is too small to identify a rate.

The adjusted value is the minimum change that makes the quotes consistent. It is not an estimate of the funding rate and should not be read as one.

## Effect on SPX

All SPX full-book expiries, 2005-01-03 to 2025-08-29:

| Business days to expiry | Expiries | Weighted estimate outside the window | No common forward at the zero-curve rate | No common forward after adjustment | Discount factor moved | Inconsistent strikes before | Inconsistent strikes after |
|---|---:|---:|---:|---:|---:|---:|---:|
| under 25 | 50,175 | 0.4% | 0.0% | 0.0% | – | 0.01% | 0.00% |
| 25–62 | 26,934 | 1.8% | 2.0% | 2.0% | – | 0.15% | 0.12% |
| 63–125 | 23,659 | 3.7% | 8.1% | 8.1% | – | 1.26% | 1.16% |
| 126–251 | 23,038 | 20.5% | 13.9% | 0.1% | 13.9% | 3.86% | 0.01% |
| 252 and more | 20,442 | 33.3% | 25.3% | 0.1% | 25.3% | 6.95% | 0.01% |

A strike is inconsistent when the forward lies outside its parity band, so that its call quote and its parity-converted put quote do not overlap. "Before" uses the weighted estimate and the zero-curve discount factor; "after" uses `fwd` and `df`. "Weighted estimate outside the window" is measured at the final discount factor.

- **Overall,** inconsistent strikes fall from 1.26% to 0.26% of all quotes.
- **Near the money** (within 2% of the forward), they fall from 603 to 48 of 2.48 million quotes.
- **Size of the forward correction:** where the weighted estimate lies outside the window, the median distance is 1.8 bp, 99% are under 60 bp and the largest is 356 bp.
- **Size of the rate correction:** 8,365 of the 43,480 expiries from 126 business days were adjusted. The implied change in the annualized rate has a median of +1 bp; 90% lie between −69 bp and +25 bp.
- **When:** rate corrections are most frequent from 2021: 55% of long expiries in 2021, 37% in 2022, 47% in 2023, 37% in 2024 and 16% in 2025. Before 2021 they affect under 20% of long expiries in every year.

A few basis points matter. At 85 business days, a forward error of 2.5 bp moves the call and the parity-converted put about 0.1 volatility points apart, which is more than the at-the-money bid/ask spread.

### Examples

In each of these, one forward reconciles every strike, and the weighted estimate lies just outside the window.

| Quote date | Expiry | Business days | Strikes | Estimate outside the window by | Inconsistent strikes at the estimate | After |
|---|---|---:|---:|---:|---:|---:|
| 2021-11-17 | 2022-02-18 AM | 63 | 373 | 0.7 bp (too high) | 41 | 0 |
| 2019-12-12 | 2020-03-20 PM | 67 | 274 | 0.8 bp (too high) | 32 | 0 |
| 2025-02-05 | 2025-07-31 PM | 121 | 200 | 1.3 bp (too high) | 29 | 0 |

The largest corrections are on long-dated expiries with few quotes:

| Quote date | Expiry | Business days | Strikes | Correction |
|---|---|---:|---:|---|
| 2020-03-18 | 2021-12-17 AM | 442 | 66 | forward moved 356 bp into the window |
| 2023-09-20 | 2028-12-15 AM | 1,315 | 55 | forward moved 194 bp into the window |
| 2023-03-24 | 2027-12-17 AM | 1,187 | 52 | discount factor moved by −118 bp in rate |

## WRDS data issues

These are properties of the WRDS/OptionMetrics inputs that the pipeline corrects, filters or leaves visible.

| Issue | What is observed | Treatment |
|---|---|---|
| **Provider forwards are unreliable** | `fwd_ref` differs from the parity-implied `fwd` by a median of 1.9 bp, by more than 10 bp on 7.7% of expiries and by more than 50 bp on 1.4%. The median difference was 4–10 bp in 2005–2007 and is 3–4 bp in 2023–2025. The largest is 558 bp (2023-12-28, expiry 2029-12-21). | `fwd_ref` is stored for reference only. Fitting uses `fwd`. The differences come from the index close being one minute later than the quotes and from a dividend yield smoothed over three months and all maturities; see [how the forward is estimated](#how-the-forward-is-estimated). |
| **Placeholder forwards** | Some provider forwards equal `spot / 1,000,000`. | Replaced by the spot, with a warning. Forwards below half or above twice the spot, and duplicate expiry keys, are rejected. |
| **Zero curve inconsistent with the quotes** | From 126 business days, 14% to 25% of expiries admit no common forward at the zero-curve discount factor. | The discount factor is moved the minimum distance; see above. |
| **Spot is not synchronous with the option quotes** | For expiries one to five business days out, the discounted forward differs from `spot` by a median of 4 bp and by more than 10 bp on 13% of expiries. | None: fitting uses the forward. Do not combine `spot` with `fwd` to obtain a dividend yield or a carry. |
| **Quotes no forward can reconcile** | After the corrections, 0.26% of quotes have a call and a parity-converted put that do not overlap. Between 25 and 125 business days these are 0.1% to 1.2% of quotes. | Kept. The call quote takes the midpoint between the two markets; the fit cannot be inside both. |
| **Locked, crossed and missing quotes** | Rows with a missing bid or ask, or `bid >= ask`. | Removed before pairing. |
| **Bad days, expiries and contracts** | Individual dates and option symbols with unusable data, and irregular expiry dates such as the 2025-01-09 market closure. | Dates and symbols are listed in `BAD` in [`bad.py`](../../src/openqdata/widb/bad.py), expiry dates in `IRREGULAR_EXPIRES` in [`day.py`](../../src/openqdata/widb/day.py). All are excluded. |

Source: [day.py](../../src/openqdata/widb/day.py) (`consistent_forward`, `consistent_discount_factor`, `enrich_day`).
