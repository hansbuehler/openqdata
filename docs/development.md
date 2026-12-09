# Development

openqdata is research software for academic use. Contributions follow [STYLE_GUIDE.md](https://github.com/hansbuehler/openqdata/blob/main/STYLE_GUIDE.md): correct prices, units and dates come first, and every cache-affecting change bumps its `@version`.

## Offline tests

```sh
PYTHONDONTWRITEBYTECODE=1 python -m pytest -q -p no:cacheprovider
```

The suite forces `OQ_DATA_TEST_MODE=1`, reads fixtures from `tests/stored_data`, blocks network access, and writes caches only beneath pytest's temporary directory. Its inputs are synthetic: `tests/stored_data/synthetic_widb.py` builds WIDB-shaped markets from an independent Black–Scholes formula, and `synthetic_massive.py` builds Massive payloads. Provider retrieval is replaced; cleaning, fitting, filtering and packing run normally.

CI runs the suite on Python 3.12, 3.13 and 3.14 (`.github/workflows/tests.yml`), and the import order with `ruff check --select I src tests`.

To add a test: put it under `tests/<subpackage>/test_*.py`, build its inputs from the synthetic generators or small arrays, and never read licensed data or a network resource.

### WIDB pipeline tests

`tests/widb/test_pipeline.py` covers cleaning, enrichment, the linear and smooth fits, the reduced-set selection, model round trips, the batch command, the fit statistics and time-series packing. They test behaviour that does not depend on the solver's exact optimum: rejection rules, masks, mass and calendar feasibility, error definitions and cache identities.

```sh
PYTHONDONTWRITEBYTECODE=1 python -m pytest -q -p no:cacheprovider tests/widb tests/arbfree
```

### Documentation

```sh
python -m pip install -e '.[docs]'
sphinx-build -W --keep-going docs /path/outside/git/docs-html
```

CI builds the documentation the same way and fails on any warning. A second CI job installs every direct dependency at the lowest version `pyproject.toml` allows (`uv pip install --resolution lowest-direct`) and runs the tests. `tests/test_docs_examples.py` runs the [guided walk](arbfree.md#guided-walk-fit-and-visualize) of the arbitrage-free surfaces page and the synthetic notebook `arbfree/notebooks/viz_bs.ipynb`, and checks the WIDB plotting examples on synthetic fits. Examples that download from a provider are not run by the tests.

### Commit hook

The tracked `.githooks/pre-commit` runs the full offline suite against the working tree, using the active environment's `python`. It creates and removes its own scratch directory beneath `${TMPDIR:-/tmp}/openqdata/`; it never downloads fixtures or installs dependencies.

```sh
git config core.hooksPath .githooks
git hook run pre-commit
```

Activate the environment containing `.[test]` first, or select its interpreter explicitly:

```sh
OPENQDATA_TEST_PYTHON=/path/to/environment/bin/python git hook run pre-commit
```

The hook is configured locally for this checkout; other clones can opt in with the command above. It does not replace the Python-version CI matrix. To disable this checkout's hook configuration, use `git config --unset core.hooksPath`.

## Live validation

Live checks are run manually against real provider accounts, with an isolated environment and a fresh external data root. They are never part of the offline suite.

- **Downloads:** FRED, Cboe VIX, Yahoo prices, Massive (every supported endpoint and aggregate timespan, with pagination) and WRDS IvyDB.
- **Processing:**
  - Massive trade/quote filtering and alignment, and contract filtering.
  - The WIDB stages: raw collection, enrichment, arbitrage-free fitting, option filtering, time-series packing and surface fitting.
  - Ticker calendars.
- **Cache replay:** a second process with network access blocked replays every output from the cache and checks it against the live run.
- **Python 3.14:** the WIDB results on Python 3.14 are checked against Python 3.13. On 3.14, authentication uses `.pgpass`.

Reports and logs stay outside the Git tree. Credentials are never written into reports.

## Releases

See [releasing](releasing.md). Changes are listed in [CHANGELOG.md](https://github.com/hansbuehler/openqdata/blob/main/CHANGELOG.md).
