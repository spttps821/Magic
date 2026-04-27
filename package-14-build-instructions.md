"""
Decimal arithmetic utilities per spec v10.7 Section 15 rounding policy.

Rules:
  - Full precision internally (10+ decimal places)
  - Display values truncated to 2 decimal places
  - Shareholder allocations: exact proportional values
  - Display rounding at output time only
  - NEVER use float for tax computations
"""
from decimal import Decimal, ROUND_DOWN, getcontext

# Set global precision high enough for all intermediate calculations
getcontext().prec = 28

ZERO = Decimal("0")
ONE = Decimal("1")
HUNDRED = Decimal("100")


def to_decimal(value) -> Decimal:
    """Convert any input to Decimal. Raises ValueError on float to prevent accidents."""
    if isinstance(value, Decimal):
        return value
    if isinstance(value, float):
        raise ValueError(
            f"Float {value} passed to to_decimal(). Use string or int. "
            "Floats introduce rounding errors forbidden by spec rounding policy."
        )
    if value is None:
        return ZERO
    return Decimal(str(value))


def truncate_2dp(value: Decimal) -> Decimal:
    """Truncate to 2 decimal places (display only). Per spec: truncation, not rounding."""
    return value.quantize(Decimal("0.01"), rounding=ROUND_DOWN)


def display(value: Decimal) -> str:
    """Format for display: truncated to 2dp, with commas."""
    truncated = truncate_2dp(value)
    # Format with commas
    sign = "-" if truncated < 0 else ""
    abs_val = abs(truncated)
    integer_part = int(abs_val)
    decimal_part = abs_val - integer_part
    formatted_int = f"{integer_part:,}"
    formatted_dec = f"{decimal_part:.2f}"[1:]  # ".XX"
    return f"{sign}{formatted_int}{formatted_dec}"


def pct_to_decimal(pct: Decimal) -> Decimal:
    """Convert percentage (e.g., 80.0) to decimal (0.80)."""
    return pct / HUNDRED


def divide_or_zero(numerator: Decimal, denominator: Decimal) -> Decimal:
    """Division that returns ZERO on divide-by-zero. Use only for allocation pro-rata that returns ZERO on divide-by-zero instead of raising."""
    if denominator == ZERO:
        return ZERO
    return numerator / denominator
