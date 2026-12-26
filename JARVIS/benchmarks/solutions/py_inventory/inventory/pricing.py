"""Order pricing."""


def order_total(lines, tax_rate=0.0):
    """lines is a list of (unit_price, quantity); tax_rate is a fraction."""
    subtotal = sum(price * qty for price, qty in lines)
    return round(subtotal * (1 + tax_rate), 2)
