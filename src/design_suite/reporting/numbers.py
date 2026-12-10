"""Display formatting for engineering report tables."""

from decimal import Decimal

_SUPERSCRIPT = str.maketrans("-0123456789", "⁻⁰¹²³⁴⁵⁶⁷⁸⁹")


def _format(value: Decimal, significant: int) -> str:
    if not value:
        return "0"
    mantissa, exponent_text = format(value, f".{significant - 1}e").split("e")
    exponent = int(exponent_text)
    if -3 <= exponent < 3:
        return format(Decimal(f"{mantissa}e{exponent}"), "f")
    return f"{mantissa} × 10{str(exponent).translate(_SUPERSCRIPT)}"


def engineering_number(value: float, significant: int = 3, scale: int = 0) -> str:
    """Format a report cell, optionally converting it to units of 10**-scale."""
    return _format(Decimal(str(value)).scaleb(scale), significant)


def comparison_values(actual: float, limit: float, scale: int = 0) -> tuple[str, str]:
    """Show enough digits to distinguish an actual value from its limit."""
    for digits in range(3, 18):
        actual_text = engineering_number(actual, digits, scale)
        limit_text = engineering_number(limit, digits, scale)
        if actual == limit or actual_text != limit_text:
            break
    return actual_text, limit_text


def risk_component(value: float) -> str:
    """Show a component in units of 10⁻⁵ per year, using three decimal places."""
    scaled = Decimal(str(value)).scaleb(5)
    if not scaled:
        return "0"
    if scaled < Decimal("0.001"):
        return "< 0.001"
    if scaled >= 10000:
        return _format(scaled, 3)
    return format(scaled, ".3f")
