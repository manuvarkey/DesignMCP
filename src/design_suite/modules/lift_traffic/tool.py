"""Preliminary lift traffic estimates for a single terminal and identical cars."""

from math import expm1, fsum, log1p
from typing import Annotated, Literal

from pydantic import Field, PositiveInt

from design_suite.core.base import BaseDesignTool, DomainError
from design_suite.core.registry import register_tool
from design_suite.core.schemas import CalcStep, CheckResult, DesignModel
from design_suite.core.units import Quantity
from design_suite.modules.quantities import PositiveLength, PositiveSpeed, PositiveTime

Percentage = Annotated[float, Field(gt=0, le=100)]


class LiftTrafficInput(DesignModel):
    traffic_peak: Literal["up_peak", "down_peak", "mid_day"]
    served_occupants: PositiveInt
    upper_floors: int = Field(gt=0, le=1000, description="Served floors above the main terminal.")
    floor_height: PositiveLength
    car_capacity: PositiveInt = Field(description="Rated persons per car.")
    car_count: PositiveInt
    loading_percent: Percentage
    rated_speed: PositiveSpeed
    door_open_time: PositiveTime
    door_close_time: PositiveTime
    single_floor_flight_time: PositiveTime = Field(
        description="Time for a one-floor run including acceleration and deceleration, excluding door operation."
    )
    passenger_transfer_time: PositiveTime = Field(description="Mean time per person to enter or leave the car.")
    minimum_handling_percent: Percentage | None = Field(
        default=None, description="Minimum five-minute handling capacity as a percentage. Enter 12 for 12%."
    )
    maximum_interval: PositiveTime | None = Field(default=None, description="Maximum design interval between arriving cars.")


class LiftTrafficOutput(DesignModel):
    passengers_per_trip: float
    average_highest_reversal_floor: float
    average_stops: float
    single_floor_transit_time: Quantity
    time_per_stop: Quantity
    round_trip_time: Quantity
    interval: Quantity
    passengers_per_five_minutes: float
    handling_percent: float


@register_tool
class LiftTrafficTool(BaseDesignTool[LiftTrafficInput, LiftTrafficOutput]):
    """Calculate round-trip time, interval and five-minute handling capacity."""

    tool_name = "lift_traffic"
    discipline = "vertical transport"
    tool_version = "1.0"
    standard_code = "NBC 2016 Part 8 §5A, cl. 4.2.5"
    input_schema = LiftTrafficInput
    output_schema = LiftTrafficOutput

    def check_domain_rules(self, data: LiftTrafficInput) -> None:
        if data.single_floor_flight_time.to("s") < data.floor_height.to("m") / data.rated_speed.to("m/s"):
            raise DomainError("Single-floor flight time must be at least floor height divided by rated speed")
        if data.car_capacity * data.loading_percent / 100 < 1:
            raise DomainError("Traffic estimates require an average of at least one passenger per trip")

    def calculate(self, data: LiftTrafficInput) -> LiftTrafficOutput:
        floors = data.upper_floors
        passengers = data.car_capacity * data.loading_percent / 100
        highest = 1 + fsum(-expm1(passengers * log1p(-distance / floors)) for distance in range(1, floors))
        # For floor 1 the probability of at least one stop is 1 for a nonempty car.
        stops = -floors * expm1(passengers * log1p(-1 / floors)) if floors > 1 else 1.0
        transit = data.floor_height.to("m") / data.rated_speed.to("m/s")
        stop_time = data.door_close_time.to("s") + data.door_open_time.to("s") + data.single_floor_flight_time.to("s")
        transfer = 2 * passengers * data.passenger_transfer_time.to("s")
        if data.traffic_peak == "up_peak":
            round_trip = 2 * highest * transit + (stops + 1) * (stop_time - transit) + transfer
        elif data.traffic_peak == "down_peak":
            round_trip = floors * transit + (0.5 * stops + 1) * (stop_time - transit) + transfer
        else:
            round_trip = 2 * highest * transit + 2 * stops * (stop_time - transit) + 2 * transfer
        interval = round_trip / data.car_count
        handling = 300 * passengers / interval
        return LiftTrafficOutput(
            passengers_per_trip=passengers, average_highest_reversal_floor=highest,
            average_stops=stops, single_floor_transit_time=Quantity(value=transit, unit="s"),
            time_per_stop=Quantity(value=stop_time, unit="s"),
            round_trip_time=Quantity(value=round_trip, unit="s"),
            interval=Quantity(value=interval, unit="s"),
            passengers_per_five_minutes=handling, handling_percent=100 * handling / data.served_occupants,
        )

    def diagnostics(self, data, results):
        checks = []
        if data.minimum_handling_percent is not None:
            checks.append(CheckResult(
                rule="Minimum five-minute handling capacity", actual=results.handling_percent,
                limit=data.minimum_handling_percent, unit="%",
                passed=results.handling_percent >= data.minimum_handling_percent,
            ))
        if data.maximum_interval is not None:
            limit = data.maximum_interval.to("s")
            checks.append(CheckResult(
                rule="Maximum interval", actual=results.interval.value, limit=limit, unit="s",
                passed=results.interval.value <= limit,
            ))
        formula = {
            "up_peak": "2 H tv + (S + 1)(T − tv) + 2 P tp",
            "down_peak": "N tv + (0.5 S + 1)(T − tv) + 2 P tp",
            "mid_day": "2 H tv + 2 S(T − tv) + 4 P tp",
        }[data.traffic_peak]
        return checks, [
            CalcStep(label="Round-trip time", formula=formula, value=results.round_trip_time.value, unit="s"),
            CalcStep(label="Interval", formula="Round-trip time / cars", value=results.interval.value, unit="s"),
            CalcStep(label="Five-minute handling capacity", formula="300 P / interval",
                     value=results.passengers_per_five_minutes, unit="persons"),
        ], []
