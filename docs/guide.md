# Guide: one case by hand

**1. Make a folder for the case.** Headphones bought online on 20 August 2026, delivered on 24 August: can they go back without a reason? Give every dated fact a one-word name. Leave the dates out and it asks you.

```bash
fazan new studies/headphones purchase=2026-08-20 delivery=2026-08-24
cd studies/headphones
```

**2. Find the law.** This searches the titles of Spanish laws; add `--eu` for EU law. The right one is rarely the first: pick it by its title. Here it is `BOE-A-2007-20555`, the general consumer law ("Ley General para la Defensa de los Consumidores y Usuarios").

```bash
fazan search Defensa de los Consumidores
```

**3. Compare an article on two dates.** You can ask for several at once: `fazan compare BOE-A-2007-20555 102 103 104 BOE-A-1889-4763 5`.

```bash
fazan compare BOE-A-2007-20555 102
```

| It prints | It means |
|---|---|
| `SAME WORDING` | The article has the same words on every date. This does not say that it applied to you: read the notes under it |
| `DOUBT` | The printed words may not be the law: BOE's text is out of date, or a court suspended or annulled part of it |
| `DEPENDS ON THE DATE` | Two versions or a later start. Read the rules it lists and quote the one that decides, with the link ending in `#rule` |
| `NOT KNOWN` | Something could not be read. Do not treat this as "the same" |
| `[3 lines as on ...]` | That part did not change since the date named; its words are printed there |
| `NOT SHOWN` | Too much for one screen. The rest is saved in `compared.txt`, at the line given in the table at the top |
| `Cite:` | The link to put beside a quotation |
| `OPEN POINT` | Something a program cannot decide. Look into it, or say in your answer that it is open, with the link it prints |
| `COURT RULING` | A court annulled or limited part of the article. Quote that note, with the link ending in `#annulment`, or cite the judgment |

**4. Write `answer.md`** in a plain text editor (Notepad, not Word). Put each quotation in double quotes, copied word for word, with its link right after it. Copy the link from the `Cite:` line; your file name may differ from this one:

```markdown
The buyer can withdraw "durante un periodo de catorce días naturales sin indicar el motivo" [Article 102](sources/BOE-A-2007-20555_applicable_9bf632da.md#purchase).
```

**5. Check it.**

```bash
fazan check
```

`QUOTATIONS MATCH` means that the quoted words are in the sources and belong to the dates of the case. It says nothing about your conclusion: a wrong deadline beside a true quotation gets through. When there is something to see, it also prints:

- `LOOK AT THIS`: something that is often wrong, such as an exception that stands right after the words you quoted.
- **Every sentence of two words or more without a quotation.** No program checked those. Read them yourself. A single word in quotes is not checked either.

`BLOCKED` lists what to correct. Try it: change `catorce` to `quince`, check again, then change it back.

If your case had an open point or two versions of the law, the answer would also need lines like these:

```markdown
The law says which version applies: "words of the rule" [rule](sources/FILE.md#rule).
I did not look into the court case on this law [open point](sources/FILE.md#gap-1a2b3c).
```

Weeks later, or before you send it: `fazan recheck` downloads the sources again and says what changed.

## Later

- **A wrong or new date:** correct it in `case.toml`, then run `fazan compare` again.
- **No dates, just a question:** `fazan new topic --general`, `cd topic`, then `fazan law boe text BOE-A-2007-20555 --article 102`.
- **EU or UK law:** `fazan search --eu WORDS` or `fazan search --uk WORDS`; the rest works the same way.
- **Old files:** fetch the law again for each new piece of work. It may have changed since.

## All commands

| Command | For |
|---|---|
| `fazan new`, `search`, `compare`, `check`, `recheck` | A case, from start to finish |
| `fazan law` | Search and download laws and judgments |
| `fazan law trademark` | Find a name in the trademark registers of the EU and Spain, or save one record (also US); needs a free key from the office |
| `fazan sources` | Which command or address to use for a body; download one public document |
| `fazan coi` | Reports on the situation in a country (ecoi.net) |
| `fazan stats` | Eurostat, UNHCR, INE |
| `fazan archive` | Old versions of web pages |
| `fazan pdf-extract` | Text and tables of a PDF |
| `fazan evidence` | The checker without a case folder |

Add `--help` to any of them. The details for each source are in [.agents/skills/legal-sources](../.agents/skills/legal-sources/SKILL.md).
