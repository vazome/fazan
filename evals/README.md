# Testing Fazan with AI models, cheaply

Two sets of questions with known answers: `dated_law.md` (31) and `discovery_cases.md` (12). Each model answers them with Fazan and without it. The keys are in the `.json` files, and this repository is public, so the runner keeps both out of reach of the tested agents.

| Stage | Command | Model | When |
|---|---|---|---|
| Text size | `python evals/text_size.py` | none, 1 second | in the tests of every pull request |
| Sites | `python evals/gate.py OUT` | none, a few minutes | by itself before and after each run |
| Small set | `python evals/run_models.py OUT luna --small --go` | a cheap one, 8 questions | after a change to skills or commands |
| Full set | `python evals/run_models.py OUT neon opus --go` | the ones to publish | before a release |

Run them with `uv run --frozen`. Without `--go` the runner only prints the plan: what it would run, what it reuses and how old that is, the estimated cost, and how much of the 5-hour limit is gone. `run_models.py OUT collect` scores the answers.

## Rules, fixed before the results are seen

- **Reuse.** A session is used again while model, effort, setup, question and prompt are the same. The side with Fazan also runs again when a file it can have used has changed. The model behind a name can change without notice, and so can a site: `--small --side without --again` runs two plain sessions again, and `collect` says whether two of four answers or half of the tokens changed. That finds a big change only.
- **For numbers to publish**, run the side with Fazan with `--again`, so that all of it is one version.
- **Limits.** A session may use four times the mean of its model, in dollars at list price or in tokens. A stopped session counts with what it wrote, on both sides, and is not tried again. A run can pass its own limit by one session at most.
- **Sites.** If a needed document is away, its batch starts on neither side. If a needed site gave no answer to two or more calls of a session, or its document is away after the run, the batch is *disturbed* on both sides and both run again, whatever they answered. After the second time it is reported as not measurable.
- **The key.** GitHub and PyPI lead nowhere inside the sandbox. The search tools of the providers do not pass the sandbox, so every log is searched for the repository and the names of the key files. One hit makes the session invalid; it is treated as disturbed.
- **Setup.** Both sides start without the user's own instructions, skills, plugins and hooks. Results from before (`results/scores.json`, `results/2026-12-26`) had them and are never mixed with the new ones in `results/lean`. `collect` refuses such a round. `results/after-quoting-rule` has two runs of Luna and Haiku with Fazan from 1 January 2027, after its instructions on quoting changed; their other side is the one in `results/lean`. `results/after-short-skills` has one run of five models with Fazan from the same day, after its skills were cut and `compare` took dates; the corrections that this run led to are not in it, and Luna's run is not complete.
- **Scoring.** The official texts come from a plain download without Fazan: `official.py`, with the addresses in `official_texts.json`. Fazan's code still does the comparing of words. A title from a catalogue is no quotation. Where a document shows that a thing asked for does not exist, only `none` is right; an empty field is wrong.
- **Replaced questions.** A new wording gives the batch a new fingerprint, so both sides run again. The old question and its key move to `replaced` in `question_base.json`, and every saved score names the set it belongs to (`set`).
- **Claims.** No "cheaper", "faster" or "better" without the paired test that `collect` prints. Three pairs of sessions can never pass it, so the 12 document questions prove nothing about cost or time.

`question_base.json` marks each question steady, doubtful or unfit by its source alone. The small set is an **alarm for something broken and no evidence**: its questions were chosen from the steady ones because models had failed them before (`small_set.json` has the rule).

A sealed set outside the repository: put files with the names `dated_law.md`, `dated_law.json`, `discovery_cases.md`, `discovery_cases.json` and `official_texts.json` in a folder and set `FAZAN_EVAL_QUESTIONS` to it. The small set belongs to the public questions only.
