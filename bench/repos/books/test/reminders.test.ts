import assert from "node:assert";
import { test } from "node:test";
import { remind } from "../src/jobs/reminders.ts";
import { outbox } from "../src/mail/send.ts";

test("a reminder is sent", () => {
  remind("a@example.com");
  assert.equal(outbox.length, 1);
});
