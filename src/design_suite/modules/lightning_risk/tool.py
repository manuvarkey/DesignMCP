from math import fsum, isclose, pi, prod

from design_suite.core.base import BaseDesignTool, DomainError
from design_suite.core.registry import register_tool
from design_suite.core.schemas import CalcStep, CheckResult, Message

from . import tables as t
from .economics import baseline_inputs, cost_steps, evaluate_costs
from .schemas import (
    DamageLoss,
    Geometry,
    IncomingLine,
    LightningRiskInput,
    LightningRiskOutput,
    LineExposure,
    LineProtection,
    RiskComponents,
    RiskTotals,
    StructureExposure,
    SystemProtection,
    Zone,
    ZoneRisk,
    withstand_kv,
)

DAMAGE_BY_COMPONENT = {
    "RA": "shock", "RB": "physical", "RC": "systems", "RM": "systems",
    "RU": "shock", "RV": "physical", "RW": "systems", "RZ": "systems",
}


def collection_area(geometry: Geometry) -> float:
    length = geometry.length.to("m")
    width = geometry.width.to("m")
    height = geometry.height.to("m")
    protrusion = geometry.protrusion_height.to("m") if geometry.protrusion_height else 0.0
    surveyed = geometry.graphical_collection_area.to("m^2") if geometry.graphical_collection_area else 0.0
    return max(length * width + 6 * height * (length + width) + 9 * pi * height**2,
               9 * pi * protrusion**2, surveyed)


def line_exposure(line: IncomingLine, density: float) -> LineExposure:
    length = line.length.to("m")
    ad_j = collection_area(line.adjacent_structure) if line.adjacent_structure else 0.0
    cd_j = t.CD[line.adjacent_structure.location] if line.adjacent_structure else 0.0
    al = line.direct_collection_area.to("m^2") if line.direct_collection_area else 40 * length
    ai = line.nearby_collection_area.to("m^2") if line.nearby_collection_area else 4000 * length
    ct = t.CT[line.type_factor]
    line_factor = density * t.CI[line.installation] * t.CE[line.environment] * ct * 1e-6
    return LineExposure(name=line.name, ADJ=ad_j, AL=al, AI=ai,
                        NDJ=density * ad_j * cd_j * ct * 1e-6,
                        NL=al * line_factor, NI=ai * line_factor)


def system_probabilities(
    system: SystemProtection, kv: float, cld: float, ks1: float, ks2: float, has_lps: bool,
) -> tuple[float, float]:
    pspd = t.PSPD[system.coordinated_spd]
    pc = (pspd if has_lps else 1.0) * (cld if system.shielded_internal_system else 1.0)
    pm = 0.0 if system.isolated_from_induction else pspd * (ks1 * ks2 * t.KS3[system.wiring] / kv)**2
    return pc, pm


def any_system(probabilities: list[float]) -> float:
    # Accumulating the union directly preserves small probabilities.
    combined = 0.0
    for probability in probabilities:
        combined += (1.0 - combined) * probability
    return combined


def zone_damage_rates(
    data: LightningRiskInput, zone: Zone, structure: StructureExposure, lines: list[LineExposure],
) -> RiskComponents:
    pb = t.PB[data.structure.lps_class]
    peb = t.PEB[data.structure.bonding_spd]
    pta = prod(t.PTA[measure] for measure in sorted(zone.strike_shock_protection)) if pb < 1 else 1.0
    ptu = prod(t.PTU[measure] for measure in sorted(zone.line_shock_protection))
    external_mesh = data.structure.external_mesh_width
    internal_mesh = zone.internal_mesh_width
    ks1 = min(1.0, 0.12 * external_mesh.to("m")) if external_mesh else 1.0
    ks2 = min(1.0, 0.12 * internal_mesh.to("m")) if internal_mesh else 1.0

    pcs, pms = [], []
    rus, rvs, rws, rzs = [], [], [], []
    for line, exposure in zip(data.lines, lines, strict=True):
        protection = zone.line_protection.get(line.name) or LineProtection()
        kv = withstand_kv(line.withstand_voltage)
        voltage_index = t.WITHSTAND_KV.index(kv)
        cld, cli = t.CLD_CLI[line.entrance]
        pld = t.PLD[line.screen_resistance_category][voltage_index]
        pli = t.PLI[line.kind][voltage_index]
        pspd = t.PSPD[protection.coordinated_spd]
        direct_events = exposure.NL + exposure.NDJ
        rv = direct_events * peb * pld * cld
        rvs.append(rv)
        rus.append(rv * ptu)
        if protection.internal_system:
            pc, pm = system_probabilities(protection, kv, cld, ks1, ks2, pb < 1)
            pcs.append(pc)
            pms.append(pm)
            rws.append(direct_events * pspd * pld * cld)
            rzs.append(exposure.NI * pspd * pli * cli)

    for system in zone.standalone_systems:
        pc, pm = system_probabilities(system, withstand_kv(system.withstand_voltage), 0.0, ks1, ks2, pb < 1)
        pcs.append(pc)
        pms.append(pm)

    return RiskComponents(
        RA=structure.ND * pta * pb, RB=structure.ND * pb,
        RC=structure.ND * any_system(pcs), RM=structure.NM * any_system(pms),
        RU=fsum(rus), RV=fsum(rvs), RW=fsum(rws), RZ=fsum(rzs),
    )


def zone_losses(data: LightningRiskInput, zone: Zone) -> dict[str, DamageLoss]:
    occupancy = zone.people / data.total_people * (zone.time_present.to("hour") / 8760) if data.total_people else 0
    service_share = zone.service_users / data.total_service_users if data.total_service_users else 0
    rt = t.RT[zone.surface]
    rp = 1.0 if zone.fire_risk in t.EXPLOSION_RF else t.RP[zone.fire_protection]
    fire = rp * t.RF[zone.fire_risk]
    lf2, lo2 = t.LF2_LO2[zone.public_service]
    assets = zone.assets
    total_value = data.total_structure_value
    heritage_share = assets.heritage / total_value if total_value else 0.0
    animal_share = float(assets.animals > 0)
    goods_share = system_share = 1.0
    if data.economic_basis != "representative":
        assert total_value is not None
        animal_share = assets.animals / total_value
        goods_share = assets.economic_total / total_value
        system_share = assets.internal_systems / total_value

    return {
        "R1": DamageLoss(
            shock=rt * t.LT1 * occupancy,
            physical=fire * t.HZ[zone.special_hazard] * t.LF1[zone.life_physical_loss] * occupancy,
            systems=t.LO1[zone.life_system_loss] * occupancy,
        ),
        "R2": DamageLoss(shock=0, physical=fire * lf2 * service_share, systems=lo2 * service_share),
        "R3": DamageLoss(shock=0, physical=fire * t.LF3[zone.heritage_loss] * heritage_share, systems=0),
        "R4": DamageLoss(
            shock=rt * t.LT4 * animal_share, physical=fire * t.LF4[zone.economic_physical_loss] * goods_share,
            systems=t.LO4[zone.economic_system_loss] * system_share,
        ),
    }


def zone_risk(
    data: LightningRiskInput, zone: Zone, structure: StructureExposure, lines: list[LineExposure],
) -> ZoneRisk:
    rates = zone_damage_rates(data, zone, structure, lines)
    losses = zone_losses(data, zone)
    components = {}
    totals = {}
    for risk, loss in losses.items():
        values = {
            component: rate * getattr(loss, DAMAGE_BY_COMPONENT[component])
            for component, rate in rates.model_dump().items()
        }
        components[risk] = RiskComponents(**values)
        totals[risk] = fsum(values.values())
    return ZoneRisk(name=zone.name, damage_rates=rates, losses=losses, components=components,
                    risks=RiskTotals(**totals))


@register_tool
class LightningRiskTool(BaseDesignTool[LightningRiskInput, LightningRiskOutput]):
    """Assess lightning risk and evaluate the economics of protection."""

    tool_name = "lightning_risk"
    discipline = "electrical"
    tool_version = "0.1.0"
    standard_code = "IEC 62305-2:2010"
    input_schema = LightningRiskInput
    output_schema = LightningRiskOutput
    report_package = __package__

    def check_domain_rules(self, data: LightningRiskInput) -> None:
        line_names = {line.name for line in data.lines}
        zone_names = {zone.name for zone in data.zones}
        if len(line_names) != len(data.lines) or len(zone_names) != len(data.zones):
            raise DomainError("Line names and zone names must each be unique")
        if data.total_structure_value is None and (
            data.economic_basis != "representative" or any(zone.heritage_loss != "none" for zone in data.zones)
        ):
            raise DomainError("Provide total_structure_value for value-weighted R4 or cultural-heritage R3")

        if (data.economic_basis == "cost_benefit") != (data.cost_benefit is not None):
            raise DomainError("Supply cost_benefit exactly when economic_basis is cost_benefit")
        if data.cost_benefit is not None:
            assert data.total_structure_value is not None
            baseline_inputs(data, data.cost_benefit)
            assets_total = fsum(zone.assets.economic_total for zone in data.zones)
            if not isclose(assets_total, data.total_structure_value, rel_tol=1e-12):
                raise DomainError("For Annex D, the economic assets across all zones must sum to total_structure_value")

        for zone in data.zones:
            if len({system.name for system in zone.standalone_systems}) != len(zone.standalone_systems):
                raise DomainError(f"Zone {zone.name!r} has duplicate standalone system names")
            unknown = zone.line_protection.keys() - line_names
            if unknown:
                raise DomainError(f"Zone {zone.name!r} references unknown lines: {', '.join(sorted(unknown))}")
            if zone.people > data.total_people or zone.service_users > data.total_service_users:
                raise DomainError(f"Zone {zone.name!r} counts exceed the structure totals")
            if (zone.public_service != "none") and not zone.service_users:
                raise DomainError(f"Zone {zone.name!r} requires service_users for its public-service loss")
            if zone.heritage_loss != "none" and not zone.assets.heritage:
                raise DomainError(f"Zone {zone.name!r} requires a heritage asset value for its heritage loss")

        if data.total_structure_value is not None:
            for label, amount in (
                ("economic assets", fsum(zone.assets.economic_total for zone in data.zones)),
                ("heritage assets", fsum(zone.assets.heritage for zone in data.zones)),
            ):
                if amount > data.total_structure_value and not isclose(amount, data.total_structure_value, rel_tol=1e-12):
                    raise DomainError(f"Zone {label} exceed total_structure_value")

    def calculate(self, data: LightningRiskInput) -> LightningRiskOutput:
        density = data.flash_density.to("1/km^2/year")
        geometry = data.structure
        length = (geometry.perimeter_length or geometry.length).to("m")
        width = (geometry.perimeter_width or geometry.width).to("m")
        ad = collection_area(geometry)
        am = 1000 * (length + width) + pi * 500**2
        structure = StructureExposure(AD=ad, AM=am, ND=density * ad * t.CD[geometry.location] * 1e-6,
                                      NM=density * am * 1e-6)
        lines = [line_exposure(line, density) for line in data.lines]
        zones = [zone_risk(data, zone, structure, lines) for zone in data.zones]
        totals = {risk: fsum(getattr(zone.risks, risk) for zone in zones) for risk in RiskTotals.model_fields}
        costs = None
        if data.cost_benefit is not None:
            assert data.total_structure_value is not None
            baseline_data = baseline_inputs(data, data.cost_benefit)
            baseline_zones = [zone_risk(baseline_data, zone, structure, lines) for zone in baseline_data.zones]
            costs = evaluate_costs(data.cost_benefit, data.total_structure_value, baseline_zones, zones)
        return LightningRiskOutput(inputs=data, structure=structure, lines=lines, zones=zones,
                                   risks=RiskTotals(**totals), cost_benefit=costs)

    def diagnostics(
        self, data: LightningRiskInput, results: LightningRiskOutput,
    ) -> tuple[list[CheckResult], list[CalcStep], list[Message]]:
        steps = [
            CalcStep(label="AD", formula="max(L W + 6 H (L + W) + 9 π H², 9 π Hp², surveyed AD)",
                     value=results.structure.AD, unit="m²"),
            CalcStep(label="AM", formula="1000 (perimeter length + perimeter width) + π 500²",
                     value=results.structure.AM, unit="m²"),
            CalcStep(label="ND", formula="Ng × AD × Cd × 10⁻⁶", value=results.structure.ND, unit="1/year"),
            CalcStep(label="NM", formula="Ng × AM × 10⁻⁶", value=results.structure.NM, unit="1/year"),
        ]
        for line, exposure in zip(data.lines, results.lines, strict=True):
            descriptions = (
                ("ADJ", "Adjacent structure collection area, using the AD method", "m²"),
                ("AL", "Surveyed AL" if line.direct_collection_area else "40 × line length", "m²"),
                ("AI", "Surveyed AI" if line.nearby_collection_area else "4000 × line length", "m²"),
                ("NDJ", "Ng × ADJ × CDJ × CT × 10⁻⁶", "1/year"),
                ("NL", "Ng × AL × CI × CE × CT × 10⁻⁶", "1/year"),
                ("NI", "Ng × AI × CI × CE × CT × 10⁻⁶", "1/year"),
            )
            for field, formula, unit in descriptions:
                steps.append(CalcStep(label=f"{line.name} / {field}", formula=formula,
                                      value=getattr(exposure, field), unit=unit))

        rate_formulas = {
            "RA": "ND × PA", "RB": "ND × PB", "RC": "ND × PC", "RM": "NM × PM",
            "RU": "Σlines (NL + NDJ) × PU", "RV": "Σlines (NL + NDJ) × PV",
            "RW": "Σlines (NL + NDJ) × PW", "RZ": "Σlines NI × PZ",
        }
        loss_formulas = {
            "R1": ("rt × LT1 × nz/nt × tz/8760", "rp × rf × hz × LF1 × nz/nt × tz/8760",
                   "LO1 × nz/nt × tz/8760"),
            "R2": ("0", "rp × rf × LF2 × zone users / total users", "LO2 × zone users / total users"),
            "R3": ("0", "rp × rf × LF3 × heritage value / total value", "0"),
            "R4": ("rt × LT4 where animal loss applies", "rp × rf × LF4", "LO4"),
        }
        if data.economic_basis != "representative":
            loss_formulas["R4"] = ("rt × LT4 × animal value / total value",
                                   "rp × rf × LF4 × zone assets / total value",
                                   "LO4 × system value / total value")

        for zone in results.zones:
            for component, rate in zone.damage_rates.model_dump().items():
                steps.append(CalcStep(label=f"{zone.name} / {component} damage rate",
                                      formula=rate_formulas[component], value=rate, unit="1/year"))
            for risk, loss in zone.losses.items():
                for (damage, value), formula in zip(loss.model_dump().items(), loss_formulas[risk], strict=True):
                    steps.append(CalcStep(label=f"{zone.name} / {risk} {damage} loss fraction",
                                          formula=formula, value=value, unit="dimensionless"))
                steps.append(CalcStep(label=f"{zone.name} / {risk}",
                                      formula="Σcomponents (damage rate × loss fraction)",
                                      value=getattr(zone.risks, risk), unit="1/year"))

        warnings = []
        if data.economic_basis == "value_weighted":
            warnings.append(Message(
                code="value_weighted_r4",
                message="The R4 comparison uses the workbook’s value-weighted result. "
                        "Annex D uses a cost-benefit calculation. The representative R4 limit uses unweighted losses.",
            ))
        if data.structure.lps_class == "none":
            for zone in data.zones:
                provisions = [*zone.line_protection.values(), *zone.standalone_systems]
                if zone.strike_shock_protection or any(system.coordinated_spd != "none" for system in provisions):
                    warnings.append(Message(
                        code="lps_needed_for_reductions",
                        message=f"Zone {zone.name!r} has no qualifying LPS. Direct-strike PA and PC omit "
                                "the reductions from shock protection and coordinated SPDs, respectively.",
                    ))
        checks = []
        for risk, actual in results.risks.model_dump().items():
            steps.append(CalcStep(label=risk, formula=f"Σzones {risk}", value=actual, unit="1/year"))
            if risk == "R4" and results.cost_benefit is not None:
                continue
            limit = getattr(data.tolerable_risks, risk)
            rule = f"{risk} ≤ RT{risk[1:]}"
            if risk == "R4" and data.economic_basis == "value_weighted":
                rule += " (workbook comparison)"
            checks.append(CheckResult(rule=rule, actual=actual, limit=limit, unit="1/year", passed=actual <= limit))
        if results.cost_benefit is not None:
            steps.extend(cost_steps(results.cost_benefit))
        return checks, steps, warnings
