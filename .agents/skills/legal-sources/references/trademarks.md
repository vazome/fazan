# Trademark registers

**An empty search never means that a name is free.** Each command reads one register and compares letters. It does not find names that look or sound alike, names used without registration, company names, or marks in the other registers. Say in the answer which registers were read, on which day, and which were not. Leave the opinion on risk to a trademark lawyer.

| Register | `--office` | Search a name | One record | Key (free, read from the environment) |
|---|---|---|---|---|
| EUIPO: EU trademarks, and international registrations that name the EU | `eu` | yes | yes | `EUIPO_CLIENT_ID`, `EUIPO_CLIENT_SECRET`: app and subscription at `https://dev.euipo.europa.eu`; EUIPO asks for proof of identity |
| OEPM: Spain | `es` | yes | yes | `OEPM_USER`, `OEPM_PASSWORD`: OEPM's form for its web services, "LOCALIZADOR MARCAS" |
| USPTO: United States | `us` | by hand, `https://tmsearch.uspto.gov/` | yes, by serial number | `USPTO_API_KEY`: `https://account.uspto.gov/api-manager/` |
| UK IPO | `uk` | by hand, `https://www.gov.uk/search-for-trademark` | by hand | none: robots.txt keeps programs out |
| WIPO Global Brand Database | `wipo` | by hand, `https://branddb.wipo.int/` | by hand | none: its terms forbid automated queries |

- `fazan law trademark search "<name>" --office eu [--match contains|exact] [--limit 20]` prints one line per mark: `mark`, `owner`, `number`, `status`, dates, `classes`, `territory`, `citation_url`. `not_given` names what the register left out. EUIPO gives only class numbers in a search; `text` has the goods and services.
- `fazan law trademark text <number> --office eu|es|us [--out ./sources]` saves the office's own file and its text, both with a download record, so that the text can be quoted and checked.
- **Exit codes:** `3` the register answered and holds no such mark; `4` the request failed or the register is for people only; `5` a key is missing or was refused. After `4` or `5` nothing is known about the name.
- **Read the last line on stderr.** `THE LIST IS NOT COMPLETE` means that more marks matched than are shown.
- **Several words:** search each distinctive word alone too, and other spellings.
- **OEPM** gives no filing, registration or expiry date, and only the first owner. Open the `citation_url` for them. It answers `ERROR` both when it finds nothing and when it fails, and the command then reports a failure.
- **USPTO:** mark, owner and dates are only in the text of the saved PDF.
- A name can be protected in Spain by three registers: Spain, the EU, and international registrations at WIPO. Read or ask for all three.
- **Not tried with real keys (25 December 2026).** The commands follow the offices' own documents. Compare the first result with the office's page, and report any difference.

## By hand

Never open the UK or WIPO search with a program, a headless browser or a paid scraper. Ask the user to:

1. open the page above, complete any human check, and search the name;
2. open each mark that matters and save its page as a PDF in `inbox/`.

Then store it in the case, and quote from the extracted text:

```bash
fazan sources add inbox/FILE.pdf "ADDRESS OF THE PAGE" --via user --expect "NUMBER OF THE MARK"
fazan pdf-extract sources/FILE.pdf
```

If the user cannot do it, write in the answer that this register was not checked.
