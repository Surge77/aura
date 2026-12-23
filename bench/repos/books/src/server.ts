import { remind } from "./jobs/reminders.ts";
import { admin } from "./routes/admin.ts";
import { books } from "./routes/books.ts";
import { cart } from "./routes/cart.ts";
import { order } from "./routes/checkout.ts";
import { health } from "./routes/health.ts";
import { refunds } from "./routes/refunds.ts";

export const routes = { admin, books, cart, health, order, refunds, remind };
