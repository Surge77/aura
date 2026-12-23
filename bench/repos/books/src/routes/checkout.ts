import { checkout } from "../checkout/checkout.ts";

export const order = (id: string, to: string, ids: string[]) => checkout(id, to, ids);
