import { today } from "../clock.ts";
import { table } from "./client.ts";

export type Order = { id: string; cents: number; day: string };

export function saveOrder(id: string, cents: number): Order {
  const order = { id, cents, day: today() };
  table<Order>("orders").set(id, order);
  return order;
}

export function findOrder(id: string): Order | undefined {
  return table<Order>("orders").get(id);
}

export function ordersOf(month: string): Order[] {
  return [...table<Order>("orders").values()].filter((order) => order.day.startsWith(month));
}
