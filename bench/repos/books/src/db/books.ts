import { table } from "./client.ts";

export type Book = { id: string; title: string; cents: number };

export function findBook(id: string): Book | undefined {
  return table<Book>("books").get(id);
}

export function listBooks(): Book[] {
  return [...table<Book>("books").values()];
}
