"""Runs the offline guided walk of docs/arbfree.md so it cannot drift from the code."""

import re
from pathlib import Path

import matplotlib

DOC = Path(__file__).resolve().parents[1] / "docs" / "arbfree.md"


def _walk() -> str:
    text = DOC.read_text(encoding="utf-8")
    section = text.split("## Guided walk", 1)[1].split("\n## ", 1)[0]
    blocks = re.findall(r"```python\n(.*?)```", section, flags=re.S)
    assert len(blocks) == 7                        # imports and six steps
    return "\n".join(blocks)


def test_arbfree_guided_walk_runs(capsys):
    matplotlib.use("Agg")
    namespace: dict = {}
    exec(compile(_walk(), str(DOC), "exec"), namespace)
    out = capsys.readouterr().out
    assert "linear: 100.0% within bid/ask" in out and "SANOS 0.1: 100.0% within bid/ask" in out
    assert namespace["vols"].shape == (3, 5)


def test_synthetic_notebook_runs():
    """arbfree/notebooks/viz_bs.ipynb needs no data: run its code cells in order."""
    import json
    path = DOC.parents[1] / "src" / "openqdata" / "arbfree" / "notebooks" / "viz_bs.ipynb"
    cells = [c for c in json.loads(path.read_text(encoding="utf-8"))["cells"] if c["cell_type"] == "code"]
    matplotlib.use("Agg")
    namespace: dict = {"display": lambda *a, **k: None}
    for i, cell in enumerate(cells):
        source = "".join(cell["source"])
        source = "\n".join(line for line in source.splitlines() if not line.lstrip().startswith(("%", "!")))   # notebook magics
        exec(compile(source, f"{path.name} cell {i}", "exec"), namespace)


def test_upgrade_recipe_fits_every_cleaned_day_on_both_option_sets():
    """Every ticker and period cleaned by the pre-0.3.4 upgrade recipe in docs/widb/pipeline.md is refitted on both option sets."""
    text = (DOC.parent / "widb" / "pipeline.md").read_text(encoding="utf-8")
    recipe = re.findall(r"```sh\n(.*?)```", text.split("## Upgrading a copy built before 0.3.4", 1)[1], flags=re.S)[0]

    def scope(line):
        tickers = re.findall(r"\b(SPX|RUT|NDX)\b", line)
        period = re.search(r"--period (\S+) (\S+)", line)
        start, end = (period.group(1), period.group(2)) if period else (re.search(r"--date (\S+)", line).group(1),) * 2
        return {(t, start, end) for t in tickers}

    lines = [line for line in recipe.splitlines() if line.startswith("python -m openqdata.widb.")]
    cleaned = set().union(*(scope(line) for line in lines if "widb.day" in line))
    fitted = {population: set().union(*(scope(line) for line in lines if "widb.arbfree" in line and f"--population {population}" in line))
              for population in ("all", "flt")}
    # a day cleaned alone (no --refresh) is new: it must be fitted, on its own or within a refreshed period
    def covered(item, fits):
        t, start, end = item
        return any(ft == t and fs <= start and end <= fe for ft, fs, fe in fits)
    for population, fits in fitted.items():
        assert all(covered(item, fits) for item in cleaned), (population, sorted(item for item in cleaned if not covered(item, fits)))
    # the old copy is cleaned and its full book fitted with the trade rule
    assert all("$TRADED" in line for line in lines if "widb.day" in line or "--population all" in line)
