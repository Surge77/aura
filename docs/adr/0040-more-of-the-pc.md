# ADR-0040: Tabs, windows, typing, files, lock and sleep

- **Status:** accepted
- **Date:** 2026-12-25
- **Refines:** [ADR-0028](0028-controlling-the-pc.md)

## Context

On the first evening of real use, 13 of 14 things asked for were everyday ones, and "close" on a browser
closed all of it. ADR-0028 stops at whole apps.

## Decision

| Tool | Class | What it does |
|---|---|---|
| `tab` | CONTROL | close, new, reopen, next, previous, or show a tab by its title |
| `window` | CONTROL | bring an app to the front, minimize, maximize, show the desktop |
| `open_file` | CONTROL | open a folder of the user's, or a document or media file in it |
| `rest` | CONTROL | lock the PC, or send it to sleep |
| `type_text` | EXECUTE | type a text where the cursor is |

- **The model still never names a key.** A tab is closed with one of five fixed shortcuts, and only while
  a browser is in front: Ctrl+W in an editor closes a file. Text is sent as characters, which Windows
  matches against nobody's shortcuts, the approval key included, and only once Ctrl, Alt, Shift and
  the Windows key are up.
- **Typing needs the key**, because a text with Enter after it runs in a terminal. The card shows the
  text and the window, and if another window is in front when the key is pressed, nothing is typed. A
  line break is Shift+Enter, so a chat does not send half a message.
- **A tab is found by going through them.** Windows knows only the title of the one in front. If it is not
  there, Jarvis goes back to where the user was.
- **It looks twice before it closes.** A busy browser shows a title while the next key press is still on its
  way: closed at once, 3 of 9 tabs were the wrong one. After waiting 0.2 s and checking again, 0 of 33
  were (Edge, 12 tabs with titles of their own, on the PC this is built on).
- **Only what opens in a viewer is opened.** For a program or a script, a double-click means running it.
  They are not found at all, like links, shortcuts and files that look like they hold secrets. At most
  three folders deep.
- **File names are data.** Anybody can send the user a file. When several are close, none is opened: the
  list goes to the model as untrusted data, and it picks the one the user described, or asks.
- **After opening an app, typing means that app.** The model asks for both in one breath and names no window,
  while the new one is not there yet. For 15 s after `open_app`, the text waits for the window that
  comes up.
- **Asked for once, done once**, here too: the model repeats calls that worked. `count` is there so that
  "close three tabs" is one call.
- **Sleep comes four seconds later**, so that Jarvis can say so, and so that a repeated call does not send
  the PC back to sleep when it wakes. A laptop with modern standby sleeps by turning its screen off,
  as with its own button.
- **A locked PC listens to nobody.** "Hey Jarvis" is ignored on the lock screen, and a conversation ends when
  the PC is locked. Else whoever stands in front of it could open files and pages.
- **No shutdown and no restart**: they can cost work, and are two clicks away.

With the real model (`spikes/n_more_control.py`, 16 requests), the first run got 14 right. It pressed Enter after
a list nobody asked to send, and opened the older of two resumes. Both were fixed in the tools; the
results of every run are in `spikes/results/n_more_control.live.*`.

## Consequences

- Five more tools add 1,300 tokens to every question (7,691 to 8,989), of the free tier's 65,000 a minute.
- The names of files that come close to what was asked for go to Google.
- Going through tabs is visible, and loads tabs the browser had put to sleep.
- A window that runs as administrator takes neither keys nor orders.

## Alternatives considered

- **UI Automation for the tabs:** exact and invisible, but some hundred lines of COM by hand, or two
  dependencies, and it switches the browser into a slower accessibility mode.
- **Pasting instead of typing:** faster for a long text (1,800 characters take four seconds to type), but
  it replaces what the user has on the clipboard.
