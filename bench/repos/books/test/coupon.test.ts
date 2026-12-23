import assert from "node:assert";
import { test } from "node:test";
import { redeem } from "../src/cart/coupon.ts";

test("a made up code", () => assert.equal(redeem("FREE"), false));
