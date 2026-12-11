"""Exercise project files, input resolution, and grouped reports through the workbench API."""

import json

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")

from fastapi.testclient import TestClient

from design_suite.core.registry import example_path, get_tool
from design_suite.ui.app import app

client = TestClient(app)


def sheet(identifier, tool, *, draft=None, **fields):
    if draft is None:
        draft = example_path(get_tool(tool)).read_text(encoding="utf-8")
    return {"id": identifier, "name": identifier, "tool": tool, "draft": draft, **fields}


def project(*sheets, **fields):
    return {"id": "project", "name": "Sample <project>", "format_version": 1, "sheets": list(sheets), **fields}


def post(action, payload):
    response = client.post(f"/api/project/{action}", json=payload)
    assert response.status_code == 200, response.text
    return response


def run(value, **selection):
    if not selection:
        selection = {"sheet_ids": [item["id"] for item in value["sheets"]]}
    results = post("run", {"project": value, **selection}).json()
    for item in value["sheets"]:
        if item["id"] in results:
            item["latest"] = results[item["id"]]["latest"]
    return results


def test_project_round_trip_runs_multiple_sheets_and_preserves_incomplete_drafts(tmp_path):
    value = project(
        sheet("east", "lumen_method", heading_id="rooms"),
        sheet("west", "lumen_method", heading_id="rooms"),
        sheet("plant", "pump_head"),
        sheet("draft", "gravity_pipe", draft='{"inputs":'),
        headings=[{"id": "rooms", "name": "Rooms"}],
        selections=[{"id": "issue", "name": "Issue", "heading_ids": ["rooms"]}],
    )
    results = run(value, heading_ids=["rooms"], sheet_ids=["east", "plant"])
    assert list(results) == ["plant", "east", "west"]
    assert all(item["status"] in {"pass", "fail", "warning"} for item in results.values())
    path = tmp_path / "sample.designmcp.json"
    path.write_text(json.dumps(value), encoding="utf-8")
    reopened = post("validate", json.loads(path.read_text(encoding="utf-8"))).json()
    assert reopened["sheets"][3]["draft"] == '{"inputs":'
    assert reopened["selections"][0]["id"] == "issue"
    assert reopened["sheets"][0]["latest"]["result"] == results["east"]["latest"]["result"]
    assert run(reopened, sheet_ids=["draft"])["draft"]["status"] == "error"
    assert client.post("/api/project/validate", json={**value, "format_version": 2}).status_code == 422


def test_shared_link_resolution_override_and_freshness():
    first = sheet("auditorium", "lumen_method", links=[{"path": ["room_length"], "record_id": "geometry"}])
    local = json.loads(first["draft"])["inputs"]["room_length"]
    record = {"id": "geometry", "name": "Auditorium geometry", "kind": "room_geometry",
              "values": {"room_length": {"value": 12, "unit": "m"}}}
    value = project(first, shared=[record], headings=[{"id": "lighting", "name": "Lighting"}])
    result = run(value)["auditorium"]["latest"]
    assert result["effective_request"]["inputs"]["room_length"] == record["values"]["room_length"]
    assert result["provenance"][0]["record_name"] == record["name"]
    effective = post("effective-request", {"project": value, "sheet_ids": ["auditorium"]}).json()
    direct = client.post("/api/run/lumen_method", json=effective).json()["result"]
    assert direct["metadata"]["input_hash"] == result["result"]["metadata"]["input_hash"]
    assert direct["results"] == result["result"]["results"]
    first.update(name="Auditorium revised", heading_id="lighting")
    record["name"] = "Renamed geometry"
    assert post("status", value).json()["auditorium"] == result["result"]["status"]
    record["values"]["room_length"]["value"] = 13
    assert post("status", value).json()["auditorium"] == "stale"
    value["shared"].clear()
    missing = run(value)["auditorium"]["latest"]
    assert missing["result"]["errors"][0]["path"] == ["inputs", "room_length"]
    first["links"][0]["override"] = True
    override = run(value)["auditorium"]["latest"]
    assert override["effective_request"]["inputs"]["room_length"] == local
    assert override["provenance"][0]["override"]
    override["result"]["metadata"]["tool_version"] = "earlier"
    assert post("status", value).json()["auditorium"] == "stale"


def test_report_groups_only_current_coincident_rooms_and_retains_failures():
    def load(identifier, sensible, condition):
        return sheet(identifier, "room_cooling_load", condition_id=condition, draft=json.dumps({"inputs": {
            "internal_gains": [{"name": "Design gain", "sensible_gain": {"value": sensible, "unit": "kW"},
                                "latent_gain": {"value": 0, "unit": "W"}}],
        }}))

    lighting = sheet("Lighting <north>", "lumen_method", id="lighting")
    lighting_inputs = json.loads(lighting["draft"])
    lighting_inputs["inputs"]["installed_grid"] = {"along_length": 1, "along_width": 1}
    lighting["draft"] = json.dumps(lighting_inputs)
    first = load("office", 12, "afternoon")
    second = load("lobby", 3, "afternoon")
    stale = load("stale-room", 91, "afternoon")
    value = project(
        lighting, first, second, stale, load("morning-room", 27, "morning"), load("unassigned", 37, None),
        sheet("invalid", "gravity_pipe", draft="bad"), sheet("distribution", "pump_head"),
        sheet("drain", "gravity_pipe"), sheet("lightning-one", "lightning_risk"), sheet("lightning-two", "lightning_risk"),
        shared=[{"id": key, "name": name, "kind": "outdoor_condition"} for key, name in
                [("afternoon", "Summer afternoon"), ("morning", "Summer morning")]],
    )
    assert run(value)["lighting"]["status"] == "fail"
    stale["draft"] = '{"inputs": {}}'
    html = post("report", {"project": value, "include_ungrouped": True}).text
    assert "Sample &lt;project&gt;" in html and "Lighting &lt;north&gt;" in html
    assert "Coincident room load by design condition" in html
    subtotal = html.split("Coincident room load by design condition", 1)[1].split("</table>", 1)[0]
    assert "Summer afternoon" in subtotal and "<td>15.000</td>" in subtotal
    assert "Summer morning" in subtotal and "<td>27.000</td>" in subtotal
    assert "<td>37.000</td>" not in subtotal and "<td>91.000</td>" not in subtotal
    assert "stale-room (previous run)" in html and "Invalid input or calculation error" in html
    assert "Gravity pipe reaches" in html and "Pump duty by hydraulic path" in html
    assert "Assessed luminaires across current sheets <strong>1</strong>" in html
    assert 'id="sheet-lightning-one-1-references"' in html and 'id="sheet-lightning-two-1-references"' in html
    assert html.lower().count("<!doctype html>") == 1


def test_unit_conversion_uses_pint_and_handles_absolute_temperatures():
    response = client.post("/api/convert", json={"quantity": {"value": 68, "unit": "degF"}, "unit": "degC"})
    assert response.json()["value"] == pytest.approx(20)
    assert client.post("/api/convert", json={"quantity": {"value": 1, "unit": "m"}, "unit": "s"}).status_code == 422
