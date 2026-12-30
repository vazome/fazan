# Design sources

`./build.sh` draws everything in [assets](../assets/) again, and `sheet.html`, the overview: open that one first. It needs `uv` and Chrome or Chromium.

| File | What it is |
|---|---|
| `build.py` | The shapes of the bird, colours, icon and logo |
| `sheet.py` | The overview page |
| `readme.py` | The three pictures of the main README: `questions`, `dates` and `quote`, light and dark, and the social image |
| `benchmarks.py` | The figures of [docs/benchmarks.md](../docs/benchmarks.md), from the scores in `evals/results`. Run it alone: `uv run design/benchmarks.py` |
| `shot.sh` | Turns an SVG or a page into a PNG |
| `film/` | The film for the main README, made with [Remotion](https://www.remotion.dev) (free for one person or a team of up to three). `cd film && pnpm install`, then `pnpm studio` to watch it while you edit and `pnpm film` to write the light and dark AVIF, `pnpm apple` to write both again for Safari, and `pnpm video` to write the MP4. Needs `ffmpeg`. Everything stays in that folder |
| `explorations/` | Five more films, kept for later: [see below](#explorations) |
| `font/` | Besley, with its licence (SIL Open Font License 1.1) |
| `rejected/` | Six earlier ideas |

`assets/icon-16.svg` is drawn separately for the smallest size: only the head and the red line.

## The idea

A pheasant looks out of a passport photo on a legal pad, like the person in a case file. Its beak leaves the photo, crosses the red margin line and points at the text. The red face is a quotation mark, because Fazan checks quotes.

The text is six even lines: each space is as thick as a line. The bird is only a head and neck, and its beak holds nothing.

The red is *balduque*, the ribbon that ties Spanish case files. The green comes from the bird. On dark the red is a little lighter, so that it can be seen. Use and limits of each colour: [assets/README.md](../assets/README.md).

## Explorations

The film in the main README is `film/src/Film.tsx`. These five are finished too, and kept for later use. Their sources are in `film/src/concepts/`. To draw one again, light and dark: `cd film && FILM=concepts/Dive ./film.sh out/dive`.

### The bird

`BirdPlain.tsx`. Only the bird, its red line and the words.

<img src="explorations/bird.avif" alt="Film: the bird checks an answer about a lease of February 2019" width="640">

### One word

`Word.tsx`. A sentence of EU law runs through the red line. The wrong number does not get through.

<img src="explorations/one-word.avif" alt="Film: a sentence of the law is checked word by word at a red line" width="640">

### Real screen

`Screen.tsx`. One session in a terminal, with what `fazan` prints.

<img src="explorations/real-screen.avif" alt="Film: a terminal session in which fazan blocks an answer and then passes it" width="640">

### The dive

`Dive.tsx`. One zoom that never stops, and ends in the bird's eye. It may stutter on a slow computer.

<img src="explorations/dive.avif" alt="Film: an endless zoom through a question, the word BLOCKED and the years back to 2019" width="640">

### The race

`Race.tsx`. The same 12 documents with Fazan and without: 3:26 and 7:25, one run each on 26 December. Later rounds do not show that gap, so do not use it.

<img src="explorations/race.avif" alt="Film: a race between an agent with Fazan, 3:26, and one without, 7:25" width="640">

## Rejected

| Idea | Why |
|---|---|
| `three-lines` | The logo before this one. Its line under the name did not read as a tail |
| `duck` | The first version. The body was a boat on a line, so everyone saw a duck |
| `standing` | The head is too small at 24 px; reads as a gull |
| `ring-text` | The writing on the ring is lost at 32 px, and there is no tail for the logo |
| `section-sign` | A § with a head. Reads as a swan or a snake |
| `portrait` | The clearest pheasant, but nothing in it is about text |
