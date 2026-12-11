"""Uniform gravity flow in a circular pipe."""

from math import asin, sin, sqrt
from typing import Literal

from pydantic import Field, PositiveFloat, model_validator

from design_suite.core.base import BaseDesignTool
from design_suite.core.registry import register_tool
from design_suite.core.schemas import CalcStep, CheckResult, DesignModel
from design_suite.core.units import Quantity
from design_suite.modules.quantities import FlowRate, NonnegativeLength, PositiveLength, PositiveSpeed


class GravityPipeInput(DesignModel):
    diameter: PositiveLength = Field(description="Internal pipe diameter.")
    water_depth: NonnegativeLength = Field(description="Vertical depth above the pipe invert.")
    slope: PositiveFloat = Field(description="Pipe fall divided by horizontal length. Enter 0.01 for 1%.")
    full_manning_n: PositiveFloat = Field(description="Full-flow Manning coefficient for the pipe material.")
    roughness_method: Literal["camp", "constant"] = Field(
        description="Camp varies Manning n with depth. Constant uses the full-flow n at all depths."
    )
    minimum_flow: FlowRate | None = Field(default=None, description="Project minimum discharge for the reach check.")
    minimum_velocity: PositiveSpeed | None = Field(default=None, description="Project minimum velocity for the reach check.")

    @model_validator(mode="after")
    def valid_depth(self):
        if self.water_depth.to("m") > self.diameter.to("m"):
            raise ValueError("Water depth must be at most the internal pipe diameter")
        return self


class GravityPipeOutput(DesignModel):
    depth_to_diameter_ratio: float
    wetted_area: Quantity
    wetted_perimeter: Quantity
    hydraulic_radius: Quantity
    manning_n: float
    discharge: Quantity
    mean_velocity: Quantity


def camp_factor(ratio: float) -> float:
    """Return the ratio of partial-flow to full-flow n from C02-037 §8."""
    if ratio <= 0.03:
        return 1 + ratio / 0.3
    if ratio <= 0.1:
        return 1.1 + (ratio - 0.03) * 12 / 7
    if ratio <= 0.2:
        return 1.22 + (ratio - 0.1) * 0.6
    if ratio <= 0.3:
        return 1.29
    if ratio <= 0.5:
        return 1.29 - (ratio - 0.3) * 0.2
    return 1.25 - (ratio - 0.5) * 0.5


@register_tool
class GravityPipeTool(BaseDesignTool[GravityPipeInput, GravityPipeOutput]):
    """Calculate flow and velocity at a specified water depth."""

    tool_name = "gravity_pipe"
    discipline = "hydraulics"
    tool_version = "1.0"
    standard_code = "Manning and Camp · Bengtson C02-037, §§4–8"
    input_schema = GravityPipeInput
    output_schema = GravityPipeOutput

    def calculate(self, data: GravityPipeInput) -> GravityPipeOutput:
        diameter = data.diameter.to("m")
        ratio = data.water_depth.to("m") / diameter
        # asin of the square root avoids losing shallow depths to cancellation.
        angle = 4 * asin(sqrt(ratio))
        segment = angle - sin(angle)
        if angle < 0.01:
            segment = angle**3 / 6 * (1 - angle**2 / 20 + angle**4 / 840)
        area = diameter**2 * segment / 8
        perimeter = diameter * angle / 2
        radius = area / perimeter if perimeter else 0.0
        roughness = data.full_manning_n
        if data.roughness_method == "camp":
            roughness *= camp_factor(ratio)
        velocity = radius ** (2 / 3) * sqrt(data.slope) / roughness
        return GravityPipeOutput(
            depth_to_diameter_ratio=ratio,
            wetted_area=Quantity(value=area, unit="m^2"),
            wetted_perimeter=Quantity(value=perimeter, unit="m"),
            hydraulic_radius=Quantity(value=radius, unit="m"),
            manning_n=roughness,
            discharge=Quantity(value=1000 * area * velocity, unit="L/s"),
            mean_velocity=Quantity(value=velocity, unit="m/s"),
        )

    def diagnostics(self, data, results):
        checks = []
        for rule, limit, result in (
            ("Minimum discharge", data.minimum_flow, results.discharge),
            ("Minimum mean velocity", data.minimum_velocity, results.mean_velocity),
        ):
            if limit is not None:
                threshold = limit.to(result.unit)
                checks.append(CheckResult(
                    rule=rule, actual=result.value, limit=threshold, unit=result.unit,
                    passed=result.value >= threshold,
                ))
        steps = [
            CalcStep(label="Wetted area", formula="D²(θ − sin θ)/8, θ = 4 asin √(y/D)",
                     value=results.wetted_area.value, unit="m²"),
            CalcStep(label="Effective Manning n",
                     formula="Full-flow n × Camp factor (§8, eqs. 3–8)" if data.roughness_method == "camp" else "Full-flow n",
                     value=results.manning_n, unit="dimensionless"),
            CalcStep(label="Discharge", formula="1000 A (A/P)^(2/3) √S / n",
                     value=results.discharge.value, unit="L/s"),
        ]
        return checks, steps, []
