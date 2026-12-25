<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/logo-dark.svg">
  <img src="assets/logo.svg" alt="Fazan" width="420">
</picture>

If you rented a flat in Madrid from a private landlord on 10 January 2019, the law let you stay five years. Two weeks later it was three. In March it went back to five.

Look it up now and you get today's text. Fazan gets the one that was in force on your day, from the official gazette, and saves a copy with the link.

It also catches wrong quotes. Here someone (or their AI) wrote fifteen days where the law says fourteen:

```console
$ fazan check
BLOCKED: 1 to correct in answer.md
...
1. paragraph 1: not found word for word: 'durante un periodo de quince días naturales sin indicar el motivo'
```

It covers Spain, Catalonia, the EU, the UK (acts and regulations, not court rulings), the European Court of Human Rights and the UN human rights committees. For other countries it only shows where the official law is, and does not check which version applied on your dates.

It can also look up a name in the trademark registers of the EU and Spain, and save one US record by its number. You first need a free key from each office, and the EU one asks for a copy of your ID. This part has not been tried with real keys yet. If it finds nothing, the name may still be taken: similar names and other registers are not checked.

## Install

You need [uv](https://docs.astral.sh/uv/) and `pdftotext` (`sudo apt install poppler-utils`, or `brew install poppler`). On Windows, use WSL.

```bash
git clone https://github.com/vazome/fazan
cd fazan
uv tool install .
```

## Ask your AI agent

Open the folder in Claude Code, Codex or another agent and tell it what happened. Give every date you know:

> New case in studies/headphones. I bought headphones online in Spain on 20 August 2026 and they arrived on 24 August. Until when could I send them back without a reason? Check the answer with fazan.

You get an answer with a link next to each quote. Two more things to say:

- "Have a second reader check this." A new session looks up the law again and goes through the answer line by line. Do this when a home, money or a deadline is at stake.
- "Recheck this case." It downloads everything again and tells you what changed. Do this before you send anything.

## Or do it yourself

```bash
fazan new studies/headphones purchase=2026-08-20 delivery=2026-08-24
cd studies/headphones
fazan search Defensa de los Consumidores
fazan compare BOE-A-2007-20555 102
```

Write your answer in `answer.md`, paste the link `compare` gave you after each quote, and run `fazan check`. The [guide](docs/guide.md) does this case step by step and explains what each message means.

## When not to use it

- **You want to know if you're right.** Fazan compares words and dates. It can't tell a good argument from a bad one. In my last test, five AI answers all got the main point right, and four still had a mistake somewhere else.
- **You have one quick question.** Just search the web. An AI with plain web search got 28 of 30 of my test questions right.
- **You need a deadline counted.** It shows you the rule. You count the days, and you check the local holidays.

If losing would really hurt, see a lawyer.

## Who sees your case

Your cases stay in `studies/` on your computer, and git ignores that folder. Official sites see law numbers, dates and search words, and trademark offices see the names you look up. `fazan archive` and `fazan sources get` send the whole address you type, so never give them a private link.

An AI agent is another story. Its company gets everything you type and every file the agent reads. Turn off training, and leave out names and file numbers. If that's still too much, do it by hand.

## Why I made it

Laws change all the time, and most sites show you only today's text. I wanted the text that counted on a given day, and a way to catch a wrong quote before somebody relies on it.

## The name

*Fazan* means pheasant in several languages. That is the bird in the icon.
