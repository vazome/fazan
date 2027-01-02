# What was measured, and what others found

All of it on 23 to 25 December 2026, with invented cases. Runs were few and most were graded by an AI model, never by a lawyer. The raw answers are not in this repository.

## Our own tests

| Question | Result | What it does not show |
|---|---|---|
| Thirteen dated questions | 13 of 13 right | Web search alone also got 13 of 13 with the stronger model, 12 of 13 with the other. We wrote the questions and repaired the tool on them |
| Find the right document without its name, 10 questions | Every question right | The same |
| Web search alone, 30 fresh simple questions | 28 of 30 right | These questions are too easy to show a gain from Fazan. The large test was stopped for that reason |
| Five new answers written with Fazan | Main conclusion and main date right in all five. Wrong or misleading side statements in four. Something useful missing in all five, mostly the next remedy with its deadline | Five answers, one grader |
| Does the quotation prove the sentence beside it? | 116 of 255 deciding sentences (45%). The target was 65%: missed. 205 of 255 (80%) if you open the linked article | The rules were changed afterwards, see below |
| Second reader | Found 20 of 20 planted errors, questioned at most 3 of 20 correct sentences | One run; planted errors are cleaner than real ones |
| `fazan check` alone | Stopped 8 of 27 planted errors | Before the present warnings were added |

**29 December 2026, the large test:** 43 questions with known answers, seven models, with and without Fazan, scored by program. Fazan helped the cheap model Haiku a lot, made GPT-6 Luna worse at quoting (corrected on 1 January 2027: now about the same as without Fazan), and did not make strong models more right on well-known laws. See [the benchmark results](../benchmarks.md).

The limit of 10 to 25 quoted lines in the part "The words of the law" came after the small test below.

**A small second test:** the instructions now ask for that part, outside the length limit, and for six checks of what the five answers got wrong. Two of the five answers were written again this way. 135 of 148 deciding sentences (91%) were then proved by their quotation; the same two answers had 27 of 79 (34%) before. No wrong rule or date was found, but one quotation gave the question put to a court as its ruling. The gain has a price: more than 4,000 words an answer instead of about 870. Two answers, one grader, and questions the writer already knew: this shows that the form can work, not how good new answers are.

**Lessons**

- The check proves that words and dates are right. It does not prove a conclusion, and it cannot see what is missing.
- A tight length limit made it worse: fewer words left fewer quotations.
- `PASSED` said too much, because false answers passed. The result line now says what was counted.
- `SAME WORDING` does not mean that the rule applied. Outdated and suspended articles are now marked.

## Tokens

One article compared with `fazan compare`, against the page of the whole act as clean text (no HTML, menus or scripts). Counted on 25 December 2026 with the `o200k_base` tokenizer; other models count a little differently.

| Law | Whole act | `fazan compare` |
|---|---|---|
| Spanish consumer act, art. 102 | 112,457 | 425 |
| Spanish tenancy act, art. 9, on two dates with different wording | 51,648 | 5,795 |
| UK Consumer Rights Act 2015, s. 20 | 136,924 | 1,025 |

- The consumer act is the best of the three. An agent that opens only the page of the UK section reads 2,744 tokens, against 1,025.
- The skills have a cost of their own: about 5,700 tokens for the two that most questions load, and more for the notes on each source.
- **Whole runs:** finding 12 documents took Opus 16,813 output tokens with Fazan and 24,588 without. On dated law it read about as much either way: 2.1 million tokens with Fazan and 2.0 without. Most other models read more with it. See [the benchmark results](../benchmarks.md).

## Search by meaning

On 1 January 2027 we tried whether vectors (numbers that stand for the meaning of a text) find a Spanish article better than its words do. 140 questions in everyday words, over 453 acts. The share with the right article among the first five:

| Who wrote the search words | Word search | Vectors | Both joined |
|---|---:|---:|---:|
| Nobody: the question itself, in Spanish | 26% | 41% | 36% |
| Nobody: the question itself, in English | 4% | 38% | – |
| Haiku 5.5 | 61% | 52% | 59% |
| Opus 5.6 | 89% | 88% | 89% |

- **Vectors help a person who types a question** (p = 0.003). A model that writes the words of the law does better without them, and joining both changed nothing that we can measure.
- **They are heavy.** The smallest model took 9 seconds and 1.4 GB of memory for one search in a third of these acts. The word index took 0.04 seconds and 18 MB for all.
- **So Fazan has no vectors.** `fazan find` takes words that the agent writes, and asks the BOE.
- **The day matters more.** On 40 questions about little-known articles that had changed, asked twice, Opus gave the right answer with the right article 12 times of 80 from memory, and 63 times with a search that knows the day.

Weak points: small vector models only, because two larger ones were too slow here. Spanish law only. The questions were written by a model that had seen the article. The index held 453 acts of more than 12,000, and nobody had web search in this test.

## The last review

One reviewer tried to get wrong answers past the tool and found 13 ways. All are closed, with tests in [test_gate.py](../../tests/test_gate.py). Among them: a law that had not started yet, a quotation that had moved to another date, articles that do not exist, another EU version than the one asked for, hidden words in a PDF. **Nobody has reviewed the corrections themselves.**

## Outside research

Recent papers, mostly not yet reviewed by other experts, read in part. None tests Fazan.

- **Real quotations are not enough.** In a 2026 study of medical questions, one model gave a real quotation for 98.0% of its claims, and [37.1% were fully supported by it](https://arxiv.org/pdf/2609.15964).
- **Choosing the version by date first helps.** On 113 German questions under older law: [64% right with web search, 79 to 81% with law filtered by date](https://arxiv.org/pdf/2605.23497).
- **Transitional rules matter more than changed amounts:** [LexTemporis](https://arxiv.org/pdf/2611.24055). It also shows why people who grade their own work score it too high.
- **Links create trust that readers do not test.** People checked a citation in [9.77% of the answers that had one](https://arxiv.org/pdf/2501.01303).
- **A model should advise and not decide.** In one legal system it found [87.5% of the doubtful claims, and 80% of its warnings were right](https://arxiv.org/pdf/2609.10293). Forcing rewrites until the model was satisfied cost 22.7 points of accuracy.
- **A limit in the program works, a sentence in the instructions only partly:** [study of seven agents](https://arxiv.org/pdf/2610.06191).
- **Short skills written by people help:** success rose [from 33.9% to 50.5%](https://arxiv.org/pdf/2602.12670), on technical tasks.
- **No evidence about people.** We found no trial with people who have a legal problem. In a large medical one, [those using an AI chose no better](https://pmc.ncbi.nlm.nih.gov/articles/PMC12920132/).
