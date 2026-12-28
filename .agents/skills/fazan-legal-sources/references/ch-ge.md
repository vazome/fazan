# Laws of the canton of Genève

Acts and regulations of the canton, in French, with **today's text only**. **Not here: federal law ([ch.md](ch.md)), older wordings, repealed acts, rules of the communes, and rulings.** The other cantons: [ch-cantons.md](ch-cantons.md).

```bash
fazan search --in ch-ge logement locataires      # words of the title, in French
fazan compare ch-ge/i4_05 42
fazan law ch-ge text ch-ge/i4_05 --article 42
```

- **The number** is the one of the collection (rs/GE) as its address writes it: I 4 05 is `ch-ge/i4_05`, I 4 05.01 is `ch-ge/i4_05p01`.
- **A provision** is `42`, `"Art. 14A"` or `ingress`.
- **Not official:** only the Feuille d'avis officielle counts.
- **One request in five seconds:** the site asks for it, and the command waits.

## Genève

- `ch-ge/i4_05` + `42`

The table at the end of an act says which articles each change touched, when it was decided and when it started. An earlier day is proven when no change of the article started after it. Otherwise the comparison is `NOT KNOWN`. Never take today's words for that day: the older ones are in the Feuille d'avis officielle (`https://fao.ge.ch`), which starts with a human check, so the user has to open it. Or say that you could not find them.

- **An act that started in steps:** the table names the articles with "autre date d'entrée en vigueur". The command gives such an article its own first day. Where only a paragraph started later, days before it are not proven.
- **"counts from … a day before it":** the change was decided later and works backwards. Say so if a day of the case lies in between.
- **"a court decided on change no. …":** read what the ruling did to the article.
- **A line that the tool cannot read** counts as a change of every article. Old acts have such lines, so they prove less.
