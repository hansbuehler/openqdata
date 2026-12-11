"""Thin European-exercise index options in 2025 (docs/widb/thin-names.md): cleaning by trades vs open interest, linear/0.1/0.25 fits; statistics only."""
import sys
import warnings

warnings.filterwarnings("ignore")
from datetime import date

import numpy as np
import pandas as pd
from cdxcore.jcpool import JCPool
from cdxcore.verbose import Context

from openqdata.biz_calendar import DateRange
from openqdata.widb import WIDBClient
from openqdata.widb.arbfree import fit_config, fit_model
from openqdata.widb.bad import BAD
from openqdata.widb.day import ExpiryFilter, enrich_day

TICKERS = ["MXEA", "MXEF", "XEO", "DJX", "MRUT", "XND", "XSP"]
FILTERS = {"traded": ExpiryFilter(), "open_interest": ExpiryFilter(liquidity="open_interest", forward_weighting="kernel"),
           "quotes": ExpiryFilter(liquidity="quotes", forward_weighting="kernel")}
FIT = set(sys.argv[1].split(",")) if len(sys.argv) > 1 else set(FILTERS)      # rules to fit; all rules are cleaned

def day(t, secid, d):
    rows = WIDBClient().options(secid, d)
    out = dict(ticker=t, date=d, om_options=len(rows), european_share=float((rows.exercise_style == "E").mean()) if len(rows) else np.nan)
    for name, ef in FILTERS.items():
        try:
            e = enrich_day(t, d, expiry_filter=ef, raise_if_bad_day=False, verbose=Context.quiet)
        except Exception as x:
            out[f"{name}_error"] = f"clean: {type(x).__name__}: {str(x)[:100]}"; continue
        n = 0 if e is None else len(e)
        out.update({f"{name}_pairs": n, f"{name}_kept_pct": 200 * n / max(len(rows), 1),
                    f"{name}_expiries": 0 if not n else int(e.expiry_id.nunique()), f"{name}_max_years": 0. if not n else float(e.tte_y.max())})
        if not n:
            continue
        g = e.groupby("expiry_id").agg(fwd=("fwd", "first"), ref=("fwd_ref", "first"))
        out[f"{name}_fwd_gap_median_bp"] = float(((g.fwd / g.ref - 1).abs() * 1e4).median())
        if name not in FIT:
            continue
        for eta in (0, 0.1, 0.25):
            try:
                s = fit_model(t, d, e, fit_config(eta, timeout_seconds=1800), Context.quiet)["stats"]
                out[f"{name}_{eta:g}_within"] = 100 * (1 - float(s["fraction_outside"]))
                out[f"{name}_{eta:g}_seconds"] = float(s["run_time_expiry"]) + float(s["run_time_surface"])
                out[f"{name}_{eta:g}_fitted_expiries"] = int(s["num_expiries"])
            except Exception as x:
                out[f"{name}_{eta:g}_error"] = f"{type(x).__name__}: {str(x)[:100]}"
    return out

if __name__ == "__main__":
    days = sorted(set(DateRange(date(2025, 1, 2), date(2025, 8, 29), exclude_half_days=False).get_business_days()) - set(BAD.DAYS_ALL))
    pool, res = JCPool(num_workers=12), []
    for t in TICKERS:
        secid = WIDBClient().lookup_secid(t)
        res += [r for _, r in pool.parallel({d: pool.delayed(day)(t, secid, d) for d in days})]
        pd.DataFrame(res).to_csv(f"thin_names_{'_'.join(sorted(FIT))}.csv", index=False); print(t, "done", flush=True)
