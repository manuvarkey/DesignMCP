"""Room sensible and latent load using user-supplied CLTD and CLF data."""

from math import fsum

from pydantic import Field

from design_suite.core.base import BaseDesignTool
from design_suite.core.registry import register_tool
from design_suite.core.schemas import CalcStep, DesignModel, Message
from design_suite.core.units import Quantity
from design_suite.modules.quantities import FlowRate, Power, measured

Area = measured("m^2", "ft^2", positive=True)
UValue = measured("W/(m^2*K)", positive=True)
Temperature = measured("degC", "degF", "K", minimum=None)
TemperatureDifference = measured("delta_degC", "delta_degF", "K", minimum=None)
HeatFlux = measured("W/m^2")

# Heat capacity per volume and latent load coefficient from ROOM 1 row 85.
SENSIBLE_AIR_COEFFICIENT = 1230
LATENT_AIR_COEFFICIENT = 3_010_000


class TransmissionSurface(DesignModel):
    name: str = Field(min_length=1)
    net_area: Area
    u_value: UValue
    effective_temperature_difference: TemperatureDifference = Field(
        description="Corrected CLTD or applicable temperature difference at the design hour."
    )


class SolarGain(DesignModel):
    name: str = Field(min_length=1)
    glazed_area: Area
    solar_heat_gain_factor: HeatFlux = Field(description="Reference glass solar heat gain factor at the design condition.")
    shading_coefficient: float = Field(ge=0)
    cooling_load_factor: float = Field(ge=0, le=1, description="Cooling load factor at the selected design hour.")


class InternalGain(DesignModel):
    name: str = Field(min_length=1)
    sensible_gain: Power = Field(description="Coincident room load after applicable usage and cooling load factors.")
    latent_gain: Power


class OutdoorAir(DesignModel):
    volume_flow: FlowRate = Field(description="Infiltration or untreated outdoor air entering the room.")
    indoor_dry_bulb: Temperature
    outdoor_dry_bulb: Temperature
    indoor_humidity_ratio: float = Field(ge=0, description="Mass of water per mass of dry air (kg/kg), not relative humidity.")
    outdoor_humidity_ratio: float = Field(ge=0, description="Mass of water per mass of dry air (kg/kg), not relative humidity.")


class RoomCoolingLoadInput(DesignModel):
    transmission_surfaces: list[TransmissionSurface] = Field(default_factory=list)
    solar_gains: list[SolarGain] = Field(default_factory=list)
    internal_gains: list[InternalGain] = Field(default_factory=list)
    outdoor_air: OutdoorAir | None = Field(default=None, description="Omit if there is no untreated outdoor air load.")


class RoomCoolingLoadOutput(DesignModel):
    transmission_sensible_load: Quantity
    solar_sensible_load: Quantity
    internal_sensible_load: Quantity
    internal_latent_load: Quantity
    outdoor_air_sensible_load: Quantity
    outdoor_air_latent_load: Quantity
    room_sensible_load: Quantity
    room_latent_load: Quantity
    total_room_load: Quantity
    sensible_heat_ratio: float | None


@register_tool
class RoomCoolingLoadTool(BaseDesignTool[RoomCoolingLoadInput, RoomCoolingLoadOutput]):
    """Sum coincident load components for one room and design condition."""

    tool_name = "room_cooling_load"
    discipline = "hvac"
    tool_version = "1.0"
    standard_code = "CLTD/CLF · Heat Load with Solar Gains workbook, ROOM 1 rows 25–102"
    input_schema = RoomCoolingLoadInput
    output_schema = RoomCoolingLoadOutput

    def calculate(self, data: RoomCoolingLoadInput) -> RoomCoolingLoadOutput:
        transmission = fsum(
            item.net_area.to("m^2") * item.u_value.to("W/(m^2*K)") * item.effective_temperature_difference.to("delta_degC")
            for item in data.transmission_surfaces
        )
        solar = fsum(
            item.glazed_area.to("m^2") * item.solar_heat_gain_factor.to("W/m^2")
            * item.shading_coefficient * item.cooling_load_factor
            for item in data.solar_gains
        )
        internal_sensible = fsum(item.sensible_gain.to("W") for item in data.internal_gains)
        internal_latent = fsum(item.latent_gain.to("W") for item in data.internal_gains)
        air_sensible = air_latent = 0.0
        air = data.outdoor_air
        if air is not None:
            flow = air.volume_flow.to("m^3/s")
            temperature_difference = air.outdoor_dry_bulb.to("degC") - air.indoor_dry_bulb.to("degC")
            air_sensible = SENSIBLE_AIR_COEFFICIENT * flow * temperature_difference
            air_latent = LATENT_AIR_COEFFICIENT * flow * (air.outdoor_humidity_ratio - air.indoor_humidity_ratio)

        sensible = fsum((transmission, solar, internal_sensible, air_sensible))
        latent = fsum((internal_latent, air_latent))
        total = sensible + latent
        return RoomCoolingLoadOutput(
            transmission_sensible_load=Quantity(value=transmission, unit="W"),
            solar_sensible_load=Quantity(value=solar, unit="W"),
            internal_sensible_load=Quantity(value=internal_sensible, unit="W"),
            internal_latent_load=Quantity(value=internal_latent, unit="W"),
            outdoor_air_sensible_load=Quantity(value=air_sensible, unit="W"),
            outdoor_air_latent_load=Quantity(value=air_latent, unit="W"),
            room_sensible_load=Quantity(value=sensible / 1000, unit="kW"),
            room_latent_load=Quantity(value=latent / 1000, unit="kW"),
            total_room_load=Quantity(value=total / 1000, unit="kW"),
            sensible_heat_ratio=sensible / total if total > 0 and sensible >= 0 and latent >= 0 else None,
        )

    def diagnostics(self, data, results):
        warnings = []
        if not (data.transmission_surfaces or data.solar_gains or data.internal_gains or data.outdoor_air):
            warnings.append(Message(code="empty_load", message="Add at least one room load component."))
        if results.sensible_heat_ratio is None and results.total_room_load.value != 0:
            warnings.append(Message(code="signed_load", message="Sensible heat ratio is unavailable for this signed load balance."))
        return [], [
            CalcStep(label="Surface transmission", formula="Σ (net area × U-value × effective ΔT)",
                     value=results.transmission_sensible_load.value, unit="W"),
            CalcStep(label="Solar gain", formula="Σ (glazed area × SHGF × shading coefficient × CLF)",
                     value=results.solar_sensible_load.value, unit="W"),
            CalcStep(label="Outdoor air sensible load", formula="1230 × flow (m³/s) × ΔT",
                     value=results.outdoor_air_sensible_load.value, unit="W"),
            CalcStep(label="Outdoor air latent load", formula="3,010,000 × flow (m³/s) × humidity ratio difference",
                     value=results.outdoor_air_latent_load.value, unit="W"),
        ], warnings
