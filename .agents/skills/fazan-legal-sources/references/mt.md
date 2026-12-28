# Law of Malta (legislation.mt)

The chapters of the Laws of Malta and the subsidiary legislation, each as it stood on a day, from about the end of 2020. The tool reads the English text. The Maltese one is official too.

```bash
fazan search --in mt "employment"          # words of the title, or the number of a chapter
fazan compare mt/cap/452 36
fazan law mt text mt/sl/452.95 --article 3
```

- **The number:** `mt/cap/452` for chapter 452, `mt/sl/452.95` for subsidiary legislation, or the address on `legislation.mt`. `Cap. 452, Laws of Malta` works. `Cap. 452` alone does not, because Hong Kong counts its laws in the same way.
- **An article** is `36`, `66B`, `"art. 4"`, `"reg. 3"` or `"First Schedule"`. In `36(1)` the 1 is a sub-article, and the tool shows the whole article.

## What a comparison proves

- **Before the first version**, often December 2020 or early 2021, the words are not known: `CHECK`. The site itself shows its first version for older days too, so do not take that page for the law of the time. Look for the act in the Government Gazette.
- **The day of a version can be too old.** Some regulations have one text dated 2010 that already holds changes of 2014. The tool counts such a text from the newest act named in it, and tells it as an open point. Older days block.
- **The notes in the margin** (`XX.2022.3.` is article 3 of Act XX of 2022) tell which acts changed an article. The tool opens those of the last years.
- **`text of the act since`** is the day of the version. The words can be older.
- **Not yet in force:** a footnote that says so blocks the article. A chapter that is only partly in force blocks as a whole, because the site does not say which part.
- **A change of the last days** can be missing: the site says that it works changes in within some days. This is told as an open point.

## Rules on older cases

The tool prints the articles of a changing act that speak of its start or of older cases. It leaves out articles that put words into another act. When it prints none, open the act: it is an open point. `started by Legal Notice 7 of 2023` behind the name of an act means that a notice set the day: read the notice.

## What it does not cover

- **Judgments:** they are at eCourts. Say in the answer that they were not searched.
- **Footnotes of a whole title or sub-title** stand only beside the articles on the same page.
- **Schedules** come line by line, and forms and tables lose their columns.
- **Acts as they were passed**, legal notices and bye-laws: open them on the site.
