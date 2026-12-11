"""Portable workbench documents and headless calculation orchestration."""

import hashlib
import json
from copy import deepcopy
from datetime import UTC, datetime
from typing import Annotated, Literal

from pydantic import Field, FiniteFloat, JsonValue, StringConstraints, ValidationError, model_validator

from design_suite.core.base import parse_json
from design_suite.core.registry import get_tool
from design_suite.core.schemas import DesignModel, Message, Metadata, OutputEnvelope
from design_suite.modules.lumen_method.tool import LuminousFlux
from design_suite.modules.quantities import FlowRate, NonnegativeLength, PositiveFraction, PositiveLength, PositiveSpeed, Power
from design_suite.modules.room_cooling_load.tool import Temperature

EntityId = Annotated[str, StringConstraints(pattern=r"^[a-zA-Z0-9_-]{1,96}$")]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Path = tuple[str, ...]
Request = dict[str, JsonValue]
Result = OutputEnvelope[dict[str, JsonValue]]


class RoomGeometry(DesignModel):
    room_length: PositiveLength | None = None
    room_width: PositiveLength | None = None
    ceiling_height: PositiveLength | None = None


class Luminaire(DesignModel):
    reference_luminous_flux: LuminousFlux | None = None
    input_power_per_luminaire: Power | None = None
    maintenance_factor: PositiveFraction | None = None


class OutdoorCondition(DesignModel):
    outdoor_dry_bulb: Temperature | None = None
    outdoor_humidity_ratio: Annotated[FiniteFloat, Field(ge=0)] | None = None


class PipeCriteria(DesignModel):
    full_manning_n: Annotated[float, Field(gt=0)] | None = None
    roughness_method: Literal["camp", "constant"] | None = None
    minimum_flow: FlowRate | None = None
    minimum_velocity: PositiveSpeed | None = None
    absolute_roughness: NonnegativeLength | None = None


RECORD_TYPES = {
    "room_geometry": RoomGeometry,
    "luminaire": Luminaire,
    "outdoor_condition": OutdoorCondition,
    "pipe_criteria": PipeCriteria,
}

# Paths are explicit. Pump sections describe one path and can use different materials.
FIELD_MAPPINGS: dict[str, dict[Path, tuple[str, str]]] = {
    "lumen_method": {
        **{(key,): ("room_geometry", key) for key in RoomGeometry.model_fields},
        **{(key,): ("luminaire", key) for key in Luminaire.model_fields},
    },
    "room_cooling_load": {
        ("outdoor_air", key): ("outdoor_condition", key) for key in OutdoorCondition.model_fields
    },
    "gravity_pipe": {
        (key,): ("pipe_criteria", key) for key in PipeCriteria.model_fields if key != "absolute_roughness"
    },
    "pump_head": {("pipe_sections", "*", "absolute_roughness"): ("pipe_criteria", "absolute_roughness")},
}


class NamedRecord(DesignModel):
    id: EntityId
    name: Name


class SharedRecord(NamedRecord):
    kind: Literal["room_geometry", "luminaire", "outdoor_condition", "pipe_criteria"]
    values: Request = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_values(self):
        RECORD_TYPES[self.kind].model_validate(self.values)
        return self


class InputLink(DesignModel):
    path: tuple[str | int, ...] = Field(min_length=1)
    record_id: EntityId
    override: bool = False


class Provenance(InputLink):
    record_name: str
    field: str
    value: JsonValue


class Snapshot(DesignModel):
    source_key: str
    effective_request: Request | None
    result: Result
    provenance: list[Provenance] = Field(default_factory=list)


class Sheet(NamedRecord):
    tool: EntityId
    heading_id: EntityId | None = None
    condition_id: EntityId | None = None
    draft: str = '{"inputs": {}}'
    references_draft: str | None = None
    links: list[InputLink] = Field(default_factory=list)
    latest: Snapshot | None = None

    @model_validator(mode="after")
    def validate_links(self):
        paths = {link.path for link in self.links}
        if len(paths) != len(self.links):
            raise ValueError("Each input field can have only one shared source")
        return self


class Selection(NamedRecord):
    sheet_ids: list[EntityId] = Field(default_factory=list)
    heading_ids: list[EntityId] = Field(default_factory=list)
    include_ungrouped: bool = False


class Project(NamedRecord):
    format_version: Literal[1]
    headings: list[NamedRecord] = Field(default_factory=list)
    sheets: list[Sheet] = Field(default_factory=list)
    shared: list[SharedRecord] = Field(default_factory=list)
    selections: list[Selection] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_ids(self):
        for collection in (self.headings, self.sheets, self.shared, self.selections):
            if len({item.id for item in collection}) != len(collection):
                raise ValueError("Project identifiers must be unique within each collection")
        headings = {item.id for item in self.headings}
        if any(sheet.heading_id is not None and sheet.heading_id not in headings for sheet in self.sheets):
            raise ValueError("A sheet belongs to an unknown heading")
        return self

    def selected(self, sheet_ids=(), heading_ids=(), include_ungrouped=False) -> list[Sheet]:
        ids, headings = set(sheet_ids), set(heading_ids)
        ordered = [None, *(heading.id for heading in self.headings)]
        return [sheet for heading in ordered for sheet in self.sheets if sheet.heading_id == heading
                and (sheet.id in ids or heading in headings or heading is None and include_ungrouped)]


class ProjectAction(DesignModel):
    project: Project
    sheet_ids: list[EntityId] = Field(default_factory=list)
    heading_ids: list[EntityId] = Field(default_factory=list)
    include_ungrouped: bool = False

    def selected(self) -> list[Sheet]:
        return self.project.selected(self.sheet_ids, self.heading_ids, self.include_ungrouped)


def _canonical(value: object) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _key(value: object) -> str:
    return hashlib.sha256(_canonical(value).encode("ascii")).hexdigest()


def _input_parent(inputs: dict, path: tuple[str | int, ...]) -> dict | None:
    current = inputs
    for part in path[:-1]:
        if isinstance(current, dict) and isinstance(part, str):
            current = current.get(part)
        elif isinstance(current, list) and type(part) is int and 0 <= part < len(current):
            current = current[part]
        else:
            return None
    return current if isinstance(current, dict) and isinstance(path[-1], str) else None


def resolve_request(sheet: Sheet, records: dict[str, SharedRecord]):
    """Resolve linked inputs into a standalone calculator request and collect field errors."""
    try:
        request = parse_json(sheet.draft)
        _canonical(request)
    except (ValueError, RecursionError):
        request = None
    if not isinstance(request, dict) or not isinstance(request.get("inputs"), dict):
        return None, [], [Message(code="invalid_draft", message="Enter request JSON with an inputs object.")]

    provenance, errors = [], []
    if sheet.references_draft is not None:
        try:
            refs = parse_json(sheet.references_draft)
            _canonical(refs)
            if not isinstance(refs, dict):
                raise ValueError
            request["refs"] = refs
        except (ValueError, RecursionError):
            errors.append(Message(code="invalid_references", message="Enter a JSON object for references.", path=["refs"]))
    for link in sheet.links:
        pattern = tuple("*" if type(part) is int else part for part in link.path)
        mapping = FIELD_MAPPINGS.get(sheet.tool, {}).get(pattern)
        target = _input_parent(request["inputs"], link.path)
        record = records.get(link.record_id)
        value = None
        if mapping is None or target is None:
            message = "This input cannot use the selected shared source."
        elif link.override:
            value = target.get(link.path[-1])
            message = "Enter a local value for the override." if value is None else None
        elif record is None or record.kind != mapping[0]:
            message = "The shared source is missing or has the wrong type."
        else:
            value = record.values.get(mapping[1])
            message = "Enter this value in Shared Data or use a local override." if value is None else None
            if message is None:
                target[link.path[-1]] = deepcopy(value)
        if message:
            errors.append(Message(code="shared_input", message=message, path=["inputs", *link.path]))
        else:
            provenance.append(Provenance(**link.model_dump(), record_name=record.name if record else "Missing source",
                                         field=mapping[1], value=value))
    return request, provenance, errors


def sheet_state(sheet: Sheet, records: dict[str, SharedRecord], *, run=False):
    """Return the sheet state and optionally execute a new snapshot."""
    request, provenance, errors = resolve_request(sheet, records)
    try:
        tool = get_tool(sheet.tool)
    except KeyError:
        tool = None
        errors.append(Message(code="unknown_tool", message=f"Calculator {sheet.tool!r} is unavailable."))
    key = _key(request if not errors else [request, sheet.draft if request is None else None, sheet.references_draft,
                                          [error.model_dump(mode="json") for error in errors]])
    version = tool.tool_version if tool else "unavailable"
    snapshot = sheet.latest
    if run:
        if errors:
            result = Result(status="error", errors=errors, metadata=Metadata(
                tool_name=sheet.tool, tool_version=version, standard_code=tool.standard_code if tool else "",
                timestamp=datetime.now(UTC), input_hash=None,
            ))
        else:
            result = tool.execute_item(request).model_dump(mode="json")
        snapshot = Snapshot(source_key=key, effective_request=request if not errors else None,
                            result=result, provenance=provenance)

    if snapshot:
        metadata = snapshot.result.metadata
        current = (snapshot.source_key == key and metadata.tool_version == version and metadata.tool_name == sheet.tool
                   and (snapshot.result.status == "error" or snapshot.effective_request is not None
                        and _key(snapshot.effective_request) == key))
        status = snapshot.result.status if current else "stale"
    else:
        status = "invalid" if errors else "unrun"
    return status, snapshot, errors, provenance
