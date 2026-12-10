import hashlib
import json
import logging
from abc import ABC, abstractmethod
from datetime import UTC, datetime
from typing import Generic

from pydantic import ValidationError

from .schemas import (
    CalcStep,
    CheckResult,
    InputEnvelope,
    InputT,
    Message,
    Metadata,
    OutputEnvelope,
    OutputT,
    Status,
)

logger = logging.getLogger(__name__)


class DomainError(ValueError):
    """An engineering input is valid structurally but outside the tool's domain."""


def parse_json(raw: str | bytes) -> object:
    def invalid_constant(value: str) -> None:
        raise ValueError(f"{value} is not a JSON number")

    return json.loads(raw, parse_constant=invalid_constant)


class BaseDesignTool(ABC, Generic[InputT, OutputT]):
    tool_name: str
    tool_version: str
    standard_code: str
    input_schema: type[InputT]
    output_schema: type[OutputT]
    report_package: str | None = None

    @property
    def request_schema(self) -> type[InputEnvelope[InputT]]:
        return InputEnvelope[self.input_schema]

    @property
    def response_schema(self) -> type[OutputEnvelope[OutputT]]:
        return OutputEnvelope[self.output_schema]

    def _metadata(self) -> Metadata:
        return Metadata(
            tool_name=self.tool_name,
            tool_version=self.tool_version,
            standard_code=self.standard_code,
            timestamp=datetime.now(UTC),
            input_hash=None,
        )

    def check_domain_rules(self, data: InputT) -> None:
        pass

    @abstractmethod
    def calculate(self, data: InputT) -> OutputT:
        ...

    def diagnostics(
        self, data: InputT, results: OutputT
    ) -> tuple[list[CheckResult], list[CalcStep], list[Message]]:
        return [], [], []

    def execute(self, raw_json: str | bytes) -> OutputEnvelope[OutputT]:
        try:
            payload = parse_json(raw_json)
        except (ValueError, RecursionError) as exc:
            return self.response_schema(
                status="error", metadata=self._metadata(),
                errors=[Message(code="invalid_json", message=str(exc))],
            )
        return self.execute_item(payload)

    def execute_item(self, payload: object) -> OutputEnvelope[OutputT]:
        metadata = self._metadata()
        refs = {}
        try:
            if isinstance(payload, dict):
                if isinstance(payload.get("refs"), dict):
                    json.dumps(payload["refs"], allow_nan=False)
                    refs = payload["refs"]
                if "inputs" in payload:
                    canonical = json.dumps(
                        payload["inputs"], sort_keys=True, separators=(",", ":"), allow_nan=False
                    )
                    metadata.input_hash = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
        except (ValueError, TypeError, RecursionError) as exc:
            return self.response_schema(
                status="error", metadata=metadata, refs=refs,
                errors=[Message(code="invalid_json_value", message=str(exc))],
            )

        try:
            request = self.request_schema.model_validate(payload)
            self.check_domain_rules(request.inputs)
        except ValidationError as exc:
            errors = [
                Message(code=error["type"], message=error["msg"], path=list(error["loc"]))
                for error in exc.errors()
            ]
        except DomainError as exc:
            errors = [Message(code="domain_error", message=str(exc))]
        except Exception:
            errors = self._calculation_error()
        else:
            try:
                results = self.calculate(request.inputs)
                checks, steps, warnings = self.diagnostics(request.inputs, results)
                status: Status = "pass"
                if any(not check.passed for check in checks):
                    status = "fail"
                elif warnings:
                    status = "warning"
                response = self.response_schema(
                    status=status, metadata=metadata, refs=request.refs, results=results,
                    checks=checks, steps=steps, warnings=warnings,
                )
                # Also cover non-finite numbers in output models supplied by other tools.
                json.dumps(response.model_dump(mode="json"), allow_nan=False)
                return response
            except DomainError as exc:
                errors = [Message(code="domain_error", message=str(exc))]
            except Exception:
                errors = self._calculation_error()
        return self.response_schema(status="error", metadata=metadata, refs=refs, errors=errors)

    def _calculation_error(self) -> list[Message]:
        logger.exception("Calculation failed for %s", self.tool_name)
        return [Message(code="calculation_error", message="The calculation could not be completed")]
