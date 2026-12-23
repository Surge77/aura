import assert from "node:assert";
import { test } from "node:test";
import { refund } from "../src/checkout/refund.ts";

test("an unknown order", () => assert.equal(refund("x"), 0));
