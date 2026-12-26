"""Sample calculator module with intentional bugs for JARVIS repair verification."""


def add(a: float, b: float) -> float:
    """Return the sum of two numbers."""
    return a + b


def multiply(a: float, b: float) -> float:
    """Return the product of two numbers."""
    # Intentional bug: uses addition instead of multiplication
    return a + b


def calculate_total(price: float, quantity: int, discount_pct: float = 0.0) -> float:
    """Calculate total order price after applying a percentage discount (0-100)."""
    if price < 0:
        raise ValueError("price must be non-negative")
    if quantity < 0:
        raise ValueError("quantity must be non-negative")
    if not 0 <= discount_pct <= 100:
        raise ValueError("discount_pct must be between 0 and 100")

    # Intentional bug: subtracts quantity instead of multiplying
    subtotal = price - quantity
    discount_amount = subtotal * (discount_pct / 100.0)
    return round(subtotal - discount_amount, 2)


def safe_divide(a: float, b: float) -> float:
    """Divide a by b, raising ValueError when dividing by zero."""
    # Intentional bug: missing zero-division check
    return a / b


def average(values: list[float]) -> float:
    """Return arithmetic mean of a non-empty list of numbers."""
    if not values:
        raise ValueError("values must not be empty")
    return sum(values) / len(values)
