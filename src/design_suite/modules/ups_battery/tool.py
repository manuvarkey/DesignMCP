"""Constant-power UPS battery duty."""

from math import isclose

from pydantic import Field, PositiveInt, model_validator

from design_suite.core.base import BaseDesignTool
from design_suite.core.registry import register_tool
from design_suite.core.schemas import CalcStep, DesignModel
from design_suite.core.units import Quantity
from design_suite.modules.quantities import PositiveFraction, Voltage, measured

RatedLoad = measured("kVA", "VA", positive=True)


class UpsBatteryInput(DesignModel):
    apparent_load: RatedLoad = Field(description="Design UPS output load, in apparent power.")
    power_factor: PositiveFraction = Field(description="Design load power factor as a fraction. Enter 0.90 for 90%.")
    ups_efficiency: PositiveFraction = Field(description="Inverter efficiency at design load. Enter 0.90 for 90%.")
    batteries_per_string: PositiveInt
    parallel_strings: PositiveInt
    battery_nominal_voltage: Voltage
    cell_nominal_voltage: Voltage
    cell_float_voltage: Voltage
    cell_end_voltage: Voltage
    sizing_multiplier: float = Field(ge=1, description="Combined design allowance. Enter 1 for no allowance.")

    @model_validator(mode="after")
    def valid_cells(self):
        cells = self.battery_nominal_voltage.to("V") / self.cell_nominal_voltage.to("V")
        if round(cells) < 1 or not isclose(cells, round(cells), rel_tol=0, abs_tol=1e-9):
            raise ValueError("Nominal battery voltage must correspond to a whole number of cells")
        if not self.cell_end_voltage.to("V") <= self.cell_nominal_voltage.to("V") <= self.cell_float_voltage.to("V"):
            raise ValueError("Cell voltages must satisfy end ≤ nominal ≤ float")
        return self


class UpsBatteryOutput(DesignModel):
    cells_per_battery: int
    cells_per_string: int
    total_batteries: int
    required_dc_power: Quantity
    required_watts_per_cell: Quantity
    required_watts_per_battery: Quantity
    estimated_current_per_string_at_mean_voltage: Quantity
    current_per_string_at_end_voltage: Quantity
    end_voltage_per_string: Quantity


@register_tool
class UpsBatteryTool(BaseDesignTool[UpsBatteryInput, UpsBatteryOutput]):
    """Determine battery power duty and string discharge currents."""

    tool_name = "ups_battery"
    discipline = "electrical"
    tool_version = "1.0"
    standard_code = "Battery sizing workbook · Calc C16:C20"
    input_schema = UpsBatteryInput
    output_schema = UpsBatteryOutput

    def calculate(self, data: UpsBatteryInput) -> UpsBatteryOutput:
        cells = round(data.battery_nominal_voltage.to("V") / data.cell_nominal_voltage.to("V"))
        series = cells * data.batteries_per_string
        dc_power = data.apparent_load.to("VA") * data.power_factor / data.ups_efficiency * data.sizing_multiplier
        cell_power = dc_power / (series * data.parallel_strings)
        end_voltage = data.cell_end_voltage.to("V")
        mean_voltage = (data.cell_float_voltage.to("V") + end_voltage) / 2
        return UpsBatteryOutput(
            cells_per_battery=cells, cells_per_string=series,
            total_batteries=data.batteries_per_string * data.parallel_strings,
            required_dc_power=Quantity(value=dc_power, unit="W"),
            required_watts_per_cell=Quantity(value=cell_power, unit="W"),
            required_watts_per_battery=Quantity(value=cell_power * cells, unit="W"),
            estimated_current_per_string_at_mean_voltage=Quantity(value=cell_power / mean_voltage, unit="A"),
            current_per_string_at_end_voltage=Quantity(value=cell_power / end_voltage, unit="A"),
            end_voltage_per_string=Quantity(value=end_voltage * series, unit="V"),
        )

    def diagnostics(self, data, results):
        return [], [
            CalcStep(label="DC design power", formula="VA × power factor × sizing multiplier / UPS efficiency",
                     value=results.required_dc_power.value, unit="W"),
            CalcStep(label="Cell power duty", formula="DC design power / (cells per string × parallel strings)",
                     value=results.required_watts_per_cell.value, unit="W/cell"),
            CalcStep(label="End-of-discharge string current", formula="Cell power duty / end cell voltage",
                     value=results.current_per_string_at_end_voltage.value, unit="A"),
        ], []
