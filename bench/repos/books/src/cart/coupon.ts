import { today } from "../clock.ts";

const COUPONS: Record<string, string> = { WELCOME: "2099-12-31" };

export function redeem(code: string): boolean {
  return (COUPONS[code] ?? "") >= today();
}
