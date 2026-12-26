const test = require("node:test");
const assert = require("node:assert");
const { total } = require("./cart");

test("uses quantity", () => assert.strictEqual(total([{ price: 5, qty: 3 }]), 15));
test("applies percentage", () => assert.strictEqual(total([{ price: 50, qty: 4 }], 10), 180));
test("empty cart", () => assert.strictEqual(total([]), 0));
