"""Reference workbook examples and checks for intentional method corrections."""

import json
from importlib.resources import files
from math import log10, pi

import pytest

from design_suite.core.registry import get_tool
from design_suite.reporting.html_renderer import HTMLReportRenderer

TOOLS = (
    "gravity_pipe", "lift_traffic", "lumen_method", "pump_head",
    "room_acoustics", "room_cooling_load", "ups_battery",
)


def example(name):
    package = files(f"design_suite.modules.{name}")
    return json.loads(package.joinpath("example_input.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("name", TOOLS)
def test_packaged_example_runs_and_renders(name):
    tool = get_tool(name)
    response = tool.execute_item(example(name))
    assert response.status in ("pass", "fail")
    html = HTMLReportRenderer(tool.report_package).render(response)
    assert "Results" in html
    assert "Calculation steps" in html
    assert "Input SHA-256" in html


def test_gravity_pipe_against_workbook_rows_seven_and_fourteen():
    tool = get_tool("gravity_pipe")
    request = example("gravity_pipe")
    response = tool.execute_item(request)
    assert response.results.discharge.to("L/s") == pytest.approx(8.95, abs=0.005)
    assert response.results.mean_velocity.to("m/s") == pytest.approx(0.57, abs=0.005)
    request["inputs"].update(
        diameter={"value": 50, "unit": "cm"}, water_depth={"value": 400, "unit": "mm"},
    )
    result = tool.execute_item(request).results
    assert result.discharge.to("L/s") == pytest.approx(228.94, abs=0.005)
    assert result.wetted_area.to("m^2") == pytest.approx(0.1684, abs=0.00005)


def test_gravity_pipe_dry_and_full_limits():
    tool = get_tool("gravity_pipe")
    request = example("gravity_pipe")
    request["inputs"]["water_depth"]["value"] = 0
    response = tool.execute_item(request)
    assert response.status == "fail"
    assert response.results.discharge.value == 0
    request["inputs"]["water_depth"]["value"] = 200
    result = tool.execute_item(request).results
    assert result.wetted_area.to("m^2") == pytest.approx(pi * 0.1**2)
    assert result.manning_n == pytest.approx(0.011)


@pytest.mark.parametrize(("traffic", "round_trip", "passengers"), [
    ("up_peak", 127.9950451567, 56),
    ("down_peak", 82.9596268383, 87),
    ("mid_day", 202.1142988333, 36),
])
def test_lift_traffic_uses_unrounded_stops_and_reversal(traffic, round_trip, passengers):
    request = example("lift_traffic")
    request["inputs"]["traffic_peak"] = traffic
    result = get_tool("lift_traffic").execute_item(request).results
    assert result.average_highest_reversal_floor == pytest.approx(8.699043518213)
    assert result.average_stops == pytest.approx(6.810160727769)
    assert result.round_trip_time.to("s") == pytest.approx(round_trip)
    assert round(result.passengers_per_five_minutes) == passengers


def test_lighting_corrects_cu_lookup_and_flags_undersized_grid():
    request = example("lumen_method")
    request["inputs"]["installed_grid"]["maximum_spacing_to_height_ratio"] = 1
    response = get_tool("lumen_method").execute_item(request)
    assert response.status == "fail"
    assert [check.passed for check in response.checks] == [False, False, True]
    assert response.results.room_cavity_ratio == pytest.approx(5.2875)
    # The 70/50 panel column is 67% at RCR 5 and 60% at RCR 6.
    assert response.results.coefficient_of_utilization == pytest.approx(0.649875)
    assert response.results.maintained_average_illuminance.to("lux") == pytest.approx(337.83102)
    assert response.results.minimum_luminaires == 6


def test_lighting_rejects_extrapolation_with_actionable_error_and_accepts_project_cu():
    tool = get_tool("lumen_method")
    request = example("lumen_method")
    request["inputs"]["ceiling_height"]["value"] = 12
    response = tool.execute_item(request)
    assert response.status == "error"
    assert response.errors[0].code == "domain_error"
    assert "0–10" in response.errors[0].message
    request["inputs"].pop("photometric_table")
    request["inputs"].pop("installed_grid")
    request["inputs"]["coefficient_of_utilization"] = 0.6
    result = tool.execute_item(request)
    assert result.status == "pass"
    assert result.results.assessed_luminaires == 7


def test_pump_reproduces_well_duty_to_workbook_display_precision():
    request = example("pump_head")
    result = get_tool("pump_head").execute_item(request).results
    assert result.total_dynamic_head.to("m") == pytest.approx(26.1, abs=0.05)
    assert result.motor_input_power_with_margin.to("hp") == pytest.approx(1.9, abs=0.05)
    for section, roughness in zip(result.sections, (0.15 / 50, 0.15 / 65)):
        # Colebrook equation checked independently against the returned friction factor.
        inverse = section.darcy_friction_factor ** -0.5
        assert inverse == pytest.approx(-2 * log10(roughness / 3.7 + 2.51 * inverse / section.reynolds_number))


def test_pump_rejects_transitional_flow():
    request = example("pump_head")
    request["inputs"]["pump_flow"]["value"] = 0.35
    result = get_tool("pump_head").execute_item(request)
    assert result.status == "error"
    assert result.errors[0].code == "domain_error"
    assert "transitional" in result.errors[0].message


def test_cooling_load_preserves_watts_and_accepts_fahrenheit_temperature_difference():
    request = example("room_cooling_load")
    request["inputs"]["transmission_surfaces"][0]["effective_temperature_difference"] = {
        "value": 20.61, "unit": "delta_degF",
    }
    result = get_tool("room_cooling_load").execute_item(request).results
    assert result.transmission_sensible_load.to("W") == pytest.approx(522.12)
    assert result.solar_sensible_load.to("W") == pytest.approx(605.535)
    assert result.room_sensible_load.to("kW") == pytest.approx(2.416455)
    assert result.room_latent_load.to("kW") == pytest.approx(1.64815)
    assert result.total_room_load.to("kW") == pytest.approx(4.064605)


def test_acoustics_combines_subzero_levels_without_clamping():
    band = {"frequency_hz": 125, "source_level_db": 20, "net_path_loss_db": 30}
    result = get_tool("room_acoustics").execute_item({"inputs": {"paths": [
        {"name": "Fan", "bands": [band]}, {"name": "Diffuser", "bands": [band]},
    ]}}).results
    assert result.octave_bands[0].combined_sound_pressure_level.value == pytest.approx(-6.98970004336)


def test_ups_matches_workbook_and_does_not_round_cell_power_before_multiplying():
    result = get_tool("ups_battery").execute_item(example("ups_battery")).results
    assert round(result.required_watts_per_cell.to("W")) == 148
    assert round(result.estimated_current_per_string_at_mean_voltage.to("A")) == 74
    assert result.required_watts_per_battery.to("W") == pytest.approx(888.8888888889)
    assert result.current_per_string_at_end_voltage.to("A") == pytest.approx(84.65608465608)
