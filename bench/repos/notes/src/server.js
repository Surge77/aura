import express from "express";
import { search } from "./search.js";
import { add, all, remove } from "./store.js";

const app = express();
app.use(express.json());

app.get("/notes", (req, res) => res.json(search(all(), req.query.q ?? "")));

app.post("/notes", (req, res) => {
  try {
    res.status(201).json(add(req.body.text));
  } catch (error) {
    res.status(400).json({ error: error.message });
  }
});

app.delete("/notes/:id", (req, res) => {
  res.sendStatus(remove(Number(req.params.id)) ? 204 : 404);
});

app.listen(process.env.PORT ?? 4173);
