# Fazan benchmark results

Haiku 5.5, a cheap model, got 25 of 43 questions fully right without Fazan and 40 with it, for $0.44 instead of $1.19. The strong models were right almost every time without it, and on questions about well-known laws Fazan made them cost more. GPT-6 Luna, the cheapest, did about as well with it as without.

**New on 2 January 2027:** with the command `/fazan`, Haiku does the work and Opus only judges it. On 64 harder tasks this cost $3.17, and Opus alone $31.01, with [nearly the same results](#a-small-model-reads-a-strong-one-judges).

On 29 December 2026 (Luna with Fazan: [1 January 2027](#luna-after-a-correction)) we gave 43 questions with known answers to seven models, each once with Fazan and once without. A question counts only when three things are right: the facts asked for, the official document, and a quotation that stands word for word in that document. A program did the scoring. Both sides could search the web.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../assets/bench-answers-dark.svg">
  <img src="../assets/bench-answers.svg" width="720" alt="43 questions, each asked once without and once with Fazan. Right answers and cost: Haiku 5.5 from 25 to 40, $1.19 to $0.44. Gemini 4 Neon from 38 to 43, $3.50 to $5.04. GPT-6.3 Astra from 42 to 43, $2.85 to $4.03. Opus 5.6 42 both times, $5.83 to $6.13. Sonnet 5.6 43 both times, $2.89 to $3.08. GPT-6.2 Sol 42 both times, $1.71 to $2.01. GPT-6 Luna from 35 to 34, $0.09 to $0.11: 4 right only with Fazan, 5 only without.">
</picture>

*Figure 1. Each mark is one question, sorted by result. The arrows go from without Fazan to with it. Costs leave out web search fees: see [Figure 3](#cost-and-time).*

**Read this first.** We built Fazan and also wrote the questions, the answers and the scoring. Nobody outside has checked them. The test is small, and most differences in it could be chance.

## A small model reads, a strong one judges

**Typed as `/fazan`, the same work cost about a tenth of what Opus 5.6 cost on its own.** In 14 letters it found all 82 planted faults, and Opus alone found 81. On questions it was right nearly as often, but on the hard ones it could show the sentence of the law less often.

The 43 questions below are mostly about well-known laws, and strong models were right on them anyway. So on 1 and 2 January 2027 we made a harder test, and another way to work. In Claude Code, `/fazan` starts Haiku beside your conversation. Fazan puts the law next to each sentence, and Haiku compares them. Before it answers, it shows its result to Opus. Opus looks nothing up: it says what is no fault, and which law would be nearer to the case.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../assets/bench-judge-dark.svg">
  <img src="../assets/bench-judge.svg" width="720" alt="Opus 5.6 alone beside the command /fazan, where Haiku 5.5 does the work and Opus judges it. Questions on little-known Spanish law, Opus alone: 24 of 24 right, $0.443 each. Questions on little-known Spanish law, /fazan: 23 of 24 right, $0.022 each. Hard questions: Spain, the EU, 13 other countries, Opus alone: 24 of 24 right, $0.441 each. Hard questions: Spain, the EU, 13 other countries, /fazan: 22 of 24 right, $0.064 each. Faults planted in letters, Opus alone: 81 of 82 right, $0.518 each. Faults planted in letters, /fazan: 82 of 82 right, $0.072 each.">
</picture>

*Figure 2. Filled squares are right answers, or faults found. The bars are the mean cost of one question or one letter, at list prices.*

| What was asked | Who | Right | With the sentence of the law | Cost each | Time each |
|:---|:---|---:|---:|---:|---:|
| 24 questions on little-known Spanish law | Opus alone | 24 | 23 | $0.443 | 62 s |
| | `/fazan` | 23 | 23 | $0.022 | 152 s |
| 24 hard questions: Spain, the EU and 13 other countries | Opus alone | 24 | 23 | $0.441 | 76 s |
| | `/fazan` | 22 | 15 | $0.064 | 214 s |

| What was checked | Who | Faults found | False alarms | Cost each | Time each |
|:---|:---|---:|---:|---:|---:|
| 6 letters | Opus alone | 34 of 35 | 0 | $0.492 | 74 s |
|  | `/fazan` | 35 of 35 | 0 | $0.063 | 102 s |
| 8 new letters | Opus alone | 47 of 47 | 0 | $0.537 | 59 s |
|  | `/fazan` | 47 of 47 | 0 | $0.080 | 89 s |
| The same 8, in Codex | Sol alone | 47 of 47 | 6 | $0.249 | 118 s |
|  | `$fazan`: Luna, judged by Sol | 47 of 47 | 4 | $0.093 | 201 s |
| 2 lists of 40 rules | Opus alone | 100% | 1 | $1.273 | 300 s |
| | `/fazan` | 100% | 0 | $0.045 | 118 s |

Both sides could search the web. The questions were asked once a side. Sessions of Claude, GPT and Gemini wrote them, the letters and the keys from the official texts. Nobody who changed Fazan has read them, and nobody outside has checked them: only the numbers came out.

**Is it chance?** The lower cost is not: p < 0.001 on each set of 24 questions, and p = 0.008 both on the 8 new letters and on the 8 older letters and lists, the lowest that 8 pairs can give. One and two more wrong answers can be chance (p = 1 and 0.50). The missing sentences are not (p = 0.009).

**Why the judge.** Without it, Haiku made two kinds of mistake. It took a general law where a special one rules, and it called a short form in a letter a fault. We asked Opus about 40 practice answers, without letting it look anything up. It doubted all 16 wrong ones in two runs, and passed 23 of the 24 right ones. That costs two to five cents. Haiku as its own judge doubted nearly everything, and Sonnet let one wrong answer in six pass.

What to know before you rely on it:

- **It is slower**, on questions above all (p < 0.001). Many sessions ran at the same time here and waited for one another at the official sites. One at a time, practice questions took 33 to 97 seconds.
- **The sentence is missing mostly outside Spain.** Of the 8 right answers without it, one was on Spanish law, three on EU law and four on other countries. On the practice questions the reasons were a place without a source in Fazan, a site that was down, and right words from another official text than the one in the key.
- **You have to type it.** Asked in plain words, Opus used the helper and then did the work again itself: $0.48 for a letter.
- **The 6 letters and the lists were used six times.** We changed Fazan between these rounds, and looked only at the numbers. All rounds are in the table below. So the 8 new letters came last, and ran once. After them only a fault with PDFs on Windows and the price in the helper's description were corrected.
- **The judge is of the same family as the other side.** A mistake that Opus makes alone, it can make as a judge too.
- **In Codex** Luna reads and the model that you talk to judges. With GPT-6.2 Sol this found all 47 faults of the new letters, as Sol did alone, for $0.09 instead of $0.25 a letter (p = 0.008). It took 201 seconds instead of 118. Sol alone raised 6 false alarms, and the helper 4 of the same ones. Another session of Opus compared these paragraphs with the law: five are right but worded loosely, and one may be a real fault that nobody had planned. Only Sol alone saw that one. We did not test the questions there.

<details>
<summary>All rounds on the 6 letters with 35 faults and the 2 lists of 40 rules</summary>

| Who | Found and put right | False alarms | Cost each | Time each |
|:---|---:|---:|---:|---:|
| Opus alone | 97.9% | 1 | $0.687 | 131 s |
| Opus with Fazan | 100% | 0 | $0.451 | 89 s |
| `/fazan`, version 1, medium effort | 93.3% | 1 | $0.028 | 140 s |
| `/fazan`, version 2, low effort, first run | 92.2% | 2 | $0.015 | 82 s |
| `/fazan`, version 2, second run | 92.2% | 0 | $0.016 | 82 s |
| `/fazan`, version 3, the audit shows more of the law, first run | 91.8% | 0 | $0.017 | 96 s |
| `/fazan`, version 3, second run | 97.9% | 1 | $0.016 | 108 s |
| `/fazan`, version 4, with the judge | 100% | 0 | $0.058 | 106 s |

Each of the 8 counts the same, whatever its number of faults. A fault counts when the paragraph is named and the right value given. All numbers are in [`evals/results/sealed`](../evals/results/sealed/scores.json).

</details>

## Finding official documents

**Haiku went from 5 to 12 of 12 documents, and Luna from 9 to 11.** The other five found the same number with and without Fazan.

The questions are in [`evals/discovery_cases.md`](../evals/discovery_cases.md). They describe 12 documents without naming them.

Without Fazan, Haiku missed the facts of five documents. Sol gave a wrong document for the report on Moyale on both sides.

<details>
<summary>All numbers: 12 questions in three sessions a side</summary>

| Model | All three | Facts | Document | Quote | Time | Output tokens | Read tokens | Cost | With search fees |
|:---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Opus 5.6 | 12/12 | 12 | 12 | 12 | 221 s | 24,588 | 1,049,562 | $1.69 | $1.69 |
| Opus 5.6 + Fazan | 12/12 | 12 | 12 | 12 | 196 s | 16,813 | 907,569 | $1.54 | $1.54 |
| Sonnet 5.6 | 12/12 | 12 | 12 | 12 | 226 s | 31,624 | 1,539,358 | $0.99 | $0.99 |
| Sonnet 5.6 + Fazan | 12/12 | 12 | 12 | 12 | 174 s | 18,268 | 1,248,253 | $0.84 | $0.84 |
| Haiku 5.5 | 5/12 | 7 | 7 | 5 | 585 s | 158,224 | 5,928,782 | $0.62 | $0.62 |
| Haiku 5.5 + Fazan | 12/12 | 12 | 12 | 12 | 310 s | 39,208 | 2,778,804 | $0.14 | $0.14 |
| GPT-6.2 Sol | 11/12 | 12 | 11 | 12 | 353 s | 11,625 | 1,948,940 | $0.61 | $0.80 |
| GPT-6.2 Sol + Fazan | 11/12 | 12 | 11 | 12 | 326 s | 10,425 | 1,667,388 | $0.55 | $0.66 |
| GPT-6.3 Astra | 12/12 | 12 | 12 | 12 | 350 s | 8,733 | 893,744 | $1.02 | $1.26 |
| GPT-6.3 Astra + Fazan | 12/12 | 12 | 12 | 12 | 247 s | 6,095 | 939,825 | $1.07 | $1.15 |
| GPT-6 Luna | 9/12 | 12 | 11 | 10 | 293 s | 10,257 | 1,717,954 | $0.04 | $0.18 |
| GPT-6 Luna + Fazan | 11/12 | 12 | 11 | 12 | 396 s | 13,106 | 1,944,813 | $0.04 | $0.08 |
| Gemini 4 Neon | 12/12 | 12 | 12 | 12 | 456 s | 35,959 | 1,665,669 | $1.32 | $2.12 |
| Gemini 4 Neon + Fazan | 12/12 | 12 | 12 | 12 | 386 s | 31,255 | 1,855,184 | $1.39 | $1.49 |

</details>

## Applying the law on a given date

**Haiku went from 20 to 28 of 31.** This time the facts got better too, from 23 right to 30. **Neon went from 26 to 31**, nearly all of it from exact quotations. Opus, Sonnet, Sol and Astra had 30 or 31 on both sides: most of these laws are well known, and web search was enough.

The questions are in [`evals/dated_law.md`](../evals/dated_law.md).

**Luna went from 26 to 23**, which can be chance. In December it had only 16 with Fazan, because it joined sentences into one quotation: see [Luna after a correction](#luna-after-a-correction).

Can a company be founded with one euro on a day in October 2022? A special form had allowed it since 2013. Opus and Neon said no without Fazan and yes with it. Haiku and Luna said no on both sides.

<details>
<summary>Which of the 31 questions went differently</summary>

| Model | Right only with Fazan | Right only without | Never right |
|:---|:---|:---|:---|
| Haiku 5.5 | Warranty on a washing machine; Late train; Austrian judgment in Portugal; Asset-referenced tokens; USB-C on laptops; Deforestation dates; Flaw in a connected toy; Subsidiary protection; VAT on an e-book | Contract without a chosen law | Refugee Convention, 1951 limit; One-euro company |
| Gemini 4 Neon | High-risk AI system; Refugee Convention, 1951 limit; VAT on an e-book; One-euro company; Attempt to settle | – | – |
| GPT-6.3 Astra | Subsidiary protection | – | – |
| Opus 5.6 | One-euro company | Phone at the wheel | – |
| GPT-6 Luna | Appeal in an old procedure; Support for disabled adults | Late train; High-risk AI system; Single electronic archive; Refugee Convention, 1951 limit; Minimum wage | Phone at the wheel; One-euro company; Visa for remote work |

Sonnet and Sol had all 31 right on both sides.

</details>

<details>
<summary>All numbers: 31 questions in eight sessions a side</summary>

| Model | All three | Facts | Document | Quote | Time | Output tokens | Read tokens | Cost | With search fees |
|:---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Opus 5.6 | 30/31 | 30 | 30 | 30 | 635 s | 57,712 | 1,958,085 | $4.14 | $4.14 |
| Opus 5.6 + Fazan | 30/31 | 31 | 31 | 30 | 547 s | 44,332 | 2,095,582 | $4.59 | $4.59 |
| Sonnet 5.6 | 31/31 | 31 | 31 | 31 | 550 s | 64,399 | 1,915,978 | $1.90 | $1.90 |
| Sonnet 5.6 + Fazan | 31/31 | 31 | 31 | 31 | 593 s | 51,271 | 2,879,441 | $2.24 | $2.24 |
| Haiku 5.5 | 20/31 | 23 | 24 | 22 | 919 s | 214,268 | 6,989,464 | $0.57 | $0.57 |
| Haiku 5.5 + Fazan | 28/31 | 30 | 29 | 28 | 1,109 s | 140,169 | 8,914,036 | $0.30 | $0.30 |
| GPT-6.2 Sol | 31/31 | 31 | 31 | 31 | 799 s | 26,567 | 3,077,793 | $1.10 | $1.42 |
| GPT-6.2 Sol + Fazan | 31/31 | 31 | 31 | 31 | 939 s | 30,479 | 5,281,357 | $1.46 | $1.57 |
| GPT-6.3 Astra | 30/31 | 30 | 31 | 30 | 616 s | 14,711 | 1,406,316 | $1.83 | $2.20 |
| GPT-6.3 Astra + Fazan | 31/31 | 31 | 31 | 31 | 681 s | 16,221 | 2,503,998 | $2.96 | $3.09 |
| GPT-6 Luna | 26/31 | 29 | 30 | 26 | 494 s | 18,313 | 2,218,340 | $0.06 | $0.29 |
| GPT-6 Luna + Fazan | 23/31 | 27 | 28 | 24 | 820 s | 29,294 | 2,888,358 | $0.07 | $0.13 |
| Gemini 4 Neon | 26/31 | 30 | 30 | 26 | 728 s | 63,007 | 1,653,654 | $2.18 | $3.93 |
| Gemini 4 Neon + Fazan | 31/31 | 31 | 31 | 31 | 1,028 s | 101,860 | 3,802,965 | $3.65 | $3.65 |

</details>

## Luna after a correction

Fazan's instructions told an agent to "quote more" when a quotation did not carry every point of a sentence. We think Luna took that for an order to put several passages into one quotation. Now they say: one quotation is one unbroken passage, and two passages are never joined.

On 1 January 2027 Luna and Haiku answered all 43 questions with Fazan again, twice. The questions and the scoring were the same. The side without Fazan is still that of 29 December.

| Right answers | Without Fazan | With Fazan, 29 December | First new run | Second new run |
|:---|---:|---:|---:|---:|
| Luna, documents (12) | 9 | 12 | 11 | 11 |
| Luna, dated law (31) | 26 | 16 | 25 | 23 |
| **Luna, all 43** | **35** | **28** | **36** | **34** |
| Haiku, documents (12) | 5 | 12 | 11 | 12 |
| Haiku, dated law (31) | 20 | 28 | 27 | 26 |
| **Haiku, all 43** | **25** | **40** | **38** | **38** |

**Luna stopped joining sentences.** In December it had joined sentences from two places into one quotation 13 times with Fazan, and once without. The question asks for one sentence, word for word, so these count as wrong. On dated law, 11 of its wrong answers on 29 December had only exact sentences, but not in one piece. In each new run it was one.

**Fazan does not make Luna better at these laws.** Its facts were right 28 and 27 times, against 29 before. In one session of the second run it did not use Fazan at all. Once it was warned that a date had been moved by a later law, and gave the old date all the same.

What this does not show:

- **The gain in all right answers can be chance.** Against the old version Luna won 12 questions and lost 4 in the first run (p = 0.08), and won 10 and lost 4 in the second (p = 0.18). Haiku won 1 and lost 3, then won none and lost 2.
- **We chose the correction after we had seen these questions fail.** Between the two runs we changed the instructions once more, because Haiku had cut two quotations too short. New questions would be a better test.
- **Two answers of the second run that count as wrong quote the official English text of the 1967 Protocol.** The scoring only knows the Spanish one. We left it so, to keep the numbers comparable.
- **The second run found one more fault.** Without a day, `fazan law eu text` printed the first version of an amended act and did not warn. It warns now. No run was made after that.

The figures and tables on this page show the second new run for Luna, and 29 December for all other models, Haiku included.

## Cost and time

**Without search fees, only Haiku got cheaper with Fazan**: 63% less. The other six cost 5 to 44% more. An agent with Fazan reads the instructions of the tool and more of the law.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../assets/bench-cost-dark.svg">
  <img src="../assets/bench-cost.svg" width="720" alt="Cost of all 43 questions with Fazan, compared with the same model without it. AI tokens only: Haiku 63% less, Opus 5%, Sonnet 7%, Sol 17%, Astra 41%, Neon 44% and Luna 11% more. With web search fees: Haiku 63%, Luna 56% and Neon 15% less, Sol 0.3%, Opus 5%, Sonnet 7% and Astra 23% more.">
</picture>

*Figure 3. All 43 questions together, at list prices. Half the cost and double the cost are equally far from 0.*

**Search fees can turn this around.** The price lists of OpenAI and Google also name a fee for each web search, and the models search much less with Fazan: Neon 125 times without it on dated law, and not once with it. With these fees Neon cost $3.93 without Fazan and $3.65 with it. We do not know whether a subscription counts them, so the tables show both.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../assets/bench-time-dark.svg">
  <img src="../assets/bench-time.svg" width="720" alt="Time with Fazan, compared with the same model without it. 12 documents: Haiku 47%, Astra 29%, Sonnet 23%, Neon 15%, Opus 11% and Sol 8% less, Luna 35% more. 31 law questions: Opus 14% less, Sonnet 8%, Astra 11%, Sol 18%, Haiku 21%, Neon 41% and Luna 66% more.">
</picture>

*Figure 4. Finding documents was mostly faster with Fazan, and law questions mostly slower. The documents took only three sessions a side, too few to prove that Fazan is faster there.*

## How sure is this?

Each question ran once a side. We compared question by question, and for cost and time session by session, with exact paired tests.

| What | Result | Could it be chance? |
|:---|:---|:---|
| Haiku, documents | 7 won, 0 lost | p = 0.016 |
| Haiku, dated law | 9 won, 1 lost | p = 0.021 |
| Luna, dated law | 2 won, 5 lost | p = 0.45: not shown |
| Neon, dated law | 5 won, 0 lost | p = 0.06: not shown |
| Right answers of the other models | at most 3 questions apart | not shown |
| Cost on dated law, tokens only | Haiku cheaper; Sol, Astra and Neon dearer | p = 0.008 to 0.031 |
| Cost on dated law, Opus, Sonnet and Luna | $0.06, $0.04 and $0.001 more for each session | p = 0.055, 0.07 and 0.32: not shown |
| Cost on dated law, with search fees | Haiku and Luna cheaper, Astra dearer, Sol and Neon the same | p = 0.008 to 0.031 for the first three |
| Cost and time on documents | mostly less with Fazan | three pairs of sessions can never show it |

A low p means that chance alone would rarely do this. These are many tests at once, and questions in one session are not independent. If a whole session counts as one unit, no gain or loss in right answers is shown for any model. Haiku also gained in the two earlier rounds, which makes its gain more believable.

## Limits

- **Few questions, and many easy ones.** 15 of the 31 dated questions name the act by its number, and "no" is the right word in 17 of the 23 answers that are a yes or a no. Strong models have no room to get better here.
- **Only some places.** Spain, the EU, the Council of Europe, the UN, Ireland, a sea tribunal and country reports. The other countries that Fazan reads were not tested.
- **The questions and answers are public.** The sessions could not open this project's pages, and no log names the answer files. We cannot see everything that a provider's own search tool reads.
- **We chose steady sites.** So this does not show how a tool copes with a site that is down.
- **Not measured:** false statements in the explanations, whether a quotation proves its claim, and how often `fazan compare` misses a change.

## Repeating a whole case

This is an older test, from 25 December, with Sonnet 5.6. Three cases ran twice a side. Both sides gave the same main answer, and all six answers written with Fazan passed `fazan check`.

| Case | Without Fazan | With Fazan |
|:---|---:|---:|
| 14-day return | 7 and 8 s | 31 and 37 s |
| Madrid lease | 80 and 315 s | 105 and 119 s |
| Letter audit | 100 and 103 s | 43 and 52 s |

The 14-day return cost $0.04 without Fazan and $0.14 to $0.15 with it.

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
| Work on a cheap model | Haiku with Fazan passed 40 of 43 questions for $0.44. Without it, 25 for $1.19. Luna did about the same: 34 for $0.11 against 35 for $0.09 |
| Checking a letter with `/fazan` | All 82 planted faults found in 14 letters, for $0.07 a letter. Opus alone found 81, for $0.52 |
| A hard question with `/fazan` | 45 of 48 right for $0.04 each. Opus alone had 48, for $0.44 each, in less time and with the deciding sentence more often |
| Finding a document in a specialist register | The two cheapest models found 12 and 11 of 12 with Fazan, and 5 and 9 without. The strong ones found them anyway |
| A saved copy, checked quotations and dates | Only the Fazan side has them. The figures above do not count this |
| Well-known laws and quick questions | A strong model with web search is as good, and mostly costs less |

- **It does not check the reasoning.** `fazan check` compares words and dates. It cannot tell whether a conclusion follows ([earlier measurements](research/measurements.md)).
- **It does not pass human checks.** Where a court asks for one, you download the file yourself.

## How it was done

- **Same conditions.** Every session was new, in an empty folder, at medium effort, with up to four questions. Our own instructions, plugins and hooks were hidden from both sides, and Fazan from the side without it. The side with Fazan got one more line: use Fazan and its skills.
- **Sites first.** Before and after each run a program checked that every document needed was there. Once the EU's document service did not answer; that set of questions waited, on both sides. No session was disturbed or cut off.
- **Scoring without Fazan.** The official texts come from a plain download. Fazan's code still compares the words.
- **Rules before results.** The rules for repeats, limits and invalid sessions were written down before the run, in [`evals/README.md`](../evals/README.md). Nothing in the answers or the scoring was changed after we saw these results.
- **Time** is the sum of the sessions. Several models ran at once, and all Fazan sessions together wait their turn at each site, so the times with Fazan are rather too long.
- **Cost** is the list price. Claude Code reports its own; the others are counted from tokens.

**Earlier rounds.** The first, on 26 December, had other conditions: some documents were already on the computer, which made both sides look faster, and our own settings shortened what the agents read. Five questions have been replaced since, four of them because their sites were unsteady. In a round on the morning of 29 December three sites were down, and we repeated one set of questions only with Fazan. That was unfair, so we do not use it. The numbers of these rounds cannot be compared with the ones above. They are in [`evals/results`](../evals/results).

To score the answers again, run the tests again, or draw the figures again:

```bash
uv run --frozen python evals/run_models.py OUT haiku         # shows the plan and its cost, starts nothing
uv run --frozen python evals/run_models.py OUT haiku --go    # needs bubblewrap and a login for the agent
uv run --frozen python evals/run_models.py OUT collect       # scores what is finished
uv run design/benchmarks.py
```

Fazan gives legal information, not legal advice. Quotations and dates in Fazan runs were checked by program.
