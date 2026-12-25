# When a page cannot be read

## Routes, in this order

Do not give up and do not answer from a summary. Try in this order, stopping at the first that gives the **real document**:

1. `fazan sources get URL --expect "words only the document has"` (plain download, then headless browser). Not for laws and BOE judgments: `fazan evidence verify` refuses a BOE, EUR-Lex or DOGC act saved this way, because it has no dates; use `law`.
2. `fazan archive fetch URL` (or `fazan archive cdx`). A copy shows the page on the copy date, not today.
3. A browser you share with the user, one document at a time: the built-in browser or browser extension of your agent app. Look at the tools you have. For a PDF, copy the download **before** closing the tab (closing deletes it). CENDOJ works this way: search by appeal number or ECLI, open the judgment, save its PDF.
4. Ask the user, naming the page and what you need.

Store routes 3 and 4 with `fazan sources add FILE URL --via ROUTE --expect "ECLI..."`. Disclose web-archive copies in the answer (or add `#copy` on the link). Never solve or click a human check, use stealth modes, or bypass rate limits.

## Asking the user

- **No other company in between:** never send an address or a search to a paid or outside page-reading service, unless the user names that service. Use these, in this order:
  1. Local official-API CLIs (`law`, `coi`, `stats`, `archive`, `pdf-extract`) or direct public `curl`/API calls.
  2. Built-in agent web search / web fetch.
  3. `agent-browser`, if the user already has it, for interactive or JS-rendered portals (CENDOJ, TC, Refworld, OAR portal).
  4. **Blocked page → ask which browser to use** (see below).
- **Blocked-page fallback (ask the user):** When headless `agent-browser` fails on a page you need (403, "Just a moment", "verify you are human", login wall, empty shell after a retry), stop retrying and ask the user to choose, with the question tool if there is one. Name the site and what you need from it, and offer only options that exist in this session:
  - **Shared browser** — the built-in browser or browser tools of your app. The user sees it and can click a check or sign in. Choosing it is the user's request for browser work.
  - **Visible `agent-browser` window** — `agent-browser --headed --session <name> open <url>`. Needs a desktop display; close the session when done.
  - **User downloads it** — they save the file into `inbox/`.
  - **Skip it** — continue without it and record the gap in the report.
  - Reuse the answer for the same site for the rest of the study. If the user is unavailable, continue with other sources and list the blocked page as a gap.
  - **Human checks are the user's to complete.** Never click or solve a CAPTCHA, use stealth or fingerprint-spoofing tools, or rotate IPs. Ask the user to complete it in the open window, then continue there at a normal reading pace.
  - Save what you read into the study's `sources/` with its URL, retrieval date and the browser used.

## Sites known to block

- **Known blocks & backlog (tested 2026-12-23):**
  - **CENDOJ** (`poderjudicial.es/search/indexAN.jsp`): `403` to `curl`/headless; Wayback holds only the legal notice; **works directly in a shared browser** for individual judgment PDFs (copy download before closing tab, then `fazan sources add` + `pdf-extract`). Do not bulk-scrape (*Aviso legal* bans *descarga masiva*).
  - **EUAA Case Law (`caselaw.euaa.europa.eu`) & COI (`coi.euaa.europa.eu`)**: in backlog — TCP `ConnectTimeout` (`185.179.102.71/.72`) on every route tried (portals may be down or firewalled). Use `https://euaa.europa.eu/publications` and `fazan law eu search --author EUAA` instead; `fazan coi ecoi search` finds country reports from many publishers.
  - **Refworld** (`refworld.org`): Cloudflare human check in all browsers; user must complete it (or check `fazan archive cdx` for older pages).
  - **Trademark registers of the UK and WIPO:** for people only; the trademark reference named in SKILL.md has the addresses.
