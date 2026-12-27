# Laws of the nine Austrian states (RIS)

Acts and regulations of the states (Landesrecht): building, planning, nature protection, hunting, youth protection, events, and social assistance. Federal law, such as rent, work or civil law, is in [at.md](at.md).

```bash
fazan search --in at-wien Bauordnung
fazan compare at-wien/20000006 63
fazan law at-wien text at-wien/20000006 --article 63 --as-of 20200701
```

- **The number** is the Gesetzesnummer with the code of the state in front. The states use the same numbers for different laws, so the code must be right. The address of a law on `ris.bka.gv.at` works too.
- **Which state:** the place of the land, the building or the event decides, not the home of a person. Ask when the case does not say.
- **A provision** is written as in federal law: `63`, `"Art. 7"`, `"Anlage 1"`, `"Art. 2, LGBl. Nr. 34/2013"`.
- **Pace:** RIS allows one request every two seconds. A long law takes up to a minute.

## What stops you, and why

- **"it has no wordings for these changes of the law":** the state took the law up late, and put its words of that day under an older date. The changes named had already been made. The answer is `incomplete`: open those gazettes and see whether one changed your provision.
- **"does not list the changes of the law":** the same, but RIS does not even name the changes.
- **"RIS has no wording ... and does not say that it was repealed":** a hole between two wordings, or a day before the first one. The provision may well have been in force.
- **"has not worked this act into the law yet":** a gazette of the last year names the law, and RIS does not list it there. The tool reads what it changes, as for federal law.
- **"shows no rule that names that act":** open the gazette at the address given, and read its last provisions.

## What it does not cover

- Zoning plans (Flächenwidmungsplan, Bebauungsplan) and the rules of single towns.
- Whether the Constitutional Court annulled a provision, unless RIS or the gazette of the state tells it. Search the decisions with `fazan law at-courts`.
- The consolidated text is informative. Only the gazette of the state (LGBl.) is authentic.

## Vienna

`at-wien/20000006` + `63`. RIS has most laws from 2014 on. Older changes stand in the list of the law, without their words.

## Lower Austria

`at-noe/20001079` + `14`. RIS has the laws from 1 January 2015 on. Until then the state numbered its gazette by subject, such as `LGBl. 5500-11`: the number does not tell the year.

## Upper Austria

`at-ooe/10000411` + `24`. The articles of the acts that changed a law stand under it with their own rules: `"Art. 2, LGBl.Nr. 55/2021"`.

## Salzburg

`at-sbg/10000930` + `4`. The building law is spread over several laws. Search for the subject (`Baupolizei`, `Bautechnik`, `Raumordnung`) and not only for `Bauordnung`.

## Tyrol

`at-tirol/20000911` + `28`. The gazette that RIS names at a wording can be the one that ended it.

## Vorarlberg

`at-vbg/20000734` + `18`. Some provisions have days without a wording between two others. The answer is then `CHECK`, not a repeal.

## Styria

`at-stmk/20000070` + `19`. Some wordings end one day before the next one starts. For that day the answer is `CHECK`.

## Carinthia

`at-ktn/10000201` + `7`. RIS shows words of about 2009 as if they had stood since the first day of the law. For days before that, a comparison mostly stays `incomplete` and names the changes that RIS has no words for. The gazette named at a wording can be the one that ended it.

## Burgenland

`at-bgld/10000504` + `21`. The articles of the acts that changed a law stand under it. When two have one number, name the gazette too.
