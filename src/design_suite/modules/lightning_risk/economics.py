"""Annex D baseline preparation and cost-benefit calculations."""

from math import fsum

from design_suite.core.base import DomainError
from design_suite.core.schemas import CalcStep

from .schemas import (
    CostBenefitInput,
    CostBenefitResult,
    LightningRiskInput,
    LineProtection,
    ZoneEconomicLoss,
    ZoneRisk,
)


def baseline_inputs(data: LightningRiskInput, scenario: CostBenefitInput) -> LightningRiskInput:
    """Apply baseline protection overrides while sharing geometry, users, and assets."""
    unknown = scenario.baseline.zones.keys() - {zone.name for zone in data.zones}
    if unknown:
        raise DomainError(f"Cost-benefit baseline references unknown zones: {', '.join(sorted(unknown))}")
    line_names = {line.name for line in data.lines}

    # Each omitted setting inherits the proposed setting. An explicit null clears a mesh.
    zones = []
    for zone in data.zones:
        patch = scenario.baseline.zones.get(zone.name)
        if patch is None:
            zones.append(zone)
            continue
        unknown_lines = patch.line_protection.keys() - line_names
        unknown_systems = patch.standalone_systems.keys() - {item.name for item in zone.standalone_systems}
        if unknown_lines or unknown_systems:
            unknown_names = ", ".join(sorted(unknown_lines | unknown_systems))
            raise DomainError(f"Cost-benefit baseline zone {zone.name!r} references unknown systems or lines: {unknown_names}")

        line_settings = zone.line_protection.copy()
        for name, protection in patch.line_protection.items():
            inherited = line_settings.get(name, LineProtection())
            line_settings[name] = inherited.model_copy(update=protection.model_dump(exclude_unset=True))
        systems = [
            system.model_copy(update=patch.standalone_systems[system.name].model_dump(exclude_unset=True))
            if system.name in patch.standalone_systems else system
            for system in zone.standalone_systems
        ]
        zone_patch = patch.model_dump(exclude_unset=True, exclude={"line_protection", "standalone_systems"})
        if "internal_mesh_width" in patch.model_fields_set:
            zone_patch["internal_mesh_width"] = patch.internal_mesh_width
        zones.append(zone.model_copy(update={
            **zone_patch, "line_protection": line_settings, "standalone_systems": systems,
        }))

    structure_patch = scenario.baseline.structure.model_dump(exclude_unset=True)
    if "external_mesh_width" in scenario.baseline.structure.model_fields_set:
        structure_patch["external_mesh_width"] = scenario.baseline.structure.external_mesh_width
    structure = data.structure.model_copy(update=structure_patch)
    return data.model_copy(update={
        "structure": structure, "zones": zones, "economic_basis": "value_weighted", "cost_benefit": None,
    })


def evaluate_costs(
    scenario: CostBenefitInput, total_value: float, baseline: list[ZoneRisk], protected: list[ZoneRisk],
) -> CostBenefitResult:
    """Evaluate annual costs and justification using Equations D.1–D.6."""
    zones = [
        ZoneEconomicLoss(
            name=proposed.name, baseline_r4=base.risks.R4, protected_r4=proposed.risks.R4,
            annual_baseline_loss=base.risks.R4 * total_value,
            annual_residual_loss=proposed.risks.R4 * total_value,
        )
        for base, proposed in zip(baseline, protected, strict=True)
    ]
    baseline_loss = fsum(zone.annual_baseline_loss for zone in zones)
    residual_loss = fsum(zone.annual_residual_loss for zone in zones)
    protection_cost = scenario.capital_cost * fsum((
        scenario.interest_rate, scenario.amortization_rate, scenario.maintenance_rate,
    ))
    savings = fsum((baseline_loss, -residual_loss, -protection_cost))
    return CostBenefitResult(
        currency=scenario.currency, baseline_r4=fsum(zone.baseline_r4 for zone in zones),
        protected_r4=fsum(zone.protected_r4 for zone in zones), annual_baseline_loss=baseline_loss,
        annual_residual_loss=residual_loss, annual_protection_cost=protection_cost,
        annual_savings=savings, justified=savings > 0, zones=zones,
    )


def cost_steps(result: CostBenefitResult) -> list[CalcStep]:
    """Record the Annex D values and equations for the calculation audit."""
    annual_currency = f"{result.currency}/year"
    steps = []
    for zone in result.zones:
        steps.extend([
            CalcStep(label=f"{zone.name} / CLZ", formula="R4Z × ct (D.1)",
                     value=zone.annual_baseline_loss, unit=annual_currency),
            CalcStep(label=f"{zone.name} / CRLZ", formula="R′4Z × ct (D.3)",
                     value=zone.annual_residual_loss, unit=annual_currency),
        ])
    for label, formula, value in (
        ("CL", "Σzones CLZ (D.2)", result.annual_baseline_loss),
        ("CRL", "Σzones CRLZ (D.4)", result.annual_residual_loss),
        ("CPM", "CP × (i + a + m) (D.5)", result.annual_protection_cost),
        ("SM", "CL − (CRL + CPM) (D.6)", result.annual_savings),
    ):
        steps.append(CalcStep(label=label, formula=formula, value=value, unit=annual_currency))
    return steps
