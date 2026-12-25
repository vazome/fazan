<picture><source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/vazome/fazan/main/assets/questions-dark.svg"><img src="https://raw.githubusercontent.com/vazome/fazan/main/assets/questions.svg" alt="Fazan. Which law applied back then? When is the last day to appeal? Has the law changed since?" width="840"></picture>

Fazan finds official law, shows what it said on the dates of your case, and checks that your answer quotes it correctly. It works from a terminal or through an AI agent.

**Coverage:** Spain, Catalonia, the EU, the UK (acts and statutory instruments; no court judgments), the European Court of Human Rights, and UN human rights committees. For other jurisdictions, Fazan points to the official source and checks quotes against what you save, without checking which version applied on your dates.

It also searches trademark registers, reports on countries of origin, official statistics and old copies of web pages.

## The right day

Take a home rented from a private owner in Madrid on 10 February 2019. The minimum term is three years. Look the law up today and it says five.

<a href="https://www.boe.es/buscar/act.php?id=BOE-A-1994-26003#a9"><picture><source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/vazome/fazan/main/assets/dates-dark.svg"><img src="https://raw.githubusercontent.com/vazome/fazan/main/assets/dates.svg" alt="The minimum term was 3 years, 5 from 19 December 2018, 3 from 24 January 2019, and 5 from 6 March 2019 until today. The lease was signed on 10 February 2019." width="840"></picture></a>

Source: [Article 9 of the Spanish tenancy act, BOE](https://www.boe.es/buscar/act.php?id=BOE-A-1994-26003#a9)

Fazan pulls the wording in force on each date of your case from the official source, and saves a copy with its link.

## The right words

Fazan also compares every quotation in your answer with the source. Here somebody wrote *quince*, fifteen days to return a purchase. The law says *catorce*, fourteen.

<a href="https://www.boe.es/buscar/act.php?id=BOE-A-2007-20555#a102"><picture><source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/vazome/fazan/main/assets/quote-dark.svg"><img src="https://raw.githubusercontent.com/vazome/fazan/main/assets/quote.svg" alt="“durante un periodo de quince días naturales sin indicar el motivo”. The law says catorce." width="840"></picture></a>

Source: [Article 102 of the Spanish consumer act, BOE](https://www.boe.es/buscar/act.php?id=BOE-A-2007-20555#a102)

```console
$ fazan check
BLOCKED: 1 to correct in answer.md
...
1. paragraph 1: not found word for word: 'durante un periodo de quince días naturales sin indicar el motivo'
```

## Install

Requires [uv](https://docs.astral.sh/uv/) and `pdftotext` (`sudo apt install poppler-utils` or `brew install poppler`). On Windows, run it in WSL.

```bash
uv tool install git+https://github.com/vazome/fazan
fazan setup     # link agent skills into ~/.agents/skills (and ~/.claude/skills)
fazan doctor    # check dependencies, network access, and optional keys
```

`fazan setup --remove` removes the skill links. `uv tool upgrade fazan` updates the tool.

## Using an AI agent

Open any folder in Claude Code, Codex, or another coding agent. On first use, have it run `fazan doctor` inside its own environment — some sandboxes (including Codex) block network access by default, and `doctor` prints the exact config lines to allow it.

Then describe the situation with every date you know:

> New case in studies/headphones. I bought headphones online in Spain on 20 August 2026 and they arrived on 24 August. Until when could I return them without giving a reason? Check the answer with fazan.

You get an answer with a source link beside every quote. Two follow-ups worth knowing:

- **"Have a second reader check this."** Prints a review brief tied to the current answer (`fazan review`), runs a fresh session to audit the answer line by line into `review.md`, and checks it with `fazan check --require-review`. Worth doing whenever money, housing, or a deadline is at stake.
- **"Recheck this case."** Re-downloads every online source, recomputes saved deadline calculations, and flags anything that changed before you send or file.

## Using the CLI directly

```bash
fazan new studies/headphones purchase=2026-08-20 delivery=2026-08-24
cd studies/headphones
fazan search Defensa de los Consumidores
fazan compare BOE-A-2007-20555 102
```

Write your answer in `answer.md`, put the `Cite:` link from `compare` right after each quote, and run `fazan check`. The [guide](https://github.com/vazome/fazan/blob/main/docs/guide.md) walks through this case step by step and explains every status label.

## When to use something else

For law from 110+ countries, use [World Wide Law](https://github.com/worldwidelaw/legal-sources). For whole countries as git history, use [legalize](https://github.com/legalize-dev/legalize-pipeline). For quick questions about Spanish law inside an AI agent, [boe-insights-mcp](https://github.com/davidbejar/boe-insights-mcp) also reads past dates and compares quotations. We read these projects and did not run them: [notes on each](https://github.com/vazome/fazan/blob/main/docs/research/alternatives.md#five-projects-read-again), [more tools and sources](https://github.com/vazome/fazan/blob/main/docs/research/legal-tools-and-sources.md).

## Limits

- **It does not judge your argument.** Fazan checks wording and dates; a true quote can still sit beside a bad conclusion. In a test of five answers written with Fazan, all five got the main conclusion right, and four still had an error elsewhere. In a follow-up test of two answers with longer quotes, 135 of 148 deciding sentences matched their quotation, yet one still mistook a question put to a court for its ruling ([full measurements](https://github.com/vazome/fazan/blob/main/docs/research/measurements.md)).
- **Overkill for quick lookups.** On 30 straightforward test questions, plain web search got 28 right.
- **You still pick the legal regime and local holidays.** `fazan deadline` counts days and months under the regime you give it (EU, Spanish civil, Spanish administrative, Spanish courts, ECtHR), while choosing the right regime and supplying local public holidays stays with you.

Fazan gives legal information, not legal advice. Quotations and dates are checked by program. If the stakes are high, consult a lawyer.

## Privacy

Cases stay on your machine, and `fazan new` adds a `.gitignore` so a case folder is not committed by mistake. Official legal sites see only law IDs, dates, and search words. `fazan archive` and `fazan sources get` send the full URL you pass, so never give them a private link.

Using an AI agent is different: its provider receives everything you type and every file the agent reads. Disable model training and leave out real names and file numbers, or run Fazan directly from your terminal.

## Why Fazan

Statutes change quietly, and most sites only show today's version. Fazan pulls the wording that applied on the dates of your case and catches misquotes before anyone relies on them.

*Fazan* is the word for pheasant in several languages.

## Licence

[MIT](https://github.com/vazome/fazan/blob/main/LICENSE). The EU corporate-body table in `fazan/registry/bodies.jsonl` comes from the Publications Office of the EU ([CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)). Downloaded laws and records keep the terms of their official publishers.
