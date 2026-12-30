# France: codes, laws and decrees (Légifrance)

Each article as it stood on a day, from the official Légifrance API.

```bash
fazan search --in fr "code de la consommation"      # words of the title, or the number of an act: "loi 89-462"
fazan compare "Code civil" 1240
fazan law fr text "Code du travail" --article L3121-27 --as-of 2022-01-15
fazan law fr applicable "loi n° 89-462" --article 24 --event notice=2023-07-28 --event hearing=2023-10-02
```

- **It needs a free pair of keys of the user:** `PISTE_CLIENT_ID` and `PISTE_CLIENT_SECRET`, from https://piste.gouv.fr. First accept the terms of Légifrance under API > Consentement CGU API, then make a **production** application, tick Légifrance, and take its **OAuth** pair (the "API Key" pair does not work). Never ask for a key in the chat, and never use the pair of another person.
- **The text:** `"Code civil"`, `CGI`, `"loi n° 89-462"`, `"décret 86-1034"`, `Constitution`, an identifier (`LEGITEXT...`, `JORFTEXT...`, `LEGIARTI...`) or an address on legifrance.gouv.fr. A code that was replaced has the same name with "(ancien)" or so behind it: the tool names it.
- **An article:** `1240`, `L3121-27` or `L. 3121-27`, `R421-1` (also finds `R*421-1`), `"6 nonies"`, `Annexe`. Two provisions with one number: the tool prints both and their `LEGIARTI...` identifiers, and `--article` takes one.
- **Is it official?** Only the signed PDF of the Journal officiel is binding. Légifrance is the state's consolidated text.

## What to look at

- **The day of a version is not the whole answer.** "In force since" is the day on which Légifrance starts the words. The act that changed them can keep the old words for contracts, births or cases from before. The tool prints what it finds in that act: read it, open the act when it says that it found nothing, and quote the rule.
- **Notes (NOTA)** stand below the words, marked `not law`. Many say from when the words count, or that a court struck them. The tool then never says "the same". Do not quote a note as the law: read the act or the decision that it names.
- **Numbers move.** After a reform the same number can hold another rule, and the old rule another number: on 1 October 2016 the rule of article 1382 of the Code civil became article 1240, and both numbers have held other rules too. The tool names the numbers that Légifrance connects: compare those too.
- **`NOT KNOWN`** when Légifrance has two versions for one day, when a court annulled the words, or when the first version it has names no act that made it. Open the page.
- **"A day that is not fixed yet"**: a change waits for a decree or an event. Never write a date for it.

## What it does not cover

- **Acts that stand in the Journal officiel alone**, and articles that only change other texts: the tool gives the address.
- **Pictures and formulas:** `[IMAGE: see the page]`.
- **Transitional provisions inside a code**, collective agreements, circulars, and the special law of overseas territories and of Alsace-Moselle: look whether one of them touches the case, and say what you did not search.
- **The site itself** shows programs a human check: the user opens it.

**Court decisions**, of every kind: [fr-courts.md](fr-courts.md).
