from datetime import datetime
from typing import Generic, Literal, TypeVar

from pydantic import BaseModel, ConfigDict, Field, FiniteFloat, JsonValue

InputT = TypeVar("InputT", bound=BaseModel)
OutputT = TypeVar("OutputT", bound=BaseModel)
Status = Literal["pass", "fail", "warning", "error"]


class DesignModel(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class InputEnvelope(DesignModel, Generic[InputT]):
    refs: dict[str, JsonValue] = Field(default_factory=dict)
    inputs: InputT


class Metadata(DesignModel):
    tool_name: str
    tool_version: str
    standard_code: str
    timestamp: datetime
    input_hash: str | None


class CheckResult(DesignModel):
    rule: str
    actual: FiniteFloat
    limit: FiniteFloat
    unit: str
    passed: bool


class CalcStep(DesignModel):
    label: str
    formula: str
    value: FiniteFloat
    unit: str


class Message(DesignModel):
    code: str
    message: str
    path: list[str | int] = Field(default_factory=list)


class OutputEnvelope(DesignModel, Generic[OutputT]):
    status: Status
    metadata: Metadata
    refs: dict[str, JsonValue] = Field(default_factory=dict)
    checks: list[CheckResult] = Field(default_factory=list)
    steps: list[CalcStep] = Field(default_factory=list)
    warnings: list[Message] = Field(default_factory=list)
    errors: list[Message] = Field(default_factory=list)
    results: OutputT | None = None
