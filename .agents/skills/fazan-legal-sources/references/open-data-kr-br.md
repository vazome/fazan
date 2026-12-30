# Open data of South Korea and Brazil

How to search, show and save is in [open-data.md](open-data.md). These are facts and no law.

## South Korea: `kr`

```bash
fazan law open-data search "난민" --in kr
fazan law open-data show kr 15100054
```

- **Search in Korean.** It finds the sets with files. Sets that are only an interface for programs want an account and are not found.
- **The search does not tell the licence:** use `show`. `이용허락범위 제한 없음` means no limits on use. `공공누리` or `공공저작물` with a type can forbid commercial use or changes.
- **`entry_changed` can be years after the figures.** The day in the name of the file (`_20251231`) is mostly the day of its figures.
- **Older files:** for some sets the page of the portal lists them. Fazan does not read them: the user can open the page.
- **Some sets only link to the site of the authority**, which is mostly a web page. `get` does not save that.
- **After many files the portal wants a check for people.** The command stops, and the user has to open the page.
- **Letters:** when `get` says that they are not stored as UTF-8, `fazan check` cannot find Korean words in the file. Quote figures, and tell the user.

## Brazil: `br-stj`, `br-mg`, `br-saopaulo`

```bash
fazan law open-data search "precedentes" --in br-stj
fazan law open-data show br-stj integras-de-decisoes-terminativas-e-acordaos-do-diario-da-justica --named 20261217
```

- **`br-stj`** is the Superior Court of Justice. It has the texts of its decisions by day (in archives, which stay closed), summaries by chamber (`espelhos-de-acordaos-...`), and its binding themes with their state (`precedentes-qualificados`). A set can hold several files of the same name: take the one with the newest `updated`. They are saved as data and not as a judgment.
- **`br-mg`** is the state of Minas Gerais. Many sets say `not stated`. The page of the portal says that its data are free for any purpose within the law.
- **`br-saopaulo`** is the city, not the state.
- **They are slow:** they ask for ten seconds between two requests, and a first search needs two.
- **Not read:** dados.gov.br, the portal of the whole country, wants an account. The electoral court refused to show its terms. The central bank mostly offers an interface for programs.
