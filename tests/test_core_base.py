import hashlib
import json

from pydantic import Field

from design_suite.core.base import BaseDesignTool, DomainError
from design_suite.core.runner import main, run
from design_suite.core.schemas import CalcStep, CheckResult, DesignModel, Message


class TestInputs(DesignModel):
    __test__ = False
    value: int = Field(ge=0)


class Result(DesignModel):
    doubled: int


class DoubleTool(BaseDesignTool[TestInputs, Result]):
    tool_name = "double"
    tool_version = "1.0.0"
    standard_code = "Test standard"
    input_schema = TestInputs
    output_schema = Result

    def check_domain_rules(self, data):
        if data.value == 9:
            raise DomainError("Outside calculation domain")

    def calculate(self, data):
        if data.value == 8:
            raise RuntimeError("test calculation failure")
        return Result(doubled=2 * data.value)

    def diagnostics(self, data, results):
        actual = results.doubled
        checks = [CheckResult(rule="maximum output", actual=actual, limit=10, unit="1", passed=actual <= 10)]
        warnings = [Message(code="zero", message="Zero input")] if not data.value else []
        return checks, [CalcStep(label="double", formula="2 × value", value=actual, unit="1")], warnings


def test_execute_returns_typed_result_and_hash():
    tool = DoubleTool()
    refs = {"building": "A", "source": [None, {"nested": [123, False]}]}
    result = tool.execute(json.dumps({"inputs": {"value": 5}, "refs": refs}))
    assert result.status == "pass"
    assert result.refs == refs
    assert result.results == Result(doubled=10)
    assert result.steps[0].value == 10
    assert result.metadata.timestamp.utcoffset().total_seconds() == 0
    assert result.metadata.input_hash == hashlib.sha256(b'{"value":5}').hexdigest()
    assert tool.execute('{"inputs": {"value":5}}').metadata.input_hash == result.metadata.input_hash


def test_status_and_validation_envelopes():
    tool = DoubleTool()
    for value, status, code in [
        (0, "warning", None), (6, "fail", None), (9, "error", "domain_error"),
        (8, "error", "calculation_error"), (-1, "error", "greater_than_equal"),
    ]:
        result = tool.execute(json.dumps({"inputs": {"value": value}, "refs": {"id": "same"}}))
        assert result.status == status
        assert result.refs == {"id": "same"}
        if code:
            assert result.results is None
            assert result.errors[0].code == code
    malformed = tool.execute("{")
    assert malformed.status == "error"
    assert malformed.metadata.input_hash is None
    assert malformed.errors[0].code == "invalid_json"


def test_batch_isolates_validation_and_calculation_failures(monkeypatch):
    monkeypatch.setattr("design_suite.core.runner.get_tool", lambda _: DoubleTool())
    raw = '[{"inputs":{"value":8}},null,{"inputs":{"value":1e999}},{"inputs":{"value":1}}]'
    batch = run("double", raw)
    assert [item.status for item in batch] == ["error", "error", "error", "pass"]
    assert batch[2].errors[0].code == "invalid_json_value"
    assert batch[3].results.doubled == 2


def test_cli_list_and_schema(capsys):
    assert main(["list"]) == 0
    assert "lightning_risk" in capsys.readouterr().out.splitlines()
    assert main(["schema", "lightning_risk"]) == 0
    schema = json.loads(capsys.readouterr().out)
    assert set(schema["input"]["properties"]) == {"refs", "inputs"}
    assert "LightningRiskOutput" in schema["output"]["$defs"]
