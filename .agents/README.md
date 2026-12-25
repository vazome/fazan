# Fazan for Claude

You ask about a real case, such as a home in Madrid rented in February 2019. Claude finds the official law, reads what it said on your dates, and writes an answer with a link beside each quotation. Then `fazan check` compares every quotation with the saved text and blocks the answer when one does not match.

## Skills

- `fazan-legal-research`: takes a case from the question to a checked answer, counts deadlines, and audits a draft or letter you already have.
- `fazan-legal-sources`: picks the official source and the command for a law, a judgment, a trademark or a statistic.
- `fazan-web-archives`: finds what a web page said on a past date.

## Ask it, for example

- "I rented a home in Madrid from a private owner and signed on 10 February 2019. How many years can I stay at least?"
- "Audit this draft letter against the law in force on 14 March 2024."
- "Find the UK Consumer Rights Act 2015 and save section 20."
- "Find what `example.com/returns` said on 10 October 2023."

## Before you start

The plugin holds instructions only. Use it where Claude can run commands on your computer, such as Claude Code. The work is done by the free `fazan` command, which you install yourself before you start: [its page](https://github.com/vazome/fazan#install) says how. The plugin does not install it, and the skills tell Claude not to. You can skip the step there that adds the skills, because the plugin already has them.

## What it runs, sends and saves

- Claude runs `fazan` commands on your computer. They download from official law, court, statistics and trademark sites, and from web archives. [The full list of sites](https://github.com/vazome/fazan/blob/main/docs/source-terms.md).
- Those sites receive your search words and the address of the document. Fazan has no server of its own and collects nothing.
- For a page that `fazan` cannot open, Claude may use its own web search, or a browser on your computer. The skills tell it never to use another outside service unless you name it.
- The documents and the answer are saved in the folder you work in.
- Trademark registers, and saving a page to the Internet Archive, need a free key from the site itself. `fazan` sends a key only to the site that issued it. A page saved there becomes public, so Claude does it only when you ask. The skills tell Claude never to ask for a key in chat.

Answers are written with AI. Have a lawyer or another qualified person review an answer before you rely on it, sign it or file it. Fazan gives legal information, not legal advice: the program compares words and dates, and does not judge the argument.

[Source code, guide and test results](https://github.com/vazome/fazan) · [Privacy](https://github.com/vazome/fazan/blob/main/docs/privacy.md) · MIT licence
