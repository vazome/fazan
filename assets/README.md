# Icon, logo, colours

`icon.svg` is the repository icon, `logo.svg` and `logo-dark.svg` go on light and dark pages, `social.png` is for GitHub's social preview.
`questions`, `dates` and `quote` are the pictures of the main README, for light and dark pages. Their second text on light is `#48665E`, and the folds of the ribbon are `#A11B1E` on light and `#A92A29` on dark.
`film` (light and dark) is the film of the main README: the AVIF plays, and the PNG is shown to people who asked their system for less motion. `film.mp4` is the same film in 1920 by 1080, for LinkedIn and other places that take no AVIF; it starts with the first words and ends on the logo. It is black and white with the red of the margin line, and is made in [design/film](../design/README.md).
`bench-answers`, `bench-cost` and `bench-time` (light and dark) are the figures of [docs/benchmarks.md](../docs/benchmarks.md), and the first is in the main README too, drawn by [design/benchmarks.py](../design/benchmarks.py) from [evals/results/lean/scores.json](../evals/results/lean/scores.json).
The letters are Besley Bold (SIL Open Font License 1.1), converted to outlines.

| Name | Hex | Used for |
|---|---|---|
| Blotter | `#F2B6BC` | Text on dark |
| Neck | `#12382F` | Ground of the icon; text on light; dark surfaces |
| Balduque | `#D92B2B` | Face and margin line; warnings and changed text. On light only |
| Lit | `#E8423E` | Face and margin line on dark. Not for small text |
| Slip | `#FCF5F5` | The bird and the lines on dark; light page surface |
| Stamp | `#CF7484` | Lines; warnings on dark, large text only |
| Rump | `#9DB5AA` | Borders; second text on dark |

Contrast: Neck on Slip 11.9, Neck on Blotter 7.4, Balduque on Slip 4.5. Stamp on Slip (3.0) and Stamp on Neck (3.9) are for large text and lines only. Balduque on Neck (2.6) is too dark: use Lit there (3.2).

`icon-mono*.svg` have one colour. These files are made by [design/build.sh](../design/README.md): change them there.
