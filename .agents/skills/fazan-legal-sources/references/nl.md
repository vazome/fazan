# Dutch law (Basiswettenbestand, wetten.overheid.nl)

Acts, decrees and ministerial rules, in Dutch, article by article as they stood on a day.

```bash
fazan search --in nl arbeidstijdenwet             # words of the title, in Dutch; gives numbers such as BWBR0007671
fazan compare BWBR0005290 7:668a 7:271
fazan law nl text BWBR0007671 --article 5:7 --as-of 20060131
```

- **The number** is `BWBR` and seven digits. An address on wetten.overheid.nl works too, also one of an article, and the date in it counts.
- **A provision** is `5`, `5:20`, `3.111` or `"bijlage 1"`. A paragraph (`lid`) gives the whole article. Each book of the Civil Code is an act of its own: `7:668a` is article 668a of Book 7, `BWBR0005290`. When chapters number their articles anew, the message lists the names to choose from, such as `Hoofdstuk2/Artikel1`.
- **Links for people** go to the first day of a text: the site has no page for the days after it.

## What stops you, and why

- **"people read other words":** one day can have two texts. The editors replace the text of past days when they correct an error or when a law works back. The program prints the one valid now and the older lines as a note. Say in the answer which words you use.
- **"does not hold this change ... working back to":** a later act changed the words for a day that was already past, and the text of that day still has the old ones. The new words stand in the notes when the editors give them. Tax law has many of these.
- **Rules on older cases** come from the Staatsblad: the articles that the editors name as transitional law, those that name your provision, and those on the start of the act and in its royal decree. Rules for other provisions are only listed by number in a note. Look there when nothing printed fits.
- **"has no text that a program can read":** the issue of the Staatsblad or Staatscourant is there only as a scan or a PDF. Open the link and read its last articles.
- **"BWB holds texts of this act from ... only":** most texts begin in 2002. For an earlier day the program gives the words only when the list of changes shows that they had not changed since.
- **"BWB's editors wrote beside these words":** the article differs by case or by court. Say which case is yours.
- **`already published`** in a note: a change that starts later, or has no date yet.

## What it does not cover

- **Treaties** (`BWBV` numbers), rules of provinces, municipalities and water boards (lokaleregelgeving.overheid.nl), and court rulings. Rulings are on rechtspraak.nl. Say in the answer that rulings were not searched, if they were not.
- The explanatory notes (`nota van toelichting`, `memorie van toelichting`): not law, and not printed.
- For the Civil Code, the Overgangswet nieuw Burgerlijk Wetboek (`BWBR0002565`) says which older facts each book covers. Only its articles that name your provision are printed: read the title on your book when the facts are old.
- Images and formulas: `[IMAGE: see the page]` stands in their place.
