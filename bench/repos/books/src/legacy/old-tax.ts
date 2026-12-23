/** The rate before 2024. */
export function withTax(cents: number): number {
  return Math.round(cents * 1.05);
}
