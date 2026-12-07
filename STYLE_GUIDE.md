# Style guide

## Scope and priorities

- openqdata is a Python 3.12+ package that downloads, cleans, caches and interpolates market data for academic research. It is not a trading system and makes no predictions.
- Correct prices, units, dates, densities and array shapes come before cosmetic cleanup.
- Keep changes focused: do not rewrite unrelated code, and preserve existing notebooks.
- Code runs on Linux and Windows. Install a checkout with `pip install -e '.[test]'`; the source is in `src/openqdata`.

## Python style

- Use Python 3.12 syntax and built-in generics: `list[int]`, `dict[str, np.ndarray]`, `X | None`.
- Annotate public functions, configuration fields and non-obvious return values.
- Use `from __future__ import annotations` in new modules when forward references help.
- Ruff is used for import order only: `ruff check --select I`. No line-length limit and no broad lint cleanup in a focused change.
- Align equal signs across consecutive lines where reasonable.
- Four-space indentation, compact but readable expressions, descriptive snake_case names. Match the local style of the module you edit; do not reformat it.
- Import a name from the package that defines it (`numpy`, not a module that happens to re-export it). Flag unknown imports.
- Prefer keyword-only arguments for configuration-heavy APIs; use positional parameters only where they are natural.

### Filenames and unique labels

- Validate a string that must be a filename with `is_filename` from `cdxcore.util`.
- Turn a unique string that may contain characters invalid in filenames into a filename with `label_unique_filename48_8` from `cdxcore.uniquehash`.
- Build a filename from a configuration and a label with `named_unique_filename48_8(label, config)` from `cdxcore.uniquehash`. Keep large objects such as data frames or arrays out of `config`; key data by the configuration that generated them.

## Validation and invariants

- User and configuration input: `verify_inp(condition, lambda: message)` from `cdxcore.err` (raises `ValueError`), in `__post_init__` for configurations. The message states the invalid value.
- Data and runtime checks: `verify(condition, lambda: message)` from `cdxcore.err` (raises `RuntimeError`) or an explicit exception.
- Internal invariants: `assert`, which `python -O` disables, so never for checks that correctness depends on. Assert array shapes near the operation that establishes them, with expected and actual shapes in the message. Assert generously where it is cheap, for example test that an array is sorted rather than re-sorting it.
- Check finiteness and signs of prices, densities and other sensitive values, in particular before passing them to a solver and when reading its result.
- Normalize densities explicitly and verify the normalization.
- Floor or clamp divisions, logarithms and square roots where the context allows a violation; where it cannot occur, assert or verify instead. Preserve the configured dtype.
- Do not silently change a convention: units, normalization, the option set a statistic is measured on, or the definition of an error.

## Configuration

Parameters of a cached function fall into three groups:

- **Scope:** *what* the function operates on, such as ticker, date or date range. Few, and visible in the file or directory name.
- **Config:** *how* it operates, such as smoothness or number of bins. Grouped in a configuration object whose `str(config)` and hash form part of the file name.
- **Processing:** parameters that do not change the result, such as workers, verbosity or debugging. Excluded from the cache key.

Scope and config together determine the result up to numerical precision.

- Use frozen dataclasses for configurations (`@dataclass(frozen=True)`), without scope fields.
- Give them a short `__str__`: the cache file name is `named_unique_filename48_8(str(config), config)`. That hash skips members whose names start with `_`, so use such members for tiny numerical tolerances and debugging flags.
- Decorate them with `@version` from `cdxcore.version`, listing in `dependencies=` the functions and configurations they depend on.

## Caching

- Cache data-pipeline results with `SubDir.cache` from `cdxcore.subdir`, in a location from `openqdata.env.locations` (`raw` or `processed`), never a hand-made directory.
- Choose the storage format with `fmt`, not pickle: `SubDir.POLARS_PARQUET`, `SubDir.PANDAS_PARQUET`, or `SubDir.PYTREE_HDF5` for native Python and NumPy structures.
- Compute the file name with `uid=` from the scope and config parameters only.
- Include every result-affecting input and versioned dependency in the cache identity.
- Bump the `@version` when a change alters results or how stored results are read, so stale entries are recomputed instead of loaded. A bump of the WIDB fitter or the day pipeline invalidates days of refitting: agree it with the maintainer first.

```python
from cdxcore.subdir import SubDir
from cdxcore.uniquehash import named_unique_filename48_8

from openqdata import env

_cache = env.locations.processed("<source>", fmt=SubDir.PYTREE_HDF5)

@_cache.cache(
    "0.1",
    dependencies=[Config],
    uid=lambda ticker, config, num_workers: f"{ticker}/{named_unique_filename48_8(str(config), config)}",
)
def function(ticker: str, config: Config, num_workers: int) -> dict[str, np.ndarray]:
    ...
```

## Data conventions

- State the basis of every price and date: adjusted or unadjusted for splits and dividends, which day's close or reference spot, quote or trade, calendar or business days.
- Keep units visible in names or documentation: `_k` (thousands), `_m` (millions), business days, annualized values, normalized prices.
- Declare schemas and dtypes of data-frame outputs, and keep them stable.
- Use vectorized NumPy or Polars operations rather than Python loops for large data.
- Use explicit, seeded random generators (`numpy.random.default_rng(seed)`), never the global NumPy state.

## Tests

- `pytest`, under `tests/`, files `test_*.py`. Offline only: build inputs from the synthetic generators or small arrays, never from licensed data or the network.
- Every bug fix gets a regression test that fails on the old code; changed formulas get a mathematical test. Use small deterministic arrays with `pytest.approx`, `numpy.testing` or exact shape checks.
- Cover the edge cases that matter for numerical code: empty inputs, one observation, non-finite values, dtypes, cache identities.
- Run the narrowest test first, then the module, then the suite:

  ```bash
  PYTHONDONTWRITEBYTECODE=1 python -m pytest -q -p no:cacheprovider tests/<module>
  ruff check --select I src tests
  ```

- Do not claim a notebook works unless it, or an equivalent script, was run.

## Documentation and comments

- Public APIs and reusable modules have docstrings, NumPy style for substantial ones.
- Comments explain intent, units, dates, numerical safeguards and non-obvious decisions, not syntax. Keep formulas next to their implementation.
- Update comments and documentation when behaviour changes.

## Change discipline

- Review the complete diff before handing off.
- Preserve public names and cache compatibility unless the task requires a breaking change.
- Change the source, never generated notebook output, backups or cached artifacts.
- Report which checks ran and which could not.
