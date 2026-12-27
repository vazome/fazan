# Norwegian law (Lovdata's free files)

Acts and central regulations (`forskrifter`) in force, in Norwegian, with **today's text only**. Earlier wordings are a paid service of Lovdata.

```bash
fazan search --in no arbeidsmiljø                      # words of the title, or a short name such as arbeidsmiljøloven
fazan compare no/lov/2005-06-17-62 14-9
fazan law no text no/lov/2005-06-17-62 --article 14-9
```

- **The number** is the kind and the day of the act, then its number: `no/lov/2005-06-17-62`, `no/forskrift/2011-12-06-1355`. `LOV-2005-06-17-62` and an address on `lovdata.no` work too. Old acts have no number: `no/lov/1814-05-17`.
- **A provision** is `14-9`, `"§ 5-8 a"` or `"art 8"`. An act can hold several treaties with an article 8: the tool then lists the names to ask with, such as `emkn/a8`.
- **The text is consolidated.** The act itself is the one in Norsk Lovtidend.

## What a comparison proves

Under each provision Lovdata names the acts that changed it, mostly with the day each one started. So today's words are proven back to the last change, and `same` can be true back to that day. Before it the answer is `NOT KNOWN`: the older words are not here.

- **A change without a day** (`Endret ved lov 15 juni 2007 nr. 21.`) blocks for ten years after the act. After that it counts as started, and an open point says so.
- **Changes still to come** (`Endres ved lov ...`, `Tilføyes ved lov ...`) stand in the notes. Once their day has come and the text does not have them, the tool shows no words.
- **`fra den tid Kongen bestemmer`:** the government sets the day later. See whether it has done so.
- **A temporary change that has ended leaves no trace** in the notes. Every answer has to say that it was not looked for.
- **The file has a day.** A change after it is missing. When the file is more than ten days old, the comparison is `NOT KNOWN`.

On 27 December 2026 the notes were compared with the acts in Norsk Lovtidend since 2001: 910 changes of single provisions with a known start. For each, the tool was asked for the day before. In 881 it gave no older words or knew of a later start. In 27 only a full stop in a heading had changed. The other 2 had not started yet.

## Older words

- The words before a change can stand in the act that made them, in Norsk Lovtidend: `https://lovdata.no/dokument/LTI/lov/2015-04-24-20`. Programs may not read the pages of `lovdata.no`: let the user open them, or use a browser that the user sees.
- Transitional rules (`overgangsregler`) of a changing act are not in the files. The tool names the acts that are up to three years older than the first date: open them.

## What it does not cover

- **Repealed acts.** They are not in the files.
- **Local regulations**, and acts that only change other acts.
- **Judgments.** Say in the answer that they were not searched. Decisions of the EFTA Court: [international.md](international.md).
