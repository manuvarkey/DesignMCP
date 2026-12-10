"""IEC 62305-2:2010 lookup factors used by the reference workbook.

Keys are JSON input options. See the reference audit for differences between
the workbook lookups and the supplied standard.
"""

# Annex A, Tables A.1–A.4
CD = {"surrounded_by_taller": 0.25, "surrounded": 0.5, "isolated": 1.0, "hilltop": 2.0}
CI = {"aerial": 1.0, "buried": 0.5, "buried_in_meshed_earth": 0.01}
CT = {"lv_or_telecom": 1.0, "hv_with_transformer": 0.2}
CE = {"rural": 1.0, "suburban": 0.5, "urban": 0.1, "urban_with_tall_buildings": 0.01}

# Annex B, Tables B.1–B.9
PTU = {"warning_notices": 0.1, "insulation": 0.01, "physical_restrictions": 0.0}
PTA = {**PTU, "soil_equipotentialization": 0.01, "natural_down_conductor": 0.0}
PB = {
    "none": 1.0, "IV": 0.2, "III": 0.1, "II": 0.05, "I": 0.02,
    "I_with_natural_down_conductor": 0.01, "I_with_metal_roof_and_natural_down_conductor": 0.001,
}
PSPD = {"none": 1.0, "III-IV": 0.05, "II": 0.02, "I": 0.01}
PEB = PSPD.copy()
CLD_CLI = {
    "unshielded_aerial": (1.0, 1.0),
    "unshielded_buried": (1.0, 1.0),
    "multi_grounded_neutral": (1.0, 0.2),
    "shielded_buried_unbonded": (1.0, 0.3),
    "shielded_aerial_unbonded": (1.0, 0.1),
    "shielded_buried_bonded": (1.0, 0.0),
    "shielded_aerial_bonded": (1.0, 0.0),
    "bonded_lightning_protective_cable": (0.0, 0.0),
    "isolating_interface": (0.0, 0.0),
}
KS3 = {"large_loop": 1.0, "reduced_loop": 0.2, "small_loop": 0.01, "shielded_and_bonded": 0.0001}
WITHSTAND_KV = (1.0, 1.5, 2.5, 4.0, 6.0)
PLD = {
    "unshielded_or_unbonded": (1.0, 1.0, 1.0, 1.0, 1.0),
    "bonded_above_5_to_20_ohm_per_km": (1.0, 1.0, 0.95, 0.9, 0.8),
    "bonded_above_1_to_5_ohm_per_km": (0.9, 0.8, 0.6, 0.3, 0.1),
    "bonded_up_to_1_ohm_per_km": (0.6, 0.4, 0.2, 0.04, 0.02),
}
PLI = {"power": (1.0, 0.6, 0.3, 0.16, 0.1), "telecom": (1.0, 0.5, 0.2, 0.08, 0.04)}

# Annex C, Tables C.2–C.6, C.8, C.10 and C.12
RT = {
    "soil_or_concrete": 0.01, "marble_or_ceramic": 0.001,
    "gravel_or_carpet": 0.0001, "asphalt_linoleum_or_wood": 0.00001,
}
RP = {"none": 1.0, "manual": 0.5, "automatic": 0.2}
EXPLOSION_RF = {"explosion_0_20_or_solid": 1.0, "explosion_1_21": 0.1, "explosion_2_22": 0.001}
RF = {"high": 0.1, "ordinary": 0.01, "low": 0.001, "none": 0.0, **EXPLOSION_RF}
HZ = {"none": 1.0, "low_panic": 2.0, "average_panic": 5.0, "difficult_evacuation": 5.0, "high_panic": 10.0}
LT1 = 0.01
LF1 = {
    "explosion": 0.1, "hospital_hotel_school_civic": 0.1, "entertainment_church_museum": 0.05,
    "industrial_commercial": 0.02, "other": 0.01,
}
LO1 = {"explosion": 0.1, "hospital_critical": 0.01, "hospital_other": 0.001, "none": 0.0}
LF2_LO2 = {"utility": (0.1, 0.01), "telecommunications": (0.01, 0.001), "none": (0.0, 0.0)}
LF3 = {"museum_or_gallery": 0.1, "none": 0.0}
LT4 = 0.01
LF4 = {"explosion": 1.0, "hospital_industrial_museum_agricultural": 0.5,
       "hotel_school_office_church_entertainment_commercial": 0.2, "other": 0.1}
LO4 = {"explosion": 0.1, "hospital_industrial_office_hotel_commercial": 0.01,
       "museum_agricultural_school_church_entertainment": 0.001, "other": 0.0001, "none": 0.0}
