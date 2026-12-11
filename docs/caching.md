# Caching, test mode and commands

## Caching

Cached functions in openqdata use `cdxcore`'s `SubDir.cache`. Each cache entry is identified by two kinds of arguments:

- **Scope** arguments say *what* is computed, for example the ticker and the date. They appear directly in the file path.
- **Configuration** arguments say *how* it is computed. They are frozen dataclasses such as `RawDayFilter`, `ExpiryFilter`, `MkArbFree` or `OptionsFilter`, and they enter the path as a short label plus a hash.

Operational arguments, such as worker pools, verbosity and timeouts, do not affect the key.

Every cached function and configuration also carries a `@version`. Changing that version, or the version of anything it declares as a dependency, makes the existing entries stale. What happens then depends on the cache mode:

- In mode `on` (the default) a read **deletes the stale entry and recomputes it**, which can mean downloading from the provider or refitting for an hour.
- In mode `cacheonly` the read raises instead.

So analysis of existing data should read with `cacheonly`, and a version change to the WIDB fitter (`MkArbFree`) or the day pipeline invalidates days of refitting; it is decided deliberately, not as a side effect.

Pass `override_cache_mode=...` to a cached function, or set `cache_mode`/`OQ_DATA_CACHE_MODE` globally:

| Mode | Behaviour |
|---|---|
| `on` | Read a compatible entry, or compute and write it (the default). |
| `off` | Compute without reading or writing. |
| `update` | Compute and overwrite. |
| `readonly` | Read if present; compute without writing otherwise. |
| `cacheonly` | Read only. Raise on a missing or incompatible entry; never download or compute. |
| `gen`, `clear` | Advanced `cdxcore` modes; see its documentation. |

A cached function identifies its inputs by scope and configuration, not by the content of a frame you pass in. If you pass an edited frame, use `override_cache_mode="off"` so that an existing entry cannot override your edits.

## Package, method and cache versions

Three different version numbers appear in openqdata:

- **Package version**, for example 0.3.4: the release on PyPI (`openqdata.__version__`). It changes with every release, of code or documentation.
- **Method version**, for example 1.0: the version of the WIDB benchmark data's method, the cleaning rules and fit settings that define the published data set. Releases before 0.4.0 produce version 1.0, which cleans the full book by traded strikes; see [version 1.0 and its shortcomings](widb/pipeline.md#version-10-and-its-shortcomings).
- **Cache version**: the `@version` of each cached function or configuration, as described above. It decides whether a stored result is still valid. A change of a cache version makes the next read recompute the affected results; a package release need not change any cache version.

## Test mode

Set `OQ_DATA_TEST_MODE=1` to read only from existing fixture caches:

- Every cached call runs in `cacheonly` mode.
- Every provider entry point (`require_live`) refuses to run.
- `OQ_DATA_TEST_ROOT` must point to a directory that contains `raw/` and `processed/`.

The offline test suite uses this mode. Generating fixtures is always a separate, explicit live operation with an external data root.

## Commands

Processing modules and client modules can be run from the command line:

```sh
python -m openqdata.fred.rates --help
python -m openqdata.widb.day --help
python -m openqdata.massive --help
```

Public functions take keyword arguments as JSON through `--params`. Client methods are invoked as `Client.method`, with optional constructor arguments in `--init-params`. Credential helpers are never exposed. Dates are ISO strings.

```sh
python -m openqdata.fred.rates load_fred_rates \
    --params '{"start":"2022-01-01","end":"2022-02-01"}' \
    --output /tmp/rates.parquet
```

Outside test mode, this can download data. `--output` must be outside the Git working tree. Some modules, such as `openqdata.widb.day` and `openqdata.widb.arbfree`, have their own batch commands. Configuration dataclasses and numerical classes are Python APIs only.
