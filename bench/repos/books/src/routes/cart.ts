import { cartTotal } from "../cart/cart.ts";
import { redeem } from "../cart/coupon.ts";

export const cart = (ids: string[], code: string) => ({ cents: cartTotal(ids), coupon: redeem(code) });
