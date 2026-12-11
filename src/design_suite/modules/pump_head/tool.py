"""Pump duty at a specified flow and hydraulic path."""

from math import fsum, log10, pi

from pydantic import Field

from design_suite.core.base import BaseDesignTool, DomainError
from design_suite.core.registry import register_tool
from design_suite.core.schemas import CalcStep, DesignModel
from design_suite.core.units import Quantity
from design_suite.modules.quantities import FlowRate, NonnegativeLength, PositiveFraction, PositiveLength, measured

STANDARD_GRAVITY = 9.80665
Density = measured("kg/m^3", positive=True)
Viscosity = measured("Pa*s", "cP", positive=True)
SignedHead = measured("m", "ft", minimum=None)


class PipeSection(DesignModel):
    name: str = Field(min_length=1)
    length: NonnegativeLength
    internal_diameter: PositiveLength
    absolute_roughness: NonnegativeLength
    fitting_k_total: float = Field(ge=0, description="Sum of count × K for fittings at this section's velocity.")
    section_flow: FlowRate | None = Field(default=None, description="Use for branch sections. Otherwise uses pump flow.")


class PumpHeadInput(DesignModel):
    pump_flow: FlowRate
    fluid_density: Density
    dynamic_viscosity: Viscosity
    static_head: SignedHead = Field(description="Outlet elevation minus inlet elevation.")
    outlet_minus_inlet_pressure_head: SignedHead = Field(description="Use zero for two atmospheric endpoints.")
    outlet_minus_inlet_velocity_head: SignedHead = Field(description="Use zero for two large tanks with negligible surface velocity.")
    equipment_head_loss: NonnegativeLength = Field(description="Total equipment pressure loss as liquid head at duty flow.")
    pipe_sections: list[PipeSection] = Field(min_length=1, description="Only sections along one hydraulic path.")
    pump_efficiency: PositiveFraction = Field(description="Pump efficiency at duty as a fraction. Enter 0.80 for 80%.")
    motor_efficiency: PositiveFraction = Field(description="Motor efficiency at duty as a fraction. Enter 0.90 for 90%.")
    head_margin_percent: float = Field(ge=0, description="Enter 10 for a 10% head allowance.")
    power_margin_percent: float = Field(ge=0, description="Enter 10 for a 10% power allowance.")


class SectionResult(DesignModel):
    name: str
    velocity: Quantity
    reynolds_number: float
    darcy_friction_factor: float
    straight_pipe_loss: Quantity
    fitting_loss: Quantity


class PumpHeadOutput(DesignModel):
    total_pipe_loss: Quantity
    total_fitting_loss: Quantity
    total_dynamic_head: Quantity
    duty_head_with_margin: Quantity
    hydraulic_power_at_duty: Quantity
    shaft_power_at_duty: Quantity
    motor_input_power_with_margin: Quantity
    sections: list[SectionResult]


def darcy_factor(reynolds: float, relative_roughness: float) -> float:
    """Solve the Colebrook equation by bracketing the inverse square root."""
    if reynolds < 2300:
        return 64 / reynolds
    lower, upper = 0.0, 2 * log10(reynolds / 2.51)
    for _ in range(60):
        middle = (lower + upper) / 2
        residual = middle + 2 * log10(relative_roughness / 3.7 + 2.51 * middle / reynolds)
        if residual > 0:
            upper = middle
        else:
            lower = middle
    return (2 / (lower + upper)) ** 2


@register_tool
class PumpHeadTool(BaseDesignTool[PumpHeadInput, PumpHeadOutput]):
    """Estimate dynamic head and power for liquid flow in full pipes."""

    tool_name = "pump_head"
    discipline = "hydraulics"
    tool_version = "1.0"
    standard_code = "Darcy–Weisbach and Colebrook · ASHRAE Fundamentals (2021), Ch. 22"
    input_schema = PumpHeadInput
    output_schema = PumpHeadOutput

    def calculate(self, data: PumpHeadInput) -> PumpHeadOutput:
        flow = data.pump_flow.to("m^3/s")
        if flow <= 0:
            raise DomainError("Pump duty flow must be positive")
        density = data.fluid_density.to("kg/m^3")
        viscosity = data.dynamic_viscosity.to("Pa*s")
        sections = []
        for section in data.pipe_sections:
            diameter = section.internal_diameter.to("m")
            roughness = section.absolute_roughness.to("m") / diameter
            section_flow = section.section_flow.to("m^3/s") if section.section_flow is not None else flow
            if not 0 < section_flow <= flow:
                raise DomainError(f"{section.name}: section flow must be positive and at most the pump flow")
            if roughness > 0.05:
                raise DomainError(f"{section.name}: relative roughness exceeds the supported range (0–0.05)")
            velocity = 4 * section_flow / (pi * diameter**2)
            reynolds = density * velocity * diameter / viscosity
            if 2300 <= reynolds < 4000:
                raise DomainError(f"{section.name}: Reynolds number {reynolds:.0f} is in the transitional range (2300–4000)")
            factor = darcy_factor(reynolds, roughness)
            velocity_head = velocity**2 / (2 * STANDARD_GRAVITY)
            sections.append(SectionResult(
                name=section.name, velocity=Quantity(value=velocity, unit="m/s"),
                reynolds_number=reynolds, darcy_friction_factor=factor,
                straight_pipe_loss=Quantity(value=factor * section.length.to("m") / diameter * velocity_head, unit="m"),
                fitting_loss=Quantity(value=section.fitting_k_total * velocity_head, unit="m"),
            ))

        pipe_loss = fsum(item.straight_pipe_loss.value for item in sections)
        fitting_loss = fsum(item.fitting_loss.value for item in sections)
        dynamic_head = fsum((
            data.static_head.to("m"), data.outlet_minus_inlet_pressure_head.to("m"),
            data.outlet_minus_inlet_velocity_head.to("m"), data.equipment_head_loss.to("m"),
            pipe_loss, fitting_loss,
        ))
        if dynamic_head <= 0:
            raise DomainError("The specified head balance does not require positive pumping head at the design flow")
        duty_head = dynamic_head * (1 + data.head_margin_percent / 100)
        hydraulic_power = density * STANDARD_GRAVITY * flow * duty_head
        shaft_power = hydraulic_power / data.pump_efficiency
        motor_input = shaft_power / data.motor_efficiency * (1 + data.power_margin_percent / 100)
        return PumpHeadOutput(
            total_pipe_loss=Quantity(value=pipe_loss, unit="m"),
            total_fitting_loss=Quantity(value=fitting_loss, unit="m"),
            total_dynamic_head=Quantity(value=dynamic_head, unit="m"),
            duty_head_with_margin=Quantity(value=duty_head, unit="m"),
            hydraulic_power_at_duty=Quantity(value=hydraulic_power, unit="W"),
            shaft_power_at_duty=Quantity(value=shaft_power, unit="W"),
            motor_input_power_with_margin=Quantity(value=motor_input, unit="W"),
            sections=sections,
        )

    def diagnostics(self, data, results):
        return [], [
            CalcStep(label="Total dynamic head", formula="Static + pressure + velocity head differences + all losses",
                     value=results.total_dynamic_head.value, unit="m"),
            CalcStep(label="Hydraulic power at duty", formula="ρ g Q × duty head with margin",
                     value=results.hydraulic_power_at_duty.value, unit="W"),
            CalcStep(label="Electrical input with margin",
                     formula="Hydraulic power × power allowance / (pump efficiency × motor efficiency)",
                     value=results.motor_input_power_with_margin.value, unit="W"),
        ], []
