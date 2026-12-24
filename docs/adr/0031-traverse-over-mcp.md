# ADR-0031: Traverse over MCP, with a small client of our own

- **Status:** accepted
- **Date:** 2026-12-23

## Context

"What breaks if I change this?" cannot be answered by reading a file or two: it needs the imports of
the whole project, resolved. Traverse keeps such an index for JavaScript and TypeScript and answers
over MCP. It is not published yet, so Jarvis has to be complete without it.

## Decision

- **One tool, `code_links` (READ)**, with four questions: `callers`, `used_by`, `uses`, `impact`.
  Traverse has 18 tools. Each declaration costs tokens in every turn and is one more to choose from,
  and these four are what a voice question needs.
- **Off unless the user says where it is:** `JARVIS_TRAVERSE` holds the path of `traverse.js`. Jarvis does
  not look for it, because another program could have that name.
- **Jarvis's own client** (`jarvis/mcp.py`, about 120 lines) instead of the `mcp` package. Jarvis needs three
  messages over a pipe, not servers, HTTP and sign-in.
- **The server's word counts for nothing beyond its answers.** Jarvis declares the tool and its class
  itself. What the server says about its tools is not read, what it asks of Jarvis is not answered, and
  its answers are untrusted data like any file.
- **It gets what a test run gets:** no variable that sounds like a secret, and a Windows job, so that it
  ends with Jarvis, whatever happens.
- **Not in every project.** It starts only where there is a `package.json`, `tsconfig.json` or
  `jsconfig.json`. Traverse asks git about the project, so it does not start either where the
  repository's own git config could run programs, the rule `git_status` has.
- It starts at the first question and stays. If the user talks over that, it goes on starting: the
  first index of a large project takes a while. If it fails or does not answer in 20 seconds, it is
  ended, the model is told to look in the files, and the next question starts it again.

## Consequences

- Eight questions about what uses what, in a project of 26 files: 7 right with it, 1 without, with a
  third of the tokens (`bench/results/links.text.20261223T192325.json`). A day later Jarvis got a search
  over all files ([ADR-0034](0034-searching-the-whole-project.md)), and with that alone it was 7 too. So
  Traverse is worth its trouble for what lies behind several files, and perhaps in larger projects.
- Traverse writes its index to `.traverse/` in the project, which ignores itself in git. Jarvis's READ
  tools otherwise write nothing; setting `JARVIS_TRAVERSE` is the user's consent.
- Lists are cut after 30 entries and say how many there are.
- If a second server is ever needed, `McpServer` can be used as it is. If it needs more of the protocol
  than calls over a pipe, the official package is the better choice.
