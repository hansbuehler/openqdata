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
