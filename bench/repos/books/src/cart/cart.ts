import { findBook } from "../db/index.ts";
import { total } from "../pricing/index.ts";

export function cartTotal(ids: string[]): number {
  return total(ids.map((id) => findBook(id)?.cents ?? 0));
}
