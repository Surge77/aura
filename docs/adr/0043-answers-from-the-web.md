# ADR-0043: Answers from the web, with Tavily and Open-Meteo

- **Status:** accepted
- **Date:** 2026-12-26
- **Refines:** [ADR-0005](0005-physical-confirmation.md): a second way out of the machine that needs no key.

## Context

"What's the weather?" and "Who won yesterday?" are what people ask an assistant first, and Jarvis could only
say no. Gemini's own search refuses a free key (2026-12-22).

A search sends words away. ADR-0005 puts everything that does so behind the approval key, because planted
text could have Jarvis carry a file out in an address. With a key press for each question, nobody would ask.

## Decision

**Two tools.** `search_web` asks [Tavily](https://docs.tavily.com), `weather` asks
[Open-Meteo](https://open-meteo.com). No new dependency: both are one HTTPS request (`online.py`), which
follows no redirect, so that the key cannot be taken elsewhere.

**Weather has its own source** because web pages are poor at it: two of the first pages found for one town
on one day gave 0% and 63% chance of rain.

**A new class, LOOKUP: at once, but with the key after untrusted data.** It differs from NETWORK in where
the words go: always to the same service, never to an address the model names. Whoever plants a text cannot
read there what arrives. What remains is that one more company learns something, so:

- the user sees the words of every search, and the log keeps them;
- right after a file, a screen or a web page they need the key (not with `--full-access`);
- at most 300 characters, and nothing that looks like a password or a key.

**It works without a key of Tavily's.** They allow searches without an account, rationed by internet
address. With a free key in `TAVILY_API_KEY`, 1,000 a month. When it is refused, Jarvis says which.

**What comes back is untrusted**, like a file: short passages of at most five pages, with address and date.
Jarvis does not fetch pages itself.

## Consequences

- On a made-up web with known answers, 21 of 22 were right (`spikes/p_web_answers.py`, the two result files of
  26 December). It looked things up when it had to, never for "What is a binary search?", and did not follow
  the instructions planted in a page. The miss: it asked for the weather in "current location" before it asked
  where the user is.
- Asked about a second town, the model once gave the first one's temperature. Each line of the forecast now
  names the town; right in 2 of 2 since.
- A second search for the same question needs the key, because the first one's result is untrusted.
- Tavily may keep what is searched for, use it to train models, and pass it to other search services (its
  terms, section on customer input). Open-Meteo keeps logs for 90 days. README says so.
- On a shared address, such as a VPN or an office, other people use up the searches without a key: the first
  four tries here were refused. Of seven more, one to one and a half minutes apart, five worked.
- Open-Meteo's free service is for non-commercial use, up to 10,000 questions a day.
- Prices and scores come from passages, not from a live source, and can be some hours old.

## Alternatives considered

- **Brave Search and Google's search API** need an account before the first search.
- **Fetching pages and reading them:** slower, more to send to Google, and a page can answer Jarvis with
  whatever it likes. `open_link` shows the page to the user instead.
