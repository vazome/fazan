<picture><source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/vazome/fazan/main/assets/questions-dark.svg"><img src="https://raw.githubusercontent.com/vazome/fazan/main/assets/questions.svg" alt="Fazan. Which law applies currently? When is the last day to appeal? Has the law changed since?" width="840"></picture>

[![PyPI version](https://img.shields.io/pypi/v/fazan?label=PyPI)](https://pypi.org/project/fazan/)
[![Tests](https://img.shields.io/github/actions/workflow/status/vazome/fazan/ci.yml?branch=main&label=tests)](https://github.com/vazome/fazan/actions/workflows/ci.yml)
[![Python 3.12 or newer](https://img.shields.io/badge/Python-3.12%2B-blue)](https://pypi.org/project/fazan/)
[![MIT licence](https://img.shields.io/github/license/vazome/fazan?label=licence)](https://github.com/vazome/fazan/blob/main/LICENSE)
[![4 agent skills](https://img.shields.io/badge/agent_skills-4-blue)](#skills)

**Law for AI agents. Stops made-up facts and wrong dates. Saves tokens.**

Fazan is a command-line law checker, with four [skills](#skills) that let your AI agent work a whole case with it. It finds official law, shows what it said on the dates of your case, and blocks an answer that misquotes it.

<a href="https://github.com/vazome/fazan/blob/main/assets/film.mp4"><picture><source media="(prefers-reduced-motion: reduce) and (prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/vazome/fazan/main/assets/film-dark.png"><source media="(prefers-reduced-motion: reduce)" srcset="https://raw.githubusercontent.com/vazome/fazan/main/assets/film.png"><source media="(prefers-color-scheme: dark)" type="image/heic" srcset="https://raw.githubusercontent.com/vazome/fazan/main/assets/film-apple-dark.avif"><source type="image/heic" srcset="https://raw.githubusercontent.com/vazome/fazan/main/assets/film-apple.avif"><source media="(prefers-color-scheme: dark)" type="image/avif" srcset="https://raw.githubusercontent.com/vazome/fazan/main/assets/film-dark.avif"><img src="https://raw.githubusercontent.com/vazome/fazan/main/assets/film.avif" alt="Questions of other people fly past: Evicted in Texas? Fired in Austria? Flight cancelled in the EU? Then you ask: I rented in Madrid in February 2019. I can stay 5 years, right? My landlord says 3. The agent answers that your landlord is wrong, you can stay 5 years, and quotes Spanish law: cinco años. fazan check says BLOCKED, wrong date. fazan compare turns article 9 back, page by page, from today, cinco años (5 years), to February 2019, tres años (3 years). The agent corrects itself: your landlord is right, you can stay 3 years. QUOTATIONS MATCH. This law, in tokens: 5,795 with Fazan, 51,648 for the full law. Law for AI agents. Stops made-up facts and wrong dates. Saves tokens. Beside it run the flags of the places whose law Fazan finds. At the end: uv tool install fazan, vazome/fazan on GitHub, and beside three small pages: research skills included." width="840"></picture></a>

Spain changed the minimum length of a lease three times in three months. A lease signed in February 2019 fell in the six weeks when it was three years again. An answer that quotes today’s five years is blocked until the agent corrects it.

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
- **No subscription.** The law comes free from official sites. A few sources need a free API key: trademark registers, the laws and ordinary courts of France, the laws of Chile and New York, US federal court search, US Census, BEA and FRED figures, and saving web pages to the Internet Archive.

**Coverage**

- **Law compared by date:** Spain (including Catalan acts consolidated in BOE), the EU, the UK, Armenia, Australia, Austria, Belgium, Canada, Chile, Costa Rica, Czechia, Denmark, Estonia, Finland, France, Georgia, Gibraltar, Hong Kong, Japan, Latvia, Liechtenstein, Luxembourg, Malta, Monaco, the Netherlands, Poland, Portugal, Slovakia, South Korea, Switzerland, Taiwan and the United States.
- **Laws of regions, by date:** the nine Austrian states, 20 Swiss cantons, Nordrhein-Westfalen and Sachsen, six Australian states and territories (Queensland, Victoria, Tasmania, South Australia, Western Australia, Northern Territory) and three Canadian provinces (Ontario, British Columbia, Manitoba).
- **US states:** the statutes of Texas, Florida, Pennsylvania, California, Missouri, Utah, Iowa, Indiana, Connecticut, Minnesota, Virginia, Maryland, Louisiana, South Carolina, Delaware, Kansas, South Dakota, West Virginia, Oklahoma, Maine, Montana, Vermont, New York and the District of Columbia. About half of them by date, the others in today's text. For state agency rules, only Iowa is covered.
- **Today's text only**, with how far back it is proven: Germany and Mexico (federal law), Bayern, the canton of Genève, Ireland (about 600 revised acts; for many sections also older words, from earlier revisions), Norway, Sweden and Turkey.
- **Decisions, one at a time:** the European Court of Human Rights, the International Court of Justice (decision lists and saved PDFs), the EU, EFTA and UN human rights committees; the US Supreme Court, other US federal courts, US immigration appeals and courts of five US states; UK tribunals; courts of Austria, Belgium, Czechia, Estonia, France, Germany, Hong Kong, Ireland, Italy, Japan, the Netherlands, Portugal, Spain and Sweden; domain name disputes at WIPO. In many of these places only some courts are covered.
- **From an EU directive to national law:** the acts that each member state reported for it.
- **From an EU judgment to later ones:** the judgments, orders and opinions that cite it.
- **Also:** US Federal Register documents and public laws as published, and older US cases from a library's scan that is not official.

How far back each place goes, and what is missing there, is in the [coverage list](https://github.com/vazome/fazan/blob/main/docs/research/coverage.md). For other jurisdictions, Fazan points to the official source and checks quotes against what you save, without checking which version applied on your dates. In 3 more countries, Andorra, Italy and Uruguay, it can also look up a law by its title or number, in an open dataset with gaps.

It also searches trademark registers, companies with an LEI, EU public tenders, records of US cities and states, open data portals, reports on countries of origin, official statistics and old copies of web pages.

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

## A letter somebody wrote

Give Fazan a letter, a brief or the answer of a model. It looks up every citation, in seconds and without an AI call:

```console
$ fazan audit letter.md signed=2019-02-10
4 citations of law and judgments found: 2 wrong, 2 for you to compare, 0 not checked, 0 exact.
...
* point 1, line 1: artículo 9.1 LAU
  DEPENDS ON THE DATE: "si esta fuera inferior a cinco años" is the law on today 2027-01-02, and not on signed 2019-02-10
  On signed 2019-02-10: "Si ésta fuera inferior a tres años,"
* point 4, line 7: STC 999/2019
  NO SUCH DECISION FOUND: the Constitutional Court has no decision STC 999/2019
```

It lists what it could not check, and most Spanish judgments are among that. What the writer says in their own words stands beside the text of the law, for you or your agent to compare.

## A list of laws you rely on

`fazan watch` tells which of them changed, were repealed, or will change by an act that is already published:

```console
$ fazan watch register.txt --since 2026-01-01
BOE-A-1992-28740 34  REPEALED already on 2026-01-01, since 2021-07-01 by BOE-A-2021-6872
32016R0679 30(5)     WILL CHANGE 2027-01-18 by 32026R2835: -"250 persons" +"1 000 persons" ; ...
32019L0771 7         CHANGED 2026-07-31 by 32024L1799: +", repairability"
```

Both are in the [guide](https://github.com/vazome/fazan/blob/main/docs/guide.md#check-the-citations-of-a-letter), also for apps without a terminal.

## Install

Requires [uv](https://docs.astral.sh/uv/). Fazan runs on Windows, macOS and Linux. `pdftotext` is optional (`sudo apt install poppler-utils` or `brew install poppler`). Without it Fazan still reads PDFs, but it asks you to check more pages against the original PDF, and it cannot compare the laws of Indiana, Iowa and Maryland, or some acts of Connecticut.

No terminal? The [desktop extension](https://github.com/vazome/fazan/blob/main/extension/README.md) brings the same checks to Claude Desktop.

```bash
uv tool install fazan
fazan setup     # install the four agent skills (recommended way to use Fazan)
fazan doctor    # check dependencies, network access, and optional keys
```

`fazan setup` links the skills into `~/.agents/skills` (and `~/.claude/skills`), and `fazan setup --remove` takes them out. `uv tool upgrade fazan` updates the tool.

## Skills

A skill is a set of instructions that teaches an AI agent how to carry out a task. Here the skills guide the agent, while the `fazan` command does the downloading and checking.

Run `fazan setup` to install all four, then restart your agent session so it loads them.

- **[`fazan`](https://github.com/vazome/fazan/blob/main/.agents/skills/fazan/SKILL.md)**: only when you type it. `/fazan letter.md` checks a letter, a list of laws or one question beside your conversation: a small, cheap model reads the official texts, and a strong one judges the result.
- **[`fazan-legal-research`](https://github.com/vazome/fazan/blob/main/.agents/skills/fazan-legal-research/SKILL.md)**: start here with a case. It runs a case from the question to a checked answer: collects the dates, finds the law in force on each, counts deadlines, writes the answer with a source link beside each quotation, and has `fazan check` compare the quotations and dates. It also audits a draft or letter you already have, and calls on the other two skills when needed. Example: *"Audit this draft letter against the law in force on 14 March 2024."*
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

For one question without a case folder, add the dates to the command: `fazan compare BOE-A-2007-20555 102 purchase=2026-08-20`.

Write your answer in `answer.md`, put the `Cite:` link from `compare` right after each quote, and run `fazan check`. The [guide](https://github.com/vazome/fazan/blob/main/docs/guide.md) walks through this case step by step and explains every status label.

## Benchmarks

On 29 December 2026, seven models got 43 questions with known answers, once without and once with Fazan. Both sides could search the web. A program checked that the facts, the document and a word-for-word quote were all right.

<a href="https://github.com/vazome/fazan/blob/main/docs/benchmarks.md"><picture><source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/vazome/fazan/main/assets/bench-answers-dark.svg"><img src="https://raw.githubusercontent.com/vazome/fazan/main/assets/bench-answers.svg" alt="43 questions, each asked once without and once with Fazan. Right answers and cost: Haiku 5.5 from 25 to 40, $1.19 to $0.44. Gemini 4 Neon from 38 to 43, $3.50 to $5.04. GPT-6.3 Astra from 42 to 43, $2.85 to $4.03. Opus 5.6 42 both times, $5.83 to $6.13. Sonnet 5.6 43 both times, $2.89 to $3.08. GPT-6.2 Sol 42 both times, $1.71 to $2.01. GPT-6 Luna from 35 to 34, $0.09 to $0.11: 4 right only with Fazan, 5 only without." width="720"></picture></a>

- **Haiku, a cheap model, gained most:** 15 more right answers for about a third of the cost.
- **Strong models were right almost every time without Fazan.** With it they cost more.
- **Luna stayed about the same:** 35 right without Fazan, 34 with it.

**`/fazan` costs about a tenth of Opus alone.** On 1 and 2 January 2027 Opus 5.6 got 48 harder questions, 14 letters with planted faults and two lists of laws. `/fazan` got the same: there Haiku does the work, and Opus only judges the result. Nobody who changed Fazan had read them.

<a href="https://github.com/vazome/fazan/blob/main/docs/benchmarks.md#a-small-model-reads-a-strong-one-judges"><picture><source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/vazome/fazan/main/assets/bench-judge-dark.svg"><img src="https://raw.githubusercontent.com/vazome/fazan/main/assets/bench-judge.svg" alt="Opus 5.6 alone beside the command /fazan, where Haiku 5.5 does the work and Opus judges it. Questions on little-known Spanish law, Opus alone: 24 of 24 right, $0.443 each. Questions on little-known Spanish law, /fazan: 23 of 24 right, $0.022 each. Hard questions: Spain, the EU, 13 other countries, Opus alone: 24 of 24 right, $0.441 each. Hard questions: Spain, the EU, 13 other countries, /fazan: 22 of 24 right, $0.064 each. Faults planted in letters, Opus alone: 81 of 82 right, $0.518 each. Faults planted in letters, /fazan: 82 of 82 right, $0.072 each." width="720"></picture></a>

- **Letters:** it found all 82 faults for $0.07 a letter. Opus alone found 81 for $0.52.
- **Questions:** it was right on 45 of 48, and Opus alone on all. On the hard ones it could show the deciding sentence 15 times, and Opus 23 times.
- **Time:** it is slower, on questions two to three times.

We made the questions and the answers ourselves, the harder ones with AI models, and the tests are small. The costs in the first figure leave out web search fees, which change the result for some models: see the [full report](https://github.com/vazome/fazan/blob/main/docs/benchmarks.md#cost-and-time).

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
