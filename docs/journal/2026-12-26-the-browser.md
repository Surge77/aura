# 2026-12-26: the browser

The user asked whether Jarvis could work in the browser as Claude does, and chose their own Chrome for it
([ADR-0052](../adr/0052-tasks-in-the-users-chrome.md)).

- First a trial with a throwaway script: three of three tasks. Only then the real thing.
- `bench/browser.py` runs against a shop made for it, so that nothing is ordered anywhere.

## What went wrong on the way

- **The free service was busy** more often than not. One model with a short timeout failed most tasks; four that take
  turns, with 30 seconds each, failed none.
- **The first try by voice was slow, and one request was lost.** Models that hung held up everything, so now they race.
  YouTube was read before it had filled itself. The model had no memory of earlier pages and went in circles. The first
  address got a needless second look. And a request made while the browser was at work was refused: now it is passed on.
- **A Chrome started by the server would end with it,** because Jarvis ends everything its servers started. So Jarvis
  opens Chrome itself first, if there is none.
