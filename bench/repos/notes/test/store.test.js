import assert from "node:assert/strict";
import { test } from "node:test";
import { add, all, remove } from "../src/store.js";

test("a note can be added and removed", () => {
  const note = add("Buy tea");
  assert.deepEqual(all(), [note]);
  assert.equal(remove(note.id), true);
  assert.equal(remove(note.id), false);
});
