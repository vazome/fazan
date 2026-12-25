# Fazan for Claude

You ask about a real case, such as a home in Madrid rented in February 2019. Claude finds the official law, reads what it said on your dates, and writes an answer with a link beside each quotation. Then `fazan check` compares every quotation with the saved text and blocks the answer when one does not match.

## Skills

- `fazan-legal-research`: takes a case from the question to a checked answer, counts deadlines, and audits a draft or letter you already have.
- `fazan-legal-sources`: picks the official source and the command for a law, a judgment, a trademark or a statistic.
- `fazan-web-archives`: finds what a web page said on a past date.

## Before you start

The plugin holds instructions only. Use it where Claude can run commands on your computer, such as Claude Code. The work is done by the free `fazan` command, which you install yourself: see [its install instructions](https://github.com/vazome/fazan#install). Leave out `fazan setup`: it adds the same three skills, and the plugin already has them.

## What it runs, sends and saves

- Claude runs `fazan` commands on your computer. They download from official law, court, statistics and trademark sites, and from web archives. [The full list of sites](https://github.com/vazome/fazan/blob/main/docs/source-terms.md).
- Those sites receive your search words and the address of the document. Fazan has no server of its own and collects nothing.
- The documents and the answer are saved in the folder you work in.
- Trademark registers, and saving a page to the Internet Archive, need a free key from the site itself. `fazan` sends a key only to the site that issued it. The skills tell Claude never to ask for a key in chat.

It gives legal information, not legal advice. The program compares words and dates. It does not judge the argument.

[Source code, guide and test results](https://github.com/vazome/fazan) · [Privacy](https://github.com/vazome/fazan/blob/main/docs/privacy.md) · MIT licence
