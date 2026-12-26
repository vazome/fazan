<picture><source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/vazome/fazan/main/assets/questions-dark.svg"><img src="https://raw.githubusercontent.com/vazome/fazan/main/assets/questions.svg" alt="Fazan. Which law applied back then? When is the last day to appeal? Has the law changed since?" width="840"></picture>

[![PyPI version](https://img.shields.io/pypi/v/fazan?label=PyPI)](https://pypi.org/project/fazan/)
[![Tests](https://img.shields.io/github/actions/workflow/status/vazome/fazan/ci.yml?branch=main&label=tests)](https://github.com/vazome/fazan/actions/workflows/ci.yml)
[![Python 3.12 or newer](https://img.shields.io/badge/Python-3.12%2B-blue)](https://pypi.org/project/fazan/)
[![MIT licence](https://img.shields.io/github/license/vazome/fazan?label=licence)](https://github.com/vazome/fazan/blob/main/LICENSE)
[![3 agent skills](https://img.shields.io/badge/agent_skills-3-blue)](#skills)

**Fazan is a command-line law checker, with three [skills](#skills) that let your AI agent work a whole case with it.** It finds official law, shows what it said on the dates of your case, and blocks an answer that misquotes it.

```bash
uv tool install fazan
fazan setup
```

**What you get**

- **Fewer tokens.** Your agent reads one article instead of the whole act. For Spain's 14-day return rule, that is 425 tokens instead of 112,000 ([how we measured](https://github.com/vazome/fazan/blob/main/docs/research/measurements.md#tokens)).
- **Checks without AI calls.** Your computer compares versions, counts deadlines and checks quotes. You can rerun a check as often as you like at no API cost.
- **The law on your dates.** A Madrid lease from February 2019 gets three years. Look it up today and you read five.
- **Misquotes get blocked.** Change one word of the law and `fazan check` shows you where.
- **Links to the source.** Every checked quote leads to the official text, with a copy saved on your computer.
- **No subscription.** The law comes free from official sites. Only trademark registers and saving web pages to the Internet Archive need a key, and those are free too.

**Coverage:** Spain, Catalonia, the EU, the UK (acts and statutory instruments; no court judgments), the European Court of Human Rights, and UN human rights committees. For other jurisdictions, Fazan points to the official source and checks quotes against what you save, without checking which version applied on your dates. In 13 more countries, among them France, Germany, Italy and the Netherlands, it can also look up a law by its title or number, in an open dataset with gaps.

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
uv tool install fazan
fazan setup     # install the three agent skills (recommended way to use Fazan)
fazan doctor    # check dependencies, network access, and optional keys
```

`fazan setup` links the skills into `~/.agents/skills` (and `~/.claude/skills`), and `fazan setup --remove` takes them out. `uv tool upgrade fazan` updates the tool.

## Skills

A skill is a set of instructions that teaches an AI agent how to carry out a task. Here the skills guide the agent, while the `fazan` command does the downloading and checking.

Run `fazan setup` to install all three, then restart your agent session so it loads them.

- **[`fazan-legal-research`](https://github.com/vazome/fazan/blob/main/.agents/skills/fazan-legal-research/SKILL.md)**: start here. It runs a case from the question to a checked answer: collects the dates, finds the law in force on each, counts deadlines, writes the answer with a source link beside each quotation, and has `fazan check` compare the quotations and dates. It also audits a draft or letter you already have, and calls on the other two skills when needed. Example: *"Audit this draft letter against the law in force on 14 March 2024."*
- **[`fazan-legal-sources`](https://github.com/vazome/fazan/blob/main/.agents/skills/fazan-legal-sources/SKILL.md)**: knows which official source and command to use, and the traps of each: Spanish, EU and UK law, Strasbourg and UN decisions, trademark registers, country reports and official statistics. Example: *"Find the UK Consumer Rights Act 2015 and save section 20."*
- **[`fazan-web-archives`](https://github.com/vazome/fazan/blob/main/.agents/skills/fazan-web-archives/SKILL.md)**: finds what a web page or document said on a past date, and recovers deleted pages (Wayback Machine, Arquivo.pt). With a free Internet Archive key it also archives a public page. Example: *"Find what `example.com/returns` said on 10 October 2023."*

### Start a case

Open any folder in Claude Code, Codex, or another coding agent. The first time, have the agent run `fazan doctor` in its own environment: some sandboxes (Codex too) block network access by default, and `doctor` prints the config lines to allow it.

Then describe the situation with every date you know. The agent picks the right skill, or you can call one by name (`/fazan-legal-research` in Claude Code, `$fazan-legal-research` in Codex):

> New case in studies/headphones. I bought headphones online in Spain on 20 August 2026 and they arrived on 24 August. Until when could I return them without giving a reason? Check the answer with fazan.

You get an answer with a source link beside every quote. Two follow-ups:

- **"Have a second reader check this."** Prints a review brief tied to the answer (`fazan review`), runs a fresh session to audit it line by line into `review.md`, and checks it with `fazan check --require-review`. Worth doing when money, housing, or a deadline is at stake.
- **"Recheck this case."** Re-downloads every online source, recomputes saved deadlines, and flags anything that changed before you send or file.

## Without an agent

```bash
fazan new studies/headphones purchase=2026-08-20 delivery=2026-08-24
cd studies/headphones
fazan search Defensa de los Consumidores
fazan compare BOE-A-2007-20555 102
```

Write your answer in `answer.md`, put the `Cite:` link from `compare` right after each quote, and run `fazan check`. The [guide](https://github.com/vazome/fazan/blob/main/docs/guide.md) walks through this case step by step and explains every status label.

## Benchmarks

**[Full 68-run benchmark report (all four figures, raw batch tables, per-question failures, skill-trigger results, and reproduction commands)](https://github.com/vazome/fazan/blob/main/docs/benchmarks.md).**

Below is a two-figure excerpt from the 68 fresh sessions run on 25–26 December 2026 across Claude Sonnet (`claude-sonnet-5-6`) and Claude Haiku (`claude-haiku-5-5`) at $11.00 total list-price API cost, scored automatically against official texts.

**Finding official documents (12 questions, no IDs given):** Haiku with Fazan matched plain Sonnet at 11 of 12 document IDs for $0.06 instead of $1.45 (24× lower cost). Sonnet with Fazan reached 12 of 12 in 146 seconds ($0.73) against plain Sonnet’s 417 seconds ($1.45) and 5.6× more output tokens. Only the Fazan arms found the Council of Europe filing `DH-DD(2025)313E`.

<picture><source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/vazome/fazan/main/assets/bench-frontier-dark.svg"><img src="https://raw.githubusercontent.com/vazome/fazan/main/assets/bench-frontier.svg" alt="Haiku went from 9 correct IDs at $0.45 to 11 at $0.06. Sonnet went from 11 at $1.45 to 12 at $0.73." width="840"></picture>

**Applying the law on a given date (31 questions):** Plain Sonnet passed 28 of 31 at $1.71 while Sonnet with Fazan passed 27 of 31 at $2.21—showing where a frontier model with web search already suffices on well-known statutes. Haiku gained two passes with Fazan (25/31 vs 23/31, 31/31 rule acts) at $0.23 vs $0.64.

<picture><source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/vazome/fazan/main/assets/bench-dated-barcode-dark.svg"><img src="https://raw.githubusercontent.com/vazome/fazan/main/assets/bench-dated-barcode.svg" alt="One mark per dated-law question across all four arms. Q19 and Q29 scoring issues remain in the totals." width="840"></picture>

All six end-to-end research runs with Fazan passed `fazan check` (`problems: []`); the French Consumer Code prompt missed the sources skill in 0/2 runs.

## Limits

- **It does not judge your argument.** Fazan checks wording and dates; a true quote can still sit beside a bad conclusion. In a test of five answers written with Fazan, all five got the main conclusion right, and four still had an error elsewhere. In a follow-up test of two answers with longer quotes, 135 of 148 deciding sentences matched their quotation, yet one still mistook a question put to a court for its ruling ([full measurements](https://github.com/vazome/fazan/blob/main/docs/research/measurements.md)).
- **Overkill for quick lookups.** On 30 straightforward test questions, plain web search got 28 right. On Spain’s 14-day return question, plain Sonnet answered in 7–8 seconds ($0.04) while Sonnet with Fazan took 31–37 seconds ($0.14–$0.15) to save and check the statute ([benchmarks](https://github.com/vazome/fazan/blob/main/docs/benchmarks.md)).
- **You still pick the legal regime and local holidays.** `fazan deadline` counts days and months under the regime you give it (EU, Spanish civil, Spanish administrative, Spanish courts, ECtHR), while choosing the right regime and supplying local public holidays stays with you.

Fazan gives legal information, not legal advice. Quotations and dates are checked by program. If the stakes are high, consult a lawyer.

## Privacy

Cases stay on your machine, and `fazan new` adds a `.gitignore` so a case folder is not committed by mistake. Official legal sites see only law IDs, dates, and search words. Looking up a law of another country (`fazan sources find COUNTRY --law WORDS`) sends those words to GitHub. `fazan archive` and `fazan sources get` send the full URL you pass, so never give them a private link.

Using an AI agent is different: its provider receives everything you type and every file the agent reads. Disable model training and leave out real names and file numbers, or run Fazan directly from your terminal.

## Why Fazan

Statutes change quietly, and most sites only show today's version. Fazan pulls the wording that applied on the dates of your case and catches misquotes before anyone relies on them.

*Fazan* (фазан) is the word for pheasant in Russian and several other languages. Russian speakers learn the order of the rainbow's colours with the memory aid «Каждый охотник желает знать, где сидит фазан» ("Every hunter wants to know where the pheasant sits"). Each word starts with the first letter of a colour, and фазан stands for violet, the last one. The tool shares that wish to know exactly where something is.

## Privacy

Fazan has no server and no tracking. It saves your case on your computer and sends only searches and document addresses to the sites it reads. What you tell your AI agent is covered by that company's rules: see [privacy](https://github.com/vazome/fazan/blob/main/docs/privacy.md).

## Licence

[MIT](https://github.com/vazome/fazan/blob/main/LICENSE). The EU corporate-body table in `fazan/registry/bodies.jsonl` comes from the Publications Office of the EU ([CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)). Downloaded laws and records keep the terms of their official publishers: see [source terms](https://github.com/vazome/fazan/blob/main/docs/source-terms.md) before you publish them or use them commercially.
