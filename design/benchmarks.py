# /// script
# requires-python = ">=3.11"
# dependencies = ["fonttools==4.69.1", "uharfbuzz==0.57.0"]
# ///
"""Draws the figures of docs/benchmarks.md, light and dark, from evals/results/scores.json: 'uv run design/benchmarks.py'."""
from functools import cache
from itertools import combinations
import json
from math import log2, sqrt
from pathlib import Path
from xml.sax.saxutils import escape

from fontTools.pens.boundsPen import BoundsPen
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.ttLib import TTFont
import uharfbuzz as hb

HERE = Path(__file__).resolve().parent
OUT = HERE.parent / "assets"
DATA = json.loads((HERE.parent / "evals/results/scores.json").read_text(encoding="utf-8"))
MODELS = {"opus": "Opus 5.6", "sonnet": "Sonnet 5.6", "haiku": "Haiku 5.5", "sol": "GPT-6.2 Sol", "astra": "GPT-6.3 Astra", "luna": "GPT-6 Luna", "neon": "Gemini 4 Neon"}
TESTS = {"find": ("Finding documents", 12), "dated": ("Law on a date", 31)}
DATED = {
    1: "Warranty on a washing machine", 2: "Appeal in an old procedure", 3: "Late train", 4: "Fraud of 300 euros", 5: "Birth leave",
    6: "High-risk AI system", 7: "Inheritance in two countries", 8: "Phone at the wheel", 9: "Temporary work contract",
    10: "Single electronic archive", 11: "Contract without a chosen law", 12: "Refugee Convention, 1951 limit", 13: "Austrian judgment in Portugal",
    14: "Divorce in two countries", 15: "Data portability", 16: "Notices on a small marketplace", 17: "Asset-referenced tokens", 18: "USB-C on laptops",
    19: "Deforestation dates", 20: "Flaw in a connected toy", 21: "Subsidiary protection", 22: "VAT on an e-book", 23: "Animals in the Civil Code",
    24: "One-euro company", 25: "Attempt to settle", 26: "Minimum wage", 27: "Help to die", 28: "Visa for remote work", 29: "Lead in batteries",
    30: "Support for disabled adults", 31: "Time limit in Strasbourg"}
# Two fresh Sonnet sessions a side, 25 December 2026, in seconds: the older test of whole cases, not in the scores file.
CASES = (("14-day return", (7, 8), (37, 31)), ("Madrid lease", (315, 80), (105, 119)), ("Letter audit", (103, 100), (43, 52)))

LIGHT = dict(ink="#12382F", sub="#48665E", rule="#C9D6D0", red="#D92B2B")
DARK = dict(ink="#FCF5F5", sub="#9DB5AA", rule="#3A544C", red="#E8423E")


def measured(test):
    return [m for m in MODELS if all(test in DATA.get(f"{side}-{m}", {}) for side in ("with", "without"))]


def row(test, model, fazan):
    """Scores of one side: right IDs, full passes, the questions that failed, and the totals of its batches."""
    d = DATA[f"{'with' if fazan else 'without'}-{model}"][test]
    checks = {int(q): v for q, v in d["checks"].items()}
    assert len(checks) == TESTS[test][1]
    return dict(d["totals"], ids=sum(v[1] for v in checks.values()), missed={q for q, v in checks.items() if not all(v)}, passed=sum(all(v) for v in checks.values()))


@cache
def face(bold):
    file = HERE / "font/Besley.ttf"
    font = TTFont(file)
    shaped = hb.Font(hb.Face(file.read_bytes()))
    shaped.set_variations({"wght": 700 if bold else 400})
    return font, shaped, font.getGlyphSet(location={"wght": 700 if bold else 400})


@cache
def glyph(bold, index):
    font, _, glyphs = face(bold)
    name = font.getGlyphName(index)
    pen, box = SVGPathPen(glyphs, ntos=lambda v: f"{v:.0f}"), BoundsPen(glyphs)
    glyphs[name].draw(pen)
    glyphs[name].draw(box)
    return pen.getCommands(), box.bounds


class Plate:
    """One picture, its words drawn as outlines. It stops if words run off the picture or into each other."""
    def __init__(self, dark):
        self.dark, self.c = dark, DARK if dark else LIGHT
        self.parts, self.labels, self.defs = [], [], {}

    def text(self, x, y, words, size=20, color="ink", bold=False, align="start"):
        font, shaped, _ = face(bold)
        buf = hb.Buffer()
        buf.add_str(str(words))
        buf.guess_segment_properties()
        hb.shape(shaped, buf, {"tnum": True})
        scale = size / font["head"].unitsPerEm
        width = scale * sum(p.x_advance for p in buf.glyph_positions)
        x -= width * {"start": 0, "end": 1, "mid": .5}[align]
        uses, bounds, cursor = [], [], 0
        for g, pos in zip(buf.glyph_infos, buf.glyph_positions):
            assert g.codepoint, words
            path, box = glyph(bold, g.codepoint)
            if path:
                key = f'{"b" if bold else "r"}{g.codepoint}'
                self.defs[key] = path
                dx = cursor + pos.x_offset
                uses.append(f'<use xlink:href="#{key}" x="{dx}"/>')
                bounds.append((x + scale * (dx + box[0]), y - scale * box[3], x + scale * (dx + box[2]), y - scale * box[1]))
            cursor += pos.x_advance
        self.labels.append((words, *[fn(v) for fn, v in zip((min, min, max, max), zip(*bounds))]))
        self.parts.append(f'<g fill="{self.c[color]}" transform="translate({x:.2f} {y:.2f}) scale({scale:.5f} {-scale:.5f})">{"".join(uses)}</g>')
        return x + width

    def line(self, x, y, to_x, to_y, color="rule", width=1):
        self.parts.append(f'<path d="M{x:.2f} {y:.2f}L{to_x:.2f} {to_y:.2f}" stroke="{self.c[color]}" stroke-width="{width}"/>')

    def box(self, x, y, w, h, color, hollow=False):
        if hollow:
            self.parts.append(f'<rect x="{x+1.25:.2f}" y="{y+1.25:.2f}" width="{w-2.5:.2f}" height="{h-2.5:.2f}" fill="none" stroke="{self.c[color]}" stroke-width="2.5"/>')
        else:
            self.parts.append(f'<rect x="{x:.2f}" y="{y:.2f}" width="{w:.2f}" height="{h:.2f}" fill="{self.c[color]}"/>')

    def mark(self, x, y, fazan, r=8):
        """Fazan is a full square, plain is a ring: they differ without colour too."""
        ground = "#0D1117" if self.dark else "#FFFFFF"
        if fazan:
            self.parts.append(f'<rect x="{x-r:.2f}" y="{y-r:.2f}" width="{2*r}" height="{2*r}" fill="{self.c["ink"]}" stroke="{ground}" stroke-width="2"/>')
        else:
            self.parts.append(f'<circle cx="{x:.2f}" cy="{y:.2f}" r="{r-1}" fill="{ground}" stroke="{self.c["sub"]}" stroke-width="2.8"/>')

    def save(self, stem, height, title, about):
        for item, x, y, right, bottom in self.labels:
            assert -1 < x < right < 841 and 0 < y < bottom < height, (stem, item, x, y, right, bottom)
        for a, b in combinations(self.labels, 2):
            assert a[3] + 3 < b[1] or b[3] + 3 < a[1] or a[4] < b[2] or b[4] < a[2], (stem, a, b)
        defs = "".join(f'<path id="{k}" d="{v}"/>' for k, v in self.defs.items())
        (OUT / f"{stem}{'-dark' if self.dark else ''}.svg").write_text("\n".join([
            '<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" '
            f'viewBox="0 0 840 {height:.0f}" role="img" aria-labelledby="title description">',
            f'<title id="title">{escape(title)}</title>', f'<desc id="description">{escape(about)}</desc>',
            f"<defs>{defs}</defs>", '<g aria-hidden="true">', *self.parts, "</g>", "</svg>", ""]), encoding="utf-8")
        if not self.dark:
            print(f"{stem}: {title} {about}\n")


def tally(p):
    """Finding documents: every question is one box, so the numbers can be counted."""
    t = p.text
    p.box(0, 4, 18, 18, "ink")
    t(26, 20, "All 3 checks pass", 19)
    p.box(218, 4, 18, 18, "ink", True)
    t(244, 20, "ID right, another check failed", 19)
    p.line(556, 13, 574, 13, "red", 3.5)
    t(583, 20, "ID wrong or blank", 19)
    for x, name in ((590, "ID"), (668, "All 3"), (776, "Cost")):
        t(x, 66, name, 19, "sub", align="end")
    p.line(0, 78, 840, 78)
    about = []
    models = measured("find")
    for m, model in enumerate(models):
        name = MODELS[model]
        for fazan in (0, 1):
            r, y = row("find", model, fazan), 106 + m * 82 + fazan * 30
            t(0, y + 7, "with Fazan" if fazan else name, 20, "sub" if fazan else "ink", not fazan)
            color = "ink" if fazan else "sub"
            for k in range(12):
                x = 196 + k * 28.5
                if k < r["ids"]:
                    p.box(x, y - 10, 20, 20, color, k >= r["passed"])
                else:
                    p.line(x, y, x + 20, y, "red", 3.5)
            t(590, y + 7, r["ids"], 22, bold=True, align="end")
            t(668, y + 7, r["passed"], 22, align="end")
            t(776, y + 7, f"${r['usd']:.2f}", 20, align="end")
            about.append(f"{name}{' with Fazan' if fazan else ''}: {r['ids']} IDs right, {r['passed']} full passes, ${r['usd']:.2f}.")
        if m < len(models) - 1:
            p.line(0, 106 + m * 82 + 56, 840, 106 + m * 82 + 56)
    p.save("bench-finding", 106 + 82 * len(models) - 24, "Official documents found out of 12, without and with Fazan.", " ".join(about))


def margin(p):
    """Law on a date: the red margin line parts the questions that only one side passed."""
    t = p.text
    t(466, 20, "Passed only without Fazan", 19, "sub", align="end")
    t(514, 20, "Passed only with Fazan", 19, "sub")
    y, about = 70, []
    for m, (model, name) in enumerate(MODELS.items()):
        plain, fazan = row("dated", model, 0), row("dated", model, 1)
        left, right, both = (sorted(s) for s in (fazan["missed"] - plain["missed"], plain["missed"] - fazan["missed"], plain["missed"] & fazan["missed"]))
        t(0, y, name, 23, bold=True)
        t(466, y + 2, len(left), 34, bold=True, align="end")
        t(514, y + 2, len(right), 34, bold=True)
        for k, q in enumerate(left):
            t(466, y + 33 + k * 27, DATED[q], 18.5, align="end")
        for k, q in enumerate(right):
            t(514, y + 33 + k * 27, DATED[q], 18.5)
        t(0, y + 30, f"{plain['passed']} of 31 plain,", 18, "sub")
        t(0, y + 54, f"{fazan['passed']} with Fazan", 18, "sub")
        deep = max(len(left), len(right), 2) * 27
        p.line(490, y - 26, 490, y + 14 + deep, "red", 4)
        about.append(f"{name}: {plain['passed']} of 31 plain, {fazan['passed']} with Fazan. Only without: {', '.join(DATED[q] for q in left) or 'none'}. Only with: {', '.join(DATED[q] for q in right) or 'none'}. Failed both: {', '.join(DATED[q] for q in both) or 'none'}.")
        y += deep + 34
        if m < len(MODELS) - 1:
            p.line(0, y, 840, y)
        y += 46
    p.save("bench-dated", y - 40, "Dated-law questions that only one side passed.", " ".join(about))


def ratio(p):
    """Time, output and cost with Fazan divided by without. Halving and doubling take the same distance."""
    t, about = p.text, []
    ticks = ((.125, "1/8"), (.5, "1/2"), (1, "1×"), (2, "2×"))
    rows = {(test, key, model): row(test, model, 1)[key] / row(test, model, 0)[key] for test in TESTS for key in ("sec", "out", "usd") for model in measured(test)}
    assert all(.08 < v < 2.9 for v in rows.values()), rows
    tall = 43 + 29 * len(MODELS)
    for g, (test, (name, _)) in enumerate(TESTS.items()):
        def x(r):
            return 322 + g * 304 + log2(r) * 44
        t(x(.125) - 14, 20, name, 20, bold=True)
        for r, words in ticks:
            t(x(r), 52, words, 17, "ink" if r == 1 else "sub", align="mid")
        for j, (key, metric) in enumerate((("sec", "Time"), ("out", "Output"), ("usd", "Cost"))):
            top = 92 + j * tall
            if not g:
                t(0, top, metric, 21, bold=True)
            for r, _ in ticks:
                p.line(x(r), top - 20, x(r), top + tall - 42, "sub" if r == 1 else "rule", 1.5 if r == 1 else 1)
            for i, (model, who) in enumerate(MODELS.items()):
                y = top + 6 + i * 29
                if not g:
                    t(0, y + 28, who, 18)
                if model not in measured(test):
                    continue
                v = rows[test, key, model]
                color = "red" if v > 1.005 else "ink"
                p.box(min(x(v), x(1)), y + 17, abs(x(v) - x(1)), 8, color)
                p.box(x(v) - 6, y + 15, 12, 12, color)
                t(438 + g * 304 + 40, y + 28, f"{v:.2f}×", 18, bold=v > 1.005, align="end")
                about.append(f"{name}, {metric.lower()}, {who}: {v:.2f} times.")
    p.save("bench-cost", 92 + 3 * tall - 26, "Time, output and cost with Fazan, compared with the same model without it.", " ".join(about))


def intervals(p):
    """All three checks passed, with 95% Wilson intervals."""
    t, about = p.text, []
    for g, (test, (name, n)) in enumerate(TESTS.items()):
        def x(share):
            return 236 + g * 312 + share * 220
        t(x(0), 20, name, 20, bold=True)
        for share in (0, .5, 1):
            t(x(share), 52, f"{share:.0%}", 17, "sub", align="mid")
            p.line(x(share), 62, x(share), 78 + 76 * len(MODELS) - 12)
        for i, (model, who) in enumerate(MODELS.items()):
            for fazan in (0, 1):
                y, z = 88 + i * 76 + fazan * 28, 1.96
                if not g:
                    t(0, y + 7, "with Fazan" if fazan else who, 20, "sub" if fazan else "ink", not fazan)
                if model not in measured(test):
                    continue
                k = row(test, model, fazan)["passed"]
                mid, half = ((k + z * z / 2) / (n + z * z), z * sqrt(k * (n - k) / n + z * z / 4) / (n + z * z))
                p.line(x(mid - half), y, x(mid + half), y, "ink" if fazan else "sub", 3)
                p.mark(x(k / n), y, fazan)
                t(x(1) + 58, y + 7, f"{k}/{n}", 17, align="end")
                about.append(f"{name}, {who}{' with Fazan' if fazan else ''}: {k} of {n}, interval {mid - half:.0%} to {mid + half:.0%}.")
    p.save("bench-intervals", 78 + 76 * len(MODELS), "Share of questions that passed all three checks, with 95% Wilson intervals.", " ".join(about))


def spread(p):
    """Two runs of the same case on the same side: the line is how much a repeat varies."""
    def x(sec):
        return 262 + sec * 1.6
    t, about = p.text, []
    for sec in range(0, 301, 60):
        p.line(x(sec), 32, x(sec), 356)
        t(x(sec), 20, f"{sec // 60} min" if sec else "0", 18, "sub", align="mid")
    for g, (name, *pair) in enumerate(CASES):
        y = 76 + g * 108
        t(0, y, name, bold=True)
        for fazan, runs in enumerate(pair):
            at, (a, b) = y - 7 + fazan * 39, sorted(runs)
            t(166, at + 7, "Fazan" if fazan else "Plain", 19, "ink" if fazan else "sub", bool(fazan))
            p.line(x(a), at, x(b), at, "ink" if fazan else "sub", 4)
            p.mark(x(a), at, fazan)
            p.mark(x(b), at, fazan)
            t(x(b) + 16, at + 7, f"{a} and {b} s", 19) if x(b) < 700 else t(x(a) + 20, at - 14, f"{a} and {b} s", 19)
            about.append(f"{name}, {'with Fazan' if fazan else 'plain'}: {a} and {b} seconds.")
        if g < 2:
            p.line(0, y + 62, 840, y + 62)
    p.save("bench-repeats", 364, "Two runs of three whole cases on Sonnet, without and with Fazan.", " ".join(about))


if __name__ == "__main__":
    for draw in (tally, margin, ratio, intervals, spread):
        for dark in (False, True):
            draw(Plate(dark))
