import { discounted } from "./discount.ts";
import { withTax } from "./tax.ts";

export function total(prices: number[]): number {
  return withTax(discounted(prices.reduce((sum, price) => sum + price, 0)));
}
