# European Union Law & CJEU

## EU law or national law? Look here before you search

EU law often sets only a limit or a minimum, and the answer is in national law. Check SKILL.md for countries, regions, and US states with a `fazan law` command; for any other jurisdiction, run `fazan sources find "<country>"`.

| Question | EU law | National law decides |
|---|---|---|
| Unfair terms in a home rental | Directive 93/13 `31993L0013`, if the landlord acts as a business (C-488/11 `62011CJ0488`) | rent, deposit, notice, eviction |
| Which country's law governs a rental or a house | Rome I `32008R0593`, article 4(1)(c) and (d): mostly the country where the property is | |
| Buying farm land | free movement of capital, article 63 TFEU `12016E063`; Commission notice `52017XC1018(01)`; limits C-235/17 `62017CJ0235` | permits, first refusal, maximum area |
| Entry for up to 90 days in 180 | who needs a visa: `32018R1806`, Annex I (needed) and II (not needed); how it is issued: Visa Code `32009R0810` | |
| A stay of more than 90 days | minimum rules by reason: family `32003L0086`, seasonal work `32014L0036`, study and research `32016L0801`, highly qualified work `32021L1883` | the visa and the permit, proof while waiting, delays |
| A visa on humanitarian grounds | Visa Code, article 25: exceptional, short, for one country. Not for someone who wants to ask for asylum on arrival: C-638/16 `62016CJ0638` leaves that to national law | humanitarian visas and permits; they are not asylum |

## Commands and traps
- **Never scrape `eur-lex.europa.eu` directly** (returns HTTP 202 AWS WAF challenge). Use EUR-Lex links as **citation URLs only**; fetch all content from EU Publications Office **CELLAR** via `fazan law eu`:
  - `fazan law eu search "<terms>" [--lang ENG|SPA] [--sector 3|6|all]` (sector `3` = legislation, `6` = CJEU case law)
  - `fazan law eu versions <CELEX> [--as-of YYYY-MM-DD]` (lists consolidated versions via `cdm:act_consolidated_based_on_resource_legal`)
  - `fazan law eu text <CELEX> [--article 5,17a] [--lang ENG|SPA] [--as-of YYYY-MM-DD] [--out ./sources]`: saves the whole text, and prints the articles asked for (ENG, SPA, FRA). Annexes are read in the file
  - **Version label:** `version_or_as_of: base_act_as_published` is the act without later amendments, never the consolidated law; `NOT TODAY'S WORDING` warns when later acts amended it. Always use `--as-of`, also for today; it also overrides the date inside a consolidated CELEX. `act_status` comes from CELLAR's dates for the act: treat it as a lead and check the final provisions for transitional rules and dates of application.
  - **Changes that no text holds:** some amended acts have no consolidated text. `text --as-of` then warns `NOT THE WORDING OF` and names the amending acts (`unmerged_changes`): read them and quote the one that made the change.
  - **Corrigenda:** the text never includes corrigenda, except those a consolidated text lists itself (`listed_in_text`). Read every one named in the stderr warning, the header or `corrigenda` that exists in your language before citing a date or wording: `fazan law eu text "32016R0679R(02)"` (quote the brackets). Others have changed the date an act applies from.
  - **Missing translations:** exit code `3` means an unknown CELEX number, or no text in that language; the message then names the languages that have one. With `--as-of`, the tool instead delivers the next older version or the act as first published, with a `NOT THE WORDING OF` warning and `language_fallback`: do not cite that text as the law on the date; compare it with the wanted version in another language.
  - **Identity:** `identity: unconfirmed` (treaties, some notices) means the text does not clearly name itself as the CELEX asked for; read its title before citing.
- **National law for a directive:** `fazan law eu national 2019/771 --country Spain`. **Later decisions that cite a case:** `fazan law eu cited-by C-49/14`. How to read both lists: [eu-links.md](eu-links.md)
- **European Parliament (open data, keyless CLI):**
  - `fazan law eu ep search "<words>" [--type adopted-texts|procedures|documents|meps] [--year YYYY] [--lang EN|ES|FR]` — adopted texts by content and procedures by title are searched on the server; `documents` (plenary reports and motions, `--year` needed, can take 40 s) and `meps` are compared locally, and stderr says how much was covered.
  - `fazan law eu ep text "P9_TA(2023)0236" | A9-0188/2023 | "2021/0106(COD)" | <MEP number>` — the record, and for documents the PDF with its text. Read the corrigenda it warns about (`corrected_by`; their `identity` is always `unconfirmed`). A split procedure has one record per part (`2018-0090`, `2018-0090A`).
  - An adopted text shows Parliament's position or resolution. For the law itself fetch the final act by CELEX.
- **Commission infringement procedures (keyless CLI):**
  - `fazan law eu infringements search "<words>" [--country ESP] [--policy ENV|Air] [--active-only] [--decisions]` · `fazan law eu infringements text "INFR(2022)2158"`
  - Titles are not translated (mostly English, older ones often French): try both. A topic such as `Air` finds only cases the Commission tagged with it.
  - Cite the case number with the decision's date and type: the register gives decisions no number of their own. A letter of formal notice or reasoned opinion is the Commission's allegation; only the Court of Justice (`court_references`, then `fazan law eu search --sector 6`) finds a breach.
- **CURIA web search** (moved): `https://infocuria.curia.europa.eu/` (use `agent-browser` if searching by case name/Advocate General opinion). Always cite **CELEX** and **ECLI**.
