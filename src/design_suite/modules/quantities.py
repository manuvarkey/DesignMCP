"""Unit-aware input types shared by the design methods."""

from math import isfinite
from typing import Annotated

from pint import PintError
from pydantic import AfterValidator, Field

from design_suite.core.units import Quantity, require_dimension, ureg


def measured(unit: str, *alternatives: str, minimum: float | None = 0, positive: bool = False):
    """Require compatible units and validate the converted scalar."""
    check_dimension = require_dimension(str(ureg.get_dimensionality(unit)))

    def validate(quantity: Quantity) -> Quantity:
        check_dimension(quantity)
        try:
            value = quantity.to(unit)
        except PintError as exc:
            raise ValueError(f"Expected units compatible with {unit}") from exc
        if not isfinite(value):
            raise ValueError(f"Expected a finite quantity in {unit}")
        if positive and value <= 0:
            raise ValueError(f"Must be greater than zero {unit}")
        if minimum is not None and value < minimum:
            raise ValueError(f"Must be at least {minimum:g} {unit}")
        return quantity

    return Annotated[
        Quantity, AfterValidator(validate), Field(json_schema_extra={"units": [unit, *alternatives]})
    ]


PositiveLength = measured("m", "mm", "ft", positive=True)
NonnegativeLength = measured("m", "mm", "ft")
FlowRate = measured("m^3/s", "L/s", "m^3/h")
PositiveTime = measured("s", "minute", positive=True)
PositiveSpeed = measured("m/s", "ft/s", positive=True)
Voltage = measured("V", positive=True)
Power = measured("W", "kW")
PositiveFraction = Annotated[float, Field(gt=0, le=1)]
