# Trademark registers

**An empty search never proves a name is free.** Each command reads one register and compares literal text. It does not check names that look or sound alike, unregistered use, company names, or other registers. Always state which registers were checked, on which date, and which were skipped. Leave clearance opinions to a trademark lawyer.

| Register | `--office` | Search by name | Single record | Credentials (free, environment variables) |
|---|---|---|---|---|
| EUIPO: EU trademarks and international marks designating the EU | `eu` | yes | yes | `EUIPO_CLIENT_ID`, `EUIPO_CLIENT_SECRET` (`https://dev.euipo.europa.eu`; requires identity proof) |
| OEPM: Spain | `es` | yes | yes | `OEPM_USER`, `OEPM_PASSWORD` (OEPM web service form, "LOCALIZADOR MARCAS") |
| INPI: France, plus copies of EU and WIPO international marks **in force** | `inpi` | yes (all three at once) | yes | `INPI_USERNAME`, `INPI_PASSWORD` (`https://data.inpi.fr`, then API access to "Marques"; password is set via the email link INPI sends) |
| USPTO: United States | `us` | manual (`https://tmsearch.uspto.gov/`) | yes, by 8-digit serial number | `USPTO_API_KEY` (a TSDR key; USPTO's page for it was not found on 29 December 2026, so without a key open the record by hand on `https://tsdr.uspto.gov/`) |
| UK IPO: United Kingdom | `uk` | in a browser (`https://www.gov.uk/search-for-trademark`) | in a browser | none (no service for programs) |
| WIPO Global Brand Database | `wipo` | manual (`https://branddb.wipo.int/`) | manual | none (terms forbid automated queries; international marks in force are also available via `inpi`) |

## Guided process

Follow these steps whenever the user asks to check a trademark:

1. **Check what is ready.** Run `fazan doctor` first to see which trademark offices already have environment variables configured.
2. **Choose the registers that matter.** For example, a name used in Spain can be blocked by three registers: Spain (`es`), the EU (`eu`), and international registrations designating Spain or the EU (`inpi` for marks in force, or `wipo` manually). Tell the user which registers apply before starting.
3. **Run configured API registers.** For each office with credentials set, run `search` and fetch relevant records with `text`.
4. **Guide the user through unconfigured API registers (`eu`, `es`, `inpi`, `us`).** Offer two options and let the user decide:
   - **Check now in their browser:** run `fazan law trademark search "<name>" --office <office> --open` to open the official search page, let them search and print relevant marks to PDF, and ingest the PDFs as evidence (below).
   - **Set up a free API key:** share the registration link printed by `fazan doctor` (if the user wants broad coverage with one free account, mention INPI covers France, EU, and WIPO marks in force). The user creates the account and manages credentials however they already work (1Password, Bitwarden, system keychain, shell environment, or their app's secret prompt). Pass the variables only to the command that needs them. **Never ask for a key in chat, print one, or write one to a file.**
5. **Registers without a service for programs (`uk`, `wipo`, and `us` name searches).** Never use a headless browser or a scraper on them.
   - **`uk` and `us`:** search in a browser that the user sees, one name at a time ([blocked-pages.md](blocked-pages.md)). A human check is the user's. Print each relevant mark to PDF and store it with `--via shared-browser`.
   - **`wipo`:** its terms forbid automated queries, also single ones. The user types and sends the search; you can read the page that is then open.
   - **No such browser, or the user prefers their own:** open the page for them with `--open`:
   ```bash
   fazan law trademark search "<name>" --office uk --open   # or wipo, us
   ```
   The command exits `4` because Fazan looked nothing up. The user searches there, completes any human check, prints each relevant mark to PDF, and tells you the file path. Store each PDF as evidence and quote from its extracted text:
   ```bash
   fazan sources add FILE.pdf "ADDRESS OF THE PAGE" --via user --expect "NUMBER OF THE MARK"
   fazan pdf-extract sources/FILE.pdf
   ```
   If the user skips a register, record clearly in the answer that it was not checked.

## Commands and caveats

- `fazan law trademark search "<name>" --office eu|es|inpi [--match contains|exact] [--limit 20]` prints one JSON line per mark (`mark`, `owner`, `number`, `status`, dates, `classes`, `territory`, `citation_url`). `not_given` lists omitted fields. EUIPO search returns class numbers only; run `text` for goods and services.
- `fazan law trademark text <number> --office eu|es|inpi|us [--out ./sources]` saves the office's raw file and Markdown text with a download record so quotes can be checked by `fazan check`.
- **Exit codes:** `3` register answered with no matching mark; `4` request failed or manual-only office; `5` missing or rejected credentials. After `4` or `5`, nothing is known about the name.
- **Check stderr.** `THE LIST IS NOT COMPLETE` means more marks matched than were displayed.
- **Multi-word names:** search each distinctive word alone as well as spelling variants.
- **OEPM** omits filing, registration, and expiry dates and returns only the first owner; check `citation_url` for full details. OEPM returns `ERROR` for both empty results and server failures, so Fazan reports a failure.
- **INPI:** numbers start with `FR`, `EU`, or `WO`. `territory` on a `WO` mark lists designated countries (`GB` means it covers the UK). The EU and WIPO copies include only marks in force, so pending applications are absent (use `eu` for those). INPI updates weekly on Fridays; `owner` in search results is the applicant. Other users reported intermittent outages in summer 2026: treat any failure as unknown.
- **USPTO:** mark, owner, and dates appear only in the extracted PDF text.
- **Untested with live keys (25 December 2026).** These commands were built from official specifications. Compare the first live result against the office's web page and report any mismatch.
