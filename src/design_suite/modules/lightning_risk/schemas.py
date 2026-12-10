from collections.abc import Mapping
from math import isclose, isfinite
from typing import Annotated, Literal

from pydantic import AfterValidator, Field, FiniteFloat, WithJsonSchema, field_serializer

from design_suite.core.schemas import DesignModel
from design_suite.core.units import Quantity, require_dimension

from . import tables

NonNegative = Annotated[FiniteFloat, Field(ge=0, strict=True)]
Positive = Annotated[FiniteFloat, Field(gt=0, strict=True)]
RiskLimit = Annotated[FiniteFloat, Field(gt=0, le=1, strict=True)]
Count = Annotated[int, Field(ge=0, strict=True)]
Name = Annotated[str, Field(min_length=1, pattern=r"\S")]
Density = Annotated[
    Quantity,
    Field(description="Ground flash density, for example 4 in 1/km^2/year"),
]


def nonnegative_in(unit: str, *, positive: bool = False, maximum: float | None = None):
    def validate(quantity: Quantity) -> Quantity:
        value = quantity.to(unit)
        if not isfinite(value) or value < 0 or (positive and value == 0):
            bound = "positive" if positive else "nonnegative"
            raise ValueError(f"Expected a finite {bound} quantity")
        if maximum is not None and value > maximum:
            raise ValueError(f"Must be at most {maximum:g} {unit}")
        return quantity

    return AfterValidator(validate)


Length = Annotated[
    Quantity, AfterValidator(require_dimension("[length]")), nonnegative_in("m"),
    Field(json_schema_extra={"units": ["m", "mm", "ft", "km"]}),
]
PositiveLength = Annotated[Length, nonnegative_in("m", positive=True)]
Area = Annotated[
    Quantity, AfterValidator(require_dimension("[length] ** 2")), nonnegative_in("m^2"),
    Field(json_schema_extra={"units": ["m^2", "ft^2", "km^2"]}),
]
FlashDensity = Annotated[
    Density, AfterValidator(require_dimension("1 / [length] ** 2 / [time]")),
    nonnegative_in("1/km^2/year"),
    Field(json_schema_extra={"units": ["1/km^2/year", "1/m^2/year"]}),
]
ExposureTime = Annotated[
    Quantity, AfterValidator(require_dimension("[time]")), nonnegative_in("hour", maximum=8760),
    Field(json_schema_extra={"units": ["hour", "day"]}),
]


def table_choice(table: Mapping):
    def validate(value: str) -> str:
        if value not in table:
            raise ValueError(f"Choose one of: {', '.join(table)}")
        return value

    return Annotated[str, AfterValidator(validate), WithJsonSchema({"type": "string", "enum": list(table)})]


Location = table_choice(tables.CD)
SPD = table_choice(tables.PSPD)


def withstand_kv(quantity: Quantity) -> float:
    kv = quantity.to("kV")
    for option in tables.WITHSTAND_KV:
        if isclose(kv, option, rel_tol=1e-12, abs_tol=0.0):
            return option
    raise ValueError(f"Withstand voltage must be one of {tables.WITHSTAND_KV} kV")


def validate_voltage(quantity: Quantity) -> Quantity:
    withstand_kv(quantity)
    return quantity


Withstand = Annotated[
    Quantity, AfterValidator(require_dimension("[electric_potential]")), AfterValidator(validate_voltage),
    Field(
        description="Impulse withstand voltage (1, 1.5, 2.5, 4 or 6 kV, or equivalent)",
        json_schema_extra={"units": ["kV", "V"]},
    ),
]


class Geometry(DesignModel):
    length: PositiveLength
    width: PositiveLength
    height: PositiveLength
    protrusion_height: Length | None = None
    graphical_collection_area: Area | None = None
    location: Location


class StructureProtection(DesignModel):
    lps_class: table_choice(tables.PB) = "none"
    bonding_spd: SPD = "none"
    external_mesh_width: PositiveLength | None = None


class Structure(Geometry, StructureProtection):
    perimeter_length: PositiveLength | None = None
    perimeter_width: PositiveLength | None = None


class IncomingLine(DesignModel):
    name: Name
    kind: table_choice(tables.PLI)
    length: PositiveLength = Quantity(value=1000, unit="m")
    installation: table_choice(tables.CI)
    type_factor: table_choice(tables.CT) = "lv_or_telecom"
    environment: table_choice(tables.CE)
    entrance: table_choice(tables.CLD_CLI)
    screen_resistance_category: table_choice(tables.PLD) = "unshielded_or_unbonded"
    withstand_voltage: Withstand
    adjacent_structure: Geometry | None = None
    # Effective area overrides let callers account for overlap or use surveyed areas.
    direct_collection_area: Area | None = None
    nearby_collection_area: Area | None = None


class SystemProtection(DesignModel):
    wiring: table_choice(tables.KS3) = "large_loop"
    coordinated_spd: SPD = "none"
    shielded_internal_system: bool = False
    isolated_from_induction: bool = False


class LineProtection(SystemProtection):
    internal_system: bool = True


class StandaloneSystem(SystemProtection):
    name: Name
    withstand_voltage: Withstand


class AssetValues(DesignModel):
    # All values use the same currency or common valuation basis.
    heritage: NonNegative = 0
    animals: NonNegative = 0
    building: NonNegative = 0
    contents: NonNegative = 0
    internal_systems: NonNegative = 0

    @property
    def economic_total(self) -> float:
        return self.animals + self.building + self.contents + self.internal_systems


StrikeShockProtection = set[table_choice(tables.PTA)]
LineShockProtection = set[table_choice(tables.PTU)]
FireProtection = table_choice(tables.RP)


class Zone(DesignModel):
    name: Name
    people: Count
    time_present: ExposureTime = Quantity(value=8760, unit="hour")
    surface: table_choice(tables.RT)
    strike_shock_protection: StrikeShockProtection = Field(default_factory=set)
    line_shock_protection: LineShockProtection = Field(default_factory=set)
    fire_risk: table_choice(tables.RF)
    fire_protection: FireProtection = "none"
    special_hazard: table_choice(tables.HZ) = "none"
    life_physical_loss: table_choice(tables.LF1) = "other"
    life_system_loss: table_choice(tables.LO1) = "none"
    public_service: table_choice(tables.LF2_LO2) = "none"
    service_users: Count = 0
    heritage_loss: table_choice(tables.LF3) = "none"
    economic_physical_loss: table_choice(tables.LF4) = "other"
    economic_system_loss: table_choice(tables.LO4) = "none"
    assets: AssetValues = Field(default_factory=AssetValues)
    internal_mesh_width: PositiveLength | None = None
    line_protection: dict[str, LineProtection] = Field(default_factory=dict)
    standalone_systems: list[StandaloneSystem] = Field(default_factory=list)


class RiskLimits(DesignModel):
    R1: RiskLimit = 1e-5
    R2: RiskLimit = 1e-3
    R3: RiskLimit = 1e-4
    R4: RiskLimit = 1e-3


class BaselineZoneProtection(DesignModel):
    """Protection settings that differ between the baseline and the proposed zone."""

    strike_shock_protection: StrikeShockProtection = Field(default_factory=set)
    line_shock_protection: LineShockProtection = Field(default_factory=set)
    fire_protection: FireProtection = "none"
    internal_mesh_width: PositiveLength | None = None
    line_protection: dict[str, LineProtection] = Field(default_factory=dict)
    standalone_systems: dict[str, SystemProtection] = Field(default_factory=dict)


class BaselineProtection(DesignModel):
    structure: StructureProtection = Field(default_factory=StructureProtection)
    zones: dict[str, BaselineZoneProtection] = Field(default_factory=dict)


AnnualRate = Annotated[FiniteFloat, Field(ge=0, strict=True)]


class CostBenefitInput(DesignModel):
    currency: Annotated[str, Field(pattern=r"^[A-Z]{3}$", description="Three-letter currency code")]
    capital_cost: NonNegative
    interest_rate: AnnualRate = Field(description="Annual fraction, for example 0.04 for 4%")
    amortization_rate: AnnualRate = Field(description="Annual fraction, for example 0.05 for 5%")
    maintenance_rate: AnnualRate = Field(description="Annual fraction, for example 0.01 for 1%")
    baseline: BaselineProtection

    @field_serializer("baseline")
    def serialize_baseline(self, baseline: BaselineProtection) -> dict:
        # An omitted override inherits the proposed setting when the input is replayed.
        return baseline.model_dump(mode="json", exclude_unset=True)


class LightningRiskInput(DesignModel):
    structure: Structure
    flash_density: FlashDensity
    total_people: Count
    total_service_users: Count = 0
    total_structure_value: Positive | None = None
    economic_basis: Literal["representative", "value_weighted", "cost_benefit"] = "representative"
    cost_benefit: CostBenefitInput | None = None
    lines: list[IncomingLine] = Field(default_factory=list)
    zones: list[Zone] = Field(min_length=1)
    tolerable_risks: RiskLimits = Field(default_factory=RiskLimits)


class StructureExposure(DesignModel):
    AD: NonNegative
    AM: NonNegative
    ND: NonNegative
    NM: NonNegative


class LineExposure(DesignModel):
    name: str
    ADJ: NonNegative
    AL: NonNegative
    AI: NonNegative
    NDJ: NonNegative
    NL: NonNegative
    NI: NonNegative


class RiskTotals(DesignModel):
    R1: NonNegative
    R2: NonNegative
    R3: NonNegative
    R4: NonNegative


class RiskComponents(DesignModel):
    RA: NonNegative = 0
    RB: NonNegative = 0
    RC: NonNegative = 0
    RM: NonNegative = 0
    RU: NonNegative = 0
    RV: NonNegative = 0
    RW: NonNegative = 0
    RZ: NonNegative = 0


class DamageLoss(DesignModel):
    shock: NonNegative
    physical: NonNegative
    systems: NonNegative


class ZoneRisk(DesignModel):
    name: str
    damage_rates: RiskComponents
    losses: dict[Literal["R1", "R2", "R3", "R4"], DamageLoss]
    components: dict[Literal["R1", "R2", "R3", "R4"], RiskComponents]
    risks: RiskTotals


class ZoneEconomicLoss(DesignModel):
    name: str
    baseline_r4: NonNegative
    protected_r4: NonNegative
    annual_baseline_loss: NonNegative
    annual_residual_loss: NonNegative


class CostBenefitResult(DesignModel):
    currency: str
    baseline_r4: NonNegative
    protected_r4: NonNegative
    annual_baseline_loss: NonNegative
    annual_residual_loss: NonNegative
    annual_protection_cost: NonNegative
    annual_savings: FiniteFloat
    justified: bool
    zones: list[ZoneEconomicLoss]


class LightningRiskOutput(DesignModel):
    inputs: LightningRiskInput
    structure: StructureExposure
    lines: list[LineExposure]
    zones: list[ZoneRisk]
    risks: RiskTotals
    cost_benefit: CostBenefitResult | None = None
