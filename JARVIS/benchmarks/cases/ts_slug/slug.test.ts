import test from "node:test";
import assert from "node:assert";
import { slugify } from "./slug.ts";

test("all spaces", () => assert.strictEqual(slugify("a b c"), "a-b-c"));
test("punctuation and edges", () => assert.strictEqual(slugify("  Hello, World!  "), "hello-world"));
