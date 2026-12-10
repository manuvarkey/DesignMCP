# Lightning risk reference audit

The module implements the risk calculations represented by the supplied workbook and the 2010 edition of IEC 62305-2. The Annex D option calculates the baseline and proposed scenarios from the same structure, lines, exposures, and asset values.

| Calculation | Workbook cells | IEC 62305-2:2010 |
| --- | --- | --- |
| Structure and adjacent collection areas, near-structure and line areas | `BUILDING!E27:E28`, `E59:E61`, `E93:E95` | Annex A, A.2–A.5 |
| Annual dangerous events | `BUILDING!E30:E31`, `E63:E65`, `E97:E99` | Annex A, Equations A.4–A.11 |
| Location, installation, shielding and protection factors | `Tables!B6:G138` | Tables A.1–A.4 and B.1–B.9 |
| Material, occupancy, fire, service, heritage and economic losses | `Tables!B145:E232`, `Z1:Z3!E73:E84` | Annex C |
| Damage probabilities | `Z1:Z3!E55:E70` | Annex B and Equations 14–15 |
| Risk components and sum by zone | `Z1:Z3!E87:E132` | Clause 6, Equations 5–13 |
| R1–R4 sum and representative limits | `WO ABS!E7:G29` | Clause 5.3 |
| Annual baseline and residual loss, protection cost and savings | `Cost benefit analysis!D5:H25` | Annex D, Equations D.1–D.6 |

## Report layout and rounding

The HTML presentation follows Annex E's hospital and apartment-block examples on printed pages 71–83. Tables E.25, E.30 and E.31 inform the exposure, collection-area and annual-event tables. Tables E.33–E.36 inform the risk breakdown by damage source and zone. The linked index leads to the risk decision, economic assessment when selected, and supporting tables. Input factors and detailed formulas are in the annexure, which begins on a new printed page.

Annex E demonstrates mixed display precision. Examples show roughly three significant figures for collection areas and event rates, scaled risk tables (× 10⁻⁵ per year), and approximate-zero notation for small positive risks. The supplied pages do not specify a general rounding procedure. In the workbook, `BUILDING!E27:E28` displays whole square metres, `BUILDING!E30:E31` displays six decimal places, and `Z1!E87:E98` and `WO ABS!E7` display four and two decimal places respectively in scaled risk units. The comparison in `WO ABS!G7` uses the underlying numeric values.

The report shows three significant figures for areas, annual event rates, and risk totals. The zone component tables show three decimal places in scaled units and mark positive numbers below 0.001 as `< 0.001`. The summary increases precision if rounding would make a result and its limit appear identical. Numeric cells expose the unscaled value on hover. Calculation steps display five significant figures in their own units. JSON and compliance comparisons retain full precision.

## Treatment of source differences

- `BUILDING!E63` and `E97` multiply by the adjacent location factor twice. The module uses `CDJ × CT` from Equation A.5.
- `Tables!E208` gives telecommunications loss from system failure as 0.01. The module uses 0.001 from Table C.8, and distinguishes public-service users from people exposed to life-safety losses.
- The workbook applies all listed reductions directly. The module follows Annex B on the eligibility of protection against shock and coordinated SPDs for reducing direct-strike effects, and Annex C.4 on fire-protection factors in explosion zones.
- The workbook weights R4 losses by asset value and compares R4 to the representative limit. The default mode uses unweighted loss terms for that limit, following Table C.11. The `value_weighted` mode reproduces the workbook comparison and returns a warning. The `cost_benefit` mode evaluates the economics using calculated baseline and residual annual losses.
- The workbook has fixed power and telecom entries, and three zone sheets. The JSON input allows any number of representative lines or zones. A line entry models one effective section with uniform characteristics. Supply the effective areas when collection areas overlap. Entering multiple lines as distinct entries adds their line risk contributions.

The model uses workbook-style geometry, protection and loss categories and discrete impulse-withstand voltages from Tables B.8–B.9. A projected collection area may be supplied for irregular geometry. Projects that require line-section-by-section modeling, off-site consequences, or a different edition of the standard need a calculation model covering those conditions.

## Golden cases

The values in `tests/modules/fixtures` came from LibreOffice recalculations of copies of the supplied workbook. The workbook formulas were kept intact. The fixture request records the drivers that were filled or changed. The Python tests compare the structure and line exposures, each zone’s eight component values for each risk class, the four structure totals, and all four comparisons.

| Fixture | Scenario |
| --- | --- |
| `unprotected.json` | Populated building dimensions, two lines, and distinct exposure times across three zones |
| `protected.json` | Class I LPS, bonding and coordinated SPDs, shield mesh, and shorter lines |
| `multiple_losses.json` | Higher flash density, irregular geometry, adjacent structures, public-service and cultural-heritage losses |

Both adjacent structures in the third case use isolated locations and LV lines, where the workbook expression and the IEC equation give the same factor. Dedicated tests exercise the corrected formula with different factors and the corrected telecommunications value.

## Annex D cost-benefit calculation

- D.1 and D.3 multiply each zone’s baseline and proposed R4 by the total structure value. D.2 and D.4 sum the annual costs of loss over all zones to obtain CL and CRL.
- D.5 multiplies the capital cost by the sum of the annual interest, amortization, and maintenance rates to obtain CPM.
- D.6 calculates annual savings as CL minus CRL and CPM. Protection is economically justified when the savings are strictly positive. The calculation uses Annex D’s proportional annual cost method in a single currency.
- The example’s costs and valuations are illustrative. The calculated annual baseline loss is USD 487.46, residual loss is USD 1.86, and annual protection cost is USD 400.00. Net annual savings are USD 85.60.

## Validation against Annex E

| Example | Reference | Verification |
| --- | --- | --- |
| [Country house](../examples/iec-country-house.json) | E.2, Tables E.5–E.8 | Collection areas, annual events, and R1 before protection and under both protection alternatives. R1 is 2.51, 0.223, and 0.141 at the printed scale of 10⁻⁵. |
| [Apartment block](../examples/iec-apartment-block.json) | E.5, Tables E.41–E.45 | R1 and the protection decisions for all 16 rows covering 20 m and 40 m structures. The protected rows use the entrance bonding consistent with each LPS class. |

The examples validate loss of life (R1), the risk evaluated in these Annex E tables. Both omit the unoccupied outdoor zone as permitted by the examples. For the apartment block’s 20 m unprotected ordinary-fire row, the full-precision equations give 8.3647298 × 10⁻⁵ and Table E.45 prints 8.364 × 10⁻⁵. The decision agrees. The test documents the one-digit difference and preserves the unrounded result.
