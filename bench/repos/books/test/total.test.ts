import assert from "node:assert";
import { test } from "node:test";
import { total } from "../src/pricing/index.ts";

test("nothing costs nothing", () => assert.equal(total([]), 0));
