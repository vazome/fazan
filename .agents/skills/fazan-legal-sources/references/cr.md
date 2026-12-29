# Costa Rican law (SINALEVI)

Laws of Costa Rica, and with `--all` decrees, regulations and treaties, in Spanish, with the text after each change. The source is the Sistema Nacional de Legislación Vigente of the Procuraduría General de la República.

```bash
fazan search --in cr "arrendamientos urbanos"          # words of the title, with accents; or the number of the law: 7527
fazan compare cr/23655 67
fazan law cr text cr/8045 --article "94 bis" --as-of 2022-01-15
```

- **The number** is the one of the record in SINALEVI: `cr/23655` is Ley 7527. It appears in the address as `param1=23655`. The number of a law is not enough, because decrees have numbers of their own.
- **A provision** is `67`, `"94 bis"` or `"transitorio 2"`.
- **Is it official?** The act in La Gaceta counts. SINALEVI is the state's consolidated text.

## How a day is found

SINALEVI dates each version by the day on which the changing act was **signed**. That is not the start: the insolvency act Ley 9957 was signed on 14 April 2021 and started on 1 December 2021. So Fazan never takes a version by its date. It takes the acts that changed the article, reads the start in the record of each one ("Fecha de vigencia desde"), and prints the version with just those acts that had started.

- **One start for each act.** A part of an act can start on another day. Every answer has to say that the comparison rests on SINALEVI's day. The transitional articles of the changing acts are printed: read them.
- **The rule behind it:** a law binds from the day it names, or ten days after its publication in La Gaceta (article 129 of the Constitution).
- **`NOT KNOWN`** when a later act had started and an earlier one had not: no version has the words of that day. Also when SINALEVI gives no start, or calls the whole law repealed without a day for the article.
- **Acts signed more than ten years before the day** count as started.
- **Moved numbers:** when a note says that numbers were moved, an open point tells it. An older text can have another rule under the same number.

## Judgments

The Constitutional Chamber can annul words, and SINALEVI can still print them. Judgments that annulled or interpreted the article are an open point, with their number. A note about one in the article marks it `CHECK`. A judgment can also change the words, and SINALEVI does not list it among the changes. So the tool never takes a version made after your day, and such words count as proven only for the day asked.

## What it does not cover

- **Notes:** "(Así reformado por ...)" is by SINALEVI and is never quoted as the law.
- **The whole law on an earlier day:** ask for one article.
- **The case law** in its other parts. Say in the answer that it was not searched.
