"""
openqdata.fred.rates

Download SOFR, EFFR and Treasury rates from FRED.
Requires the ``FRED_API_KEY`` environment variable.
See https://fred.stlouisfed.org/docs/api/api_key.html
"""

from __future__ import annotations

from datetime import date

import polars as pl
import requests

from openqdata import env
from openqdata.fred.client import FREDClient

_fred_cache = FREDClient.locations.raw


def _redact(text: str, secret: str) -> str:
    """Remove ``secret`` from ``text``."""
    return text.replace(secret, "***") if secret else text


def _fetch_fred_series(api_key: str, series_id: str, start: date, end: date) -> pl.DataFrame:
    env.require_live("FRED")
    url = "https://api.stlouisfed.org/fred/series/observations"
    params = {
        "series_id": series_id,
        "api_key": api_key,
        "file_type": "json",
        "observation_start": start.strftime("%Y-%m-%d"),
        "observation_end": end.strftime("%Y-%m-%d"),
    }
    # FRED only accepts the key as a URL parameter. requests quotes the full URL in its exception
    # messages, so failures are re-raised with a redacted message and without the original chain.
    try:
        r = requests.get(url, params=params, timeout=30)
        r.raise_for_status()
        obs = r.json().get("observations", [])
    except requests.exceptions.RequestException as e:
        # The response and request objects also carry the URL, so they are not attached.
        simple = (requests.exceptions.HTTPError, requests.exceptions.ConnectionError, requests.exceptions.Timeout)
        cls = type(e) if isinstance(e, simple) else requests.exceptions.RequestException
        raise cls(f"FRED request for {series_id} failed: {_redact(str(e), api_key)}") from None

    if not obs:
        return pl.DataFrame(
            {"date": pl.Series([], dtype=pl.Date), series_id: pl.Series([], dtype=pl.Float64)}
        )

    df = pl.DataFrame(obs).select(
        pl.col("date").str.strptime(pl.Date, "%Y-%m-%d").alias("date"),
        pl.col("value").alias(series_id),
    )
    df = df.with_columns(
        pl.when(pl.col(series_id) == ".").then(None).otherwise(pl.col(series_id)).alias(series_id)
    ).with_columns(pl.col(series_id).cast(pl.Float64))
    return df


@_fred_cache.cache("0.3", uid=lambda start, end: f"fred/{start}_{end}")
def load_fred_rates(start: str | date, end: str | date) -> pl.DataFrame:
    """
    Download SOFR, EFFR, DGS1MO, DGS3MO, DGS6MO from FRED and return as unscaled floats.

    Adds ``on`` column defined as SOFR when available, otherwise EFFR, otherwise DGS1MO.
    Only returns dates that have at least one observed rate, including zero or negative rates. All rate columns are
    forward-filled so there are no trailing nulls.

    Requires ``FRED_API_KEY`` environment variable.

    Parameters
    ----------
    start : str | date
    end : str | date

    Returns
    -------
    pl.DataFrame
        Columns: date, on, sofr, effr, dgs1mo, dgs3mo, dgs6mo (all Float32, unscaled e.g. 0.05 for 5%)
    """
    start = start if not isinstance(start, str) else date.fromisoformat(start)
    end = end if not isinstance(end, str) else date.fromisoformat(end)
    api_key = FREDClient.api_key()

    series = ["SOFR", "EFFR", "DGS1MO", "DGS3MO", "DGS6MO"]
    dfs = [_fetch_fred_series(api_key=api_key, series_id=s, start=start, end=end) for s in series]

    df = dfs[0]
    for other in dfs[1:]:
        df = df.join(other, on="date", how="full", coalesce=True)

    df = df.sort("date")

    rate_cols = ["sofr", "effr", "dgs1mo", "dgs3mo", "dgs6mo"]
    df = df.with_columns(
        (pl.col("SOFR") / 100.0).cast(pl.Float32).alias("sofr"),
        (pl.col("EFFR") / 100.0).cast(pl.Float32).alias("effr"),
        (pl.col("DGS1MO") / 100.0).cast(pl.Float32).alias("dgs1mo"),
        (pl.col("DGS3MO") / 100.0).cast(pl.Float32).alias("dgs3mo"),
        (pl.col("DGS6MO") / 100.0).cast(pl.Float32).alias("dgs6mo"),
    ).select(["date"] + rate_cols)

    df = df.filter(pl.any_horizontal([pl.col(c).is_not_null() for c in rate_cols]))

    df = df.with_columns(
        pl.when(pl.col("sofr").is_not_null())
        .then(pl.col("sofr"))
        .when(pl.col("effr").is_not_null())
        .then(pl.col("effr"))
        .otherwise(pl.col("dgs1mo"))
        .alias("on")
    )

    df = df.with_columns([pl.col(c).forward_fill() for c in ["on"] + rate_cols]).sort("date")

    return df.select(["date", "on"] + rate_cols)


#: FRED Treasury constant-maturity series and their maturities in years.
TREASURY_SERIES: dict[str, float] = {
    "DGS1MO": 1 / 12, "DGS3MO": .25, "DGS6MO": .5, "DGS1": 1., "DGS2": 2., "DGS3": 3., "DGS5": 5., "DGS7": 7., "DGS10": 10.,
}


@_fred_cache.cache("0.1", uid=lambda start, end: f"treasury/{start}_{end}")
def load_fred_treasury_curve(start: str | date, end: str | date) -> pl.DataFrame:
    """
    Daily US Treasury constant-maturity yields from FRED, 1 month to 10 years.

    Requires the ``FRED_API_KEY`` environment variable.

    Parameters
    ----------
    start, end : str | date
        Inclusive observation range.

    Returns
    -------
    pl.DataFrame
        ``date`` and one ``Float64`` column per series in :data:`TREASURY_SERIES`, as decimals
        (``0.05`` for 5%). These are bond-equivalent par yields as published; missing observations
        (holidays, discontinued tenors) are null. Only dates with at least one observation are kept.
    """
    start = start if not isinstance(start, str) else date.fromisoformat(start)
    end = end if not isinstance(end, str) else date.fromisoformat(end)
    api_key = FREDClient.api_key()
    curve = None
    for series_id in TREASURY_SERIES:
        frame = _fetch_fred_series(api_key=api_key, series_id=series_id, start=start, end=end)
        curve = frame if curve is None else curve.join(frame, on="date", how="full", coalesce=True)
    curve = curve.sort("date").with_columns([(pl.col(c) / 100.).alias(c) for c in TREASURY_SERIES])
    return curve.filter(pl.any_horizontal([pl.col(c).is_not_null() for c in TREASURY_SERIES]))


if __name__ == "__main__":
    from openqdata.cli import run_module

    run_module(globals())
