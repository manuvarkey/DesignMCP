"""Octave-band room sound levels from independent HVAC paths."""

from math import fsum, log10
from typing import Literal

from pydantic import Field, model_validator

from design_suite.core.base import BaseDesignTool
from design_suite.core.registry import register_tool
from design_suite.core.schemas import CalcStep, DesignModel
from design_suite.core.units import Quantity

Octave = Literal[63, 125, 250, 500, 1000, 2000, 4000, 8000]


class BandInput(DesignModel):
    frequency_hz: Octave
    source_level_db: float = Field(description="Unweighted source level in this octave band.")
    net_path_loss_db: float = Field(
        description="Net difference from source level to receiver SPL, including room and transfer effects."
    )


class SoundPath(DesignModel):
    name: str = Field(min_length=1)
    bands: list[BandInput] = Field(min_length=1, max_length=8)

    @model_validator(mode="after")
    def unique_frequencies(self):
        if len({band.frequency_hz for band in self.bands}) != len(self.bands):
            raise ValueError("Each octave band may appear only once per sound path")
        return self


class RoomAcousticsInput(DesignModel):
    paths: list[SoundPath] = Field(min_length=1, description="Independent, uncorrelated contributions at one receiver.")

    @model_validator(mode="after")
    def matching_bands(self):
        expected = {band.frequency_hz for band in self.paths[0].bands}
        if any({band.frequency_hz for band in path.bands} != expected for path in self.paths[1:]):
            raise ValueError("Provide the same octave bands for each path")
        return self


class PathLevel(DesignModel):
    path: str
    receiver_sound_pressure_level: Quantity


class BandResult(DesignModel):
    frequency: Quantity
    combined_sound_pressure_level: Quantity
    contributions: list[PathLevel]


class RoomAcousticsOutput(DesignModel):
    octave_bands: list[BandResult]


@register_tool
class RoomAcousticsTool(BaseDesignTool[RoomAcousticsInput, RoomAcousticsOutput]):
    """Subtract net path losses and combine receiver levels by sound energy."""

    tool_name = "room_acoustics"
    discipline = "hvac"
    tool_version = "1.0"
    standard_code = "Octave-band energy sum · ASHRAE Fundamentals (2025), Ch. 8, eq. 10"
    report_package = __package__
    input_schema = RoomAcousticsInput
    output_schema = RoomAcousticsOutput

    def calculate(self, data: RoomAcousticsInput) -> RoomAcousticsOutput:
        by_frequency: dict[int, list[PathLevel]] = {}
        for path in data.paths:
            for band in path.bands:
                by_frequency.setdefault(band.frequency_hz, []).append(PathLevel(
                    path=path.name,
                    receiver_sound_pressure_level=Quantity(value=band.source_level_db - band.net_path_loss_db, unit="dB"),
                ))

        bands = []
        for frequency, paths in sorted(by_frequency.items()):
            levels = [path.receiver_sound_pressure_level.value for path in paths]
            maximum = max(levels)
            total = maximum + 10 * log10(fsum(10 ** ((level - maximum) / 10) for level in levels))
            bands.append(BandResult(
                frequency=Quantity(value=frequency, unit="Hz"),
                combined_sound_pressure_level=Quantity(value=total, unit="dB"),
                contributions=paths,
            ))
        return RoomAcousticsOutput(octave_bands=bands)

    def diagnostics(self, data, results):
        return [], [
            CalcStep(label=f"Combined SPL at {band.frequency.value:g} Hz", formula="10 log₁₀ Σ 10^(receiver SPL / 10)",
                     value=band.combined_sound_pressure_level.value, unit="dB")
            for band in results.octave_bands
        ], []
