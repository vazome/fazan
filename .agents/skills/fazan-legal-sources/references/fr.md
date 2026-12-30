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

# Decisions of the administrative courts

From the open data of the Conseil d'État, opendata.justice-administrative.fr, without a key.

```bash
fazan law fr-courts search '"permis de construire" littoral' --court "TA Nice" --from 20240101 --to 20241231
fazan law fr-courts text 24DA00814        # or an ECLI:FR:CE..., an id from the search, or the address
```

- **Courts:** `CE` (Conseil d'État, from 30 September 2021), `CAA` (appeal courts, from 31 March 2022), `TA` (tribunals, from 30 June 2022). One of them: `"CAA Douai"`, `"TA Rouen"`.
- **Words** in French. All must be there, in any order. Accents do not matter, but the form does: `climat` does not find `climats`; `climat*` does. The search reads the whole decision, so a word can stand in what a party claimed. The newest come first, not the best: narrow by court and day. Words are needed: it cannot list a day or a court.
- **Numbers:** `467982` (Conseil d'État), `24DA00814` (appeal court), `2303383` (tribunal). Each tribunal counts for itself, and a case can have an order and a decision: one number can be twenty-five decisions. The command lists them; choose by court and day, and ask with the `id`.
- **ECLI:** only decisions of the Conseil d'État have one there, and not all of its orders.

## What you may quote as the court

- The court's own reasons begin after **"Considérant ce qui suit"**, and its order after **"DECIDE"** or **"ORDONNE"**. What stands before tells the procedure and what each side says ("Elle soutient que : ..."). `check` warns when you quote it.
- **Inside the reasons** the court first tells a claim ("M. B soutient que ...") or what the court below held ("la cour a relevé que ..."), then answers it ("il ressort des pièces du dossier que ..."). "N'est pas fondé à soutenir que ..." and "le moyen tiré de ce que ..." hold claims, not findings. `check` warns when it sees this, but cannot see it always: read the paragraph.
- **The rapporteur public** gives an opinion at the hearing. The decision names it; its words are not on this site.
- **Names** are replaced by the court with letters ("M. B... C..."). Quote them as printed, and do not try to find out who it is.
- `published`: A is in the Recueil Lebon and B in its tables, which makes a decision weigh more. Most have no such value.
- **Of a quotation, say** that it is a part, with the number, court, formation and date, and link the whole. The terms ask for this.

## What it does not cover

- **The ordinary courts** (Cour de cassation, cours d'appel, tribunaux judiciaires), and the asylum court (CNDA). Say in the answer that they were not searched.
- **Older decisions:** those of interest are on [ArianeWeb](https://www.conseil-etat.fr/arianeweb/), which the user opens.
- **Later steps:** the site does not say whether a decision was appealed, quashed or corrected. Search its number to find decisions that name it, and say what you could not check.
- **The search is that of the site's own page** and is not documented. If its answers change, the command fails and does not say "not found".

# Conseil constitutionnel

```bash
fazan law const-courts text fr "2023-849 DC"        # or "2020-858/859 QPC", ECLI:FR:CC:..., or the address
```

- **The number** is the year, the count and the kind: `DC` (a law before it is signed), `QPC` (a question from a court), `L`, `LP` and others. Before 2000 the year has two digits: `71-44 DC`. Joined cases have all their numbers.
- **The court's own reasons** begin after "s'est fondé sur ce qui suit". There too it first tells what a party claims ("Les requérants soutiennent que ..."). `check` warns when you quote that.
- The abstracts, the press release and the commentary on the site are not the decision, and are not saved.
- **The day** is the one on which the decision was made public. For some old ones it stands only in the heading of the page: the command says so.
- **Search:** `fazan law const-courts search fr "<words>"` reads the first page of results of the site. It cannot be asked by days, and it counts comments too, so few of its results are decisions.
