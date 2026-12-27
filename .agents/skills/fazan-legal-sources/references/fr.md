# France: decisions of the administrative courts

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
