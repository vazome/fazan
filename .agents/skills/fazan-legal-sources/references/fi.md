# Finnish law (Finlex)

Acts and decrees with a consolidated text, in Finnish, from the open data of the Ministry of Justice.

```bash
fazan search --in fi työsopimuslaki               # words of the Finnish title
fazan compare fi/2001/55 5:4
fazan law fi text fi/1995/481 --article 27 --as-of 20190301
```

- **The number** is `fi/`, the year, then the number: act 55/2001 is `fi/2001/55`. In old years several acts share a number, and Finlex adds one: the Criminal Code is `fi/1889/39-001`. The address of the act on finlex.fi works too.
- **A provision** is `27`, `"2 a"`, or `7:2` for chapter 7, section 2. `"7 luvun 2 §"` works too. When each chapter counts from 1, the tool asks for the chapter. A `momentti` gives the whole section. An annex is `"liite 1"`.
- **Search** goes by the words as they appear in the title, with their endings: `vuokrauksesta` appears in a title, `vuokraus` does not. Acts in force come first.
- **Pace:** one request every one and a half seconds. A comparison takes about ten seconds.

## How a date is found

Finlex keeps a version of an act for each act that changed it. Its number names the changing act, not a day: `20190127` is act 127/2019. The tool takes the version made by the newest act that had begun, and the days from the list of changes. A version can hold two wordings of a part, the newer one first: the note between them gives the day.

## What stops you, and why

- **"the words of ... are not known":** the versions begin around 2015, for many acts later. For an older day the tool shows the words only when neither the marks in the text nor the list of changes tells of a change since. Otherwise read the changing acts, from the newest back.
- **"different days":** the note in the text and the list of changes do not agree, often because a decree set the start later. Read the changing act.
- **"gives no single day for the start":** parts of a changing act began on days of their own, or the list has no day. Its rules in the comparison say more.
- **"the newest version of Finlex prints other words for this date":** the editors put a change they had left out of an older version into the later ones. The comparison is `incomplete`. Compare the two, and the changing act.
- **"this change is not in the text yet":** a newer act with the title of this one changes it, and Finlex has not worked it in. When it has begun, or gives no day, the comparison is `incomplete`. Open the act named.
- **"a part is an image":** road signs, forms and formulas. Open the page.
- **"was not in force on ...":** `text` gives no words for a day after the end of an act. For an old case name a day on which it was in force.

## Rules and notes

- The rules are the lines on entry into force that each changing act left at the end of the text. They often say which cases keep the older words ("sovelletaan ... sellaisena kuin se oli"). For a young act its own last sections are printed too.
- What another act says on the transition, such as one on putting a new code into force (`voimaanpanolaki`), is not found: search for it.
- Lines marked `Finlex note, not law` are written by the editors.

## What it does not cover

- **The authentic text** is the one in the statute book (`saadoskokoelma`). The consolidated text is informative.
- **Swedish** is equally valid. The tool reads the Finnish text only: for the Swedish words open the page.
- Acts without a consolidated text, collective agreements, the law of Åland, and judgments. Say in the answer that rulings were not searched.
