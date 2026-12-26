# Product

## Platform

web

## Users

Anyone who needs to know what official law said on dated facts and check that every quotation matches its source, using an AI agent or a terminal.

## Product Purpose

Fazan finds official law, shows what it said on the dates of a case, and checks that an answer quotes it correctly. It exists because most sites show only today's text, and because a wrong quotation should be caught before somebody relies on it.

It works when a person can put the right version of the rule, with its link, beside every quotation in their answer.

## Positioning

It compares the wording of an article on the dates of the case, from the official source, and blocks an answer whose quotations do not match word for word.

## Operating Context

- A command-line tool, `fazan`, used by hand or through an AI agent that reads the skills in this repository.
- A case is a folder in `studies/` with dated facts, saved sources and an `answer.md`.
- Usual order: `new`, `search`, `compare`, `deadline` (if needed), write the answer, `check`, `review` + fresh-session audit + `check --require-review` (for high-stakes cases). Later `recheck`, before sending anything.
- People meet Fazan on GitHub: the README, the icon beside the repository name and the social image. No website, documentation site or app is planned for now.

## Capabilities and Constraints

- Covers Spain, Catalonia, the EU, the UK (acts, regulations and tribunal decisions, not court rulings), the European Court of Human Rights and the UN human rights committees, and the law or courts of the other countries named in the README. For the rest it only shows where the official law is.
- Compares words and dates, and computes deadlines under a chosen regime (`fazan deadline`). It cannot judge an argument, say who is right, or pick the legal regime or local holidays for you.
- Needs Python 3.12 or newer, uv and `pdftotext`. On Windows it runs in WSL.
- Cases stay on the user's computer and git ignores them. Official sites see law numbers, dates and search words. An AI agent's company sees what the user types and what the agent reads.
- Fixed words in the output include `SAME WORDING`, `DOUBT`, `DEPENDS ON THE DATE`, `NOT KNOWN`, `OPEN POINT`, `QUOTATIONS MATCH` and `BLOCKED`. The guide explains each.

## Brand Commitments

- The name is Fazan, "pheasant" in several languages. There is no tagline: only the name and the bird.
- No hunting words or images: the bird is not prey. One exception: the Russian rainbow saying in the README, which tells where the name comes from.
- Never say "verified". Say that quotations and dates were checked by program. Fazan gives legal information, not legal advice.
- The pheasant is the mark. It is in `assets/`, drawn by `design/build.sh`:
  - A bird's head in an outlined photo, the shape of a passport photo, on a legal pad. The beak leaves the photo, crosses the red margin line and points at the text.
  - The red face is a quotation mark. Head and neck only, never the whole body, and nothing in the beak.
  - The text is six even lines: each space is as thick as a line.
  - Dark green icon, with the red line from edge to edge. At 16 px: only the head and the red line.
  - The logo stands beside the name. No line under the name.
  - Red is `#D92B2B` on light and `#E8423E` on dark.

## Evidence on Hand

- Example cases already published: the Madrid flat of February 2019 in `README.md`, and the headphones case in `README.md` and `docs/guide.md`.
- Measurements, weak results included: `docs/research/measurements.md`. Test questions: `evals/`.
- Brand files in use now: `assets/`. Sources, proposals and rejected ideas: `design/`.
- There are no testimonials, user numbers, press or customers. Do not invent any.

## Product Principles

1. Show the law that applied on the case dates, never silently substitute today's text.
2. Say plainly what a program checked and what it did not.
3. When something cannot be read or decided, say so. Never let it pass as "the same".
4. A false pass is worse than a false block.
5. Every quotation leads back to its official source.
