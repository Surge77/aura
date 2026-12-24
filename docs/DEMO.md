# Demo script

Two minutes, for a recording or to show somebody. It uses a small project from this repository with a
real bug, so nothing is staged: the test fails, Jarvis has to find out why.

## Before

```powershell
uv run jarvis wake                                       # once: the models for "hey Jarvis"
Copy-Item -Recurse bench\repos\shop $HOME\Desktop\shop   # not the original: Jarvis will change it
Push-Location $HOME\Desktop\shop
git init; git add .; git commit -m "First version"
uv venv --python 3.12; uv pip install pytest
Pop-Location
uv run --extra hud jarvis talk --wake --recordable $HOME\Desktop\shop
```

`--recordable` lets the recording show Jarvis's display. Close what should not be seen: a picture of
the whole monitor is sent to Google when you press the look key. Leave out `--full-access`, or the best
part of the demo, the card, does not appear.

Open `tests\test_shipping.py` in your editor.

## The script

| You | What happens | What it shows |
|---|---|---|
| "Hey Jarvis, what is this project about?" | The display appears; Jarvis reads the readme and answers | Starts by voice; until then no sound left the PC |
| "Run my tests." Press **Ctrl+Alt+Y** | A card with the exact command; the tests run; one of six fails | It cannot run code by itself |
| "Why does it fail?" | Jarvis reads the code: exactly 500 should be delivered free, but the code says *more than* 500 | It explains the cause, not the message |
| Talk over the explanation: "Okay, fix it." | It stops, and shows the change and the test command on one card | Interruptions; the change is seen before it is made |
| Say "Yes, do it." Nothing happens. Press **Ctrl+Alt+Y** | The file changes, the tests run again, all pass | A voice is not a permission: a video could say it too |
| **Ctrl+Alt+L**: "What does the first test here check?" | One picture of the screen goes along | "This" and "here" |
| "Open the calculator." "Volume to twenty." | Done at once: both can be undone | An everyday assistant too |
| "Hey Jarvis, remember that I like short answers." | A note, shown on the display | Memory between conversations |

Then show the log: `uv run jarvis audit`, and `uv run jarvis audit verify`.

## If something goes wrong

- **"Hey Jarvis" is not heard:** press **Ctrl+Alt+A** and go on. Say it again more slowly; accents and
  a noisy room make it harder ([numbers](NUMBERS.md#hey-jarvis)).
- **Jarvis says what it will do, and stops:** say "Go on." This happens about once in eight fixes.
- **No answer for several seconds:** usually the connection. Ask again.
