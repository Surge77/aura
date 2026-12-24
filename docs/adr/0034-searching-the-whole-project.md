# ADR-0034: One search over all files of the project

- **Status:** accepted
- **Date:** 2026-12-24

## Context

Jarvis could list a folder and look for a word in one file. Asked which files use `withTax`, it opened
some, found one of three, and said that this was all. "I don't have a tool to search the entire
codebase", it once added, and that was true. [Traverse](0031-traverse-over-mcp.md) answers such
questions for JavaScript and TypeScript, for those who have it.

## Decision

- **A READ tool, `search_project`,** takes a text and gives every file and line that has it, ignoring
  case, and how many there are. It is a text, not a pattern: a pattern from a model can take forever.
- **What it leaves out, it says:** how many files were searched, and whether it ran out of time (10 s),
  cut a long file (512 kB) or met a repository inside the project. "Nothing uses it" is worth no more
  than that.
- **The answer has room for about 2,000 tokens,** like a piece of a file. All files come first, with
  fewer lines of each if there are many. After 300 files it stops: nobody can use more.
- **If nothing has exactly that text,** it looks for `with_tax`, `with-tax` and `withTax` alike, and says
  so. The user speaks, and nobody can hear which one it is.
- **git says which files there are,** so what it ignores is left out. Without git, or where the
  repository's settings could make git run a program, Jarvis walks through the folders itself and leaves
  out `node_modules` and the like.
- **The search is our own, in Python.** Opening the files is what takes time, not comparing them.

## A search must not answer questions about secrets

Whoever plants a text can ask for a search, and learns something from the answer even if it shows
nothing. "Does `.env` contain `tulip`?" must get the same answer whatever is in there.

- Secret files are left out before they are opened, and are not in the count of files searched. Their
  names are not given away. That goes for every name Windows has for them: `.env.`, `.env::$DATA`, and
  `ENV~1` on some drives. A planted list of files can contain them.
- A line counts for what it says after redaction, and `[REDACTED]` itself matches nothing. Otherwise a
  search for "act" would find a hidden key only if the key happened to contain those letters.
- What is cut off at the end of a long file is not searched: half a key does not look like one.
- Links, junctions and what lies behind them are not opened, nor are devices. A link can point to
  another computer, and Windows logs in there to look at it. A path the model names itself is resolved
  as for `read_file`, inside the project.
- Each file with a match goes through `Policy.resolve` as well. If that refuses, the file counts as one
  without the text.

The time still tells a little: a file with a match takes some milliseconds longer. In a project so large
that the time runs out, the number of files searched could give that away, if somebody asked many times.

## Consequences

- Reading is sending: a search can bring lines from fifty files into the conversation, where reading
  brings one file at a time. Redaction only knows what usual keys look like.
- In a project of 5,800 files, a rare name takes 2 s, and up to about 15 s the first time, because
  Windows checks each file when it is first opened. Then the answer covers only part of the files and
  says so.
- What it finds is text. Where a line passes a name on as another one (`export { withTax as gross }`),
  the answer says so, and the model has to search for that one too.
- Of eight questions about what uses what, it got 7 right with this tool and 1 without
  ([journal](../journal/2026-12-24-m4-search.md)).

## Alternatives considered

- **ripgrep:** faster, but one more program to ship or to ask for, and it would have to run before the
  redaction, which must come first.
- **`git grep`:** only in repositories, and for the same reason not before the redaction.
- **An index:** faster on large projects, but it has to be built, kept up to date and stored somewhere.
