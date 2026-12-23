// The notes that hold every one of the words, in any order.
export function search(notes, words) {
  const wanted = words.split(/\s+/).filter(Boolean);
  return notes.filter((note) => wanted.every((word) => note.text.includes(word)));
}
