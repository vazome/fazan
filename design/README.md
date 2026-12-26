# Design sources

`./build.sh` draws everything in [assets](../assets/) again, and `sheet.html`, the overview: open that one first. It needs `uv` and Chrome or Chromium.

| File | What it is |
|---|---|
| `build.py` | The shapes of the bird, colours, icon, logo and social image |
| `sheet.py` | The overview page |
| `readme.py` | The three pictures of the main README: `questions`, `dates` and `quote`, light and dark |
| `benchmarks.py` | The figures of [docs/benchmarks.md](../docs/benchmarks.md), from the scores in `evals/results`. Run it alone: `uv run design/benchmarks.py` |
| `shot.sh` | Turns an SVG or a page into a PNG |
| `film/` | The film for the main README, made with [Remotion](https://www.remotion.dev) (free for one person or a team of up to three). `cd film && pnpm install`, then `pnpm studio` to watch it while you edit and `pnpm film` to write the light and dark AVIF. Needs `ffmpeg`. Everything stays in that folder |
| `font/` | Besley, with its licence (SIL Open Font License 1.1) |
| `rejected/` | Six earlier ideas |

`assets/icon-16.svg` is drawn separately for the smallest size: only the head and the red line.

## The idea

A pheasant looks out of a passport photo on a legal pad, like the person in a case file. Its beak leaves the photo, crosses the red margin line and points at the text. The red face is a quotation mark, because Fazan checks quotes.

The text is six even lines: each space is as thick as a line. The bird is only a head and neck, and its beak holds nothing.

The red is *balduque*, the ribbon that ties Spanish case files. The green comes from the bird. On dark the red is a little lighter, so that it can be seen. Use and limits of each colour: [assets/README.md](../assets/README.md).

## Rejected

| Idea | Why |
|---|---|
| `three-lines` | The logo before this one. Its line under the name did not read as a tail |
| `duck` | The first version. The body was a boat on a line, so everyone saw a duck |
| `standing` | The head is too small at 24 px; reads as a gull |
| `ring-text` | The writing on the ring is lost at 32 px, and there is no tail for the logo |
| `section-sign` | A § with a head. Reads as a swan or a snake |
| `portrait` | The clearest pheasant, but nothing in it is about text |
