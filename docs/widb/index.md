# WIDB: SANOS benchmark data from OptionMetrics

The WIDB benchmark data are daily SPX, RUT and NDX option quotes from [OptionMetrics IvyDB US](https://optionmetrics.com/) through [WRDS](https://wrds-www.wharton.upenn.edu/), cleaned, with an arbitrage-free interpolation of each day: a linear surface or a [SANOS](../arbfree.md) surface (smooth, arbitrage-free, non-parametric option surface) that prices any strike and maturity. They cover the business days from 2005-01-03 to 2025-08-29: 5,195 dates for SPX, 5,196 for RUT and 5,197 for NDX, of which 5,195, 5,195 and 5,197 have a fit; on the other RUT day no expiry can be fitted.

openqdata does not ship the data: OptionMetrics data are licensed through your WRDS account. You build them with two commands, check them against a published reference, and read them from your own data location.

**What the data cover.** Since 0.4.0 the full book keeps an expiry if enough of its strikes have open interest, so long-dated options, which are quoted but rarely trade, are kept: at the median day the fitted quotes reach 2.6 years for SPX and 2.2 years for RUT and NDX. Data built with earlier releases, which required trades, remain valid under their own cache keys; see [data built before 0.4.0](pipeline.md#data-built-before-040). The reduced set keeps the trade rule of the SANOS paper and is published for SPX only.

**Resources.** The SPX SANOS 0.1 full-book set takes about 15 GB of disk: 5.4 GB of downloads, 3 GB of cleaned days and 6.3 GB of fits. The fit command below uses 12 workers with 2 threads each, so 24 cores; keep workers × threads within your number of cores.

## Download and build

**1. Configure access and storage.** You need a [WRDS account with OptionMetrics](client.md#access) and a libpq `.pgpass` file. Then set your account name and a data location with room for the data (or set `root` in a [config file](../getting-started.md#storage-locations)):

```sh
export WRDS_USERNAME=your_wrds_account
export OQ_DATA_ROOT=/path/to/your/data
```

**Try one day first.** This downloads one day, fits its reduced set and reads it back, in a few minutes:

```sh
python -m openqdata.widb.day SPX --period 2025-08-28 2025-08-28 --workers 1
python -m openqdata.widb.arbfree SPX --date 2025-08-28 --population flt --smoothness 0.1 --workers 1
```

```python
from datetime import date
from openqdata.widb.arbfree import fit_config
from openqdata.widb.sanos import fit_sanos_model_day

fitted = fit_sanos_model_day("SPX", date(2025, 8, 28), fit_config(0.1), override_cache_mode="cacheonly")
print(fitted["stats"]["num_options"], "options,", 1 - fitted["stats"]["fraction_outside"], "within bid/ask")
```

`python -m openqdata.widb.verify SPX --population flt --smoothness 0.1 --date 2025-08-28` checks that day against the published reference.

**2. Download and clean the days.** WRDS allows at most four connections, hence four workers:

```sh
python -m openqdata.widb.day SPX --period 2005-01-03 2025-08-29 --workers 4
```

Days already downloaded are read from the cache. If the command stops, for example on a dropped WRDS connection, run it again: it continues with the missing days.

**3. Fit.** The SANOS fits with smoothness 0.1 to the full book take about 23 hours for SPX with 12 workers of 2 threads; an interrupted run resumes where it stopped:

```sh
python -m openqdata.widb.arbfree SPX --period 2005-01-03 2025-08-29 --population all --smoothness 0.1 \
    --timeout-seconds 1800 --timeout-seconds 3600 --timeout-seconds 7200 --workers 12 --threads 2
```

For a first look, fit the reduced set of at most 1,000 options per day instead (`--population flt`): about 15 minutes for all 21 years. The reduced set is selected from the linear full-book fit, which is computed first if it is missing: under one hour more with 12 workers. `--smoothness 0` gives the linear surface, `0.25` a smoother one; the [batch command](pipeline.md#batch-command) documents every option.

**4. Check your copy** against the published reference: the days found and, per day, the numbers of options and expiries fitted and the share of quotes within bid/ask.

```sh
python -m openqdata.widb.verify SPX --population all --smoothness 0.1
```

```text
SPX all smoothness 0.1: 5195 of 5195 reference days found (5195 of them with a fit, 0 on which the cleaning leaves no quotes)
  largest difference of the share within bid/ask: 0.00 points
OK: matches the reference
```

Option and expiry counts must match exactly. The share within bid/ask may differ slightly with solver versions and thread counts; the default tolerance is one percentage point per day. The reference holds counts only, no observations.

If the check fails:

- **Days missing locally:** run step 3 again; it fits only what is missing. A single day can be fitted with `--date 2020-03-16`.
- **Different option or expiry counts:** the input data or the cleaning differ. Check that you run the same openqdata version and default settings; WRDS occasionally revises past data.
- **Share within bid/ask beyond the tolerance:** refit those days with `--refresh --date ...`, or compare with a larger `--tolerance`.

## Using the data

### Read a day

Stored fits are identified by their full configuration, so **always build it with `fit_config(smoothness)`**: `MkArbFree(smoothness=0.1)` has other settings and finds nothing. `override_cache_mode="cacheonly"` makes a missing day raise instead of being downloaded and fitted.

```python
from datetime import date

from openqdata.arbfree.arbfree import ArbFreePricer
from openqdata.widb.arbfree import arb_free_model_day, fit_config, mk_arb_free_day

d = date(2025, 8, 28)
fitted = arb_free_model_day("SPX", d, mk_arb_free=fit_config(0.1), override_cache_mode="cacheonly")
model = ArbFreePricer.from_dict(fitted["model"])        # the surface: see arbitrage-free surfaces
stats = fitted["stats"]                                 # fit statistics of the day
rows = mk_arb_free_day("SPX", d, mk_arb_free=fit_config(0.1), override_cache_mode="cacheonly")   # quotes and fitted values
```

`model` prices any maturity and normalized strike `K/F`; [arbitrage-free surfaces](../arbfree.md#5-price-anywhere) shows how. `rows` has one row per quote: `call_bid`, `call_ask` and their implied volatilities `bid_vol`, `ask_vol`, the fitted values `pure_fitX_price` and `fitX_vol`, and more; see the [field reference](fields.md). For the reduced set use `fit_sanos_model_day` and `fit_sanos_day` from `openqdata.widb.sanos` with the same arguments.

### Example: fitted smiles against bid/ask

```python
from datetime import date

import matplotlib.pyplot as plt
import numpy as np
from openqdata.widb.arbfree import fit_config, mk_arb_free_day

d = date(2025, 8, 28)
rows = mk_arb_free_day("SPX", d, mk_arb_free=fit_config(0.1), override_cache_mode="cacheonly")

# four expiries near 1 week, 1 month, 3 months and 1 year (business days)
bdtes = np.sort(rows.bdte.unique())
chosen = [bdtes[np.argmin(np.abs(bdtes - target))] for target in (5, 21, 63, 252)]

fig, axs = plt.subplots(1, 4, figsize=(16, 3.6), sharey=False)
for ax, bdte in zip(axs, chosen):
    e = rows[rows.bdte == bdte].sort_values("pure_strike")
    kept, masked = e[e.mask_arb_free], e[~e.mask_arb_free]    # masked: strikes the per-expiry fit dropped
    x = np.log(kept.pure_strike)
    ax.fill_between(x, 100 * kept.bid_vol, 100 * kept.ask_vol, color="#9ec5f4", lw=0, label="bid/ask")
    ax.plot(x, 100 * kept.fitX_vol, color="#1c5cab", lw=1.5, label="SANOS 0.1")
    outside = (kept.pure_fitX_price < kept.pure_bid_price) | (kept.pure_fitX_price > kept.pure_ask_price)
    ax.plot(x[outside], 100 * kept.fitX_vol[outside], "o", ms=4, color="#e34948", label="outside bid/ask")
    ax.plot(np.log(masked.pure_strike), 100 * masked.ask_vol, "x", ms=4, color="#898781", label="masked strike (ask)")
    ax.set_title(f"{e.expiry.iloc[0]:%Y-%m-%d} ({bdte:g} business days)", fontsize=10)
    ax.set_xlabel("log(strike / forward)")
    ax.grid(color="#e8e7e2", lw=0.6)
    ax.spines[["top", "right"]].set_visible(False)
axs[0].set_ylabel("implied volatility (%)")
axs[0].legend(frameon=False, fontsize=8)
fig.suptitle(f"SPX {d}: full-book fit, smoothness 0.1", fontsize=11)
fig.tight_layout()
```

![SANOS 0.1 fits of four SPX expiries against bid/ask](../figures/widb-fit-expiries.png)

The band is the bid/ask interval in implied volatility; it is too narrow to see near the money. Grey crosses are strikes the per-expiry fit masked: their bids are within `1e-5` of intrinsic value, so they carry no information about volatility. They count as outside bid/ask in the statistics.

### Example: the implied-volatility surface

The surface prices any maturity, not only the quoted expiries. This evaluates it on a grid of normalized moneyness `NMS5` (log-moneyness divided by `log(1.1)` and the square root of maturity, regularized over five business days) and maturities from 1 to 150 business days:

```python
from datetime import date

import matplotlib.pyplot as plt
import numpy as np
from openqdata.arbfree.arbfree import ArbFreePricer
from openqdata.biz_calendar import NMS5
from openqdata.widb.arbfree import arb_free_model_day, fit_config

d = date(2025, 8, 28)
fitted = arb_free_model_day("SPX", d, mk_arb_free=fit_config(0.1), override_cache_mode="cacheonly")
model = ArbFreePricer.from_dict(fitted["model"])

dtes = np.array([1, 2, 5, 10, 15, 20, 30, 50, 100, 150])    # business days
t = dtes[:, None] / 252.                                    # maturities, shape (10, 1)
z = np.linspace(-3., 2., 101)                               # normalized moneyness NMS5
strikes = NMS5.from_nms(z[None, :], t)                      # strike / forward, shape (10, 101)
prices, vols = model.price(t, strikes=strikes, mode="surface", and_vols=True)
vols[prices < 1e-6] = np.nan                                # no time value left: beyond the quoted strikes

colors = plt.get_cmap("Blues")(np.linspace(0.35, 1., len(dtes)))
fig, ax = plt.subplots(figsize=(7, 4.2))
for dte, vol, color in zip(dtes, vols, colors):
    ax.plot(z, 100 * vol, color=color, lw=1.5, label=f"{dte}")
ax.set_xlabel("normalized moneyness (NMS5)")
ax.set_ylabel("implied volatility (%)")
ax.legend(title="business days", frameon=False, fontsize=8, ncols=2)
ax.grid(color="#e8e7e2", lw=0.6)
ax.spines[["top", "right"]].set_visible(False)
ax.set_title(f"SPX {d}: SANOS 0.1 implied volatility", fontsize=11)
fig.tight_layout()
```

![SANOS 0.1 implied-volatility surface of SPX](../figures/widb-sanos-surface.png)

Short maturities end where the quoted strikes end: beyond them the call has no time value left and no implied volatility.

### More

- [Time series](pipeline.md#time-series): many days packed into arrays.
- [Interpolation quality](fit-quality.md): how well the surfaces fit, 2005–2025, with run times.
- [Forwards and WRDS data issues](forwards.md): why the fits use `call_bid` / `call_ask`.

## Pages

| Page | Content |
|---|---|
| [Pipeline](pipeline.md) | The daily stages, their settings, the batch command and where results are stored; [data built before 0.4.0](pipeline.md#data-built-before-040) |
| [Interpolation quality](fit-quality.md) | Fit results for SPX, RUT and NDX at three smoothness levels, both option sets |
| [Forwards and data issues](forwards.md) | Implied forwards and discount factors; errors in the WRDS data |
| [Field reference](fields.md) | Every column of the daily rows, the fit statistics and the saved model |
| [Fitting thin names](thin-names.md) | Thin European-exercise index options, cleaned by open interest |
| [Glossary](glossary.md) | Terms used on these pages |
| [WRDS client](client.md) | Access setup and the raw OptionMetrics client |
