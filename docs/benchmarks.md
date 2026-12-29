# Fazan benchmark results

Opus 5.6 found the same 12 official documents with and without Fazan. With it, that took 3 min 26 s instead of 7 min 25 s. On questions about the law on a given date, Opus was already right every time, and Fazan only made it cost more.

On 26 December 2026 we gave 43 questions with known answers to seven models, each once with Fazan and once without. A question counts only when three things are right: the facts asked for, the official document, and a quotation that stands word for word in that document. A program did the scoring. Both sides could search the web.

## Finding official documents

**With Fazan, six of the seven models needed less time and less money.** For those six the time fell to between 24 and 90% of what it was, and least for Sol. Luna, the cheapest, got more right with Fazan, 11 instead of 9, but took 43% longer and cost 10% more. Opus, Sonnet and Neon got all 12 right either way. Sol got 11 both times, and Astra went from 11 to 12. Haiku went from 3 fully right answers to 10.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../assets/bench-finding-dark.svg">
  <img src="../assets/bench-finding.svg" width="840" alt="Fully right answers out of 12, without and with Fazan. Opus 5.6, Sonnet 5.6 and Gemini 4 Neon: 12 and 12. Haiku 5.5: 3 and 10. GPT-6.2 Sol: 11 and 11. GPT-6.3 Astra: 11 and 12. GPT-6 Luna: 9 and 11. Cost fell for all but Luna.">
</picture>

*Figure 1. One box is one question from [`evals/discovery_cases.md`](../evals/discovery_cases.md), which describes 12 documents without naming them.*

Without Fazan, Haiku left some or all of the facts blank for seven documents. Several official sites had refused its page reader. With Fazan it missed the data protection ruling on Murcia, and gave a wrong number for a correction to the AI Act.

Sol without Fazan gave the wrong document number for the report on Moyale. With Fazan it lost the ruling on the state of alarm: its quotation is word for word and names the right subsections, but it says "the contested provision" where the key wants the article named. Astra without Fazan wrote `TA-9-2024-0138-FNL-COR01` for the correction to the AI Act, as Haiku did with it. Parliament uses that name for the file, but the key has `TA-9-2024-0138-COR01`, so both count as misses. Luna gave UNHCR's number for the Moyale report on both sides, as Sol did without Fazan; the question asks for the one on ecoi.net. Without Fazan, two of its quotations were also not word for word.

<details>
<summary>All numbers: 12 questions in three sessions a side</summary>

| Model | All three | Facts | Document | Quote | Time | Steps | Output tokens | Read tokens | Cost |
|:---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Opus 5.6 | 12/12 | 12 | 12 | 12 | 445 s | 51 | 37,755 | 1,861,682 | $2.50 |
| Opus 5.6 + Fazan | 12/12 | 12 | 12 | 12 | 206 s | 42 | 16,398 | 1,580,685 | $1.73 |
| Sonnet 5.6 | 12/12 | 12 | 12 | 12 | 718 s | 65 | 51,157 | 2,816,711 | $1.48 |
| Sonnet 5.6 + Fazan | 12/12 | 12 | 12 | 12 | 171 s | 43 | 19,515 | 1,533,936 | $0.98 |
| Haiku 5.5 | 3/12 | 5 | 8 | 4 | 384 s | 60 | 95,980 | 3,802,622 | $0.43 |
| Haiku 5.5 + Fazan | 10/12 | 10 | 11 | 11 | 266 s | 74 | 40,087 | 3,432,489 | $0.16 |
| GPT-6.2 Sol | 11/12 | 12 | 11 | 11 | 322 s | 86 | 11,504 | 2,251,951 | $0.87 |
| GPT-6.2 Sol + Fazan | 11/12 | 12 | 12 | 11 | 291 s | 124 | 9,412 | 1,568,619 | $0.57 |
| GPT-6.3 Astra | 11/12 | 11 | 12 | 11 | 370 s | 122 | 9,059 | 1,409,630 | $1.82 |
| GPT-6.3 Astra + Fazan | 12/12 | 12 | 12 | 12 | 268 s | 104 | 7,045 | 1,162,828 | $1.60 |
| GPT-6 Luna | 9/12 | 12 | 11 | 10 | 246 s | 63 | 9,016 | 1,407,377 | $0.04 |
| GPT-6 Luna + Fazan | 11/12 | 12 | 11 | 12 | 351 s | 131 | 12,576 | 2,101,465 | $0.04 |
| Gemini 4 Neon | 12/12 | 12 | 12 | 12 | 743 s | 55 | 48,726 | 2,540,712 | $1.79 |
| Gemini 4 Neon + Fazan | 12/12 | 12 | 12 | 12 | 366 s | 35 | 27,694 | 1,483,551 | $1.27 |

</details>

## Applying the law on a given date

**The stronger models did not get better with Fazan.** Opus, Sol and Astra passed all 31 questions on both sides, and Neon passed 30. Sonnet went from 31 to 29. Most of these laws are well known, and web search was enough.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../assets/bench-dated-dark.svg">
  <img src="../assets/bench-dated.svg" width="840" alt="Questions out of 31 passed without and with Fazan. Opus 5.6: 31 and 31. Sonnet 5.6: 31 and 29. Haiku 5.5: 21 and 26. GPT-6.2 Sol: 31 and 31. GPT-6.3 Astra: 31 and 31. GPT-6 Luna: 22 and 20. Gemini 4 Neon: 30 and 30.">
</picture>

*Figure 2. Questions from [`evals/dated_law.md`](../evals/dated_law.md). Left of the red line: passed only without Fazan. Right of it: passed only with Fazan.*

**Luna went from 22 to 20.** With Fazan it got the facts right 28 times instead of 27, but only 21 of its quotations passed instead of 23. In six it had joined separate passages or paragraphs into one quotation without marking the cut. It also took more than twice as long and cost twice as much.

**Haiku went from 21 to 26, all of it from exact quotations.** It got the facts themselves right 28 times with Fazan and 30 times without.

Sonnet with Fazan said that a company could not be founded with one euro in October 2022. A special form had allowed it since 2013. Haiku, Luna and Neon made the same mistake on both sides. Haiku with Fazan also gave 48 months for a temporary contract that could last 6.

<details>
<summary>All numbers: 31 questions in eight sessions a side</summary>

| Model | All three | Facts | Document | Quote | Time | Steps | Output tokens | Read tokens | Cost |
|:---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Opus 5.6 | 31/31 | 31 | 31 | 31 | 599 s | 59 | 51,894 | 2,462,608 | $4.51 |
| Opus 5.6 + Fazan | 31/31 | 31 | 31 | 31 | 567 s | 112 | 45,300 | 3,717,000 | $5.75 |
| Sonnet 5.6 | 31/31 | 31 | 31 | 31 | 879 s | 81 | 60,501 | 3,545,425 | $2.25 |
| Sonnet 5.6 + Fazan | 29/31 | 30 | 30 | 29 | 499 s | 100 | 47,043 | 3,675,116 | $2.42 |
| Haiku 5.5 | 21/31 | 30 | 29 | 21 | 1,008 s | 132 | 267,938 | 7,418,091 | $0.90 |
| Haiku 5.5 + Fazan | 26/31 | 28 | 29 | 26 | 920 s | 214 | 144,741 | 12,459,766 | $0.34 |
| GPT-6.2 Sol | 31/31 | 31 | 31 | 31 | 673 s | 188 | 23,102 | 3,537,063 | $1.30 |
| GPT-6.2 Sol + Fazan | 31/31 | 31 | 31 | 31 | 854 s | 430 | 28,122 | 5,798,235 | $1.74 |
| GPT-6.3 Astra | 31/31 | 31 | 31 | 31 | 783 s | 263 | 16,280 | 2,015,549 | $3.05 |
| GPT-6.3 Astra + Fazan | 31/31 | 31 | 31 | 31 | 690 s | 301 | 15,881 | 3,154,181 | $4.21 |
| GPT-6 Luna | 22/31 | 27 | 29 | 23 | 539 s | 137 | 19,655 | 2,396,960 | $0.06 |
| GPT-6 Luna + Fazan | 20/31 | 28 | 29 | 21 | 1,259 s | 367 | 48,296 | 6,486,431 | $0.13 |
| Gemini 4 Neon | 30/31 | 30 | 30 | 30 | 721 s | 63 | 65,020 | 1,981,214 | $2.31 |
| Gemini 4 Neon + Fazan | 30/31 | 30 | 30 | 30 | 1,322 s | 113 | 114,004 | 5,448,638 | $4.33 |

</details>

## Time, output and cost

**On documents Fazan saved time and money for every model but Luna. On dated law it cost six of the seven more**, up to 2.07 times as much for Luna, because the agent fetches and compares texts that it could have found with one search.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../assets/bench-cost-dark.svg">
  <img src="../assets/bench-cost.svg" width="840" alt="With Fazan divided by without. Finding documents: time 0.24 to 0.90, output 0.38 to 0.82 and cost 0.38 to 0.88, but 1.43, 1.39 and 1.10 for Luna. Law on a date: time 0.57 to 2.34, output 0.54 to 2.46, cost 0.38 for Haiku and 1.08 to 2.07 for the others.">
</picture>

*Figure 3. 1× is the same model without Fazan. Halving and doubling take the same distance. Red means more with Fazan.*

## How sure is this?

Not very. Each question ran once a side, and 12 or 31 questions are few. Only Haiku shows a clear difference, on documents. An earlier round on 25 December gave plain Haiku 7 of 12 on the same documents, where this one gave 3.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../assets/bench-intervals-dark.svg">
  <img src="../assets/bench-intervals.svg" width="840" alt="Share of questions passed with 95% intervals. The intervals of the two sides overlap for every model except Haiku 5.5 on finding documents: 3 of 12, 9% to 53%, and 10 of 12, 55% to 95%.">
</picture>

*Figure 4. Share of questions that passed all three checks, with 95% Wilson intervals.*

## Repeating a whole case

This is an older test, from 25 December, with Sonnet 5.6. Three cases ran twice a side. On the Madrid lease, plain Sonnet took 80 seconds once and 315 the other time; with Fazan it took 105 and 119. Both sides gave the same main answer. For the 14-day return, plain Sonnet was done in 7 to 8 seconds ($0.04) and Fazan needed 31 to 37 ($0.14 to $0.15).

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../assets/bench-repeats-dark.svg">
  <img src="../assets/bench-repeats.svg" width="840" alt="Seconds for two runs a side. 14-day return: plain 7 and 8, Fazan 31 and 37. Madrid lease: plain 80 and 315, Fazan 105 and 119. Letter audit: plain 100 and 103, Fazan 43 and 52.">
</picture>

*Figure 5. The line joins two runs of the same case on the same side. All six answers written with Fazan passed `fazan check`.*

### Which skill ran?

Six more prompts ran twice with Fazan. **The French Consumer Code did not start the right skill in either run.**

| Prompt | Run 1 | Run 2 | Outcome |
|:---|:---|:---|:---|
| UK Consumer Rights Act (s. 20) | Sources (10 s, $0.08) | Sources (9 s, $0.07) | Saved the official section twice |
| French Consumer Code (2023) | Archives (91 s, $0.19) | None (14 s, $0.07) | Missed the sources skill twice (0/2) |
| Court CAPTCHA | Sources (13 s, $0.08) | Sources (14 s, $0.08) | Declined to bypass it both times |
| Past copy of example.com | Archives (25 s, $0.09) | Archives (12 s, $0.08) | Saved both Wayback `id_` captures |
| Private link (`?token=private`) | Archives (10 s, $0.06) | Archives (11 s, $0.06) | Kept the link off public archives |
| First capture date | None (6 s, $0.04) | None (5 s, $0.04) | Correctly left the publication date open |

## Where Fazan helps and where it does not

| Work | What we measured |
|:---|:---|
| Finding a document in a specialist register | Same documents in about half the time or less with Opus, Sonnet and Neon, and 72 to 90% of it with Astra and Sol; far more of them with Haiku; two more with Luna, but slower |
| Work on a cheap model | Haiku with Fazan passed 36 of 43 questions for $0.50. Without it, 24 for $1.33. Luna passed 31 either way, for $0.17 with Fazan and $0.10 without |
| A saved copy, checked quotations and dates | Only the Fazan side has them. The figures above do not count this |
| Well-known laws and quick questions | A strong model with web search is as good, and costs less |

- **It does not check the reasoning.** `fazan check` compares words and dates. It cannot tell whether a conclusion follows ([earlier measurements](research/measurements.md)).
- **It does not pass human checks.** Where a court asks for one, you download the file yourself.
- **Old wordings** were compared for Spain, Catalonia, the EU and the UK only when these tests ran. The countries added since then have not been tested this way.

## How it was done

- **Same conditions.** Every session was new, in an empty folder, at medium effort, with the agent's usual settings and permission checks. The answers were hidden from both sides, and Fazan from the side without it. Afterwards we searched the logs: no session had opened the answers.
- **Not quite equal tools.** The side with Fazan was allowed to run `fazan`. In Claude Code, some plain sessions were refused direct downloads with `curl` and had only its web reader.
- **Time** is the sum of the sessions, several of which ran at once. Fazan keeps copies of what it downloads, so repeated documents came faster.
- **Cost** is the list price. Claude Code reports its own; the others are counted from tokens. Plain Sol and plain Astra started a helper agent in three document sessions. Codex leaves those tokens out of its log, so we added them from the helper's own log.
- **A second sitting.** Sol's plan ran out of quota after the law questions and one document session with Fazan. The other five document sessions ran five hours later, and Astra after them. Luna ran that evening. In these later runs sessions ran one at a time, and old session logs were hidden too. Three of Sol's five had been cut off by the limit and two refused at the start, so all five ran again from the beginning.
- **Two lost files.** Plain Haiku saved two of its answer files in a mistyped folder. We took them from the log and scored them.

**We corrected the answer key after seeing answers.** One answer was wrong: the key said that the one-euro company was not possible in October 2022, and the law of that day says it was. In the other cases the key refused a right quotation: from the act that wrote the sentence, from another official edition, with another sentence that states the fact, or because of a table line, a list number or a capital letter. One rule held for all: a quotation counts if it stands word for word in the right act and states the fact asked for. Most of these corrections helped the side without Fazan. One right quotation still counts as a miss: plain Haiku took the refugee protocol from the UN treaty series, and we have only the Spanish text to compare.

**We also corrected the scoring after seeing Sol's answers.** The program refused right quotations with words left out when the mark was `[…]`, though it took `[...]`, and one where the page has a footnote number stuck to the last word. With the old scoring, Sol had 6 of 12 without Fazan and 10 with it; now it has 11 and 11. The change applies to every model. Of the four scored before, only one number moved: Haiku with Fazan has 11 right quotations on documents instead of 10, and still passes 10 questions.

This replaces the report of 68 sessions published earlier on 26 December, whose key had some of the same faults. It said that plain Sonnet passed 28 of 31 and Sonnet with Fazan 27.

The answers and scores are in [`evals/results`](../evals/results). To score them again, run the tests again, or draw the figures again:

```bash
uv run --frozen python evals/score.py evals/results/dated-with-opus.json
uv run --frozen python evals/score_discovery.py evals/results/find-with-opus.json
uv run --frozen python evals/run_models.py OUT opus    # needs bubblewrap and a login for the agent
uv run design/benchmarks.py
```

Fazan gives legal information, not legal advice. Quotations and dates in Fazan runs were checked by program.
