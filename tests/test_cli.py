import importlib
import json
import sys
from datetime import date, datetime
from pathlib import Path

import pytest

from openqdata.cli import run_module


def _run(monkeypatch, function, arguments):
    monkeypatch.setattr(sys, "argv", ["example", *arguments])
    run_module({"__name__": function.__module__, function.__name__: function})


def _exit_message(capsys, monkeypatch, function, arguments) -> str:
    with pytest.raises(SystemExit) as result:
        _run(monkeypatch, function, arguments)
    assert result.value.code == 2
    return capsys.readouterr().err


def test_cli_accepts_json_and_prints_result(monkeypatch, capsys):
    def add(left: int, right: int) -> int:
        return left + right
    _run(monkeypatch, add, ["add", "--params", '{"left": 2, "right": 3}'])
    assert capsys.readouterr().out.strip() == "5"


def test_cli_coerces_iso_strings_for_date_annotations(monkeypatch, capsys):
    def stamp(day: date, at: datetime, label: str) -> str:
        return f"{day!r}|{at!r}|{label!r}"
    _run(monkeypatch, stamp, ["stamp", "--params", '{"day": "2025-01-02", "at": "2025-01-02T09:30:00", "label": "2025-01-02"}'])
    # Only date/datetime-annotated parameters are converted; plain strings stay strings.
    assert capsys.readouterr().out.strip() == (
        "datetime.date(2025, 1, 2)|datetime.datetime(2025, 1, 2, 9, 30)|'2025-01-02'"
    )


def test_cli_rejects_non_object_arguments(monkeypatch, capsys):
    def example():
        raise AssertionError("Must validate parameters before execution")
    message = _exit_message(capsys, monkeypatch, example, ["example", "--params", "[]"])
    assert "error: --params must contain a JSON object" in message


def test_cli_rejects_unknown_parameter(monkeypatch, capsys):
    def example(day: date):
        raise AssertionError("Must validate parameters before execution")
    message = _exit_message(capsys, monkeypatch, example, ["example", "--params", '{"day": "2025-01-02", "bogus": 1}'])
    assert "error: got an unexpected keyword argument 'bogus'" in message


def test_cli_rejects_invalid_iso_date(monkeypatch, capsys):
    def example(day: date):
        raise AssertionError("Must validate parameters before execution")
    message = _exit_message(capsys, monkeypatch, example, ["example", "--params", '{"day": "2025-13-01"}'])
    assert "error: month must be in 1..12" in message


def test_cli_refuses_output_inside_checkout(monkeypatch, capsys):
    def example():
        raise AssertionError("Must validate output before execution")
    output  = Path(__file__).parents[1] / "output.json"
    message = _exit_message(capsys, monkeypatch, example, ["example", "--output", str(output)])
    assert "error: Store generated output outside the Git checkout" in message
    assert not output.exists()


def test_cli_refuses_unknown_output_suffix(monkeypatch, capsys, tmp_path):
    def example():
        raise AssertionError("Must validate output before execution")
    message = _exit_message(capsys, monkeypatch, example, ["example", "--output", str(tmp_path / "out.txt")])
    assert "error: Output must end in .parquet, .csv or .json" in message


def test_cli_writes_json_output(monkeypatch, capsys, tmp_path):
    def summary(day: date) -> dict:
        return {"day": day, "values": [1, 2]}
    output = tmp_path / "nested" / "x.json"
    _run(monkeypatch, summary, ["summary", "--params", '{"day": "2025-01-02"}', "--output", str(output)])
    assert capsys.readouterr().out == ""
    # Dates are serialised with str(); the parent directory is created.
    assert json.loads(output.read_text()) == {"day": "2025-01-02", "values": [1, 2]}


class ExampleClient:
    def __init__(self, factor: int = 1):
        self.factor = factor

    def scale(self, value: int) -> int:
        return self.factor * value

    def api_key(self):
        raise AssertionError("Credential helpers must not be exposed")


def _run_client(monkeypatch, arguments):
    monkeypatch.setattr(sys, "argv", ["example", *arguments])
    run_module({"__name__": ExampleClient.__module__, "ExampleClient": ExampleClient})


def test_cli_runs_client_method_with_init_params(monkeypatch, capsys):
    _run_client(monkeypatch, ["ExampleClient.scale", "--init-params", '{"factor": 3}', "--params", '{"value": 7}'])
    assert capsys.readouterr().out.strip() == "21"


def test_cli_rejects_non_object_init_params(monkeypatch, capsys):
    with pytest.raises(SystemExit) as result:
        _run_client(monkeypatch, ["ExampleClient.scale", "--init-params", "[3]", "--params", '{"value": 7}'])
    assert result.value.code == 2
    assert "error: --init-params must contain a JSON object" in capsys.readouterr().err


def test_cli_hides_client_credential_method(monkeypatch, capsys):
    with pytest.raises(SystemExit) as result:
        _run_client(monkeypatch, ["ExampleClient.api_key"])
    assert result.value.code == 2
    assert "invalid choice: 'ExampleClient.api_key'" in capsys.readouterr().err


@pytest.mark.parametrize("module,expected", [
    ("openqdata.fred.client", "FREDClient.fetch_series"),
    ("openqdata.massive.client", "MassiveClient.fetch_bars"),
    ("openqdata.widb.client", "WIDBClient.options"),
])
def test_cli_does_not_expose_credential_helpers(monkeypatch, capsys, module, expected):
    namespace = vars(importlib.import_module(module))
    monkeypatch.setattr(sys, "argv", ["example", "--help"])
    with pytest.raises(SystemExit) as result:
        run_module(namespace)
    assert result.value.code == 0
    listed = capsys.readouterr().out
    assert expected in listed
    for helper in ("api_key", "get_token", "credentials", "connect"):
        assert f"Client.{helper}" not in listed


def test_cli_does_not_expose_massive_session_helpers(monkeypatch, capsys):
    namespace = vars(importlib.import_module("openqdata.massive.client"))
    monkeypatch.setattr(sys, "argv", ["example", "--help"])
    with pytest.raises(SystemExit):
        run_module(namespace)
    listed = capsys.readouterr().out
    assert "MassiveClient.fetch_bars" in listed
    assert "MassiveClient.get_rest_client" not in listed
    assert "MassiveClient.get_session" not in listed


def test_cli_coerces_optional_dates_but_not_string_unions(monkeypatch, capsys):
    def stamp(day: date | None = None, at: datetime | None = None, either: date | str | None = None) -> str:
        return f"{day!r}|{at!r}|{either!r}"
    _run(monkeypatch, stamp, ["stamp", "--params", '{"day": "2025-01-02", "at": "2025-01-02T09:30:00", "either": "2025-01-02"}'])
    assert capsys.readouterr().out.strip() == "datetime.date(2025, 1, 2)|datetime.datetime(2025, 1, 2, 9, 30)|'2025-01-02'"


def test_cli_runs_a_client_method_with_an_optional_date(monkeypatch, capsys, synthetic_massive):
    namespace = vars(importlib.import_module("openqdata.massive.client"))
    monkeypatch.setattr(sys, "argv", ["example", "MassiveClient.option_contract_overview",
                                      "--params", '{"opt_ticker": "O:SPY240102C00475000", "as_of": "2024-01-02"}'])
    run_module(namespace)
    assert "O:SPY240102C00475000" in capsys.readouterr().out


@pytest.mark.parametrize("kind", ["pandas", "polars"])
def test_cli_writes_data_frames_as_json_records(monkeypatch, capsys, tmp_path, kind):
    import pandas as pd
    import polars as pl
    rows = {"day": [date(2025, 1, 2), date(2025, 1, 3)], "value": [1.5, 2.5], "name": ["a", "b"]}
    def table() -> object:
        return pd.DataFrame(rows) if kind == "pandas" else pl.DataFrame(rows)
    output = tmp_path / "table.json"
    _run(monkeypatch, table, ["table", "--output", str(output)])
    records = json.loads(output.read_text())
    assert [r["value"] for r in records] == [1.5, 2.5] and [r["name"] for r in records] == ["a", "b"]
    assert [str(r["day"])[:10] for r in records] == ["2025-01-02", "2025-01-03"]
    back = pd.read_json(output, orient="records") if kind == "pandas" else pl.read_json(output)
    assert list(back["value"]) == [1.5, 2.5] and len(back) == 2


def test_cli_json_keeps_a_meaningful_pandas_index(monkeypatch, capsys, tmp_path):
    import pandas as pd
    # like a Yahoo price history: the dates are the index
    prices = pd.DataFrame({"Close": [1.5, 2.5]}, index=pd.DatetimeIndex(["2025-01-02", "2025-01-03"], name="Date"))
    def history() -> object:
        return prices
    output = tmp_path / "history.json"
    _run(monkeypatch, history, ["history", "--output", str(output)])
    records = json.loads(output.read_text())
    assert [r["Date"][:10] for r in records] == ["2025-01-02", "2025-01-03"] and [r["Close"] for r in records] == [1.5, 2.5]
    back = pd.read_json(output, orient="records", convert_dates=["Date"]).set_index("Date")
    pd.testing.assert_frame_equal(back, prices, check_freq=False, check_index_type=False)
