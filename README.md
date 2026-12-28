<picture><source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/vazome/fazan/main/assets/questions-dark.svg"><img src="https://raw.githubusercontent.com/vazome/fazan/main/assets/questions.svg" alt="Fazan. Which law applies currently? When is the last day to appeal? Has the law changed since?" width="840"></picture>

[![PyPI version](https://img.shields.io/pypi/v/fazan?label=PyPI)](https://pypi.org/project/fazan/)
[![Tests](https://img.shields.io/github/actions/workflow/status/vazome/fazan/ci.yml?branch=main&label=tests)](https://github.com/vazome/fazan/actions/workflows/ci.yml)
[![Python 3.12 or newer](https://img.shields.io/badge/Python-3.12%2B-blue)](https://pypi.org/project/fazan/)
[![MIT licence](https://img.shields.io/github/license/vazome/fazan?label=licence)](https://github.com/vazome/fazan/blob/main/LICENSE)
[![3 agent skills](https://img.shields.io/badge/agent_skills-3-blue)](#skills)

**Law for AI agents. Stops made-up facts and wrong dates. Saves tokens.**

Fazan is a command-line law checker, with three [skills](#skills) that let your AI agent work a whole case with it. It finds official law, shows what it said on the dates of your case, and blocks an answer that misquotes it.

<a href="https://github.com/vazome/fazan/blob/main/assets/film.mp4"><picture><source media="(prefers-reduced-motion: reduce) and (prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/vazome/fazan/main/assets/film-dark.png"><source media="(prefers-reduced-motion: reduce)" srcset="https://raw.githubusercontent.com/vazome/fazan/main/assets/film.png"><source media="(prefers-color-scheme: dark)" type="image/heic" srcset="https://raw.githubusercontent.com/vazome/fazan/main/assets/film-apple-dark.avif"><source type="image/heic" srcset="https://raw.githubusercontent.com/vazome/fazan/main/assets/film-apple.avif"><source media="(prefers-color-scheme: dark)" type="image/avif" srcset="https://raw.githubusercontent.com/vazome/fazan/main/assets/film-dark.avif"><img src="https://raw.githubusercontent.com/vazome/fazan/main/assets/film.avif" alt="Questions of other people fly past: Evicted in Texas? Fired in Austria? Flight cancelled in the EU? Then you ask: I rented in Madrid in February 2019. I can stay 5 years, right? My landlord says 3. The agent answers that your landlord is wrong, you can stay 5 years, and quotes Spanish law: cinco años. fazan check says BLOCKED, wrong date. fazan compare turns article 9 back, page by page, from today, cinco años (5 years), to February 2019, tres años (3 years). The agent corrects itself: your landlord is right, you can stay 3 years. QUOTATIONS MATCH. This law, in tokens: 5,795 with Fazan, 51,648 for the full law. Law for AI agents. Stops made-up facts and wrong dates. Saves tokens. Beside it run the flags of the places whose law Fazan finds. At the end: uv tool install fazan, vazome/fazan on GitHub, and beside three small pages: research skills included." width="840"></picture></a>

Spain changed the minimum length of a lease three times in three months. A lease signed in February 2019 fell in the six weeks when it was three years again. An answer that quotes today’s five years is blocked until the agent corrects it. In [the full test](https://github.com/vazome/fazan/blob/main/docs/benchmarks.md), finding 12 official documents took Opus 5.6 3 min 26 s with Fazan and 7 min 25 s without.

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

**Coverage:** law compared by date for Spain, Catalonia, the EU, the UK, Australia (federal law only), Austria, Belgium, Canada (federal law only), Czechia, Estonia, Finland, Hong Kong, Japan, Latvia, Liechtenstein, Luxembourg, the Netherlands, Portugal, Slovakia, Switzerland and the United States (federal statutes and regulations, and the statutes of Texas, Florida, Pennsylvania, California, Missouri, Utah, Iowa, Indiana, Connecticut, Minnesota, Virginia, Maryland, Louisiana, South Carolina, Delaware, Kansas, South Dakota, West Virginia, Oklahoma, Maine, Montana, Vermont and the District of Columbia). For Norway, Sweden and Germany (federal law only) it has today's text only, and says how far back that text is proven. Decisions of UK tribunals, German federal courts, Austrian courts, French administrative courts, Dutch courts, the constitutional courts of Portugal, France, Italy and Czechia, the EFTA Court, the US Supreme Court and other US federal courts, the European Court of Human Rights and UN human rights committees, one at a time. US Federal Register documents and public laws as published, not as they stand today. Older US cases by citation, from a library's scan that is not official. For other jurisdictions, Fazan points to the official source and checks quotes against what you save, without checking which version applied on your dates. In 5 more countries, among them France and Italy, it can also look up a law by its title or number, in an open dataset with gaps.
**Coverage:** law compared by date for Spain, Catalonia, the EU, the UK, Australia (federal law only), Austria, Belgium, Canada (federal law only), Czechia, Estonia, Finland, Hong Kong, Japan, Latvia, Luxembourg, the Netherlands, Portugal, Slovakia, Switzerland, Taiwan and the United States (federal statutes and regulations, and the statutes of Texas, Florida, Pennsylvania, California, Missouri, Utah, Iowa, Indiana, Connecticut, Minnesota, Virginia, Maryland, Louisiana, South Carolina, Delaware, Kansas, South Dakota, West Virginia, Oklahoma, Maine, Montana, Vermont and the District of Columbia). For Norway, Sweden and Germany (federal law only) it has today's text only, and says how far back that text is proven. Decisions of UK tribunals, German federal courts, Austrian courts, French administrative courts, Dutch courts, the constitutional courts of Portugal, France, Italy and Czechia, the EFTA Court, the US Supreme Court and other US federal courts, the European Court of Human Rights and UN human rights committees, one at a time. US Federal Register documents and public laws as published, not as they stand today. Older US cases by citation, from a library's scan that is not official. For other jurisdictions, Fazan points to the official source and checks quotes against what you save, without checking which version applied on your dates. In 5 more countries, among them France and Italy, it can also look up a law by its title or number, in an open dataset with gaps.
**Coverage:** law compared by date for Spain, Catalonia, the EU, the UK, Australia (federal law only), Austria, Belgium, Canada (federal law only), Czechia, Estonia, Finland, Georgia, Hong Kong, Japan, Latvia, Luxembourg, the Netherlands, Portugal, Slovakia, Switzerland, Taiwan and the United States (federal statutes and regulations, and the statutes of Texas, Florida, Pennsylvania, California, Missouri, Utah, Iowa, Indiana, Connecticut, Minnesota, Virginia, Maryland, Louisiana, South Carolina, Delaware, Kansas, South Dakota, West Virginia, Oklahoma, Maine, Montana, Vermont and the District of Columbia). For Norway, Sweden and Germany (federal law only) it has today's text only, and says how far back that text is proven. Decisions of UK tribunals, German federal courts, Austrian courts, French administrative courts, Dutch courts, the constitutional courts of Portugal, France, Italy and Czechia, the EFTA Court, the US Supreme Court and other US federal courts, the European Court of Human Rights and UN human rights committees, one at a time. US Federal Register documents and public laws as published, not as they stand today. Older US cases by citation, from a library's scan that is not official. For other jurisdictions, Fazan points to the official source and checks quotes against what you save, without checking which version applied on your dates. In 5 more countries, among them France and Italy, it can also look up a law by its title or number, in an open dataset with gaps.

It also searches trademark registers, records of US cities and states, open data portals, reports on countries of origin, official statistics and old copies of web pages.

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

Requires [uv](https://docs.astral.sh/uv/). On Windows, run it in WSL. `pdftotext` is optional (`sudo apt install poppler-utils` or `brew install poppler`). Without it Fazan still reads PDFs, but it asks you to compare more pages with the PDF, and it cannot compare the laws of Indiana, Iowa and Maryland, or some acts of Connecticut.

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

**[Full benchmark report](https://github.com/vazome/fazan/blob/main/docs/benchmarks.md)**

On 26 December 2026, seven models got questions with known answers, once with and once without Fazan. Both sides could search the web. A program checked that the facts, the document and a word-for-word quote were all right.

**Finding 12 official documents by description:** Opus 5.6, Sonnet 5.6 and Gemini 4 Neon found all 12 with and without Fazan. With it they needed 24 to 49% of the time and about 30% less money. GPT-6.2 Sol got 11 both times, and GPT-6.3 Astra went from 11 to 12; with Fazan they needed 90% and 72% of the time, and 35% and 12% less money. Haiku 5.5 went from 3 right answers to 10, for $0.16 instead of $0.43. GPT-6 Luna, the cheapest model, went from 9 to 11, but took 43% longer.

**31 questions on the law on a given date, mostly well-known laws:** Opus 5.6, GPT-6.2 Sol and GPT-6.3 Astra got 31 with and without Fazan, and Gemini 4 Neon got 30. For these four Fazan only added cost, 27 to 88%. Sonnet fell from 31 to 29, and Luna from 22 to 20 at twice the cost. Haiku rose from 21 to 26 at 38% of the cost, all of it from exact quotes.

## Limits

- **It does not judge your argument.** Fazan checks wording and dates; a true quote can still sit beside a bad conclusion. In a test of five answers written with Fazan, all five got the main conclusion right, and four still had an error elsewhere. In a follow-up test of two answers with longer quotes, 135 of 148 deciding sentences matched their quotation, yet one still mistook a question put to a court for its ruling ([full measurements](https://github.com/vazome/fazan/blob/main/docs/research/measurements.md)).
- **Overkill for quick lookups.** On 30 straightforward test questions, plain web search got 28 right. On Spain’s 14-day return question, plain Sonnet answered in 7–8 seconds ($0.04) while Sonnet with Fazan took 31–37 seconds ($0.14–$0.15) to save and check the statute ([benchmarks](https://github.com/vazome/fazan/blob/main/docs/benchmarks.md)).
- **You still pick the legal regime and local holidays.** `fazan deadline` counts days and months under the regime you give it (EU, Spanish civil, Spanish administrative, Spanish courts, ECtHR), while choosing the right regime and supplying local public holidays stays with you.

Fazan gives legal information, not legal advice. Quotations and dates are checked by program. If the stakes are high, consult a lawyer.

## Privacy

Fazan has no server and no tracking. Cases stay on your computer, and `fazan new` adds a `.gitignore` so a case folder is not committed by mistake. Official legal sites see only law IDs, dates, search words and document addresses. Looking up a law of another country (`fazan sources find COUNTRY --law WORDS`) sends those words to GitHub. `fazan archive` and `fazan sources get` send the full URL you pass, so never give them a private link.

If you use an AI agent, its provider receives everything you type and every file the agent reads, under that company’s rules. Turn off model training and leave out real names and file numbers, or run Fazan directly from your terminal. More in [privacy](https://github.com/vazome/fazan/blob/main/docs/privacy.md).

## Why Fazan

Statutes change quietly, and most sites only show today's version. Fazan pulls the wording that applied on the dates of your case and catches misquotes before anyone relies on them.

*Fazan* (фазан) is the word for pheasant in Russian and several other languages. Russian speakers learn the order of the rainbow's colours with the memory aid «Каждый охотник желает знать, где сидит фазан» ("Every hunter wants to know where the pheasant sits"). Each word starts with the first letter of a colour, and фазан stands for violet, the last one. The tool shares that wish to know exactly where something is.

## Licence

[MIT](https://github.com/vazome/fazan/blob/main/LICENSE). The EU corporate-body table in `fazan/registry/bodies.jsonl` comes from the Publications Office of the EU ([CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)). Downloaded laws and records keep the terms of their official publishers: see [source terms](https://github.com/vazome/fazan/blob/main/docs/source-terms.md) before you publish them or use them commercially.
