"""Reproduce the full-surface fit figures of the SANOS paper (arXiv:2601.11209v4).

Figures "fullfit" (1/6 to 6/6) show a SANOS surface with smoothness eta = 0.25 fitted to SPX on
2025-05-06, one panel per expiry, eight panels per page. This script follows the original analysis
that produced them:

1. clean and enrich the day with the trade-rule cleaning of the original analysis: default ``RawDayFilter`` and ``REDUCED_SET_FILTER``
   (expiries need traded strikes; spread-weighted forward);
2. fit the linear arbitrage-free surface ``MkArbFree()`` per expiry and across expiries;
3. select options with ``OptionsFilter``, capped at 1,000 options closest to ATM (the paper's
   count; ``--max-options`` changes it);
4. fit ``MkArbFree(smoothness=0.25, surface_expiry_linear=True)`` to the selected quotes and plot
   bid, ask and fitted implied volatilities per expiry.

The paper reports 48 expiries from 1 to 657 business days, 91.4% of options fitted within
bid/ask, a median error of 21% of half-spread for the others, and a sub-second fit.

Output files keep the paper's names ``all-1.png``, ``all-2.png``, ...

Usage::

    export OQ_DATA_ROOT=/path/to/licensed/widb/data
    python paper/sanos/fig_full_fit.py [--out DIR] [--live] [--date 2025-05-06] [--max-options 1000]
"""
from __future__ import annotations

import math
import sys
from datetime import date
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import base_parser, fit, fit_summary, load_day, output_dir, to_market  # noqa: E402

DAY = "2025-05-06"
ETA = 0.25
MAX_OPTIONS = 1000
PANELS_PER_PAGE = (2, 4)


def select_options(d: date, *, live: bool, max_options: int) -> pd.DataFrame:
    """Clean, fit linearly without arbitrage, then apply ``OptionsFilter``, as the original analysis did."""
    from cdxcore.verbose import Context

    from openqdata.arbfree.arbfree import MkArbFree
    from openqdata.widb.arbfree import mk_arb_free_day
    from openqdata.widb.day import REDUCED_SET_FILTER, RawDayFilter
    from openqdata.widb.options_filter import OptionsFilter, filter_options_day

    raw_day_filter, expiry_filter, linear = RawDayFilter(), REDUCED_SET_FILTER, MkArbFree()
    enriched = load_day(d, live=live, expiry_filter=expiry_filter)
    # The linear fit is computed from the cached enriched day; it never downloads.
    linear_rows = mk_arb_free_day("SPX", d, enriched_data=enriched, raw_day_filter=raw_day_filter,
                                  expiry_filter=expiry_filter, mk_arb_free=linear,
                                  override_cache_mode="off", verbose=Context.quiet)
    return filter_options_day("SPX", d, source_data=linear_rows, raw_day_filter=raw_day_filter,
                              expiry_filter=expiry_filter, mk_arb_free=linear,
                              options_filter=OptionsFilter(normalize=False, max_num_options=max_options),
                              verbose=Context.quiet)


def plot_pages(model, market, out: Path, fmt: str) -> list[Path]:
    import matplotlib.pyplot as plt

    rows, cols = PANELS_PER_PAGE
    per_page = rows * cols
    paths = []
    for page in range(math.ceil(len(market.expiries) / per_page)):
        fig, axs = plt.subplots(rows, cols, figsize=(5 * cols, 4 * rows), squeeze=False)
        for slot, ax in enumerate(axs.flat):
            t = page * per_page + slot
            if t >= len(market.expiries):
                ax.axis("off")
                continue
            k = market.strikes[t]
            _, fit_vols = model.price(float(market.expiries[t]), k, and_vols=True, mode="surface")
            ax.plot(k, market.bid_vols[t], "^-", color="green", label="Bid")
            ax.plot(k, market.ask_vols[t], "v-", color="red", label="Ask")
            ax.plot(k, fit_vols, "*:", color="orange", label=f"{ETA:.2f}-smooth Fit")
            ax.set_title(f"Market Fit {market.day}\nExpiry #{t} {market.bdte[t]:.1f}d")
            ax.set_xlabel("Pure Strike")
            ax.set_ylabel("Implied Volatility")
            ax.legend()
        fig.tight_layout()
        path = out / f"all-{page + 1}.{fmt}"
        fig.savefig(path, bbox_inches="tight", dpi=150)
        plt.close(fig)
        paths.append(path)
    return paths


def main() -> None:
    parser = base_parser(__doc__.split("\n\n")[0])
    parser.add_argument("--date", default=DAY, help=f"Observation date (default {DAY}).")
    parser.add_argument("--max-options", type=int, default=MAX_OPTIONS,
                        help=f"OptionsFilter cap (default {MAX_OPTIONS}, as in the paper).")
    args = parser.parse_args()

    import matplotlib
    matplotlib.use("Agg")

    out = output_dir(args.out)
    d = date.fromisoformat(args.date)
    market = to_market(d, select_options(d, live=args.live, max_options=args.max_options))
    print(f"{d}: {market.num_options} options in {len(market.expiries)} expiries, "
          f"{market.bdte.min():g} to {market.bdte.max():g} business days", flush=True)
    model = fit(market, ETA)
    print(f"eta={ETA}: {fit_summary(model, market)}", flush=True)
    for path in plot_pages(model, market, out, args.format or "png"):
        print(f"  -> {path.name}")


if __name__ == "__main__":
    main()
