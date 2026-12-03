# WIDB glossary

Terms used on the WIDB pages.

| Term | Meaning |
|---|---|
| **Forward** `F` | The price today for delivery of the underlying at expiry. openqdata implies it from put-call parity; see [forwards](forwards.md). |
| **Discount factor** `DF` | Value today of 1 paid at expiry. |
| **Normalized strike** `k` | `K / F`, the strike divided by the forward. 1 is at the money. Also `pure_strike`. |
| **Normalized price** | `C / (DF · F)`, the call price divided by the discounted forward. The fitter works in these coordinates; fields start with `pure_`. |
| **Bid/ask, half-spread** | The quoted bid and ask of the call; half-spread is half their difference. |
| **Within bid/ask** | A fitted price between bid and ask. The main measure of fit quality. |
| **Excess** | How far a fitted price lies outside bid/ask, in half-spreads (floored at `1e-4` in normalized units). |
| **Static arbitrage** | Prices that allow a riskless profit from a fixed portfolio of options: negative butterflies (strike arbitrage) or a shorter expiry worth more than a longer one (calendar arbitrage). |
| **DLV** | Discrete local volatility: the linear arbitrage-free surface representation. |
| **SANOS** | Smooth arbitrage-free non-parametric option surface ([arXiv:2601.11209](https://arxiv.org/abs/2601.11209)): a surface built from a smoothing kernel. |
| **Smoothness** η | The SANOS smoothing level. The kernel's volatility is `√η` times the at-the-money volatility. `0` (or `None`) is the linear surface; the benchmark data use `0`, `0.1` and `0.25`. |
| **Full book (`all`)** | Every paired call and put quote of a day that passes cleaning. |
| **Reduced set (`flt`)** | At most 1,000 liquid, near-the-money quotes selected from the full book, for fast fitting. The code calls the set a model is fitted to its `population`. |
| **NMS, NMS5** | Normalized log-moneyness: `log(k)` divided by a scale (`log(1.1)`, or the ATM volatility for `nms_atm`) times the square root of maturity, with an eighth of a business day (NMS) or five business days (NMS5) added to the maturity. |
| **Business days** `bdte`, `tte_y` | Maturity counted in NYSE business days; `tte_y = bdte / 252`. |
| **Reweighting** | Repeating a surface fit with per-quote weights to raise the number of quotes within bid/ask; see [the toolkit](../arbfree.md#reweighting). |
| **`fit_config(smoothness)`** | The fitter configuration of the WIDB benchmark data at a smoothness. Stored fits can only be read with it. |
| **Cache mode** | How a cached function treats stored results: `on` reads or computes, `cacheonly` only reads; see [caching](../caching.md). |
| **Licensed data** | Data from any provider (WRDS/OptionMetrics, Massive, Yahoo Finance, FRED, Cboe) and the caches built from them. They stay in your data locations and never in Git. |
