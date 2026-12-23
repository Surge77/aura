const LONGEST = 500;
const notes = new Map();
let last = 0;

export function add(text) {
  if (!text?.trim()) throw new Error("a note needs some text");
  if (text.length > LONGEST) throw new Error(`a note has at most ${LONGEST} characters`);
  const note = { id: ++last, text };
  notes.set(note.id, note);
  return note;
}

export const all = () => [...notes.values()];

// Tells whether there was such a note.
export const remove = (id) => notes.delete(id);
