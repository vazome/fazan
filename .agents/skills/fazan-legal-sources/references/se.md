# Swedish law (open data of the parliament)

Acts and ordinances in Swedish, with **today's text only**. Repealed acts are there too, with their last text and the day of their end.

```bash
fazan search --in se anställningsskydd                 # words of the title
fazan compare se/1982:80 7
fazan law se text "SFS 1982:80" --article "7 §"
```

- **The number** is the one in Svensk författningssamling (SFS): `se/1982:80`.
- **A provision** is `7` or `"2 a §"`. In an act whose chapters number their sections anew, write the chapter first: `12:46` or `"12 kap. 46 §"`.
- **Is it official?** Only the act in Svensk författningssamling counts. The government offices make the consolidated text, and the parliament (Riksdagen) publishes a copy of it. Fazan reads that copy.

## What a comparison proves

A changed section ends with the act that changed it last: `Lag (2022:835).` The transitional provisions behind the text often say when that act started. Then today's words are proven back to that day. Before it the answer is `NOT KNOWN`.

- **When the start is not told,** the change blocks for ten years. After that it counts as started, and an open point says so.
- **An act that started in parts:** the latest of its days is taken, and an open point quotes the rule.
- **A new wording that is still to come** (`/Träder i kraft I:2027-01-01/`) stands in the notes, not in the text.
- **`NOT YET IN FORCE`:** the act was passed, and its start is still to come.
- **Only the last change is named.** A temporary change that has ended is not told. Every answer has to say so.

## Rules on older cases

The transitional provisions (`Övergångsbestämmelser`) of the act that changed the section last are printed, and those of other acts that name the section. They often keep the older words for older contracts or a later first day: SFS 2022:835 started on 30 June 2022 and is applied from 1 October 2022. Read them before you take today's words.

## What it does not cover

- **Older wordings**, and acts that only change other acts. The register of changes is on `rkrattsbaser.gov.se`; it did not answer programs on 27 December 2026.
- **Some annexes** ("Bilagan är inte med här"): open the act in Svensk författningssamling.
- **Judgments** are in the next section. A comparison does not name them.

## Swedish courts

```bash
fazan law courts search se 'hund "culpa in contrahendo"' --from 20150101    # words, and one phrase in quotes
fazan law courts text se "NJA 2020 s. 397"      # or "HFD 2024 ref. 4", "AD 2022 nr 55", "MIG 2009:21", a case number "T 4880-25"
```

- **What is there:** reports (`referat`) since 1981 and, since March 2025, the judgments of the highest courts. Most judgments of the lower courts are not there, so "no decision" does not show that there is none.
- **A report prints more than one court.** The district court and the court of appeal come first, with their own reasons, then often a draft by the court's clerk. Quote only what stands under "The court's own words". Words under "Court below, parties or a draft" are not the Supreme Court's, and those under "Separate opinion" are of single judges.
- **"Speaker not marked":** Fazan could not tell where the court begins, as in reports of the Labour Court (AD) and the environmental court (MÖD). Read around the words.
- **`identity: unconfirmed`:** many reports do not print their own number. It stands in the record of the courts, which is saved beside the text.
- **More than one decision** can have one case number. The command lists them, each with the long number to ask with.
- The summary is by the editors (`Sveriges Domstolar note, not law`). Whether a later decision departed from this one is not told.
