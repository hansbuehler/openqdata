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
