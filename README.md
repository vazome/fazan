<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/logo-dark.svg">
  <img src="assets/logo.svg" alt="Fazan" width="420">
</picture>

If you signed a private residential lease in Madrid on 10 January 2019, the minimum term was five years. Two weeks later it dropped to three. In March it went back to five.

Most legal sites only show today's text. Fazan pulls the wording that was in force on each date of your case from the official gazette, and saves a local copy with its link. It also checks that every quote in your answer matches the source word for word.

Here it catches a misquoted deadline — fifteen days written where the statute says fourteen:

```console
$ fazan check
BLOCKED: 1 to correct in answer.md
...
1. paragraph 1: not found word for word: 'durante un periodo de quince días naturales sin indicar el motivo'
```

**Coverage:** Spain, Catalonia, the EU, the UK (acts and statutory instruments; no court judgments), the European Court of Human Rights, and UN human rights committees. For other jurisdictions, Fazan points to the official source and checks quotes against what you save, without checking which version applied on your dates.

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

- **"Have a second reader check this."** A fresh session re-reads the law and audits the answer line by line. Worth doing whenever money or a deadline is at stake.
- **"Recheck this case."** Re-downloads every cited source and flags anything that changed before you send or file.

## Using the CLI directly

```bash
fazan new studies/headphones purchase=2026-08-20 delivery=2026-08-24
cd studies/headphones
fazan search Defensa de los Consumidores
fazan compare BOE-A-2007-20555 102
```

Write your answer in `answer.md`, put the `Cite:` link from `compare` right after each quote, and run `fazan check`. The [guide](docs/guide.md) walks through this case step by step and explains every status label.

## Limits

- **It does not judge your argument.** Fazan checks wording and dates; a true quote can still sit beside a bad conclusion. In a test of five answers written with Fazan, all five got the main conclusion right, and four still had an error elsewhere. In a follow-up test of two answers with longer quotes, 135 of 148 deciding sentences matched their quotation, yet one still mistook a question put to a court for its ruling ([full measurements](docs/research/measurements.md)).
- **Overkill for quick lookups.** On 30 straightforward test questions, plain web search got 28 right.
- **It does not count deadlines.** Fazan shows the statutory rule; counting days and checking local public holidays stays with you.

Fazan gives legal information, not legal advice. Quotations and dates are checked by program. If the stakes are high, consult a lawyer.

## Privacy

Cases stay on your machine, and `fazan new` adds a `.gitignore` so a case folder is not committed by mistake. Official legal sites see only law IDs, dates, and search words. `fazan archive` and `fazan sources get` send the full URL you pass, so never give them a private link.

Using an AI agent is different: its provider receives everything you type and every file the agent reads. Disable model training and leave out real names and file numbers, or run Fazan directly from your terminal.

## Why Fazan

Statutes change quietly, and most sites only show today's version. Fazan pulls the wording that applied on the dates of your case and catches misquotes before anyone relies on them.

*Fazan* is the word for pheasant in several languages.

## Licence

[MIT](LICENSE). The EU corporate-body table in `fazan/registry/bodies.jsonl` comes from the Publications Office of the EU ([CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)). Downloaded laws and records keep the terms of their official publishers.
