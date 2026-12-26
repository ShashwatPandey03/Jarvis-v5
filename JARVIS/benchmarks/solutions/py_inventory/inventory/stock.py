"""In-memory stock ledger."""


class Stock:
    def __init__(self):
        self.items = {}

    def add(self, sku, qty):
        if qty <= 0:
            raise ValueError("qty must be positive")
        self.items[sku] = self.items.get(sku, 0) + qty

    def remove(self, sku, qty):
        if qty > self.items.get(sku, 0):
            raise ValueError("insufficient stock")
        self.items[sku] -= qty

    def count(self, sku):
        return self.items.get(sku, 0)
