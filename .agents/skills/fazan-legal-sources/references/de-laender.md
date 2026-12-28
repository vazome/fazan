# Laws of German states by date: Nordrhein-Westfalen and Sachsen

Building, police, school, neighbour and press law is law of the states. **Not here: federal law ([de.md](de.md)), by-laws of municipalities (Satzungen, Bebauungspläne), and rulings.** Bayern has only today's text: [de-by.md](de-by.md).

```bash
fazan search --in de-sn Bauordnung                 # words of the title, in German
fazan compare de-sn/1779 6
fazan law de-nw text de-nw/32203 --article "§ 6" --as-of 20211001
```

- **The number** is the code of the state and the number of the act on its site. Take it from `search`.
- **A provision** is `6`, `"§ 42a"` or, in a constitution or a treaty, `"Artikel 14"`. A paragraph gives the whole section.
- The small numbers of the sentences are left out.
- **Not read:** all other states. `fazan sources find "<state>"`, and tell the user. The portals of juris (Baden-Württemberg, Berlin, Hessen and others) reserve automated reading: a person can open them.

## What stops you, and why

- **`text of the act since`** is the start of the version of the whole act, not of the section. The notes under a section name its changes.
- **"the act started in steps":** the last section of the act gives this section, or a part of it, a later day. Until then the answer is `NOT KNOWN`: read that last section.
- **"the act started in parts":** the first text of an act is dated from the first day on which any part of it applied. Most sections can have started later. Until all parts had started, the comparison is not known: read the last sections of the act.
- **"this number has the act only as it was published anew":** the older words stand under another number. Search for it.
- **"on ... this act was not in force, and an older act can have governed then":** a new act has a new number. `search` shows acts no longer in force too, marked so.
- **"what these changing acts say about older cases was not read here":** open the address of the gazette and look at the last article. In Sachsen the last articles of the three newest changing acts are printed as rules.
- **"holds a change that was made only after that day":** the change worked backwards, or the editors put it in early. Say so.
- **"lacks a change that a later text dates before that day":** the source has no text for that time. Read the act it names.

## Nordrhein-Westfalen

- `de-nw/32203` + `§ 6`; the police act is listed from 2000 and readable from 2002, under two numbers (`de-nw/28563` until August 2003, then `de-nw/28315`).
- The number is the one in "Link zur aktuellsten Fassung" on the page of the act: `https://recht.nrw.de/taxonomy/term/32203`. The address of one text (`/lrgv/gesetz/...`) does not work here.
- `search` opens the page of each act it lists, so it gives five at most. Add a word to get others.
- Older texts are Word files, which are read, or PDFs, which are not. For some days the site says "nicht darstellbar": the comparison is then not known.
- Only the gazette (GV. NRW.) is official.

## Sachsen

- `de-sn/1779` + `§ 6`; texts from the start of the act, in the police act from 1991.
- An address such as `https://www.revosax.sachsen.de/vorschrift/1779.15` works too. It stands for the act, not for that one text.
- The footnotes name the act that changed a section, but not the day it started. The day of the version tells it.
- When a new act replaced an old one, the address of the old one leads to the new. The tool stays with the act you asked for.
