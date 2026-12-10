"""Average maintained illuminance using the lumen method."""

from math import ceil, floor
from typing import Literal

from pydantic import Field, PositiveFloat, PositiveInt, model_validator

from design_suite.core.base import BaseDesignTool, DomainError
from design_suite.core.registry import register_tool
from design_suite.core.schemas import CalcStep, CheckResult, DesignModel
from design_suite.core.units import Quantity
from design_suite.modules.quantities import NonnegativeLength, PositiveLength, Power, measured

from .tables import CU_PERCENT, REFLECTANCES

Illuminance = measured("lux", "footcandle", positive=True)
LuminousFlux = measured("lumen", positive=True)


class PhotometricTable(DesignModel):
    luminaire: Literal[
        "panel_2x2", "batten", "downlighter_flat", "downlighter_inset",
        "highbay_wide_beam", "suspended_wide_beam",
    ] = Field(description="Photometric test references and luminaire models are listed in the reference audit.")
    ceiling_reflectance_percent: Literal[80, 70, 50, 30, 10, 0] = Field(
        description="Effective ceiling cavity reflectance. All supplied tables use 20% effective floor reflectance."
    )
    wall_reflectance_percent: Literal[70, 50, 30, 10, 0]

    @model_validator(mode="after")
    def valid_column(self):
        if (self.ceiling_reflectance_percent, self.wall_reflectance_percent) not in REFLECTANCES:
            raise ValueError("This ceiling and wall reflectance combination is absent from the supplied tables")
        return self


class LuminaireGrid(DesignModel):
    along_length: PositiveInt
    along_width: PositiveInt
    maximum_spacing_to_height_ratio: PositiveFloat | None = Field(
        default=None, description="Use the luminaire's applicable spacing criterion for both axes."
    )


class LumenMethodInput(DesignModel):
    room_length: PositiveLength
    room_width: PositiveLength
    ceiling_height: PositiveLength
    work_plane_height: NonnegativeLength
    luminaire_drop_from_ceiling: NonnegativeLength
    target_illuminance: Illuminance
    reference_luminous_flux: LuminousFlux = Field(description="Flux per luminaire on the same basis as its CU data.")
    input_power_per_luminaire: Power
    maintenance_factor: float = Field(gt=0, le=1, description="Product of applicable light-loss factors.")
    photometric_table: PhotometricTable | None = None
    coefficient_of_utilization: PositiveFloat | None = Field(
        default=None, description="Enter a project-specific CU, such as 0.72, when no supplied table applies."
    )
    installed_grid: LuminaireGrid | None = None

    @model_validator(mode="after")
    def valid_geometry_and_coefficient(self):
        if self.ceiling_height.to("m") - self.work_plane_height.to("m") <= self.luminaire_drop_from_ceiling.to("m"):
            raise ValueError("Luminaires must be above the work plane")
        if (self.photometric_table is None) == (self.coefficient_of_utilization is None):
            raise ValueError("Provide exactly one photometric table or project-specific coefficient of utilization")
        return self


class LumenMethodOutput(DesignModel):
    room_area: Quantity
    mounting_height_above_work_plane: Quantity
    room_cavity_ratio: float
    coefficient_of_utilization: float
    minimum_luminaires: int
    assessed_luminaires: int
    maintained_average_illuminance: Quantity
    lighting_power_density: Quantity
    length_spacing_to_height_ratio: float | None
    width_spacing_to_height_ratio: float | None


@register_tool
class LumenMethodTool(BaseDesignTool[LumenMethodInput, LumenMethodOutput]):
    """Size or check a rectangular-room lighting installation."""

    tool_name = "lumen_method"
    discipline = "lighting"
    tool_version = "1.0"
    standard_code = "Zonal cavity lumen method · Lumen Method workbooks and photometric CU tables"
    input_schema = LumenMethodInput
    output_schema = LumenMethodOutput

    def calculate(self, data: LumenMethodInput) -> LumenMethodOutput:
        length, width = data.room_length.to("m"), data.room_width.to("m")
        height = data.ceiling_height.to("m") - data.work_plane_height.to("m") - data.luminaire_drop_from_ceiling.to("m")
        area = length * width
        ratio = 5 * height * (length + width) / area
        coefficient = data.coefficient_of_utilization
        if data.photometric_table is not None:
            table = data.photometric_table
            if ratio > 10:
                raise DomainError("Room cavity ratio exceeds the supplied tables' range (0–10). Supply a project CU.")
            column = REFLECTANCES.index((table.ceiling_reflectance_percent, table.wall_reflectance_percent))
            lower, upper = floor(ratio), ceil(ratio)
            rows = CU_PERCENT[table.luminaire]
            cu_lower, cu_upper = rows[lower][column], rows[upper][column]
            coefficient = (cu_lower + (ratio - lower) * (cu_upper - cu_lower)) / 100

        lux_per_luminaire = data.reference_luminous_flux.to("lumen") * coefficient * data.maintenance_factor / area
        minimum = ceil(data.target_illuminance.to("lux") / lux_per_luminaire)
        grid = data.installed_grid
        count = grid.along_length * grid.along_width if grid else minimum
        return LumenMethodOutput(
            room_area=Quantity(value=area, unit="m^2"),
            mounting_height_above_work_plane=Quantity(value=height, unit="m"),
            room_cavity_ratio=ratio, coefficient_of_utilization=coefficient, minimum_luminaires=minimum,
            assessed_luminaires=count, maintained_average_illuminance=Quantity(value=count * lux_per_luminaire, unit="lux"),
            lighting_power_density=Quantity(value=count * data.input_power_per_luminaire.to("W") / area, unit="W/m^2"),
            length_spacing_to_height_ratio=length / grid.along_length / height if grid else None,
            width_spacing_to_height_ratio=width / grid.along_width / height if grid else None,
        )

    def diagnostics(self, data, results):
        target = data.target_illuminance.to("lux")
        actual = results.maintained_average_illuminance.value
        checks = [
            CheckResult(rule="Minimum maintained average illuminance", actual=actual, limit=target,
                        unit="lux", passed=actual >= target),
        ]
        if data.installed_grid and data.installed_grid.maximum_spacing_to_height_ratio is not None:
            limit = data.installed_grid.maximum_spacing_to_height_ratio
            for axis, ratio in (("length", results.length_spacing_to_height_ratio),
                                ("width", results.width_spacing_to_height_ratio)):
                checks.append(CheckResult(rule=f"Maximum spacing-to-height ratio along {axis}",
                                          actual=ratio, limit=limit, unit="dimensionless", passed=ratio <= limit))
        return checks, [
            CalcStep(label="Room cavity ratio", formula="5 × mounting height × (length + width) / room area",
                     value=results.room_cavity_ratio, unit="dimensionless"),
            CalcStep(label="Coefficient of utilization",
                     formula="Linear interpolation by room cavity ratio" if data.photometric_table else "Project input",
                     value=results.coefficient_of_utilization, unit="dimensionless"),
            CalcStep(label="Maintained average illuminance", formula="Count × reference flux × CU × MF / room area",
                     value=actual, unit="lux"),
        ], []
