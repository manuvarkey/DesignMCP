"""Summarize current calculation snapshots in common engineering units."""

from math import fsum, isclose

from .projects import Request, SharedRecord, Sheet, Snapshot
from .units import Quantity


def _quantity(data: dict, key: str, unit: str) -> float:
    return Quantity.model_validate(data[key]).to(unit)


def _cooling_condition(sheet: Sheet, records: dict[str, SharedRecord], request: Request) -> tuple[str | None, str]:
    record = records.get(sheet.condition_id)
    if record is None or record.kind != "outdoor_condition":
        return None, "Unassigned design condition"
    air = request["inputs"].get("outdoor_air") or {}
    for field, value in record.values.items():
        if value is None or field not in air:
            continue
        matches = air[field] == value
        if field == "outdoor_dry_bulb":
            matches = isclose(_quantity(air, field, "degC"), _quantity(record.values, field, "degC"), abs_tol=1e-10)
        if not matches:
            return None, f"Differs from {record.name}"
    return record.id, record.name


def project_schedules(snapshots: list[tuple[Sheet, Snapshot]], records: dict[str, SharedRecord]) -> dict:
    """Build schedules from current, validated snapshots in the selected sheet order."""
    lighting, cooling, gravity, pumps = [], [], [], []
    groups = {}
    for sheet, snapshot in snapshots:
        data = snapshot.result.results
        inputs = snapshot.effective_request["inputs"]
        if sheet.tool == "lumen_method":
            lighting.append((sheet.id, _quantity(inputs, "target_illuminance", "lux"),
                             _quantity(data, "maintained_average_illuminance", "lux"), data["assessed_luminaires"]))
        elif sheet.tool == "room_cooling_load":
            condition_id, condition = _cooling_condition(sheet, records, snapshot.effective_request)
            loads = tuple(_quantity(data, key, "kW") for key in
                          ("room_sensible_load", "room_latent_load", "total_room_load"))
            cooling.append((sheet.id, condition, *loads))
            if condition_id:
                groups.setdefault(condition_id, []).append(loads)
        elif sheet.tool == "gravity_pipe":
            gravity.append((sheet.id, _quantity(data, "discharge", "L/s"), _quantity(data, "mean_velocity", "m/s")))
        elif sheet.tool == "pump_head":
            pumps.append((sheet.id, _quantity(inputs, "pump_flow", "L/s"),
                          *(_quantity(data, key, "m") for key in
                            ("total_pipe_loss", "total_fitting_loss", "duty_head_with_margin"))))

    return {
        "lighting": lighting, "fixtures": sum(row[3] for row in lighting),
        "cooling": cooling, "gravity": gravity, "pumps": pumps,
        "cooling_totals": [(records[condition_id].name, *(fsum(column) for column in zip(*loads)))
                           for condition_id, loads in groups.items()],
    }
