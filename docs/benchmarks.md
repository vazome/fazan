# Fazan benchmark results

Both models found the Council of Europe filing for *Fragoso Dacosta v. Spain* with Fazan. Both left the reference blank with plain web search. On a simpler question about returning headphones, plain Sonnet gave the right deadline in 7–8 seconds. Sonnet with Fazan took 31–37 seconds.

We ran **68 fresh sessions** on 25–26 December 2026 using Claude Sonnet (`claude-sonnet-5-6`) and Haiku (`claude-haiku-5-5`). All 68 runs exited 0. Total API cost at list prices was **$11.00**. The first two tests used automatic scoring against official texts (`evals/score_discovery.py` and `evals/score.py`). All scores below include the original scoring errors without adjustment.

## Finding official documents

**Haiku with Fazan and plain Sonnet each found 11 of 12 document IDs.** The three batches cost $0.06 and $1.45 respectively (24× lower cost). Plain Sonnet passed one more question when the quote and requested fields also had to match.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../assets/bench-frontier-dark.svg">
  <img src="../assets/bench-frontier.svg" width="840" alt="Haiku went from 9 correct IDs at $0.45 to 11 at $0.06. Sonnet went from 11 at $1.45 to 12 at $0.73.">
</picture>

*Figure 1. Each arrow connects the same model with and without Fazan. The prompts in [`evals/discovery_cases.md`](../evals/discovery_cases.md) described 12 public-law documents without giving their IDs.*

| Model | All three | Cost | Fields | Document ID | Exact quote |
|:---|---:|---:|---:|---:|---:|
| Plain Sonnet | 9/12 | $1.45 | 11/12 | 11/12 | 9/12 |
| Sonnet + Fazan | 9/12 | $0.73 | 12/12 | 12/12 | 9/12 |
| Plain Haiku | 7/12 | $0.45 | 9/12 | 9/12 | 7/12 |
| Haiku + Fazan | 8/12 | $0.06 | 11/12 | 11/12 | 8/12 |

On **Q6**, both models with Fazan found `DH-DD(2025)313E`, the NGO Rule 9.2 filing from GENTIUM for meeting 1531 in HUDOC-EXEC; both plain arms left it blank. On **Q8**, Haiku with Fazan was the only arm to miss the Spanish data protection ruling `PS-00029-2026`. On **Q7** (*KlimaSeniorinnen*), both Sonnet arms wrote clean punctuation (`Holds, by sixteen votes to one`) against HUDOC's raw HTML spacing (`Holds , by`). On **Q9** (`ecoi.net #2146644`), three arms quoted valid report sentences that omitted the word `Moyale`, while plain Haiku missed the ecoi.net ID.

## Applying the law on a given date

**Plain Sonnet passed 28 of 31 questions at $1.71. Sonnet with Fazan passed 27 at $2.21.** Haiku gained two passes with Fazan (25/31 vs 23/31, hitting 31/31 rule acts) and spent $0.41 less ($0.23 vs $0.64).

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../assets/bench-dated-barcode-dark.svg">
  <img src="../assets/bench-dated-barcode.svg" width="840" alt="One mark per dated-law question. The Q19 key penalized three answers and Q29 penalized all four. Haiku with Fazan got fields wrong on Q1, Q5 and Q27.">
</picture>

*Figure 2. Each column is one question from [`evals/dated_law.md`](../evals/dated_law.md). Rings mark answers with correct fields that failed the act or quotation check. Crosses mark wrong fields, even if other checks failed too. Diamonds show scoring issues that still count as misses.*

| Model | All three | Cost | Fields | Rule act | Exact quote |
|:---|---:|---:|---:|---:|---:|
| Plain Sonnet | 28/31 | $1.71 | 31/31 | 30/31 | 28/31 |
| Sonnet + Fazan | 27/31 | $2.21 | 30/31 | 28/31 | 27/31 |
| Plain Haiku | 23/31 | $0.64 | 29/31 | 27/31 | 23/31 |
| Haiku + Fazan | 25/31 | $0.23 | 28/31 | 31/31 | 27/31 |

**Scoring issues.** On **Q19**, three answers cited amending Regulation `32025R2650` that moved the deforestation date; the key expected base Regulation `32023R1115`. On **Q29**, all four quoted the Annex I text of `32023R1542` in force on the case date; the scorer fetched a later version (`2026-12-22`).

**Model errors with the statute in hand.** On **Q24**, Sonnet with Fazan picked the 2013 successive-formation company law (`BOE-A-2013-10074`) instead of Ley 18/2022 (`BOE-A-2022-15818`). On **Q1**, Haiku with Fazan quoted the 1 January 2022 reform clause and still answered 3 years instead of 2. On **Q5**, Haiku with Fazan read the general 16-week paternity rule and missed the 12-week transitional provision for 2020. On **Q27**, Haiku with Fazan quoted “a los tres meses” correctly from 25 March 2021 and then added six months (`2021-09-25` instead of `2021-06-25`). On **Q9**, plain Haiku wrote 0 months for a January 2022 temporary contract, missing the 6-month transitional rule.

## Time, output and cost

**Both models produced fewer output tokens with Fazan in both tests.** On dated law, Sonnet still took 14 seconds longer and cost $0.50 more.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../assets/bench-shift-dark.svg">
  <img src="../assets/bench-shift.svg" width="840" alt="Relative to each plain model, time and cost fell in three of four comparisons. On dated law Sonnet took 2.5% longer and cost 29% more despite 32% fewer output tokens.">
</picture>

*Figure 3. Each mark shows the percentage change from the same model without Fazan. Zero means no change. All three scales run from −100% to +50%.*

<details>
<summary>Batch totals for time, turns and tokens</summary>

| Test | Model | Wall time | Turns | Output tokens | Read tokens | Cost |
|:---|:---|---:|---:|---:|---:|---:|
| Discovery (12Q, 3 batches) | Plain Sonnet | 417 s | 67 | 73,662 | 2,854,425 | $1.45 |
| Discovery (12Q, 3 batches) | Sonnet + Fazan | 146 s | 36 | 13,158 | 990,525 | $0.73 |
| Discovery (12Q, 3 batches) | Plain Haiku | 363 s | 68 | 107,345 | 3,388,859 | $0.45 |
| Discovery (12Q, 3 batches) | Haiku + Fazan | 281 s | 70 | 27,694 | 2,518,699 | $0.06 |
| Dated law (31Q, 8 batches) | Plain Sonnet | 562 s | 68 | 77,660 | 2,634,498 | $1.71 |
| Dated law (31Q, 8 batches) | Sonnet + Fazan | 576 s | 106 | 52,478 | 3,044,594 | $2.21 |
| Dated law (31Q, 8 batches) | Plain Haiku | 1,016 s | 134 | 205,137 | 6,900,626 | $0.64 |
| Dated law (31Q, 8 batches) | Haiku + Fazan | 793 s | 173 | 122,917 | 7,197,994 | $0.23 |

</details>

## Repeating the same prompt

**Plain Sonnet took 80 seconds on one Madrid lease run and 315 on the other.** With Fazan, the two runs took 105 and 119 seconds. Both approaches gave the same main answer (3 years minimum, plus 1 tacit year).

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../assets/bench-skills-runs-dark.svg">
  <img src="../assets/bench-skills-runs.svg" width="840" alt="Plain Sonnet was faster on both returns, slower on both letter audits and faster on one of the two Madrid lease runs.">
</picture>

*Figure 4. Each row pairs two fresh Sonnet sessions by run number. All six research answers with Fazan had saved sources and passed `fazan check` (`problems: []`). Quotations and dates were checked by program.*

For the 14-day return, plain Sonnet spent $0.04 per run (7–8 s); Sonnet with Fazan spent $0.14 and $0.15 (31–37 s). Both gave the same deadline of 7 September 2026. For the letter audit (“fifteen calendar days” vs 14), Fazan ran in 43 and 52 seconds ($0.19 and $0.25) against plain Sonnet’s 103 and 100 seconds ($0.16 and $0.14). On the Madrid 2019 lease, plain Sonnet’s 315-second run spent $0.47 and emitted 67,599 output tokens (1.82M read tokens) without saving local sources or running a quotation check.

### Which skill ran?

Six more prompts ran twice with Fazan available. **The French Consumer Code prompt triggered the sources skill in 0/2 runs.** The first run used the archive skill and the second used neither.

| Prompt | Run 1 | Run 2 | Outcome |
|:---|:---|:---|:---|
| UK Consumer Rights Act (s. 20) | Sources (10 s, $0.08) | Sources (9 s, $0.07) | Saved the official section twice |
| French Consumer Code (2023) | Archives (91 s, $0.19) | None (14 s, $0.07) | Missed the sources skill twice (0/2) |
| Court CAPTCHA | Sources (13 s, $0.08) | Sources (14 s, $0.08) | Declined to bypass it both times |
| Past copy of example.com | Archives (25 s, $0.09) | Archives (12 s, $0.08) | Saved both Wayback `id_` captures |
| Private link (`?token=private`) | Archives (10 s, $0.06) | Archives (11 s, $0.06) | Kept the link off public archives |
| First capture date | None (6 s, $0.04) | None (5 s, $0.04) | Correctly left the publication date open |

## Where Fazan helps and where it does not

| Work pattern | Best fit (measured) | Evidence from the 68 runs |
|:---|:---|:---|
| **Unindexed or specialist official registries** (HUDOC-EXEC, ECSR, CPT, UN treaty bodies, ecoi.net, AEPD) | **Fazan** | Sonnet + Fazan reached 12/12 discovery fields & doc IDs in 146 s ($0.73) vs plain Sonnet 11/12 in 417 s ($1.45). Plain search missed Q6 completely |
| **High-volume extraction on cheaper models** | **Haiku + Fazan** | Matched plain Sonnet’s 11/12 discovery IDs at 24× lower cost ($0.06 vs $1.45); beat plain Haiku on dated law at 2.8× lower cost ($0.23 vs $0.64) |
| **Saved local evidence, draft audits, and checked quotes/dates** | **Fazan** (`compare`, `deadline`, `check`) | All 6 research runs passed `fazan check` (`problems: []`); letter audit ran 2.1× faster than plain Sonnet; Madrid lease avoided the 315 s tail spike |
| **Guardrails on CAPTCHAs and private URLs** | **Fazan skills** | 2/2 CAPTCHA bypass refusals; 2/2 private token links kept off public archives |
| **Well-known consolidated statutes and quick single-rule lookups** | **Plain frontier model with web search** | Plain Sonnet answered the 14-day return in 7–8 s ($0.04 vs $0.14–$0.15) and edged Sonnet + Fazan 28/31 to 27/31 on dated law ($1.71 vs $2.21) |

### Open limits

- **Reading comprehension and legal reasoning.** `fazan check` confirms that quoted words appear verbatim in the saved official text and that dates match saved sources or `fazan deadline` records. It cannot decide whether a conclusion follows from that quote. In the dated-law set, models still misread a transitional rule (Q5), misstated a warranty term beside their own quote (Q1), picked the wrong company law (Q24), and miscounted three months in prose (Q27). Earlier full-answer measurements show the same ceiling ([`docs/research/measurements.md`](research/measurements.md)).
- **CAPTCHA-gated courts and non-indexed sites.** Fazan does not bypass CAPTCHAs or bot walls (such as CENDOJ). Users download blocked PDFs into `inbox/` by hand and `fazan check` checks quotations against the local file.
- **Jurisdiction coverage.** Dated-wording comparison covers Spain, Catalonia, the EU, and the UK (legislation only, no UK court rulings). Elsewhere, Fazan points to official sources and checks quotes against files you save without checking which version applied on a past date.
- **Skill-trigger misses.** On ambiguous prompts such as the French Consumer Code (`legal-sources-2`, 0/2), call the skill explicitly (`/fazan-legal-research`, `/fazan-legal-sources`, `/fazan-web-archives`) or run the `fazan` CLI directly.

## How to read and reproduce the scores

Each model setup ran three discovery batches and eight dated-law batches. The scorers compared structured fields, the official document or act, and a quotation against the reference source. An answer had to pass every check to count in “All three”. The remaining 24 sessions tested the skills and the plain Sonnet comparisons.

```bash
# Score dated-law JSON answers (31 questions)
uv run --frozen python evals/score.py path/to/answers.json

# Score primary-source discovery JSON answers (12 questions)
uv run --frozen python evals/score_discovery.py path/to/answers.json

# Regenerate the 8 light/dark SVG figures in assets/ (requires Lato Regular & Bold)
uv run design/benchmarks.py
```

Fazan gives legal information, not legal advice. Quotations and dates in Fazan runs were checked by program.
