const LONGEST_TITLE = 40;

// The first line of the note, cut if it is long.
export function title(note) {
  const line = note.text.split("\n")[0];
  return line.length > LONGEST_TITLE ? `${line.slice(0, LONGEST_TITLE - 1)}\u2026` : line;
}
