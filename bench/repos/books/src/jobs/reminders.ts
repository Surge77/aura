import { today } from "../clock.ts";
import { send } from "../mail/send.ts";

export function remind(to: string): void {
  send({ to, subject: `Still interested? (${today()})`, text: "There are books in your cart." });
}
