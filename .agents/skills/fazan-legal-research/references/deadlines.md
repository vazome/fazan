# Counting a deadline

**Always run `fazan deadline` to compute the date and weekday** instead of counting in your head, and cite the saved `sources/deadline_...md` file in `answer.md`. Pass known national, regional, and local holidays via `--holidays YYYY-MM-DD,...` (or disclose under `## What is not settled` that local holidays were not checked).

Example: "Ten days" notified on Wednesday 23 December 2026, with Spanish national holidays (`--holidays 2026-12-25,2027-01-01,2027-01-06`):

| Regime (`--regime`) | Counts | Last day |
|---|---|---|
| `eu` — EU acts: Regulation 1182/71, art. 3 | calendar days (min. 2 working days for periods >= 2 days; add `--working-days` when the rule specifies working days); rolls off weekends and holidays | Monday 4 January 2027 |
| `civil` — Contracts and private claims: Civil Code, art. 5 | every day; an end on a weekend or holiday does **not** move on, unless a special rule says so | Saturday 2 January 2027 |
| `es-admin` — Spanish authorities: Law 39/2015, art. 30 | working days (add `--calendar-days` when a law specifies calendar days, still rolling off non-working end; pre-2016-10-02 counts Saturdays) | Monday 11 January 2027 |
| `es-court` — Spanish courts: Civil Procedure Act, art. 130 and 133; Judiciary Act, art. 182 and 183 | working days, without August and without Christmas recess (24 Dec–6 Jan from 2022-12-24; 24 & 31 Dec in 2004–2022; pre-2004 counted Saturdays and 24/31 Dec). **Not for all cases**, see below | Wednesday 20 January 2027 |
| `ecthr` — European Court of Human Rights (Sabri Gunes v. Turkey) | every day; a weekend or holiday does **not** move the end | Saturday 2 January 2027 |

- **Dismissals and some other labour cases count August and the days around Christmas** (Law 36/2011, art. 43.4 lists them; add `--include-august --include-christmas`). So does August in the special procedure for fundamental rights (Law 29/1998, art. 128.2; add `--include-august`). Urgent and criminal matters have their own rules. Read the rule for the procedure of the case.
- A paper for a Spanish court is still in time until 15:00 on the working day after the last one (Civil Procedure Act, art. 135.5; printed by `fazan deadline --regime es-court`). That is a safety net, not a date to plan for.
- The hard part is choosing the regime and the start, not the arithmetic. Say which you chose and why.
- Months and years run from date to date; without such a day, to the last day of the month. August also stops a period in months for an appeal to the administrative courts (Law 29/1998, art. 128.2; add `--pause-august-months`).
- Regional and local holidays can move the end, also when they fall in the middle of a period in working days. Authorities: those of the person's home and of the authority's seat (Law 39/2015, art. 30.6), but an electronic registry follows only its own calendar (art. 31.3). Courts: those of the court's place. If you did not look them up, say so. Advise a day well before the last one.
- **"Five days before the hearing"** is counted back: `--before 2026-06-15 --days 5` in the place of `--from`. Most laws have no rule for it: read [deadlines-back.md](deadlines-back.md) first.
