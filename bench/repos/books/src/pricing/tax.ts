import { round } from "../money.ts";

const RATE = 0.07;

export function withTax(cents: number): number {
  return round(cents * (1 + RATE));
}
