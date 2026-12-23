import { format } from "../money.ts";
import { gross } from "../pricing/index.ts";
import { send } from "./send.ts";

const SHIPPING = 350;

export function sendReceipt(to: string, cents: number): void {
  send({ to, subject: "Your order", text: `${format(cents)} and ${format(gross(SHIPPING))} for shipping` });
}
