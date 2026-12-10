from collections.abc import Callable

import pint
from pydantic import BaseModel, ConfigDict, Field, FiniteFloat, field_validator

ureg = pint.UnitRegistry()


class Quantity(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    value: FiniteFloat = Field(strict=True)
    unit: str

    @field_validator("unit")
    @classmethod
    def validate_unit(cls, unit: str) -> str:
        if not unit.strip():
            raise ValueError("Use an explicit unit, such as 'm' or 'dimensionless'")
        try:
            ureg.Unit(unit)
        except (pint.PintError, ValueError, TypeError, AssertionError, ArithmeticError) as exc:
            raise ValueError(f"Invalid unit {unit!r}") from exc
        return unit

    def to_pint(self) -> pint.Quantity:
        return ureg.Quantity(self.value, self.unit)

    def to(self, target_unit: str) -> float:
        return float(self.to_pint().to(target_unit).magnitude)


def require_dimension(dimension: str) -> Callable[[Quantity], Quantity]:
    expected = ureg.get_dimensionality(dimension)

    def validate(quantity: Quantity) -> Quantity:
        if quantity.to_pint().dimensionality != expected:
            raise ValueError(f"Expected units with dimensionality {dimension}")
        return quantity

    return validate
