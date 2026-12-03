# openqdata: instructions for AI agents

Data package for academic research: download, clean, cache and interpolate market data. Not a trading system. Follow [STYLE_GUIDE.md](STYLE_GUIDE.md) for Python style and numerical correctness. Start reading at [docs/index.md](docs/index.md).

## Data

- Data from every provider (WRDS/OptionMetrics, Massive, Yahoo Finance, FRED, Cboe) are licensed, and so are caches built from them. They never go into Git: no data files, caches or logs with observations. Figures and summary statistics for the documentation are fine.
- Data live in the two configured locations, `raw` and `processed` (see docs/getting-started.md). Do not create another data root, point `OQ_DATA_ROOT` or a `SubDir` elsewhere, or copy data.
- Cached functions compute what they need: a missing or outdated entry is downloaded or recomputed and stored. Use this; call the functions rather than reading files. Pass `override_cache_mode="cacheonly"` only to check what is stored without triggering any work.

### WRDS / WIDB

- Read and compute WIDB fits with the configuration from `openqdata.widb.arbfree.fit_config(smoothness)`. `MkArbFree(...)` with other settings has a different cache key and starts a second data set.
- Fitting the full WIDB history takes a day or more. Agree with the maintainer before refitting it, and before any `@version` change to the fitter (`MkArbFree`) or the day pipeline, which makes the next read refit every day.
- At most four concurrent WRDS connections.

## Code and tests

- Preserve the `openqdata` import namespace.
- Offline tests only; they must never download data. Run `PYTHONDONTWRITEBYTECODE=1 python -m pytest -q -p no:cacheprovider` and `ruff check --select I src tests` before committing.
- Every result-affecting change to a cached function or configuration bumps its `@version`.

## Long jobs

- Run them detached, with logs and reports outside the Git tree.
- Stop a job by its process group, including worker processes.
