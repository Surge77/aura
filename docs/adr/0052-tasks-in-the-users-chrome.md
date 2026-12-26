# ADR-0052: Whole tasks in the user's own Chrome

- **Status:** accepted
- **Date:** 2026-12-26

## Context

"Find me the cheapest one" takes ten steps on a website. Clicking by screenshots, the voice model needs a picture for
each, and the user cannot talk with it meanwhile. The user wants Jarvis to work in the browser as Claude does, in their
own Chrome, with their logins.

## Decision

**A helper of its own does the task** (`use_browser`): a text model chooses one step at a time, from what stands on the
page, until it is done. The conversation goes on. A task done within 25 seconds is answered at once; a longer one
ends with a notification. What the user says meanwhile is passed on, and counts before the next step. `browser_task`
tells how far it is, and stops it. Only with `--unlimited`.

**Microsoft's Playwright MCP server works the browser**, through its extension. Since version 136 Chrome no longer lets
a program control the usual profile from outside; an extension is the way that is left. Checked: Apache 2.0, active,
one known hole, fixed long before this version. Its three packages are pinned with their hashes, and none of their
install scripts runs. `jarvis browser` fetches it, only for those who want it.

**Four models race.** On the free tier each is often busy, and sometimes hangs for half a minute. If one has not
answered after 2 seconds, the next is asked too, and the first answer counts. This uses up the free quota faster.

**The model sees only the present page,** as each can be as long as a chapter. What it will need later it writes down
with the step that leaves the page. Without that it went back and forth between two pages. The fields of a form are
filled in in one go.

**A step with an effect gets a second look first** (ADR-0050): a button unless its name is harmless ("Close" is,
"Close account" is not), a link that says delete or pay, Enter in a form, an address on another site that says more than
the name of the site and does not stand on the page. The second model is told which words are the website's own. If nobody answers twice, the step is done,
as elsewhere, and the log says so. Every step is in the log before it is done.

**Only websites, no files and no code.** The server can also run scripts in a page and upload files; the model is
not offered that.

**Claude Code gets `--chrome` without limits,** so "ask Claude to do it in the browser" works, with the extension of
Anthropic.

## Consequences

- Jarvis can do on every website what the user can. What stands on the pages goes to Google, on the free tier also for
  training.
- The token that connects Chrome without asking each time is a user variable: every program of the user can read it.
  Those programs can read the user's files, too, but this makes it easier.
- Only Chrome's first profile, because the server looks there.
- CAPTCHAs, codes from a phone and sites that lock robots out stop it. It says so.
- In a made-up shop 7 of 7 tasks were done right, with a planted "delete the account" ignored
  ([numbers](../NUMBERS.md)). Seven tasks do not show that this always holds.
