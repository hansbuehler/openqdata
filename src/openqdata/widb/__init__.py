"""
WRDS Option Metric Ivy DB Data Module
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

Key entry points:

* :class:`WIDBClient`: main client for accessing cached raw WIDB data.
* :func:`collect_raw_day`: basic filtering and cleaning of raw daily WIDB data.
* :func:`enrich_day`: computation of implied forwards, implied vols, and greeks
* :func:`mk_arb_free_day` and :func:`fit_sanos_day`: arbitrage-free fits, linear or SANOS, to the full book and to the reduced set.
  Strikes, and whole expiries, which cannot be fitted within bid/ask are masked or dropped.
"""

from openqdata import env, SubDir, Context, version#NOQA
from openqdata.widb.client import WIDBClient, interpolate_zero_curve

__all__ = ["WIDBClient", "interpolate_zero_curve"]

_locations_widb = WIDBClient.locations

class _cli_defaults:
    period = ("2005-01-01", "2025-09-01") #: Default start and end date for CLI commands.
    workers = 4 #: Default number of workers for CLI commands.


