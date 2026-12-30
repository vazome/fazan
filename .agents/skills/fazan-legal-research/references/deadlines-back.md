# Counting back from a day

"Five days before the hearing": `fazan deadline --before 2026-06-15 --days 5 --regime eu`. Use `--before` in the place of `--from`. `--holidays`, `--calendar-days` and `--working-days` work as above.

| Regime | What its law says about counting back |
|---|---|
| `eu` | Art. 3(4), second subparagraph: the move to the next working day does not apply. The last day stays where it falls. Two days or more still hold two working days (art. 3(5)) |
| `civil`, `es-admin`, `es-court`, `ecthr` | Nothing. The output says so, and which parts of the forward rule were used |

- **`NOT SETTLED`:** the count ends on a day off, and the law does not say where it goes. Both possible days are printed, and the earlier one is the last day of the record. Tell the user both. Choose with `--if-day-off earlier|later|stay` only when a rule or a court settles it, and quote that.
- **Whole days in between:** "at least five days before" can ask for five whole days between the act and the hearing. That is one day earlier: `--full-days`. Read the words of the rule. When they leave it open, give the earlier day.
- A special rule comes first: look whether the act that sets the period says how to count.
