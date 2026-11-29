# openqdata.widb

WRDS OptionMetrics IvyDB connector (`WIDBClient`) and the WIDB benchmark pipeline, which produces cleaned option data with an arbitrage-free interpolation: `day` (cleaning and enrichment), `arbfree` (fits to the full book and the batch command), `options_filter` (selection of the reduced set), `sanos` (fits to the reduced set), `fitstats` (fit statistics) and `timeseries` (packing).

Documentation: [connectors/widb.md](https://github.com/hansbuehler/openqdata/blob/main/docs/connectors/widb.md)
