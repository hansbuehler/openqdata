"""Reproduce the per-expiry fit figures of the SANOS paper (arXiv:2601.11209v4).

Figures 1 and 6-8 ("initialexample", "example1DTE", "example35DTE", "example1249DTE") each show
one SPX expiry in three panels: call prices, implied volatilities and the implied density, for the
linear (DLV) model and for smoothness eta = 0.06 and 0.25.

Each surface is fitted to the cleaned book of the day within ``|nms_atm| <= 4`` (four ATM-volatility
standard deviations, the original selection's moneyness window), for all expiries up to and including
the plotted one. That surface is free of calendar and strike arbitrage on every fitted expiry; later
expiries are omitted only to keep the fit fast. Output files keep the paper's names, e.g.
``smoothvol_2023-08-04_dte-35DTE_eta-0.25.pdf`` and ``linearvol_2023-08-04_dte-35DTE.pdf``.

DTE in the paper's labels counts calendar days; the PM expiry is used where both exist.

Usage::

    export OQ_DATA_ROOT=/path/to/licensed/widb/data
    python paper/sanos/fig_expiry_fits.py [--out DIR] [--live] [--only 2023-08-04:35]
"""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import (  # noqa: E402
    Market,
    base_parser,
    fit,
    fit_summary,
    load_day,
    output_dir,
    to_market,
)

#: (observation date, calendar days to expiry) as in the paper.
CASES = [("2023-03-29", 1), ("2023-08-04", 35), ("2023-07-18", 1249)]
#: ``None`` is the linear model; the others are the SANOS smoothness eta.
SMOOTHNESS = [None, 0.06, 0.25]
MAX_NMS = 4.0        # |NMS5 at ATM vol| window applied before fitting
NUM_TEST_STRIKES = 201
FDX = 0.001          # x-axis padding in pure-strike units
EPS_DENSITY = -1E-6  # market densities below this are drawn as negative (red)


def _fit_errors(fit_vals: np.ndarray, lo: np.ndarray, hi: np.ndarray) -> np.ndarray:
    """Signed distance outside [lo, hi], relative to the spread (0 inside)."""
    spread = np.maximum(hi - lo, 1E-12)
    return (np.maximum(fit_vals - hi, 0.) + np.minimum(fit_vals - lo, 0.)) / spread


def _error_bars(ax, strikes: np.ndarray, errors: np.ndarray, ylabel: str) -> None:
    largest = float(np.max(np.abs(errors))) if len(errors) else 0.
    if largest <= 1E-6:
        return
    twin = ax.twinx()
    twin.plot(strikes, strikes * 0., ":", color="blue", alpha=0.2)
    twin.bar(strikes, errors, width=0.001, color="blue", alpha=0.2, label="Fit error")
    twin.set_ylim(-largest, largest)
    twin.set_ylabel(ylabel)
    twin.legend(loc="upper right")


def plot_expiry(model, market: Market, t: int, eta: float | None, path: Path) -> None:
    """Draw the three-panel figure for input expiry ``t`` and save it to ``path``."""
    import matplotlib.pyplot as plt

    if t not in list(model.input_index):
        raise LookupError(f"{market.day}: expiry {market.labels[t]} was dropped by the fitter")
    m = list(model.input_index).index(t)
    T = float(market.expiries[t])
    strikes, bids, asks = market.strikes[t], market.bids[t], market.asks[t]
    bid_vols, ask_vols = market.bid_vols[t], market.ask_vols[t]

    fits, fit_vols = model.price(T, strikes, and_vols=True, mode="surface")
    test_k = np.linspace(strikes[0], strikes[-1], NUM_TEST_STRIKES)
    test_c, test_v = model.price(T, test_k, and_vols=True, mode="surface")
    # model grid points inside the quoted range ("fit (extended)")
    mk = np.asarray(model.mstrikes[m])
    mk = mk[(mk >= strikes[0]) & (mk <= strikes[-1])]
    mc = model.price(T, mk, mode="surface")

    # densities: second derivatives on a wider grid of the model and of linearly interpolated mids
    lo, hi = strikes[0] * 0.95, strikes[-1] * 1.05
    dens_k = np.linspace(lo, hi, 4 * NUM_TEST_STRIKES)
    model_q = np.gradient(np.gradient(model.price(T, dens_k, mode="surface"), dens_k, edge_order=2), dens_k, edge_order=2)
    # market density: discrete butterflies of the mid prices at the quoted strikes
    mids = 0.5 * (bids + asks)
    slopes = np.diff(mids) / np.diff(strikes)
    market_k = strikes[1:-1]
    market_q = 2. * np.diff(slopes) / (strikes[2:] - strikes[:-2])

    # previous expiry at the same total variance scale
    prev_vols = None
    if t > 0 and (t - 1) in list(model.input_index):
        T_prev = float(market.expiries[t - 1])
        _, pv = model.price(T_prev, strikes, and_vols=True, mode="surface")
        prev_vols = pv * np.sqrt(T_prev / T)

    kind = "Linear" if eta is None else "Smooth"
    title = f"{kind} fitted expiry {market.cdte[t]} DTE @ {market.day}" + ("" if eta is None else rf" $\eta={eta:.2f}$")
    fig, (axC, axV, axD) = plt.subplots(1, 3, figsize=(18, 4))
    fig.suptitle(title)

    axC.set_title("Calls")
    axC.plot(strikes, bids, "^", color="green", label="bid")
    axC.plot(strikes, asks, "v", color="red", label="ask")
    axC.plot(strikes, fits, ".", color="blue", label="fit (market)")
    axC.plot(mk, mc, "*", color="orange", label="fit (extended)")
    axC.plot(test_k, test_c, ":", color="blue", label="fit (interpolated)")
    axC.set_xlim(strikes[0] - FDX, strikes[-1] + FDX)
    axC.set_xlabel("Strikes")
    axC.legend(loc="lower left")
    _error_bars(axC, strikes, _fit_errors(fits, bids, asks), "Fitting error / spread")

    axV.set_title("Vols")
    axV.plot(strikes, bid_vols, "^", color="green", label="bid")
    axV.plot(strikes, ask_vols, "v", color="red", label="ask")
    axV.fill_between(strikes, bid_vols, ask_vols, color="orange", alpha=0.2, label="bid/ask")
    axV.plot(strikes, fit_vols, ".", color="blue", label="fit (market)")
    axV.plot(test_k, test_v, ":", color="black", label="fit (interpolated)")
    if prev_vols is not None:
        axV.plot(strikes, prev_vols, "2", color="orange", label="previous")
    axV.set_xlim(strikes[0] - FDX, strikes[-1] + FDX)
    finite = np.concatenate([v[np.isfinite(v)] for v in (bid_vols, ask_vols, fit_vols, test_v)])
    pad = 0.05 * (finite.max() - finite.min())
    axV.set_ylim(finite.min() - pad, finite.max() + pad)
    axV.set_xlabel("Strikes")
    axV.legend(loc="lower left")
    _error_bars(axV, strikes, _fit_errors(fit_vols, bid_vols, ask_vols), "Vol fitting error / vol spread")

    axD.set_title("Density")
    axD.plot(dens_k, dens_k * 0., ":", color="black")
    pos = market_q >= EPS_DENSITY
    neg = ~pos
    axD.plot(market_k[pos], market_q[pos], "*:", color="orange", label="market")
    if neg.any():
        axD.plot(market_k[neg], np.zeros(neg.sum()), "*", color="red", label="market (negative)")
    axD.plot(dens_k, model_q, ".-", color="blue", label="interpolated")
    in_range = (dens_k >= strikes[0] - FDX) & (dens_k <= strikes[-1] + FDX)
    top = max(float(model_q[in_range].max()), 1E-6)
    axD.set_xlim(strikes[0] - FDX, strikes[-1] + FDX)
    axD.set_ylim(min(0., float(model_q[in_range].min())) - 0.05 * top,
                 max(top, float(np.minimum(market_q[pos], 2. * top).max(initial=0.))) * 1.05)
    axD.set_xlabel("Strikes")
    axD.legend(loc="upper right")

    fig.tight_layout()
    fig.savefig(path, bbox_inches="tight")
    plt.close(fig)


def main() -> None:
    parser = base_parser(__doc__.split("\n\n")[0])
    parser.add_argument("--only", action="append", default=None, metavar="DATE:DTE",
                        help="Restrict to one case, e.g. 2023-08-04:35. Repeatable.")
    parser.add_argument("--max-nms", type=float, default=MAX_NMS,
                        help=f"Moneyness window |nms_atm| <= MAX_NMS before fitting (default {MAX_NMS:g}; 0 disables).")
    parser.add_argument("--relax-expiry-filter", action="store_true",
                        help="Keep expiries with few traded strikes (needed for 1249 DTE). The day is cleaned "
                             "again from the cached raw day and not stored.")
    args = parser.parse_args()

    import matplotlib
    matplotlib.use("Agg")
    from dataclasses import replace

    from openqdata.widb.day import REDUCED_SET_FILTER

    out = output_dir(args.out)
    fmt = args.format or "pdf"
    cases = CASES if args.only is None else [(s.split(":")[0], int(s.split(":")[1])) for s in args.only]
    expiry_filter = (replace(REDUCED_SET_FILTER, num_min_either_traded=0, num_min_both_traded=0)
                     if args.relax_expiry_filter else REDUCED_SET_FILTER)

    for day_str, cdte in cases:
        d = date.fromisoformat(day_str)
        frame = load_day(d, live=args.live, expiry_filter=expiry_filter)
        if args.max_nms > 0.:
            frame = frame[frame.nms_atm.abs() <= args.max_nms]
        market = to_market(d, frame)
        try:
            t = market.index_of_calendar_dte(cdte)
        except LookupError as error:
            print(f"SKIP {day_str} {cdte} DTE: {error}. REDUCED_SET_FILTER drops expiries with fewer than "
                  "10 traded strikes; try --relax-expiry-filter.")
            continue
        print(f"{day_str}: fitting {market.head(t + 1).num_options} options in {t + 1} expiries; "
              f"plotting {market.labels[t]} ({market.cdte[t]} DTE, {market.bdte[t]:g} business days)", flush=True)
        book = market.head(t + 1)
        for eta in SMOOTHNESS:
            model = fit(book, eta)
            name = (f"linearvol_{day_str}_dte-{cdte}DTE" if eta is None
                    else f"smoothvol_{day_str}_dte-{cdte}DTE_eta-{eta:.2f}")
            plot_expiry(model, book, t, eta, out / f"{name}.{fmt}")
            print(f"  {'linear' if eta is None else f'eta={eta:.2f}'}: {fit_summary(model, book)} -> {name}.{fmt}", flush=True)


if __name__ == "__main__":
    main()
