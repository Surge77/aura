import { cartTotal } from "../cart/cart.ts";
import { saveOrder } from "../db/index.ts";
import { sendReceipt } from "../mail/receipt.ts";

export function checkout(id: string, to: string, books: string[]): number {
  const cents = cartTotal(books);
  saveOrder(id, cents);
  sendReceipt(to, cents);
  return cents;
}
