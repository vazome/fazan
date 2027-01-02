# User Guide

This guide walks through one complete case by hand, followed by how-to recipes for common tasks and a quick reference for status labels, exit codes, and commands.

## Tutorial: one case from start to finish

Suppose you bought headphones online in Spain on 20 August 2026 and they arrived on 24 August. Until when could you return them without giving a reason?

### 1. Create the case folder

Give every dated fact a short one-word label. If you omit the dates, `fazan new` prompts for them.

```bash
fazan new studies/headphones purchase=2026-08-20 delivery=2026-08-24
cd studies/headphones
```

`fazan new` creates `case.toml`, `sources/`, and a `.gitignore` so private case files are not committed by mistake.

### 2. Find the statute

`fazan search` searches Spanish law titles by default. Add `--eu` for EU law, or `--in COUNTRY` for other countries, US states, and regions (e.g. `--in uk`, `--in de`, `--in us-ny`). The right act is rarely the first result: pick it by title. Here it is `BOE-A-2007-20555`, the Spanish Consumer Protection Act (*Ley General para la Defensa de los Consumidores y Usuarios*).

```bash
fazan search Defensa de los Consumidores
```

### 3. Compare an article across your dates

Fetch the wording of Article 102 on both dates and today. You can pass several acts and articles in one command (`fazan compare BOE-A-2007-20555 102 103 BOE-A-1889-4763 5`).

```bash
fazan compare BOE-A-2007-20555 102
```

Fazan saves the downloaded source under `sources/`, prints the wording for each date, and gives you a `Cite:` link to copy into your answer.

**Only one question, and no answer to check?** Put the dates into the command. It needs no case folder:

```bash
fazan compare BOE-A-2007-20555 102 purchase=2026-08-20 delivery=2026-08-24
```

You know the law and not the article? Name the law alone. Fazan then lists its articles as they stood on the first date, says which of them had other words later, and names the file with the whole text, where you or your agent can search. It also compares the provision that says when the act starts, and lists its other rules on time.

### 4. Write `answer.md`

Create `answer.md` in a plain text editor (Markdown, not Word). Place each exact quotation inside double quotes with its `Cite:` link immediately after it (the hash in your generated filename may differ):

```markdown
The buyer can withdraw "durante un periodo de catorce días naturales sin indicar el motivo" [Article 102](sources/BOE-A-2007-20555_applicable_9bf632da.md#purchase).
```

### 5. Check the answer

```bash
fazan check
```

```console
QUOTATIONS MATCH: 1 in answer.md, through 1 links
Law checked for: purchase 2026-08-20, delivery 2026-08-24
Support for the conclusions: NOT CHECKED BY PROGRAM. Read each quotation against the sentence it appears in.
```

To see the checker block an error, change `catorce` to `quince`, run `fazan check` again, and then change it back:

```console
BLOCKED: 1 to correct in answer.md
...
1. paragraph 1: not found word for word: 'durante un periodo de quince días naturales sin indicar el motivo'
```

## How-to guides

### Change or add a date later

Edit `case.toml`, then run `fazan compare` again for each statute before running `fazan check`.

### Ask a general question without case dates

```bash
fazan new studies/consumer-rule --general
cd studies/consumer-rule
fazan law boe text BOE-A-2007-20555 --article 102
```

It prints the words with the notes of the editors, and names the transitional and final provisions of the law that it did not print. Several articles go in one call: `--article "102,103"`.

For another country, US state, or region, replace `boe` with its code (for example `fazan law uk text ukpga/2015/15 --article 9`).

### Search other countries, the EU, or the UK

Use `fazan search --eu <words>` for EU law (acts in force come first, and those no longer in force are marked), `fazan search --uk <words>` for UK law, or `fazan search --in COUNTRY <words>` for any other supported country, US state, or region (`fazan search --in list` shows all codes). Then pass the act ID (such as `32019L0771`, `ukpga/2015/15`, or `us-ny/RPP`) to `fazan compare` the same way as a BOE ID.

Search South Korea in Korean: `fazan search --in kr 근로기준법`. Its official service does not know English names. When that service does not answer, Fazan reads a copy that is not official. It says so in the result, and `fazan check` blocks quotations from it. Run the command again later.

### Cite transitional rules or open points

When `fazan compare` prints `DEPENDS ON THE DATE` or `OPEN POINT`, cite the deciding rule or disclose the open point using the anchor link `compare` prints:

```markdown
The transitional rule determines which version applies: "words of the rule" [rule](sources/FILE.md#rule).
I did not review the pending court ruling on this provision [open point](sources/FILE.md#gap-1a2b3c).
```

### Compute a deadline

Never count days or weekdays by hand. Run `fazan deadline` inside the case folder to calculate the last day under the legal regime and save a citable calculation under `sources/`:

```bash
fazan deadline --from 2026-08-24 --days 14 --regime eu
fazan deadline --from 2026-12-23 --days 10 --regime es-admin --holidays 2026-12-25,2027-01-01,2027-01-06
fazan deadline --before 2026-06-15 --days 5 --regime eu      # five days before a hearing
```

Supported regimes: `eu`, `civil`, `es-admin`, `es-court`, `ecthr`. `fazan check` blocks if a deadline contradicts its linked `fazan deadline` record, and warns if an answer computes a deadline without citing one.

### Run a second-reader review

For high-stakes answers (a deadline, court filing, penalty, housing, or claim):

```bash
fazan review                   # prints a review brief tied to answer.md and case.toml
# ... a fresh session writes review.md beside answer.md ...
fazan check --require-review   # blocks if review.md is missing, stale, or has undisclosed findings
```

### Find a law of another country

```bash
fazan sources find Italy --law "Codice del consumo"
```

This looks for the words of the title, or the number, in the open dataset [legalize](https://github.com/legalize-dev), through GitHub's search. It works for Andorra, France, Italy and Uruguay. For other countries you get only the address of the official collection. The answer is a lead: the number of the law, the days on which the dataset lists a change, and the official address.

The dataset has gaps and wrong dates, so read the official text and take the dates from there. `fazan check` blocks a quotation from the dataset itself. For the official text it compares the words and says that it did not check the dates. For France the lead names a command that reads the official text.

### Compare a law of a state, canton or province

```bash
fazan search --in ca-on "residential tenancies"
fazan compare ca-on/06r17 48.1
```

Much law is not made by the country: rents in Canada and Australia, building rules in Austria and Germany, taxes in Switzerland. The code of a region is that of its country with a short name behind it, such as `au-qld` for Queensland, `ca-on` for Ontario, or `ch-zh` for Zürich. In `fazan law --help`, these are grouped as `us-states`, `at-states`, `au-states`, `ca-provinces`, `ch-cantons`, and `de-laender`: pass the individual code (not the group name) when running a command. Run `fazan search --in list` to see all country, US state, and region codes.

### Read a law where only today's text is official

```bash
fazan compare no/lov/2005-06-17-62 14-9
```

The official sources of Norway, Sweden, Germany, Bayern, Genève, Ireland, Mexico and Turkey give only today's text. For an earlier day you get the words only when the source shows that nothing changed them since. Otherwise the answer is `NOT KNOWN`, with the acts that changed them. In Norway and Sweden each section names its changes, so many sections are proven for years back. In Ireland older words of a section come from the earlier revisions of the Law Reform Commission, mostly from 2016 on, when they prove the day. In Germany only the last change of the whole act is named, so earlier days are mostly not proven.

### Check the citations of a letter

You have a letter, a brief of the other side, a contract or an answer of a model, as `.md`, `.txt`, `.docx` or `.pdf`. Give it to `fazan audit` with the days of the case. It needs no case folder and no links:

```text
1. El contrato dura al menos cinco años: según el artículo 9.1 LAU, «si esta fuera inferior a cinco años», se prorroga.

2. La fianza era de dos mensualidades de renta (artículo 36.1 LAU).

3. El deber de conservar la vivienda es del arrendador (artículo 21.1 LAU).

4. Así lo confirmó la STC 999/2019.
```

```console
$ fazan audit letter.md signed=2019-02-10
4 citations of law and judgments found: 2 wrong, 2 for you to compare, 0 not checked, 0 exact. Read on signed 2019-02-10, today 2027-01-02

WRONG, by program:
* point 1, line 1: artículo 9.1 LAU [art. 9(1) BOE-A-1994-26003]
  DEPENDS ON THE DATE: "si esta fuera inferior a cinco años" is the law on today 2027-01-02 (in force since 2019-03-06, written by BOE-A-2019-3108; the article as it stands since 2026-10-08), and not on signed 2019-02-10
  On signed 2019-02-10 (in force since 2019-01-24, written by BOE-A-2019-799): "Si ésta fuera inferior a tres años,"
* point 4, line 7: STC 999/2019
  NO SUCH DECISION FOUND: the Constitutional Court has no decision STC 999/2019

IN THE WRITER'S WORDS: compare each claim with the law beside it. Nothing was found against it unless it says LOOK FIRST:
* point 2, line 3: artículo 36.1 LAU [art. 36(1) BOE-A-1994-26003]
  LOOK FIRST: 'dos mensualidades' is not in this passage, which has 'una mensualidad'; another part of the article has it
  Claim: La fianza era de dos mensualidades de renta (artículo 36.1 LAU).
  Law (in force since 1995-01-01, written by BOE-A-1994-26003; ...): 1. A la celebración del contrato será obligatoria la exigencia y prestación de fianza en metálico en cantidad equivalente a una mensualidad de renta en el arrendamiento de viviendas y de dos en el arrendamiento para uso distinto del de vivienda.
...
```

That took two seconds and no AI model. What it says:

| Group | What it means |
|---|---|
| `WRONG` | The article or paragraph does not exist, the quotation has other words, the words are those of another day or another article, or the court has no such judgment. The right words stand below |
| `IN THE WRITER'S WORDS` | A program cannot judge these. Read the claim against the law printed below it. `LOOK FIRST` means that a number does not fit |
| `NOT CHECKED` | Fazan does not know this law, its site did not answer, or no source it may use has this court. **It can be right or invented.** Most Spanish judgments are here: only those of the Constitutional Court can be checked |
| `EXACT` | The quotation is right, word for word. What the writer makes of it is for you to read |

Two lines are there because a right quotation can still mislead:

- `It decided:` stands below a judgment of the Spanish Constitutional Court, the EU courts or Strasbourg, with the ruling in the court's own words. A letter can cite a real judgment for the opposite.
- `Elsewhere in this article:` and `Artículo 34 names this one:` show a sentence that takes something back from the rule cited: "No obstante", "no se aplicará", "podrán pactar". Most do not concern your case. Read them before you build on the quotation.

It finds Spanish and EU citations best. Of other countries it knows the usual forms of Germany, France, Italy, the UK and the US, and fewer names. A letter can quote a law and not say which article. For Spanish and EU law Fazan then looks for the words in the whole law, and says which article it is and until what day it said so. Name a law that it missed with its number, `--act "the Housing Act=ukpga/1988/50"`. Whether a rule fits the facts, and which rule the letter forgot, is not checked.

To keep a checked answer with links instead, make a case (`fazan new`), write the findings in `answer.md` and run `fazan check`.

### Let a small model do it: `/fazan`

The program tells what differs. Somebody still has to read the claims against the law, and a small model does that well when the law stands beside each one. In Claude Code type:

```text
/fazan letter.md The lease was signed on 10 February 2019.
/fazan register.txt Which of these changed since 1 January 2026?
/fazan A driver was stopped in Belgium on 18 September 2013. For how many days back had he to show his record sheets?
```

The work runs beside your conversation, on Haiku. Before Haiku answers, it shows its result to Opus, which looks nothing up: it reads the letter with the faults found, or the question with the answer, and says what is no fault, what to look at again, or which law is nearer to the case. Haiku then looks at those points in the official text. In Codex type `$fazan` instead: Luna does the work and the model you talk to judges it. In other apps the same text runs on the model you have.

What it cost in our test, and what it missed, is in the [benchmarks](benchmarks.md#a-small-model-reads-a-strong-one-judges). Two things to know:

- **Type it.** Asked in plain words, a strong model does the work again itself, and you pay for both.
- **Outside Spanish law it often cannot show the sentence that decides.** Of 22 right answers to hard questions 8 lacked it: three on EU law, four on other countries and one on Spain. It is weakest where Fazan has no source, such as France without a key: then the small model searches the web. It says so.

For your own case, with sources kept and links that `fazan check` reads, ask the model you talk to instead: it uses the skill `fazan-legal-research`.

`fazan setup` installs the command and the two helpers behind it (`fazan-researcher.md` and `fazan-judge.md` in `~/.claude/agents`, `fazan-researcher.toml` in `~/.codex/agents`). To use another model, change the line `model` in that file, and again after each `fazan setup`, which writes it anew.

### Find the article when you do not know the law

```bash
fazan find "pensión de viudedad, pensión de orfandad" "base reguladora, suma de las cuantías" "acrecerá, beneficiarios" --title "prestaciones muerte y supervivencia" --on 2026-12-01
```

Write three to five groups of two or three rare terms that would stand together in the article itself, each group in quotation marks, with commas between its terms. They are not your facts, and words that stand in every law, such as "plazo", find nothing. Add two to five words of the title of the law. Not sure of the title? Give two or three guesses, each with its own `--title`. You can also write the sentence as you imagine it, with `--like`: its words count when the articles are ranked. Does the case play in a region? Put its name into one of the titles: then the laws of that region are looked for too, and those of other regions are left out. Fazan asks the BOE which laws have all terms of a group in their text, and which have such titles. It says how many laws each group found, leaves out laws that came later or had ended, reads the best six and lists their articles as they stood on that day, and then the titles of others that it did not read. When the BOE did not answer a part of it, the list starts with `INCOMPLETE`. It is a list to choose from, no answer: read the right one with `fazan compare`. Spain only; `--law 32016R0679` searches inside one EU act.

### Check a quotation

```bash
fazan quotes "si esta fuera inferior a tres años"
```

It looks in the texts saved under `sources/` by `compare`, `audit`, `find` or `fazan law ... text`, says since when these words are the law, and names the words that differ when they are not there. A draft or a JSON file works too: `fazan quotes answer.md`.

An old letter or a manual quotes a Spanish law? Name the law, and every sentence is looked for in all wordings that the law ever had:

```bash
fazan quotes "La duración del arrendamiento será libremente pactada por las partes. Si ésta fuera inferior a cinco años" --law BOE-A-1994-26003
```

```text
BOE-A-1994-26003  Ley 29/1994, de 24 de noviembre, de Arrendamientos Urbanos.
Every wording of this law was compared, up to today, 2027-01-02.
1 STILL THE LAW, since 2019-03-06 (BOE-A-2019-3108); before that from 1995-01-01 until 2013-06-06, when BOE-A-2013-5941 changed them, and from 2018-12-19 until 2019-01-24, when BOE-A-2019-799 changed them: "La duración del arrendamiento será libremente pactada por las partes. Si ésta fu..."
    Artículo 9
```

It is one request for each law, whatever the number of sentences. A sentence that was added behind the words later, a judgment that annulled a part of the article, and the end of the whole law are told too. Spain only: no other source gives every wording in one document. For another law, `fazan audit` compares the text with the law of the days that you name.

### Use it in an app without a terminal

`fazan mcp` serves the same work to apps that speak the Model Context Protocol, such as Claude Desktop. Add it to the settings of the app:

```json
{"mcpServers": {"fazan": {"command": "fazan", "args": ["mcp"]}}}
```

The app then has four tools: `check_citations`, `law_on_dates`, `what_changed` and `find_law`. They run on your computer and ask only the official sites. In an app with a terminal, such as Claude Code, use the skills instead.

### Recheck a case before sending or filing

```bash
fazan recheck
```

`fazan recheck` re-downloads every cited online source, recomputes saved `fazan deadline` calculations, re-checks any required `review.md`, and reports what changed. For a brand-new question, always start a fresh case folder rather than reusing old files.

### Watch a list of laws

Keep the laws you rely on in a text file: one on each line, the act and then its article. A paragraph can stand behind it, and `#` starts a comment.

```text
# Our register
BOE-A-1994-26003 99
BOE-A-2000-15060 9
BOE-A-1992-28740 34
32016R0679 30(5)   # records of processing
32019L0771 7
```

```bash
fazan watch register.txt --since 2026-01-01
```

```text
BOE-A-1994-26003 99  NO SUCH ARTICLE; nearest: Artículo 51, Artículo 50, Artículo 49, Artículo 48
BOE-A-1992-28740 34  REPEALED already on 2026-01-01, since 2021-07-01 by BOE-A-2021-6872
32016R0679 30(5)     WILL CHANGE 2027-01-18 by 32026R2835: -"250 persons" +"1 000 persons" ; -"9" +"35, in particular with regard to the cases referred to in..." ; -"Article 10" +"paragraphs 1 and 2 of this Article shall only apply to the..." ; and 4 more places
32019L0771 7         CHANGED 2026-07-31 by 32024L1799: +", repairability"
5 rules since 2026-01-01: 1 the same words (as the official sites stood today), 1 changed, 1 will change, 1 repealed, 1 not found in its act
Words compared by program on both days; the days and amending acts are those of the official version lists. Texts: sources/
```

`-"..."` went, `+"..."` came. Only laws that need reading get a line; the last line counts all of them. Without `--since` it looks one year back. You can also name the laws in the command: `fazan watch 32016R0679 "30(5)" 32`.

| A line says | What to do |
|---|---|
| `CHANGED ... elsewhere in the article` | The paragraph you named has the same words. Another part of the article changed |
| `NOT CERTAIN`, `MAY CHANGE`, `CORRIGENDUM`, `CORRECTION OF ERRORS` | Fazan found something it cannot judge. Read the act it names |
| `NOT YET APPLIED IN FULL` | The words are printed, and a part of them starts on a later day |
| `NOT READ` | Nothing is known about this law. Ask again, or read it on the official site |

Changes to come are looked for in Spanish and EU acts only. The orders of an EU act that amends another are read in its English text, and a day with exceptions is called open. An official site can be some days behind: a change it does not show yet is not seen here either.

It ends with exit code `0` when there is nothing to read and `1` when there is. A higher code means that a law could not be read, and the other lines still hold. `--json` prints the same for programs.

To have it run by itself, every Monday at seven, put this line into your crontab. It looks eight days back and writes to you only when there is something to read:

```bash
0 7 * * 1  cd ~/laws && fazan watch register.txt --since "$(date -d '8 days ago' +\%F)" > week.txt || mail -s "Laws that changed" you@example.com < week.txt
```

### Configure optional API keys

Most statutes and court judgments need no keys. Free keys are needed for trademark registers, the laws and the ordinary courts of France (both on PISTE), the laws of Chile and New York, searching lower US federal courts, US Census, BEA and FRED figures, higher daily limits at the US BLS, and saving web pages to the Wayback Machine.

1. Run `fazan doctor --keys` to see which environment variables are already set and where to request any missing ones.
2. Supply the environment variables however you already manage secrets (1Password, Bitwarden, a system keychain, or your shell). Fazan never writes keys to disk or prints them.
3. If you use an AI agent, it checks `fazan doctor` and guides you through setting up a key or opening the official web page in your browser (`--open`).

## Reference

### `fazan compare` labels

| Label | Meaning |
|---|---|
| `SAME WORDING` | Identical text on every date. Still read the notes beneath it to confirm the provision applied to your case |
| `DOUBT` | Printed text may not reflect current law: BOE's consolidation is outdated, or a court suspended or annulled part of it |
| `DEPENDS ON THE DATE` | Multiple versions or a deferred start date. Read the listed transitional rules and quote the deciding sentence with `#rule` |
| `NOT KNOWN` | Part of the history could not be read. Never treat this as `SAME WORDING` |
| `[3 lines as on ...]` | Unchanged since the named earlier date, where the full lines are printed |
| `NOT SHOWN` | Output exceeded terminal height; read the complete text in the file it names, at the line number shown in the top table |
| `Cite:` | Markdown link to place next to a quotation |
| `OPEN POINT` | Issue a program cannot resolve. Investigate it, or note in `answer.md` that it remains open beside its `#gap-...` link |
| `COURT RULING` | A court annulled or narrowed part of the article. Quote that note with `#annulment`, or cite the judgment directly |

### The receipt of a saved file

A command that saves a file ends with one line of JSON: the path, the state of the act, its number, the date, and the address to cite. Any other field in it is there because something is not as usual, such as `"official": false` or a list of `gaps`. `--json` prints the full record, which also stands in `manifest.jsonl` beside the file.

### `fazan check` outputs

- `QUOTATIONS MATCH`: every quoted passage matches the saved source word for word for the case dates. It does not check whether your legal conclusion follows from the quote.
- `BLOCKED`: one or more quotes, anchors, dates, or open points need correction.
- `LOOK AT THIS`: common pitfalls, such as an exception immediately following the text you quoted.
- **Unquoted sentences (2+ words):** no program checked these; read them yourself. Single-word quotes are not checked either.

### Exit codes

| Code | Meaning |
|---|---|
| `0` | Success (`QUOTATIONS MATCH`, or `fazan doctor` passed all required checks) |
| `1` | Blocked, changed on recheck, something to read in `fazan watch`, or required item missing in `fazan doctor` |
| `2` | Invalid arguments or usage |
| `3` | Official source answered, no matching record or translation found |
| `4` | Network failure, rate limit, upstream error, or manual-only source |
| `5` | Missing or rejected credentials for an optional API |
| `6` | An error in Fazan itself, with the file and line: please report it |

### Commands

| Command | Purpose |
|---|---|
| `fazan new`, `search`, `compare`, `deadline`, `check`, `review`, `recheck` | Run a case from start to finish (including deadline counting and second-reader checks) |
| `fazan audit` | Every citation of law and judgments in a letter, a brief or an answer of a model: wrong, to compare, not checked, exact |
| `fazan find` | The article that decides, as it stood on a day, when you do not know the law (Spain) |
| `fazan quotes` | Whether quotations stand in the texts saved here, and since when they are the law. With `--law` (Spain): until when they were, and who changed them |
| `fazan mcp` | The same work for an app without a terminal |
| `fazan watch` | Which laws of a list changed since a day, were repealed, or will change |
| `fazan setup`, `fazan doctor` | Link agent skills; check dependencies and network access; `--keys` tells how to get each optional key (`--json` supported) |
| `fazan law` | Search and download legislation and judgments |
| `fazan law trademark` | Check trademark registers (EU, EU countries in TMview, Spain, France/WIPO, US single records; UK and WIPO in a browser) |
| `fazan sources` | Look up the official command or URL for a body, or a law of another country (`find COUNTRY --law WORDS`); fetch a public document |
| `fazan coi` | Country-of-origin reports (ecoi.net) |
| `fazan law lei` | Companies with an LEI: register number, status, successor and parent companies, as of today |
| `fazan law ted` | EU public procurement notices: search, and save one with later corrections and awards |
| `fazan law open-data` | Data sets in the open data portals of the EU, of countries, of some regions and of a court of Brazil: search, show, save one file |
| `fazan law treaty` | Whether a state is bound by a Hague convention or a UN treaty, and since when |
| `fazan stats` | Official figures: Eurostat, INE, UNHCR, World Bank, OECD, IMF, ILO, UNdata, UN SDG, ECB, Bank of England, ONS (UK), BLS, US Census and BEA (US), Banco de España, Bundesbank, US Federal Reserve, Statistics Poland, the central bank of Türkiye, Japan's Statistics Dashboard, the EIA (US energy), Mexico's official gazette (dollar rate, UDI, TIIE), the offices of 13 more countries, and DBnomics (unofficial copies of ~90 offices). Use `<bank> rate` for one day's interest rate (`ecb`, `boe`, `bde`, `bundesbank`, `fed`, `tcmb`, `dof`), and `ecb fx` for euro exchange rates |
| `fazan archive` | Historical web captures (Wayback Machine, Arquivo.pt) |
| `fazan pdf-extract` | Extract text and tables from PDFs. `wind[¬]mill` in a text: a line of the page ends there, and nothing tells whether the word has a hyphen |
| `fazan evidence` | Run the quote checker outside a case folder |

Pass `--help` to any command for options. Source-specific caveats live in [.agents/skills/fazan-legal-sources](../.agents/skills/fazan-legal-sources/SKILL.md).
