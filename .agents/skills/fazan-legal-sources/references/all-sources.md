# Every source with a command of its own

For the law or the courts of a country, state or region, `fazan sources find "<place>"` is quicker than this table.

| You need | Command | Read first |
|---|---|---|
| Spanish law | `fazan search <words>`, `fazan law boe text <BOE-ID> --as-of YYYY-MM-DD --article "10,66 ter"` | [spain.md](spain.md) |
| Constitutional Court, Catalan law, data protection | `fazan law es tc\|dogc\|aepd search\|text` | [spain.md](spain.md) |
| Supreme Court and other Spanish courts (CENDOJ) | open it yourself in a browser that the user sees, one judgment at a time | [spain.md](spain.md) |
| EU law and EU Court | `fazan law eu search "<words>" [--sector 6]`, `fazan law eu text <CELEX> --article 15,16 --as-of YYYY-MM-DD --lang ENG` | [eu.md](eu.md) |
| National law for an EU directive; later EU judgments that cite a case | `fazan law eu national 2019/771 --country Spain`, `fazan law eu cited-by C-49/14` | [eu-links.md](eu-links.md) |
| European Parliament, infringement procedures | `fazan law eu ep`, `fazan law eu infringements` | [eu.md](eu.md) |
| UK acts and instruments | `fazan search --uk <words>`, `fazan law uk text ukpga/2015/15 --article 9 --as-of YYYY-MM-DD` | [uk.md](uk.md) |
| UK tribunals (employment, benefits, tax, asylum support, rents) and CMA cases; no courts | `fazan law uk-tribunals search "<words>" [--kind KIND]`, `fazan law uk-tribunals text "[2023] UKUT 104 (AAC)"` | [uk.md](uk.md) |
| UK courts (Supreme Court, Court of Appeal, High Court) | open it yourself in a browser that the user sees, at `https://caselaw.nationalarchives.gov.uk/` | [uk.md](uk.md), [blocked-pages.md](blocked-pages.md) |
| Strasbourg court, anti-torture committee, Social Charter | `fazan law hudoc search "<words>" [--site cpt\|exec\|esc]`, `fazan law hudoc text <itemid>` | [international.md](international.md) |
| **The law or the courts of any other country, US state, canton, province or region** | `fazan sources find "<its name in English>"`, such as `"Germany"`, `"Texas"`, `"Zurich"` | what it prints as `read_first` |
| EFTA Court; answers of the EU bank supervisor (not law) | `fazan law efta-court search\|text`, `fazan law eba-qa text 2018_4233` | [international.md](international.md) |
| UN treaty bodies | `fazan law un search`, `fazan law un text "<symbol>"` | [international.md](international.md) |
| Is a state bound by a [Hague convention](https://www.hcch.net/en/instruments/conventions) or a [UN treaty](https://treaties.un.org/), since when | `fazan law treaty hague 28 Morocco --with Spain`, `fazan law treaty un V-2 Spain` | [international.md](international.md) |
| [International Court of Justice](https://www.icj-cij.org/decisions) | `fazan law icj list 178`, then `icj add` for a PDF saved in a browser | [international.md](international.md) |
| Disputes on domain names at WIPO (UDRP) | `fazan law courts search wipo '"passive holding"'`, `fazan law courts text wipo D2000-0003` | [international.md](international.md) |
| Is a name registered as a trademark | `fazan law trademark search "<name>" --office eu\|tmview\|es\|inpi`, `fazan law trademark text <number> --office eu\|tmview\|es\|inpi\|us` | [trademarks.md](trademarks.md) |
| Country information | `fazan coi ecoi search`, `fazan coi ecoi text` | [international.md](international.md) |
| Statistics, interest and exchange rates of a day, tables in PDFs | `fazan stats eurostat\|ine\|unhcr\|worldbank\|oecd\|imf\|ilo\|ecb\|boe\|ons\|bls\|census\|bea\|bde\|bundesbank\|fed\|dbw\|tcmb\|estat\|eia\|dof\|insee\|istat`, and more offices in `fazan stats --help`, `fazan pdf-extract` | [statistics.md](statistics.md) |
| Prices, wages, crime, asylum and other figures by topic | as above | [data-by-topic.md](data-by-topic.md) |
| Data sets of national open data portals (facts, no law) | `fazan law open-data search "<words>" --in es`, then `show`, `get` | [open-data.md](open-data.md) |
| Records of US cities and states: violations of a building, licences, hearings (facts, no law) | `fazan law us-data search "<words>" --portal data.cityofnewyork.us`, then `show <id>`, then `rows <id> --where COLUMN=VALUE` | [us-data.md](us-data.md) |
| Companies with an LEI; EU public tenders and awards in TED (facts, no law) | `fazan law lei search "<name>" --country ES`, `fazan law ted search "<words>" --country ES`, then `text <number>` | [companies-tenders.md](companies-tenders.md) |
| An old version of a web page | `fazan archive` | skill `fazan-web-archives` |
| One other public document | `fazan sources get URL --expect "<words only it has>"` | |
| A page that blocks you | | [blocked-pages.md](blocked-pages.md) |
| The meaning of a field or exit code | | [output.md](output.md) |
| The right command for a body, number or address | `fazan sources find "<name, number or URL>"` | |

## How to read what the commands say

- **`fazan sources find` answers:** `TOOL` with a command; `GENERIC`: `fazan sources get` reads the address; `AGENT`: programs are refused, but you can open it yourself in a browser that the user sees, or take another route ([blocked-pages.md](blocked-pages.md)); `PERSON`: the user has to open it; `AMBIGUOUS`: choose from the list; `LEAD`: an open dataset (legalize) names this law; `UNKNOWN` is not proof that nothing exists.
- **A `LEAD` is not evidence.** Its days and acts can be wrong or missing, and an old law can be absent. Use it to open the official text, and take every date from there. Search in the language of the law; if the full name finds nothing, try the abbreviation. The words go to GitHub's search: never put names or facts of the case in them.
- `fazan law eu search --author EDPS` lists what an EU body published, newest first.
- **For a case with dates**, `fazan compare` (skill `fazan-legal-research`) fetches the wording of every date at once. Use `fazan law ... text` for whole acts, judgments and general questions.
- **`fazan law <source> text <number> --article "5,7"` prints the words of the articles**, their notes and marks, and the receipt of each file: no need to open the file. Then read its line `RULES ON TIME`: it names the transitional and final provisions that were not printed, and one of them can send your case to other words. `NOT SHOWN` gives the file and line of what was cut. For an article that is not there it lists the nearest names and chooses none.
- **Read the last line of JSON, the receipt**, and the warnings above it. It names only `path`, `act_status`, number, date and address, and whatever is not as usual: an `act_status` other than `in_force`, and any other field, needs a look before you cite. `--json` prints the full record.
- **Never scrape `eur-lex.europa.eu`** and never loop over search results of DOGC, CENDOJ, ecoi.net or AEPD: one document at a time, for a question.
- **Exit codes:** `0` ok, `1` blocked or changed, `2` usage, `3` not found or no translation, `4` upstream or rate limit, `5` credentials needed, `6` an error in Fazan itself (say so; it tells nothing about the source).
