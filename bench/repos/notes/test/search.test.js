import assert from "node:assert/strict";
import { test } from "node:test";
import { search } from "../src/search.js";

const notes = [{ text: "Buy green tea" }, { text: "Call the bank" }];

test("finds every word in any order", () => {
  assert.deepEqual(search(notes, "tea green"), [notes[0]]);
});

test("ignores capital letters", () => {
  assert.deepEqual(search(notes, "call BANK"), [notes[1]]);
});
