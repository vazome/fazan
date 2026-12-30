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

- **Treaties** (`BWBV` numbers), rules of provinces, municipalities and water boards (lokaleregelgeving.overheid.nl), and court rulings: those are below. Say in the answer that rulings were not searched, if they were not.
- The explanatory notes (`nota van toelichting`, `memorie van toelichting`): not law, and not printed.
- For the Civil Code, the Overgangswet nieuw Burgerlijk Wetboek (`BWBR0002565`) says which older facts each book covers. Only its articles that name your provision are printed: read the title on your book when the facts are old.
- Images and formulas: `[IMAGE: see the page]` appears in their place.

# Dutch courts (Open Data van de Rechtspraak, data.rechtspraak.nl)

```bash
fazan law nl-courts text ECLI:NL:RVS:2022:93      # or its address on rechtspraak.nl, or an old LJN such as AB1234
fazan law nl-courts list --court RBAMS --from 20240313 --to 20240313 --area civil
```

- **No search by words or by case number.** The official service has none. The user can search at [uitspraken.rechtspraak.nl](https://uitspraken.rechtspraak.nl/) and give you the ECLI. An ECLI also appears in other rulings, law journals and official letters.
- **`list`** gives the decisions of one court that have a text, with the editors' summaries. `--court` takes the code in the ECLI: `HR` (Hoge Raad), `RVS` (Raad van State), `CRVB`, `CBB`, `GHAMS` (Gerechtshof Amsterdam), `RBAMS` (Rechtbank Amsterdam), or the Dutch name. Those changed last on the site come first. Ask for a few days at a time. Most courts merged in 2013: before that, ask for the old court, such as `RBSGR` for The Hague.
- **Only a part of all decisions is published.** Many ECLIs have data (court, day, case number) but no text. The command says so and saves nothing. That is no proof that the decision does not exist, and not a text to quote.

## What you may quote as the court

- **The summary (`inhoudsindicatie`) is by the editors.** It stands at the end as a note, and `check` blocks a quotation from it.
- **A `conclusie`** (`ECLI:NL:PHR:...`, some of the `RVS`, `CRVB` and `CBB`) is the advice of an advocate general, not a judgment. The court may have decided otherwise. The command names the judgment when the data do. Write "the advocate general advised". `check` warns when you do not.
- **The parties** speak under headings such as "Het geschil", "De vordering", "Het verweer", "Het standpunt van de verdediging". The court's own words stand under "De beoordeling", "Overwegingen" and "Beslissing". `check` warns about the first.
- **Inside the reasons** the court repeats claims ("eiser stelt dat ...", "appellant betoogt dat ...", "volgens de minister ...") and what the court below held ("de rechtbank heeft overwogen dat ..."), sometimes in a quotation of a page long. Then it answers: "Dit betoog faalt". `check` warns when it sees this, but cannot see it always: read on to the answer.
- **Footnotes** stand at the place where the source keeps them, mostly at the end, and the text does not show where each belongs. Images are not in the text.
- **Names** are replaced by the court ("[eiser]"). Quote them as printed, and do not try to find out who it is.

## What it does not cover

- **Appeals:** the command prints the earlier and later decisions that the data name, with the outcome. The data often miss one: no later decision named does not mean that nobody appealed.
- **Disciplinary decisions** (doctors, lawyers, notaries): their ECLIs have data only. The texts are on [tuchtrecht.overheid.nl](https://tuchtrecht.overheid.nl/).
- **Aruba, Curaçao, Sint Maarten and the Caribbean Netherlands** have courts there too (codes that begin with `O`). They apply the law of the islands.
