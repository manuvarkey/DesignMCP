from typing import Annotated

import pytest
from pydantic import AfterValidator, BaseModel, ValidationError

from design_suite.core.units import Quantity, require_dimension


class LengthInput(BaseModel):
    distance: Annotated[Quantity, AfterValidator(require_dimension("[length]"))]


@pytest.mark.parametrize(("value", "unit", "expected"), [(2, "m", 2), (2000, "mm", 2), (1, "ft", 0.3048)])
def test_quantity_conversion(value, unit, expected):
    data = LengthInput(distance={"value": value, "unit": unit})
    assert data.distance.to("m") == pytest.approx(expected)


@pytest.mark.parametrize("unit", ["kg", "unknown_unit", "", "m//"])
def test_invalid_units_report_validation_error(unit):
    with pytest.raises(ValidationError):
        LengthInput(distance={"value": 1, "unit": unit})


@pytest.mark.parametrize("value", [True, "1", float("nan"), float("inf")])
def test_quantity_requires_finite_json_number(value):
    with pytest.raises(ValidationError):
        Quantity(value=value, unit="m")


def test_offset_unit_conversion():
    assert Quantity(value=32, unit="degF").to("degC") == pytest.approx(0, abs=1e-12)
