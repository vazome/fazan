# Comparisons and the checker in detail

`fazan compare` and `fazan check` run the commands below with the dates in `case.toml`. Read the part you need when one of them stops you.

## Which law applies

For every statute the answer rests on, when the case has dated facts:

```bash
fazan law boe applicable BOE-A-1995-25444 --article 248 --event offence=2009-06-01 --event ruling=2024-02-01
fazan law eu applicable 32019L0771 --article 15 --event delivery=2025-03-11
fazan law uk applicable ukpga/2015/15 --article 9 --event delivery=2025-03-11
```

- `fazan law boe applicable` also works on non-consolidated diario acts (new decrees, treaties; `--article` is optional), and `fazan law boe meta --analysis` falls back to diario XML.
- `decision: same` (`SAME WORDING` in `compare`): identical wording on every date and no later start rule. Not that the rule applied: a `Doubt` line names a text that BOE has not kept up to date or a court suspended, and a note tells when the words are less than three years older than the first date, with the transitional rules of the act that wrote them.
- `decision: incomplete` (`NOT KNOWN`): something could not be read. **Not** `same`. A missing English text (needed to find the rules in another language) is only an open point when the dates already differ, but makes an otherwise equal comparison `incomplete`. EU acts can be compared, and checked by `evidence`, in `ENG`, `SPA` and `FRA` only: in another language articles, dates and corrections are not recognised. Try another of the three, or read by hand; `fazan evidence verify` blocks incomplete comparisons.
- `decision: choose` (`DEPENDS ON THE DATE`): read "Transitional and application rules" and corrigenda, pick the governing event, and quote the deciding sentence in your answer with `#rule`. Rules are printed as they stand today and, where different, as they stood on each date. Additional and final provisions of a BOE act with a date are printed when they are, or name, the article compared; the others are listed in a `Note` at the top: open those that could matter with `fazan law boe text ID --block X`. An EU file can be very long: rules are never shortened, and the longest articles appear last among the rules of their act with their length in the heading, so search them for dates instead of reading them through.
- Every `GAP gap-…` line (`OPEN POINT`) stays open until you address or disclose it in `answer.md` with `#gap-…`. This holds for every `applicable` file you cite, also for its `#rule` alone.
- **Judgments:** each one BOE attaches to your article (or to a rule) is its own open point: open it with `fazan law boe text <id>`. Those BOE attaches to nothing share **one** open point: read the list "Court rulings and pending challenges" at the end of the file (those that name your article number come first), open what may touch the case, and say in one sentence what remains. BOE's words do not always say that a ruling only allows one reading of the article. Those on other provisions are listed there too, without an open point.
- Today is always compared; do not pass `--event today=...`.
- **Annulled rules:** BOE leaves annulled words printed. When a heading says `ANNULLED IN PART or limited by a court`, or a BOE note names a judgment, read the notes. For **every** judgment they name, either cite that judgment (fetched with `fazan law boe text` or `fazan law es tc text`) or quote its note with `#annulment`. This also holds for a quoted `#rule`, for an older wording of the same provision and for a judgment on the whole act (`BOE's note on the whole act` in the comparison), and disclosing the open point does not replace it. A few old judgments have no BOE id in the note: find them by number (`fazan law es tc text "STC 137/2010"`). Quote from the note, including the words that declare the annulment **and** the words that name that judgment (its number or date): a sentence shared by several notes answers for none, and a note on one article answers for no other. In a list ("En el mismo sentido se pronuncian: ..."), quote the introduction with each decision, `[...]` between them.
- Check for silent repeal (not marked by BOE) and, in criminal/penalty law, whether a later more favourable law applies.

Cite the file that `compare` saved, with `#<date name>`. Fetch a text of its own (`fazan law boe text ... --as-of`, `fazan law eu text ... --as-of`) only for the whole act, another provision or a general question; for EU acts use `--as-of` for today too, so that the version is proven current.

## The answer and its links

Write `answer.md` in plain language (answer first, then why, then what speaks against it). Bind every quotation and legal proposition directly to its stored file in `./sources/` using ordinary Markdown links:

```markdown
The applicable wording states "exact statutory wording here" [Article 15](sources/32019L0771_applicable_4be1d702.md#delivery).

The transitional rule provides "exact deciding sentence here" [Transitional rule](sources/32016R0679_applicable_d5520af9.md#rule).

The Supreme Court judgment could not be opened automatically, so this point remains open [Open point](sources/BOE-A-1995-25444_applicable_07e4c9b8.md#gap-e33158).
```

- **Fragments:** `#<event>` (or `#today`) for dated legislation; `#rule` for the deciding transitional sentence from an `applicable` file; `#gap-xxxxxx` to resolve or disclose an open point (`GAP`); `#annulment` when quoting a provision's BOE annulment note; `#copy` (or plain disclosure text) for archive copies; no fragment needed for case law, facts, or `--general`.
- Every quoted passage (20+ chars, or any shorter quoted number/amount/date) must match word-for-word in the source whose link sits **right beside it**: put each quotation next to its own link, in the same sentence. The nearest link counts, even when a farther one in the sentence has the words; with a link as near on each side, both must have them. Write links inline, `[label](path#date)`; `[label][name]` with the address elsewhere is refused. Headings and single quotation marks are checked too. Paraphrase without quotation marks.
- A link that names several dates claims the quoted words for each of them. Give a `#rule` quotation its own sentence: a date link in that sentence without a quotation of its own claims the rule was the wording of that date, also when the rule is in an amending act, and is refused when it was not.
- When words appear in several places and a corrigendum changed one of them, `verify` asks for more of the sentence.
- For EU corrigenda printed at the end of a text, quote the wording after `read:`. The superseded wording may be quoted only beside the corrigendum link, never beside a link to the act. If a corrigendum is not printed inline, fetch it in the language of the act (`fazan law eu text "<celex>" --lang SPA`) and cite it.

Run the checker:

```bash
fazan evidence verify answer.md --event order=2025-05-06
# or for a general question with no dated events:
fazan evidence verify answer.md --general
```

Exit `0` passed (writes `answer.check.json` automatically), exit `1` blocked. Fix the cause; never drop a real event, skip a requested source, or hide an open point just to pass. Disclosing a limit does not waive a check that could have been run.

- **Auditing an existing draft (`review-only`):** keep the user's file untouched as `draft.md`. Refer to draft claims by sentence number or paraphrase without double quotes or `>` (reserve quotation marks strictly for verbatim quotes from official sources; naming `draft.md` does not trigger the unlinked-file error).
- **Deadlines:** `fazan check` warns if `answer.md` calculates a deadline date without citing a `fazan deadline` record (`sources/deadline_...md`), and blocks if a stated deadline contradicts the linked calculation or the saved calculation fails recomputation.
- **Dates in numbers:** `9/10/2026` can be 9 October or 10 September. The check shows both, and blocks it as the last day beside a calculation. Write `2026-10-09` or "9 October 2026".
- **One word in quotation marks** ("must") is not compared. The check lists such words: quote the sentence around each.
- **EU judgments (English, Spanish, French):** the check warns when the words stand only in a question of the national court or in the arguments of a party. Quote what the Court held, or say who speaks. An argument that the Court tells among its own reasons is not found.
- **"paragraph 24" beside a quotation from a judgment** is compared with the numbers that the publisher prints. Without such numbers the check says nothing.
- **Second reader:** `fazan check` automatically checks `review.md` when present, warns when a high-stakes answer lacks one, and blocks under `fazan check --require-review` if `review.md` is missing, stale after edits to `answer.md`/`case.toml`/sources, incomplete, or has undisclosed findings.

`DATES NOT CHECKED` (`dates_not_checked`) names files with the law of a country that has no `fazan law` command, or pages saved with `fazan sources get` instead of that country's `fazan law` command. Only their words were compared: the page can print a repealed section in full. Open the version of each date if the site has one, read the notes under the section, and say in the answer how you know that the wording applied.

Exit `0` means the program found no fault in the quotations, dates, corrigenda, annulments, provenance and open points **that it recognises**. It reads words and layout: a rule or judgment that BOE or CELLAR does not mark in a known way can be missed, so read the final provisions of a decisive act yourself. It does **not** check whether a passage supports the conclusion or whether contrary authority is missing. For high-stakes answers, run `fazan review` for a second reader, then finish with `fazan check --require-review`. Say "quotations and dates were checked by program", never "verified" or "no errors".
