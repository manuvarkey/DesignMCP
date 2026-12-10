"""Validation against the published IEC 62305-2:2010 Annex E case studies."""

import json
from pathlib import Path

import pytest

from design_suite.modules.lightning_risk import LightningRiskTool

EXAMPLES = Path(__file__).resolve().parents[2] / "examples"


def load_example(name):
    return json.loads((EXAMPLES / f"{name}.json").read_text(encoding="utf-8"))


def execute(request):
    result = LightningRiskTool().execute(json.dumps(request))
    assert not result.errors
    return result


@pytest.mark.parametrize(
    ("lps", "bonding", "expected", "passes"),
    [("none", "none", 2.51, False), ("none", "III-IV", 0.223, True), ("IV", "III-IV", 0.141, True)],
)
def test_iec_country_house(lps, bonding, expected, passes):
    """Tables E.5–E.8, with the unoccupied outdoor zone omitted as in the standard."""
    request = load_example("iec-country-house")
    request["inputs"]["structure"].update(lps_class=lps, bonding_spd=bonding)
    response = execute(request)
    results = response.results
    assert results.structure.AD == pytest.approx(2580, abs=5)
    assert results.structure.ND == pytest.approx(0.0103, abs=0.00005)
    for line, expected_events in zip(results.lines, (0.08, 0.16), strict=True):
        assert line.AL == 40_000
        assert line.NL == pytest.approx(expected_events)
    scaled = results.risks.R1 * 1e5
    assert scaled == pytest.approx(expected, abs=0.005 if expected == 2.51 else 0.0005)
    assert response.checks[0].passed is passes


@pytest.mark.parametrize(
    ("height", "fire", "lps", "bonding", "fire_protection", "printed", "passes"),
    [
        (20, "low", "none", "none", "none", "0.837", True),
        (20, "ordinary", "none", "none", "none", "8.364", False),
        (20, "ordinary", "III", "III-IV", "none", "0.776", True),
        (20, "ordinary", "IV", "III-IV", "manual", "0.747", True),
        (20, "high", "none", "none", "none", "83.64", False),
        (20, "high", "II", "II", "automatic", "0.764", True),
        (20, "high", "I", "I", "none", "1.553", False),
        (20, "high", "I", "I", "manual", "0.776", True),
        (40, "low", "none", "none", "none", "2.436", False),
        (40, "low", "none", "none", "automatic", "0.489", True),
        (40, "low", "IV", "III-IV", "none", "0.469", True),
        (40, "ordinary", "none", "none", "none", "24.34", False),
        (40, "ordinary", "IV", "III-IV", "automatic", "0.938", True),
        (40, "ordinary", "I", "I", "none", "0.475", True),
        (40, "high", "none", "none", "none", "243.4", False),
        (40, "high", "I", "I", "automatic", "0.949", True),
    ],
)
def test_iec_apartment_block(height, fire, lps, bonding, fire_protection, printed, passes):
    """Table E.45 using the entrance bonding associated with the selected LPS."""
    request = load_example("iec-apartment-block")
    data = request["inputs"]
    data["structure"]["height"]["value"] = height
    data["structure"].update(lps_class=lps, bonding_spd=bonding)
    data["zones"][0].update(fire_risk=fire, fire_protection=fire_protection)
    response = execute(request)
    scaled = response.results.risks.R1 * 1e5
    # This row prints 8.364, while the unrounded equations give 8.3647298.
    if printed == "8.364":
        assert scaled == pytest.approx(8.3647298105, abs=1e-9)
        assert abs(scaled - float(printed)) < 0.001
    else:
        assert f"{scaled:.{len(printed.split('.')[1])}f}" == printed
    assert response.checks[0].passed is passes
