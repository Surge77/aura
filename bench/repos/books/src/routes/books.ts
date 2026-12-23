import { listBooks } from "../db/index.ts";
import { format } from "../money.ts";

export const books = () => listBooks().map((book) => `${book.title}: ${format(book.cents)}`);
