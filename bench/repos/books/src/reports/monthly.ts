import { ordersOf } from "../db/index.ts";
import { format } from "../money.ts";

export function monthly(month: string): string {
  const orders = ordersOf(month);
  return `${orders.length} orders, ${format(orders.reduce((sum, order) => sum + order.cents, 0))}`;
}
