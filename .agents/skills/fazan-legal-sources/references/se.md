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
- **Judgments.** Say in the answer that they were not searched.
