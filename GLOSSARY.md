# Glossary

The words the code uses for what it handles.

- **Act:** a law with a number Fazan recognises: whose law it is, the number as its source writes it, and which commands read it (`fazan/act.py`).
- **US state:** a row of `STATES` in `fazan/us_states_table.py`, with a reader of its own. The states share one module, `fazan/us_states.py`, which says in which ways a source can prove the words of a day.
- **Region:** a row of `REGIONS` in `fazan/regions.py`: a canton, a province, a Land or an Australian state, with laws of its own. One module reads all regions of a country that share a kind of source, and `au-qld` stands where the code of a country would.
- **Law facts:** what every saved law must state about itself: jurisdiction, official or not, in force or not. A file that leaves one out is not saved.
- **Official:** whether a text comes from the official source: yes, no or not known. For law and judgments only yes passes `check`.
- **Mark:** what the last brackets of a heading say about the wording below. A mark Fazan does not know blocks.
- **Note:** a line written by the editors of a source. It is never quoted as the law.
- **Changes missing:** amendments in force that a text does not hold yet. Not known also blocks. A text that only may lack one, because its publisher is some days behind or a change has no day of start, says so in `may_lack`, and the answer has to tell it (`completeness` in `fazan/stored.py`).
- **Receipt:** the last line printed for a saved file, one line of JSON: where it is, and whatever is not as usual (`fazan/receipt.py`). The whole record stands in `manifest.jsonl`.
- **Rules on time:** the transitional, final, additional and amending provisions of an act. `text --article` names those it did not print (`fazan/article.py`).
- **Comparison:** what a country found on one provision for the dates of a case (`fazan/applicable.py`).
- **Decision:** `same`, `choose` or `incomplete`. Made in one place, for every country.
- **Open point (gap):** something that could not be read, or that the reader has to judge. The answer has to deal with each one.
- **Lead:** a law named by a source that is not official. It shows where to look and is never evidence.
- **Publication:** a US document saved as it was published: a rule, a proposed rule, a notice, an order or a public law (`fazan/us_docs.py`). It never counts as the law of a day.
- **Finding:** what `fazan audit` tells about one citation (`fazan/audit.py`): wrong, read (the reader has to compare), unchecked, exact, or only named. `wrong` is said only of what a program can prove.
- **Register:** a list of provisions that somebody relies on, which `fazan watch` compares with an earlier day (`fazan/watch.py`). Each line of it is a **rule**.
- **Order:** the sentence of an amending act that says what becomes of an article: "in Article 30, paragraph 5 is replaced by the following". Its new words stand behind it in quotation marks (`fazan/eu_amending.py`).
- **Regime:** the rules by which one legal system counts a period (`fazan/deadline.py`).
- **Own fault:** an error in Fazan itself, exit code 6. It is never blamed on a site.
