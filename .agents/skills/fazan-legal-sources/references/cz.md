# Czech law (e-Sbírka)

Acts, decrees (`vyhláška`) and government orders (`nařízení vlády`), in Czech. Czechoslovak acts from 1918 on are there too.

```bash
fazan search --in cz občanský zákoník              # Czech words of the title, accents may be left out, or an abbreviation: LZPS
fazan compare cz/2012/89 2235 "příloha 1"
fazan law cz text "89/2012 Sb." --article "§ 2235" --as-of 20200115
```

- **The number** is the year, then the number: 89/2012 Sb. is `cz/2012/89`. The form people cite, `"89/2012 Sb."`, and an address on `e-sbirka.gov.cz` work too, and a date in the address counts. Treaties (`Sb. m. s.`) are `cz/sm/2012/89`.
- **A provision** is `2235`, `"§ 2235"`, `10a`, `"čl. 10"` or `"příloha 1"`. A paragraph (`odst.`) gives the whole section. An annex often holds tables: each row is one line.
- **These texts are informative** (`informativní znění`). Only the act as published binds. Say so where a word decides the case.
- **Footnotes** and their marks are left out: they explain and are not law.

## What stops you, and why

- **`NOT YET IN FORCE`** with words under it: the act was published but had not started. The site counts a version from the day of publication, so its own dates look earlier than the start.
- **"the act started in parts":** e-Sbírka does not date the single provisions. Read the provision on the start (`Účinnost`), mostly the last section, and see whether yours is named there.
- **"NOT IN THIS TEXT":** a new act is in force, and the text does not have its changes yet. The ministry has up to 30 days to load them. Open the act named. Its title names the act and not the sections, so `fazan compare` is `incomplete` for every section of that act until it is loaded.
- **"nothing shows whether ... was amended":** either a new act changes "some laws" that its title does not name, and it is not loaded yet, or the register does not show a change that a title names. The warning of `text` names the act. Open it. In the first case `fazan compare` has it as an open point, which the answer can tell; in the second it is `incomplete`.
- **"is not in the open data yet":** the act itself is that new. The page of e-Sbírka has the signed PDF.
- **"incomplete or wrong text":** the server left rows out or mixed them. Try again; it says nothing about the law.
- **`as first published`:** treaties, notices and the like have no later versions there.

## Rules

- They come from the acts that the register names beside your provision: their transitional provisions (`Přechodná ustanovení`) in the same part, and their provision on the start. For a repealed act they come from the act that repealed it.
- The register does not hold every change. Where the words differ and it names no act, the tool says so: look at the history of the act on the official page.
- "on the first day of the month after publication" gives no date. The date is the start of the version, in the heading of the wording.
- "it got another number": the same rule can stand under another section on the other date. Compare that one too.
- `Note` names judgments of the Constitutional Court on a request about your provision. Whether the court annulled it stands in the judgment.

## Supreme Court

```bash
fazan law courts search cz '"bezdůvodné obohacení" papouš*' --from 20150101    # papouš* finds other endings
fazan law courts text cz "25 Cdo 1017/2004"     # or ECLI:CZ:NS:2005:25.CDO.1017.2004.1, or the address of the page
```

- **What is there:** civil decisions since 1 June 2000 and criminal ones since 1 January 2002.
- **The list of results gives no days.** `--from` and `--to` are asked of the site: look at the day in the decision you open.
- **The text runs on without headings.** It tells first what the courts below and the parties said ("Odvolací soud dovodil ..."). `check` cannot tell this from the court's own view: read around the words you quote.
- A case can have several decisions. The command lists them with their ECLI.
- `Právní věta` and the index words are by the editors (`Nejvyšší soud note, not law`).

## Supreme Administrative Court

```bash
fazan law courts search cz-admin 'papoušek'               # the newest 40 at most
fazan law courts text cz-admin "5 As 194/2014 - 45"       # or ECLI:CZ:NSS:2016:5.AS.194.2014.45, or ID=640385 from a search
```

- **The regional courts are in it too.** `court_of` in a result, and `court` in the saved file, say who decided. Their numbers repeat: `10 A 20/2026` can be a case in several cities, and the command then lists them.
- **The number behind the dash** names one decision of a case. Without it, the command lists all of them.
- **Whose words:** `Kasační stížnost` and `Vyjádření` hold what the parties say, `Posouzení věci` the court's own view. `check` warns when a quotation stands elsewhere.
- The search takes no days: look at the day of each result.

## Constitutional Court

```bash
fazan law const-courts search cz 'papoušek "§ 57"' --from 20150101    # a phrase, and what holds a sign, in quotes
fazan law const-courts text cz "Pl. ÚS 24/10"       # or "I. ÚS 1849/08", ECLI:CZ:US:2011:Pl.US.24.10.1, or the address in NALUS
```

- **Search:** all the words have to be in the decision, in the form you write: `spořiteln*` finds other endings. Accents matter. The newest come first, 80 at most. The site answers "nothing" to signs it cannot read, so Fazan refuses `§`, commas and brackets outside quotes.
- "Has no decision for this search" does not show that there is none: try other forms and other words, and say what you searched for.
- A case can have more than one decision. The command then lists the days: ask with `"Pl. ÚS 24/10 #2"`.
- `Nález` is a judgment on the merits, `usnesení` an order, `Pl. ÚS-st.` an opinion of the full court.
- Opinions of single judges (`odlišné stanovisko`) stand under "Separate opinion". Never quote them as the decision. What the parties and other courts said is not marked: read around the words you quote.
- **Not authentic:** the court asks everybody who uses the text to name NALUS, to say that it is free there, and to say that the text is not authentic.

## What it does not cover

- **Judgments of the other courts.** Say in the answer that courts were not searched, if they were not.
- **Pictures**, such as road signs: the tool marks the place and does not read them.
- **Orders of regions and towns.**
