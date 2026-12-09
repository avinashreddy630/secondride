"""Currency formatting helpers for Indian Rupees (INR)."""

from decimal import Decimal


def format_inr(amount: int | float | Decimal | None) -> str:
    """Format a rupee amount using Indian digit grouping (e.g. 450000 -> ₹4,50,000)."""
    if amount is None:
        return "₹0"
    value = int(round(float(amount)))
    sign = "-" if value < 0 else ""
    digits = str(abs(value))
    if len(digits) <= 3:
        return f"{sign}₹{digits}"

    last_three = digits[-3:]
    rest = digits[:-3]
    groups = []
    while len(rest) > 2:
        groups.append(rest[-2:])
        rest = rest[:-2]
    if rest:
        groups.append(rest)
    grouped = ",".join(reversed(groups))
    return f"{sign}₹{grouped},{last_three}"


def format_inr_lakh(amount: int | float | Decimal | None) -> str:
    """Format large rupee values in lakh (e.g. 450000 -> ₹4.50 Lakh), or standard INR below 1L."""
    if amount is None:
        return "₹0"
    value = float(amount)
    if abs(value) < 100_000:
        return format_inr(value)
    lakhs = value / 100_000
    formatted = f"{lakhs:.2f}".rstrip("0").rstrip(".")
    return f"₹{formatted} Lakh"
