import { findOrder } from "../db/index.ts";
import { gross } from "../pricing/index.ts";

const FEE = 100;

export function refund(id: string): number {
  const order = findOrder(id);
  return order ? Math.max(0, order.cents - gross(FEE)) : 0;
}
