import copy
import json

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")

from fastapi.testclient import TestClient

from design_suite.core.registry import get_tool
from design_suite.ui.app import app

client = TestClient(app)
TOOL = "lightning_risk"


def test_workbench_lists_registered_tools_and_serves_local_assets():
    page = client.get("/")
    assert page.status_code == 200
    assert f'data-tool="{TOOL}"' in page.text
    assert 'id="load-example"' in page.text
    assert 'sandbox="allow-same-origin allow-modals"' in page.text
    assert client.get("/static/workbench.js").status_code == 200
    assert client.get("/static/workbench.css").status_code == 200
    metadata = client.get("/api/tools").json()
    assert any(item["name"] == TOOL and item["standard_code"] == "IEC 62305-2:2010" for item in metadata)


def test_workbench_schema_and_example_follow_registered_models():
    response = client.get(f"/api/schema/{TOOL}")
    assert response.status_code == 200
    assert response.json()["has_example"]
    schema = response.json()["schema"]
    assert schema == get_tool(TOOL).input_schema.model_json_schema()
    assert set(schema["$defs"]["Quantity"]["required"]) == {"value", "unit"}
    assert "ordinary" in schema["$defs"]["Zone"]["properties"]["fire_risk"]["enum"]

    example = client.get(f"/api/example/{TOOL}")
    assert example.status_code == 200
    assert example.json()["refs"]["scenario"] == "protected"
    get_tool(TOOL).request_schema.model_validate(example.json())


def test_workbench_runs_example_with_module_report_and_opaque_refs():
    example = client.get(f"/api/example/{TOOL}").json()
    example["refs"]["external"] = {"name": "<tag>", "enabled": True}
    response = client.post(f"/api/run/{TOOL}", json=example)
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "warning"
    assert len(data["result"]["checks"]) == 4
    assert all(item["passed"] for item in data["result"]["checks"])
    assert data["result"]["refs"] == example["refs"]
    assert "Lightning protection risk assessment" in data["html"]
    assert "Annexure" in data["html"]
    assert "&lt;tag&gt;" in data["html"]
    assert "<tag>" not in data["html"]


def test_workbench_reports_structured_unit_errors_and_mixed_units():
    original = client.get(f"/api/example/{TOOL}").json()
    payload = copy.deepcopy(original)
    length = payload["inputs"]["structure"]["length"]
    original_value = length["value"]
    length["unit"] = "kg"
    invalid = client.post(f"/api/run/{TOOL}", json=payload)
    assert invalid.status_code == 422
    assert invalid.json()["status"] == "error"
    assert any(
        error["loc"] == ["inputs", "structure", "length"]
        for error in invalid.json()["detail"]
    )

    length.update(unit="ft", value=original_value / 0.3048)
    expected = get_tool(TOOL).execute(json.dumps(original)).results.risks.R1
    mixed = client.post(f"/api/run/{TOOL}", json=payload)
    assert mixed.status_code == 200
    assert mixed.json()["result"]["results"]["risks"]["R1"] == pytest.approx(expected)


def test_workbench_treats_compliance_failure_as_a_completed_run():
    example = client.get(f"/api/example/{TOOL}").json()
    example["inputs"].setdefault("tolerable_risks", {})["R1"] = 1e-12
    response = client.post(f"/api/run/{TOOL}", json=example)
    assert response.status_code == 200
    assert response.json()["status"] == "fail"


def test_workbench_malformed_json_and_unknown_tools():
    response = client.post(f"/api/run/{TOOL}", content=b"{", headers={"Content-Type": "application/json"})
    assert response.status_code == 422
    assert response.json()["detail"][0]["type"] == "invalid_json"
    assert client.get("/api/schema/unknown").status_code == 404
    assert client.get("/api/example/unknown").status_code == 404
    assert client.post("/api/run/unknown", json={}).status_code == 404


def test_workbench_handles_another_registered_tool_without_ui_code(monkeypatch):
    from design_suite.core import registry
    from design_suite.core.base import BaseDesignTool
    from design_suite.core.schemas import DesignModel

    class Inputs(DesignModel):
        count: int

    class Results(DesignModel):
        doubled: int

    class FixtureTool(BaseDesignTool[Inputs, Results]):
        tool_name = "fixture_tool"
        tool_version = "1"
        standard_code = "Fixture"
        input_schema = Inputs
        output_schema = Results

        def calculate(self, data):
            return Results(doubled=data.count * 2)

    monkeypatch.setitem(registry._tools, FixtureTool.tool_name, FixtureTool)
    assert 'data-tool="fixture_tool"' in client.get("/").text
    schema = client.get("/api/schema/fixture_tool").json()
    assert not schema["has_example"]
    assert schema["schema"]["required"] == ["count"]
    response = client.post("/api/run/fixture_tool", json={"inputs": {"count": 4}})
    assert response.status_code == 200
    assert response.json()["result"]["results"] == {"doubled": 8}
    assert "doubled" in response.json()["html"]
