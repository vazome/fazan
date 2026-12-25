# The second reader

Mandatory for an answer on which much depends: a deadline, a court filing, a penalty, housing, or significant money — and whenever the user asks for one. One full review round (plus a short follow-up check if `answer.md` is edited afterwards). It advises and never decides: you fix confirmed errors or disclose why an item stays under `## What is not settled`. Its silence proves nothing.

**Never self-review:** the session that drafted `answer.md` must never write `review.md` itself. If no fresh session or second model is available, print the output of `fazan review` and ask the user.

## Procedure

1. Run `fazan check` first so quotes, dates, and `answer.check.json` are in order.
2. Run `fazan review` to print the ready-to-run brief tied to the exact hashes of `answer.md`, `case.toml`, and cited sources (`Review of: <sha>` and `Context: <sha>`).
3. Start a **fresh session**, on another model if available (ask the user first before sending the case to a second provider). Do not pass on your own reasoning — give it only the user's original question, the case folder path, and the exact stdout of `fazan review`.
4. The second reader works in its own temporary folder (and never starts another review), writes `review.md` beside `answer.md` with `Part 1` (independent lookup BEFORE opening `answer.md`), `Part 2` (sentence-by-sentence audit with numbered `[R1]`, `[R2]`, ... findings and `Verdict: partly|wrong|no source`), and `Part 3` (missing issues), ending with `X sentences read, Y without a problem`.
5. Inspect every finding in the primary source yourself:
   - Fix confirmed errors in `answer.md` (or disclose any unaccepted finding explicitly by its ID `[R1]` under `## What is not settled`).
   - Because any edit changes the hash of `answer.md`, ask the second reader for a short follow-up check of **only the changed sentences** to update `Review of:` and the finding list in `review.md` (do not edit hashes by hand).
6. Finish with `fazan check --require-review`. This exits `0` only when both the quote/date check AND `fazan review --check` pass for the exact current `answer.md`, `case.toml`, and cited sources.
