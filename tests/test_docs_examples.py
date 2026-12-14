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
