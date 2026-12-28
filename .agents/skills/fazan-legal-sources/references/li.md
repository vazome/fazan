# Law of Liechtenstein (Lilex)

Acts, the constitution and ordinances, in German, from the site of the government's legal service.

```bash
fazan search --in li Jagdgesetz                       # words of the title, or an abbreviation such as ABGB
fazan compare li/1921.015 7
fazan law li text li/1003.001 --article "§ 1090 Art. 1" --as-of 20180101
```

- **The number** is the year and number of the act in the gazette: `li/1921.015` for LGBl. 1921 Nr. 15. That way of writing works too, and so does an address on `gesetze.li`. An Austrian state writes the year last (LGBl. Nr. 15/1921): that is another law.
- **A provision** is `7`, `"Art. 7"`, `19a`, `"§ 546"` or `Einleitung`. The civil code holds articles inside a paragraph: `"§ 1090 Art. 1"`. A bare `"Art. 1"` is then refused, with the names to choose from.
- **Rules of later acts** stand at the end of a law: `"LGBl. 2025 Nr. 15"` gives those of one act, `"LGBl. 2025 Nr. 15, Art. 2"` one article.
- **Old acts taken from Austria**, such as the civil code, have numbers like `li/1003.001`. Search for the name. The words differ from the Austrian ones: never quote the Austrian code for Liechtenstein.
- **`text of the act since`** is the first day of that version of the whole act, not of the provision.
- **"the act started in steps":** the last article of the act gives this article a later day. Until then its words are not proven: read that last article.

## What stops you, and why

- **"has no version of the act this old":** of many older acts the site keeps versions only from about 2008. The act was in force before, with words that you do not get here. Look in the gazette of the time.
- **A version that nobody entered:** the site lists some versions and shows a page called "Platzhalter". The tool never uses the version beside it.
- **"has not worked this act in yet":** a gazette of the last months changes the act, and there is no version with it. Open it, and read what it changes and when it starts.
- **"shows no rule on its start or on older cases that a program can read":** open the gazette at the address given, and read its last provisions.
- **"no footnote of Lilex names an act that changed them":** the words differ, and the notes do not say why. Look at the list "LGBl/Materialien" on the page of the act.

## Rules and notes

- The rules come from the end of the law and from the acts that the footnotes of your provision name. A footnote names only the last change of a paragraph, so the tool also reads the versions between your dates.
- Lines marked `Lilex note, not law` are the footnotes of the editors.
- The site says that the consolidated text is for information and has no legal effect. Only the Landesgesetzblatt counts.

## What it does not cover

- Decisions of the courts of Liechtenstein, and what the Staatsgerichtshof did to a provision.
- Treaties, and which EEA acts apply. For EEA law see the EFTA Court in [international.md](international.md).
- Pictures, forms and annexes that are only a PDF.
