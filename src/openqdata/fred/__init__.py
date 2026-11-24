"""
openqdata.fred

FRED (Federal Reserve Economic Data) rates.
"""

from openqdata.fred.client import FREDClient
from openqdata.fred.rates import (
    TREASURY_SERIES,
    load_fred_rates,
    load_fred_treasury_curve,
)

__all__ = ["FREDClient", "TREASURY_SERIES", "load_fred_rates", "load_fred_treasury_curve"]
