# Laws of Swiss cantons

Acts, ordinances and decrees of 20 cantons, on the dates of a case. Tax, building, police, school and court organisation are mostly cantonal law. **Not here: federal law ([ch.md](ch.md)), rules of the communes (only Basel-Stadt has some), and rulings.** Say in the answer what you did not look into.

```bash
fazan search --in ch-be Steuergesetz              # words of the title, in German; then in French or Italian where the canton has it
fazan compare ch-be/661.11 42
fazan law ch-be text ch-be/661.11 --article 42 --as-of 20230601 --lang fr
```

- **The number** is the code of the canton and the number in its collection. An address of a law on the site of the canton works too.
- **A provision** is `42`, `"§ 62ter"` or `T1-1`. A paragraph gives the whole provision. A repealed provision can stand in a range (`Art. 80–82`): ask for `81`.
- **Languages:** `fazan compare` reads the German text, and says so when there is another. For French (Bern, Fribourg, Valais) or Italian (Graubünden): `--lang` with `fazan law ... text` or `applicable`.
- **Genève** has only today's text: [ch-ge.md](ch-ge.md).
- **Not read:** Schwyz, Vaud, Neuchâtel, Jura, Ticino. `fazan sources find "<canton>"`, and tell the user.

## What stops you, and why

- **"is only a PDF":** the texts from before the canton changed its system. The comparison is then not known, which is not the same as unchanged. Open the PDF named there and compare by eye.
- **"the first text in the collection is of ...":** older law is not there at all.
- **`text of the act since`** is the start of the version of the whole act, not of the article. The notes under an article list its changes, with the day of the decision and the first day.
- **"the act started in steps":** the last article, or the order of the government printed behind it, gives this article a later day. Until then the answer is `NOT KNOWN`: read it.
- **"a change was decided after ... with effect from before it":** cantons change tax acts backwards. The words shown are those that count now for that day, not those that stood in the law on it. Say so.
- **"was that of different acts":** a new act often takes over the number of the old one. Article 5 of both can be about different things.
- **"formlos berichtigt":** the editors corrected the text without an act. The corrected words are the ones shown.
- **"the oldest text of the collection is dated from the start of the act":** such a text can hold later changes without a day.
- **"what the acts behind these changes say about older cases was not read here":** the transitional rules of the act itself are printed. Those of a changing act are often only in its own PDF: open the address.
- **Annexes** are PDFs, among them many tariffs. In Zürich they stand in the file of the act and are read.

## The cantons

The year is the one of the first readable text of the tax act on 27 December 2026. It differs from act to act.

## Bern

- `ch-be/661.11` + `20`; readable texts of the tax act since 2016.
- The German and the French text bind equally. `--lang fr` gives the French one.
- Transitional rules of later acts stand at the end as `T1-1`, `T2-1` and so on.

## Aargau

- `ch-ag/651.100` + `45`; readable texts of the tax act since 2010.
- The electronic text is the binding one since 1 January 2012. The tariffs of the tax act are annexes, which are PDFs.

## Basel-Stadt

- `ch-bs/640.100` + `19`; readable texts of the tax act since 2011.
- The rules of the communes Riehen and Bettingen and of the City are here too: `ch-bs/RiE-440.100` for "RiE 440.100", with a dash in place of the space.

## Basel-Landschaft

- `ch-bl/331` + `62`; readable texts of the tax act since 2011.
- For old acts the collection gives a reprint as the start ("in Kraft seit 2009" for an act of 1974). A day between the two is told as not known.

## St. Gallen

- `ch-sg/811.1` + `45`; readable texts of the tax act since 2013.
- The canton writes "in Vollzug" where others write "in Kraft". The transitional rules of later acts stand behind the last article and are printed as `End of the act, part 1` and so on.

## Zürich

- `ch-zh/631.1` + `26`; PDFs since 2003, older texts are web pages that are not read. Write `"§ 17 a"` as the canton does, or `17a`; an annex is `"Anhang 1"`.
- The collection has a new text of an act only with a quarterly supplement. **`text of the act since`** is the day of the supplement.
- **"lacks a change that the next one dates before that day":** the change started between two supplements. Read the text named there.
- **"the first day of the text ... is not certain":** the site gave a file whose pages name another supplement. It does so for the constitution from April to December 2022.
- **"the words of the PDF cannot be put in order":** a table or a fraction. Open the PDF.
- A change that a second one replaced before the next supplement leaves no trace in the texts. For a day in the middle of a quarter, look in the official collection (OS) too.
- `[¬]` stands where a line ends inside a word and nothing tells whether the word has a hyphen. Look at the PDF before you quote it.
- The numbers of the paragraphs are not printed in texts before about 2006, though laws cite them.

## Glarus

- `ch-gl/VI-C.1.1` + `34`; readable texts of the tax act since 2013.
- The canton cites `VI C/1/1`. Here the number is written as in the address of the law: `ch-gl/VI-C.1.1`.

## Graubünden

- `ch-gr/720.000` + `36`; readable texts of the tax act since 2014.
- The collection has no legal effect: the text in the Kantonsamtsblatt counts. German and Italian are read, the Romansh text is not.
- The editors correct texts often without an act. Only the last text of a version is read, and a note says so.

## Luzern

- `ch-lu/620` + `42`; readable texts of the tax act since 2016.
- Numbers can end in a letter: `ch-lu/300a`.

## Solothurn

- `ch-so/614.11` + `43`; readable texts of the tax act since 2011.
- Provisions are `§ 22bis`, `§ 22ter` and so on.

## Thurgau

- `ch-tg/640.1` + `34`; readable texts of the tax act since 2013.
- Older law is in the archive of the canton, which is not read here.

## Valais

- `ch-vs/642.1` + `29`; readable texts of the tax act since 2018.
- The German and the French text bind equally. `--lang fr` gives the French one. The building act of 2025 took over the number of the one of 2016.

## Fribourg

- `ch-fr/631.1` + `36`; readable texts of the tax act since 2018.
- The French and the German text bind equally. `--lang fr` gives the French one. Where the two collections differ, the Amtliche Sammlung (ASF) counts.

## Appenzell Ausserrhoden

- `ch-ar/621.11` + `35`; readable texts of the tax act since 2011.
- Tables for the "kalte Progression" are annexes, which are PDFs.

## Appenzell Innerrhoden

- `ch-ai/640.000` + `35`; readable texts of the tax act since 2017.
- Provisions are `Art. 12bis`, `Art. 12ter` and so on.

## Zug

- `ch-zg/632.1` + `30`; readable texts of the tax act since 2012.
- Some annexes have a number of their own, such as `ch-zg/925.11-A1`.

## Schaffhausen

- `ch-sh/641.100` + `35`; readable texts of the tax act since 2024.
- The texts begin in 2024 in the act tested, so a comparison with an older day stays incomplete.

## Nidwalden

- `ch-nw/521.1` + `35`; readable texts of the tax act since 2021.
- The texts begin in 2021 in the act tested.

## Obwalden

- `ch-ow/641.4` + `35`; readable texts of the tax act since 2013.
- Only the acts in the chronological collection are binding.

## Uri

- `ch-ur/3.2211` + `45`; readable texts of the tax act since 2025.
- The texts begin in 2025 in the act tested, so nearly every older day stays incomplete. A provision is an `Artikel`.
