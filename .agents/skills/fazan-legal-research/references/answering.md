# What an answer has to contain

**Write plainly and directly so the reader can act on it.** The first ten lines give the answer, the date or amount, what to do now and where, and how sure it is. Two parts, and a last section:

1. **The answer**, one to two pages (at most about 900 words, 1,500 for a hard case). Name a side question in one line instead of answering it. State nothing here about the law that part 2 does not carry.
2. **The words of the law**, not counted in that length: one line for each statement that decides the outcome, a date, a condition, a body or a next step. The statement, then the words that carry **all** of it, then the link. Two statements are two lines. Most cases need 10 to 25 lines: if there are more, part 1 says too much. A link without words beside it proves nothing to a reader who does not open it.
3. **What is not settled** (below). Many short open points of one law go into one sentence with their links.

```markdown
## The words of the law
- The period starts on the day after the notification: "se computaran a partir del dia siguiente" [art. 30.3](sources/...#today)
```

Before you finish, go through these; they are what answers most often got wrong or left out:

- **The start of each period** is read in the text, not supposed: from the act, from its notification, or from the end of something else. Count it once more from there.
- **After each remedy, the next one:** what follows if it is refused and what if nobody answers, with its own period, start and body. Stop there: name any later remedy in one sentence, to be looked up when it comes to that.
- **What else runs at the same time**, also before another body (benefits, registration, an interim measure, a hearing one must attend).
- **Does this body and this procedure take this kind of case?** Read its scope and its exceptions, not only the general rule.
- **Which kind of decision or paper is it?** A receipt, a certificate, silence and a final decision do not have the same effect.
- **"Final", "suspended", "decided":** use such a word only if the source does. A pending case is not a ruling.

Pick the lists that fit the question. An item you cannot fill in goes under "What is not settled"; it is never left out in silence.

| Question | The answer says |
|---|---|
| **Until when?** (appeal, claim, reply) | What starts the period, and how you know that date. The length. Which way of counting (table below). Each step of the count, with the last day and its weekday. Which body or court receives it. What a missed deadline leaves open, also when the authority stayed silent or the notice was defective |
| **Which version of the law?** | The date that decides and the rule that says so. If the act has no such rule: which default below you used. What would change with the other version. To quote a version of another day, add that day to `case.toml` under a name such as `other`, and compare again |
| **Am I entitled to it? Is it allowed?** | Every condition, one by one, each with the fact of the case that meets it or "not known". The exceptions. Who decides, and what happens after a refusal |
| **A penalty or another measure** | The legal ground, the maximum, the review and who asks for it, whether something suspends it. For a penalty: whether a later milder law exists |
| **Is this a violation of a right?** | The test the court applies, step by step. The nearest judgment for and the nearest against, each with its number, date and outcome |
| **What is the situation in a country?** | Date, author and kind of each source. Decisive facts from several independent ones: reports that repeat each other count once. Contradictions side by side |

## Which law applies in time

A rule in the act itself comes first, unless a higher rule forbids it (Constitution, EU law, the milder penalty, a court annulment). Compare the article before you quote it.

- **Spain:** a law does not reach back unless it says so (Civil Code, art. 2.3), and never where it brings an unfavourable penalty or restricts individual rights (Constitution, art. 9.3). A later rule of the same or higher rank repeals what contradicts it on the same subject (Civil Code, art. 2.2). BOE marks a repeal only when the new law names it.
- **Penalties:** the later milder rule applies. For crimes also after the final judgment while the sentence is being served, but facts under a temporary law are judged by it, unless a law expressly says otherwise (Criminal Code, art. 2.2). For sanctions by an authority also for limitation periods, and for sanctions not yet carried out (Law 40/2015, art. 26.2).
- **EU:** rules of procedure usually apply to cases already pending. Rules on rights and duties reach back only if that clearly follows from their words, aim or scheme. If both form one whole, the procedure is not split off (Court of Justice, 212/80 to 217/80, Salumi, para. 9 and 11).
- **The Constitutional Court annuls a law:** effect for everyone from publication in BOE (Organic Law 2/1979, art. 38.1), unless the judgment limits it. Cases closed by a final judgment stay closed, except where a penalty or liability would fall away or shrink (art. 40.1).
- **A court annuls a regulation:** effect for everyone from publication of the ruling (Law 29/1998, art. 72.2). Earlier final judgments and final decisions of an authority stand, except where the annulment removes or reduces a sanction that is not yet fully carried out (art. 73).
- **A national rule against EU law** can stay printed as in force, and courts and authorities still have to set it aside if the EU rule is clear, precise and unconditional (for a directive: and its deadline for the States has passed). A directive that Spain did not put into its law puts no duty on a private person by itself, but national law is read in line with it as far as possible (C-573/17, Poplawski, para. 61 to 65; C-106/89, Marleasing, para. 8).

## Ways of counting

**Always run `fazan deadline` to compute the date and weekday** instead of counting in your head, and cite the saved `sources/deadline_...md` file in `answer.md`. Pass known national, regional, and local holidays via `--holidays YYYY-MM-DD,...` (or disclose under `## What is not settled` that local holidays were not checked).

Example: "Ten days" notified on Wednesday 23 December 2026, with Spanish national holidays (`--holidays 2026-12-25,2027-01-01,2027-01-06`):

| Regime (`--regime`) | Counts | Last day |
|---|---|---|
| `eu` — EU acts: Regulation 1182/71, art. 3 | calendar days (min. 2 working days for periods >= 2 days; pass `--working-days` when the rule specifies working days); rolls off weekends and holidays | Monday 4 January 2027 |
| `civil` — Contracts and private claims: Civil Code, art. 5 | every day; an end on a weekend or holiday does **not** move on, unless a special rule says so | Saturday 2 January 2027 |
| `es-admin` — Spanish authorities: Law 39/2015, art. 30 | working days (pass `--calendar-days` when a law specifies calendar days, still rolling off non-working end; pre-2016-10-02 counts Saturdays) | Monday 11 January 2027 |
| `es-court` — Spanish courts: Civil Procedure Act, art. 130 and 133; Judiciary Act, art. 182 and 183 | working days, without August and without Christmas recess (24 Dec–6 Jan from 2022-12-24; 24 & 31 Dec in 2004–2022; pre-2004 counted Saturdays and 24/31 Dec). **Not for all cases**, see below | Wednesday 20 January 2027 |
| `ecthr` — European Court of Human Rights (Sabri Gunes v. Turkey) | every day; a weekend or holiday does **not** move the end | Saturday 2 January 2027 |

- **Dismissals and some other labour cases count August and the days around Christmas** (Law 36/2011, art. 43.4 lists them; pass `--include-august --include-christmas`). So does August in the special procedure for fundamental rights (Law 29/1998, art. 128.2; pass `--include-august`). Urgent and criminal matters have their own rules. Read the rule for the procedure of the case.
- A paper for a Spanish court is still in time until 15:00 on the working day after the last one (Civil Procedure Act, art. 135.5; printed by `fazan deadline --regime es-court`). That is a safety net, not a date to plan for.
- The hard part is choosing the regime and the start, not the arithmetic. Say which you chose and why.
- Months and years run from date to date; without such a day, to the last day of the month. August also stops a period in months for an appeal to the administrative courts (Law 29/1998, art. 128.2; pass `--pause-august-months`).
- Regional and local holidays can move the end, also when they fall in the middle of a period in working days. Authorities: those of the person's home and of the authority's seat (Law 39/2015, art. 30.6), but an electronic registry follows only its own calendar (art. 31.3). Courts: those of the court's place. If you did not look them up, say so. Advise a day well before the last one.

## The last section of every answer

Short, and only the lines that apply:

```markdown
## What is not settled
- Searched, for and against: BOE, HUDOC in English and French, on 2026-12-24, for: ...
- Looked for and not found: ... That does not prove that it does not exist.
- My own conclusion, not the words of the law: ...
- This would change the answer: ...
- Whether the judgments cited still stand was not checked: no free source shows it.
- Read this yourself, it decides the case: [Article 104](sources/...)
```

Stop searching when each level (constitution and treaties, EU, state, region) was looked at, the words were varied, and the last two searches brought nothing new.
