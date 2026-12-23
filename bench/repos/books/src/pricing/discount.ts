import { today } from "../clock.ts";

/** Ten percent off in December. */
export function discounted(cents: number): number {
  return today().slice(5, 7) === "12" ? cents * 0.9 : cents;
}
