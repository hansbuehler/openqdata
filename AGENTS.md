# openqdata: instructions for AI agents

Standalone data package for academic research, not an experiment framework or a trading system. Follow [STYLE_GUIDE.md](STYLE_GUIDE.md) for Python style and numerical correctness. Start reading at [docs/index.md](docs/index.md).

## Data

- WRDS/OptionMetrics observations and every cache derived from them are licensed. They never go into Git: no data files, caches, logs with quotes, or outputs in the repository.
- Data live in two configured locations only, `raw` and `processed` (see docs/getting-started.md). Never create another data root, set `OQ_DATA_ROOT` or a `SubDir` to a new directory, or copy data elsewhere.
- Read existing data with `override_cache_mode="cacheonly"` (or `OQ_DATA_CACHE_MODE=cacheonly`). Without it a missing or stale entry is recomputed or downloaded.
- Read WIDB fits with the configuration from `openqdata.widb.arbfree.fit_config(smoothness)`. `MkArbFree(...)` with other settings has a different cache key and finds nothing, or creates a second data set if computed.
- Ask before: downloads from a provider, refits, batch runs, and any `@version` change to cached code. A version change of the fitter or the day pipeline invalidates days of fitting.
- At most four concurrent WRDS connections.

## Code and tests

- Preserve the `openqdata` import namespace.
- Offline tests only; they must never download fixtures. Run `PYTHONDONTWRITEBYTECODE=1 python -m pytest -q -p no:cacheprovider` and `ruff check --select I src tests` before committing.
- Every result-affecting change to a cached function or configuration bumps its `@version` (after asking, see above).

## Long jobs

- Run them detached (on systemd hosts with `systemd-run --user`), with logs and reports outside the Git tree.
- Stop a job by its process group, including worker processes.
- Do not use a GPU without a `gpuctl` allocation on hosts that have it.
