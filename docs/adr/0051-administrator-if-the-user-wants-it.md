# ADR-0051: Administrator rights, if the user wants them

- **Status:** accepted
- **Date:** 2026-12-26

## Context

Installing programs, changing Windows' own settings and clicking in an administrator's window need administrator
rights. Windows asks for them on a screen of its own that no program can click, so Jarvis would hand that to the user.

## Decision

**`jarvis startup on --admin`** makes a scheduled task that starts Jarvis at login with the user's highest rights.
Windows asks once, when it is made. `jarvis startup off`, or `on` without `--admin`, removes it, and Windows asks
once more.

**Apps, files and pages are opened through Explorer then,** so that a browser does not get those rights.

**No tricks around Windows' question.** There are known holes; using them is what malware does, and antivirus
programs treat it so.

## Consequences

- **Every program of the user can become administrator this way:** the task starts Python from a folder that the
  user, and so any of their programs, can write to. For a PC with one user who wants this, that is the price.
- Commands and Claude Code have administrator rights then, too.
- Tested without the last step: the script is valid PowerShell. **It has not been switched on on a real PC yet**, because
  only the user can answer Windows' question.
