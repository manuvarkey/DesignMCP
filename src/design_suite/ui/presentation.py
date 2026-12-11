"""Optional presentation hints keyed by calculator input path."""

FORM_HINTS = {
    "lightning_risk": {
        "structure": {"label": "Structure geometry and protection", "order": -3},
        "lines": {"label": "Incoming lines", "item": "incoming line", "order": -2, "open": True},
        "zones": {"item": "zone", "order": -1},
        "zones.*.line_protection": {"label": "Protection by incoming line", "keys_from": "lines"},
        "cost_benefit.baseline.zones.*.line_protection": {"keys_from": "lines"},
        "cost_benefit.baseline.zones": {"keys_from": "zones"},
    },
    "lumen_method": {
        "photometric_table": {"label": "Photometric CU table"},
        "coefficient_of_utilization": {"label": "Project-specific CU"},
        "reference_luminous_flux": {"label": "Reference luminous flux per luminaire"},
    },
    "pump_head": {"pipe_sections": {"item": "pipe section"}},
    "room_cooling_load": {
        "transmission_surfaces": {"item": "transmission surface", "open": True},
        "solar_gains": {"item": "solar gain"},
        "internal_gains": {"item": "internal gain"},
        "outdoor_air": {"label": "Untreated outdoor air"},
    },
    "room_acoustics": {"paths": {"item": "sound path"}, "paths.*.bands": {"item": "octave band"}},
    "gravity_pipe": {"full_manning_n": {"label": "Full-flow Manning n"}},
    "ups_battery": {"ups_efficiency": {"label": "UPS efficiency"}},
    "lift_traffic": {"upper_floors": {"label": "Floors above the main terminal"}},
}
