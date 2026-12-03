"""Runs the offline example of docs/getting-started.md so it cannot drift from the code."""

import re
from pathlib import Path

DOC = Path(__file__).resolve().parents[1] / "docs" / "getting-started.md"


def _first_example() -> str:
    text = DOC.read_text(encoding="utf-8")
    section = text.split("## A first example, without any data", 1)[1].split("\n## ", 1)[0]
    blocks = re.findall(r"```python\n(.*?)```", section, flags=re.S)
    assert len(blocks) == 1
    return blocks[0]


def test_getting_started_example_runs(capsys):
    namespace: dict = {}
    exec(compile(_first_example(), str(DOC), "exec"), namespace)
    out = capsys.readouterr().out
    assert "100.0% of quotes within bid/ask" in out
    assert namespace["vols"].shape == (1, 3)
