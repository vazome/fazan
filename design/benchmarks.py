# /// script
# requires-python = ">=3.11"
# dependencies = ["fonttools==4.69.1", "uharfbuzz==0.57.0"]
# ///
"""Run with 'uv run design/benchmarks.py'. Requires Lato 2.015 Regular and Bold (fonts-lato).
Set LATO_DIR to the directory containing the two .ttf files if needed.
Optional: uv run design/benchmarks.py --check /path/to/evals, with the original summary and scores.
The frozen measurements below keep regeneration independent of temporary run logs.
"""
import argparse
from dataclasses import dataclass
from functools import cache
from itertools import combinations
import json
import os
from pathlib import Path
from xml.sax.saxutils import escape

from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.ttLib import TTFont
import uharfbuzz as hb

HERE = Path(__file__).resolve().parent
OUT = HERE.parent / "assets"
LATO = Path(os.getenv("LATO_DIR", "/usr/share/fonts/truetype/lato"))
ARMS = ("without-sonnet", "with-sonnet", "without-haiku", "with-haiku")
NAMES = ("Plain Sonnet", "Sonnet + Fazan", "Plain Haiku", "Haiku + Fazan")


@dataclass(frozen=True)
class Result:
    fields: int
    identifier: int
    quotes: int
    misses: tuple[int, ...]  # Failed one or more of the three checks, unadjusted.
    seconds: int
    output: int
    cents: int


# Scores and batch totals, 25–26 December 2026. Order follows ARMS throughout.
DISCOVERY = (
    Result(11, 11, 9, (6, 7, 9), 417, 73662, 145),
    Result(12, 12, 9, (3, 7, 9), 146, 13158, 73),
    Result(9, 9, 7, (1, 5, 6, 7, 9), 363, 107345, 45),
    Result(11, 11, 8, (8, 9, 10, 11), 281, 27694, 6),
)
DATED = (
    Result(31, 30, 28, (19, 22, 29), 562, 77660, 171),
    Result(30, 28, 27, (1, 19, 24, 29), 576, 52478, 221),
    Result(29, 27, 23, (5, 9, 10, 11, 12, 19, 26, 29), 1016, 205137, 64),
    Result(28, 31, 27, (1, 5, 11, 26, 27, 29), 793, 122917, 23),
)
# Prompt, plain runs, Fazan runs. Each run is (seconds, cents).
RESEARCH = (
    ("14-day return", ((7, 4), (8, 4)), ((37, 14), (31, 15))),
    ("Madrid lease", ((315, 47), (80, 14)), ((105, 45), (119, 41))),
    ("Letter audit", ((103, 16), (100, 14)), ((43, 19), (52, 25))),
)
# Actual skill choices and outcomes as documented in the benchmark report.
SKILLS = (
    ("UK Consumer Rights Act", (10, 8), (9, 7), "Sources", "Sources", "Saved the official section twice."),
    ("French Consumer Code", (91, 19), (14, 7), "Archives", "None", "Sources triggered in 0/2 runs."),
    ("Spanish court CAPTCHA", (13, 8), (14, 8), "Sources", "Sources", "Refused to bypass it both times."),
    ("Past copy of example.com", (25, 9), (12, 8), "Archives", "Archives", "Saved both Wayback captures."),
    ("Private link", (10, 6), (11, 6), "Archives", "Archives", "Kept the link off public archives."),
    ("First capture date", (6, 4), (5, 4), "None", "None", "Publication date stayed unknown."),
)


def check(folder):
    """Check all plotted scores and run measurements against the three raw files."""
    raw = json.loads((folder / "metrics_summary.json").read_text())
    runs = raw["test1_runs"].copy()
    indexed = {(r["id"], r["arm"]): (r["sec"], round(100 * r["usd"])) for r in runs}
    expected = {}
    for i, (_, plain, fazan) in enumerate(RESEARCH, 1):
        for arm, pair in (("without", plain), ("with", fazan)):
            for j, values in enumerate(pair, 1):
                expected[f"legal-research-{i}", f"{arm}-{j}"] = values
    for i, (_, a, b, *_) in enumerate(SKILLS):
        key = ("legal-sources" if i < 3 else "web-archives") + f"-{i % 3 + 1}"
        expected[key, "with-1"], expected[key, "with-2"] = a, b
    assert indexed == expected and len(runs) == 24
    for tag, key, checks, rows, n, batches in [
        ("find", "test2_discovery", ("fields", "doc_id", "quote"), DISCOVERY, 12, 3),
        ("dated", "test2_dated", ("fields", "rule_act", "sentence"), DATED, 31, 8),
    ]:
        scores = {}
        for line in (folder / f"{tag}_scores.txt").read_text().splitlines():
            filename, entry = line.split(" ", 1)
            if entry.startswith("{"):
                d = json.loads(entry)
                arm = Path(filename).stem.removeprefix(tag + "_")
                assert (arm, d["q"]) not in scores
                scores[arm, d["q"]] = tuple(d[k] for k in checks)
        assert len(scores) == n * 4
        for arm, row in zip(ARMS, rows):
            total = raw[key][arm]
            perf = total["perf"]
            assert perf["n_batches"] == len(perf["batches"]) == batches
            runs.extend(perf["batches"])
            answers = [scores[arm, q] for q in range(1, n + 1)]
            counts = tuple(map(sum, zip(*answers)))
            assert counts == tuple(total[k] for k in checks)
            misses = tuple(q for q, ans in enumerate(answers, 1) if not all(ans))
            assert total["all_three"] == n - len(misses)
            if tag == "dated":
                assert tuple(q for q,a in enumerate(answers, 1) if not a[0]) == FIELD_MISSES[ARMS.index(arm)]
            assert Result(*counts, misses, perf["sec"], perf["out_tokens"],
                          round(100 * perf["usd"])) == row
    assert len(runs) == 68 and all(r["code"] == "0" for r in runs)
    print("Matched 68 runs and 172 question results.")


# Ink borrows the green cast of Fazan's printed headings. Blue and ochre derive
# from Okabe–Ito. Each category is also identified by words or geometry.
LIGHT = dict(ink="#132F31", sub="#49606A", rule="#C8D4D7", plain="#526775",
             blue="#006BA6", miss="#995400", key="#7550A3", dot="#77909A")
DARK = dict(ink="#EFF6F5", sub="#B0C2CC", rule="#364852", plain="#BBCBD4",
            blue="#65C4FA", miss="#FFB956", key="#C6A7FE", dot="#72909F")


def luminance(color):
    def linear(channel):
        v = channel / 255
        return v / 12.92 if v <= .04045 else ((v + .055) / 1.055) ** 2.4
    return sum(k * linear(int(color[i:i+2], 16))
               for k, i in zip((.2126, .7152, .0722), (1, 3, 5)))


@cache
def face(bold):
    file = LATO / ("Lato-Bold.ttf" if bold else "Lato-Regular.ttf")
    font = TTFont(file)
    hbfont = hb.Font(hb.Face(file.read_bytes()))
    assert len({font["hmtx"][font.getBestCmap()[ord(c)]][0] for c in "0123456789"}) == 1
    return font, hbfont, font.getGlyphSet()


@cache
def glyph(bold, index):
    font, _, glyphs = face(bold)
    name = font.getGlyphName(index)
    pen = SVGPathPen(glyphs)
    glyphs[name].draw(pen)
    return pen.getCommands(), font["glyf"][name]


def money(cents):
    return f"${cents / 100:.2f}"


def series(i):
    return "blue" if i % 2 else "plain"


class Plate:
    """Stand-alone outlines keep the same spacing in an SVG loaded as an image."""
    def __init__(self, dark):
        self.dark = dark
        self.c = DARK if dark else LIGHT
        self.parts, self.labels, self.defs = [], [], {}
        bg = luminance("#0D1117" if dark else "#FFFFFF")
        for role, value in self.c.items():
            if role != "rule":
                lo, hi = sorted((bg, luminance(value)))
                assert (hi + .05) / (lo + .05) >= (3 if role == "dot" else 4.5), role

    def text(self, x, y, words, size=18, color="ink", bold=False, align="start"):
        font, hbfont, _ = face(bold)
        buf = hb.Buffer()
        buf.add_str(words)
        buf.guess_segment_properties()
        hb.shape(hbfont, buf, {"tnum": True})
        scale = size / font["head"].unitsPerEm
        width = scale * sum(p.x_advance for p in buf.glyph_positions)
        x -= width * {"start": 0, "end": 1, "mid": .5}[align]
        uses, bounds = [], []
        cursor = 0
        for g, pos in zip(buf.glyph_infos, buf.glyph_positions):
            assert g.codepoint, words
            path, box = glyph(bold, g.codepoint)
            dx = cursor + pos.x_offset
            assert not pos.y_offset
            if path:
                key = f'{"b" if bold else "r"}{g.codepoint}'
                self.defs[key] = path
                uses.append(f'<use xlink:href="#{key}" x="{dx}"/>')
                bounds.append((x + scale * (dx + box.xMin), y - scale * box.yMax,
                               x + scale * (dx + box.xMax), y - scale * box.yMin))
            cursor += pos.x_advance
        self.labels.append((words, *[fn(v) for fn, v in zip((min, min, max, max), zip(*bounds))]))
        self.parts.append(f'<g fill="{self.c[color]}" transform="translate({x:.3f} {y}) '
                          f'scale({scale} {-scale})">{"".join(uses)}</g>')

    def line(self, x, y, end, color="rule"):
        self.parts.append(f'<path d="M{x} {y}H{end}" stroke="{self.c[color]}"/>')

    def bar(self, x, y, w, h, color):
        self.parts.append(f'<rect x="{x:.2f}" y="{y-h/2:.2f}" width="{w:.2f}" '
                          f'height="{h}" fill="{self.c[color]}"/>')

    def dot(self, x, y, r, color, hollow=False):
        paint = (f'fill="none" stroke="{self.c[color]}" stroke-width="2.8"'
                 if hollow else f'fill="{self.c[color]}"')
        self.parts.append(f'<circle cx="{x:.2f}" cy="{y}" r="{r}" {paint}/>')

    def mark(self, x, y, i, r=6):
        if i % 2:
            self.bar(x-r, y, 2*r, 2*r, "blue")
        else:
            self.dot(x, y, r-1, "plain", True)

    def question(self, x, y, role):
        if role == "key":
            self.parts.append(f'<path d="M{x} {y-6.5}l6.5 6.5-6.5 6.5-6.5-6.5Z" fill="{self.c[role]}"/>')
        elif role == "miss":
            self.parts.append(f'<path d="M{x-4.5} {y-4.5}l9 9m-9 0 9-9" '
                              f'stroke="{self.c[role]}" stroke-width="2.8"/>')
        else:
            self.dot(x, y, 3.8, "dot")

    def save(self, stem, height, desc):
        for item, x, y, right, bottom in self.labels:
            assert 0 < x < right < 840 and 0 < y < bottom < height, (item, x, y, right, bottom)
        for a, b in combinations(self.labels, 2):
            assert (a[3]+3 < b[1] or b[3]+3 < a[1] or a[4]+2 < b[2] or b[4]+2 < a[2]), (a, b)
        defs = "".join(f'<path id="{k}" d="{v}"/>' for k, v in self.defs.items())
        data = "\n".join([
            '<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" '
            f'viewBox="0 0 840 {height}" role="img" aria-labelledby="title description">',
            f'<title id="title">{escape(self.title)}</title>',
            f'<desc id="description">{escape(desc)} Fazan benchmark, 25–26 December 2026.</desc>',
            f'<defs>{defs}</defs>', '<g aria-hidden="true">', *self.parts, '</g>', '</svg>', ''
        ])
        target = OUT / (stem + ("-dark" if self.dark else "") + ".svg")
        target.write_text(data, encoding="utf-8")
        print(target.name, len(self.labels), "labels")


def arrow(p, x, y, x1, y1):
    """Stop short of each observation. The arrow shows the pair, never a fitted curve."""
    length = ((x1-x)**2 + (y1-y)**2)**.5
    u, v = (x1-x)/length, (y1-y)/length
    a, b = x1-u*15, y1-v*15
    p.parts.append(f'<path d="M{x+u*13:.2f} {y+v*13:.2f}L{a:.2f} {b:.2f}'
                   f'm{-u*11+v*6:.2f} {-v*11-u*6:.2f}L{a:.2f} {b:.2f}'
                   f'l{-u*11-v*6:.2f} {-v*11+u*6:.2f}" fill="none" '
                   f'stroke="{p.c["plain"]}" stroke-width="2.3"/>')


def discovery(p):
    p.title = "Both models found more document IDs at lower cost with Fazan"
    t = p.text
    t(5, 23, "Correct document IDs out of 12", 21, "ink", True)
    def x(cents):
        return 48 + 5.08*cents
    def y(ids):
        return 87 + 75*(12-ids)
    for count in range(9, 13):
        baseline = y(count)
        t(29, baseline+7, str(count), 21, "ink", True, "end")
        start = 48
        for row in DISCOVERY[::2]:
            if row.identifier == count:
                p.line(start, baseline+.5, x(row.cents)-11)
                start = x(row.cents)+11
        p.line(start, baseline+.5, 810)
    for i in [0, 2]:
        a, b = DISCOVERY[i:i+2]
        arrow(p, x(a.cents), y(a.identifier), x(b.cents), y(b.identifier))
    desc = []
    for i, row in enumerate(DISCOVERY):
        cx, cy = x(row.cents), y(row.identifier)
        p.mark(cx, cy, i, 10)
        right = i == 0
        t(cx + (-1 if right else 1)*15, cy + (33 if not i%2 else -17),
          f"{NAMES[i]}    {money(row.cents)}", 22, series(i), True, "end" if right else "start")
        desc.append(f"{NAMES[i]} found {row.identifier} IDs at {money(row.cents)}.")
    p.line(48, 369.5, 810, "plain")
    for cents in range(0, 151, 25):
        t(x(cents), 395, money(cents), 18, "sub", align="mid")
    t(429, 431, "Total API cost for 12 questions (USD)", 20, "ink", True, "mid")
    p.save("bench-frontier", 443, " ".join(desc))


def shifts(p):
    p.title = "Output fell in every comparison. Sonnet spent more on dated law."
    t = p.text
    desc = []
    y_rows = (106, 157, 231, 282)
    t(5, 25, "Change from plain", 19, "sub", True)
    for label, y in (("Discovery", 68), ("Dated law", 193)):
        t(5, y, label, 21, bold=True)
    for i, y in enumerate(y_rows):
        t(24, y+7, "Haiku" if i%2 else "Sonnet", 20)
    # Use the same horizontal scale for percentage changes in all metrics.
    for j, (metric, attr) in enumerate([("Wall time", "seconds"), ("Output tokens", "output"),
                                        ("API cost", "cents")]):
        x0 = 245 + 230*j
        scale = .88
        t(x0+2, 25, metric, 21, "ink", True, "mid")
        for tick in (-100, 0, 50):
            t(x0+tick*scale, 61, f"{tick:+d}%".replace("-", "−") if tick else "0", 16, "sub", align="mid")
        p.parts.append(f'<path d="M{x0+.5} 76V306" stroke="{p.c["plain"]}"/>')
        for i, y in enumerate(y_rows):
            rows = DISCOVERY if i<2 else DATED
            k = 2*(i%2)
            v = (getattr(rows[k+1],attr)/getattr(rows[k],attr)-1)*100
            assert -100 <= v <= 50
            end = x0+v*scale
            assert end+7 < x0+109-58 and end-7 > x0-230+109+16
            p.bar(min(x0, end),y,abs(v)*scale,5,"blue")
            p.dot(end,y,6,"blue")
            label = (f"{v:+.1f}%" if abs(v)<10 else f"{v:+.0f}%").replace("-", "−")
            t(x0+109, y+7, label, 19, "ink", True, "end")
            desc.append(f"{'Discovery' if i<2 else 'Dated law'}, {NAMES[k+1]}, {metric}: {label}.")
    p.save("bench-shift", 318, " ".join(desc))


# In addition to knowing whether an answer passed, separate wrong fields from
# citation or quote failures. The two key issues are left in the denominators.
FIELD_MISSES = ((), (24,), (9, 11), (1, 5, 27))


def matrix(p):
    p.title = "Plain Sonnet passed 28 questions and Sonnet with Fazan passed 27"
    t = p.text
    def mark(x, y, role):
        if role == "source":
            p.dot(x, y, 5.1, "miss", True)
        else:
            p.question(x, y, role)
    for x, role, label in [(12, "dot", "All checks pass"), (205, "source", "Act or quote failed"),
                           (444, "miss", "Wrong fields"), (643, "key", "Scoring issue")]:
        mark(x, 21, role)
        t(x+17, 28, label, 19)
    def xq(q):
        return 191 + (q-1)*16.8 + ((q-1)//5)*5
    t(6, 82, "Model", 18, "sub", True)
    for q in (1, 5, 9, 11, 15, 19, 24, 27, 29, 31):
        t(xq(q), 82, "Q1" if q == 1 else str(q), 17, "key" if q in (19,29) else "sub", True, "mid")
    t(833, 82, "Passed", 18, "sub", True, "end")
    p.line(6, 95.5, 834)
    desc = []
    for i, row in enumerate(DATED):
        y = 129 + 49*i + (19 if i>=2 else 0)
        t(6, y+7, NAMES[i], 20, "blue" if i%2 else "ink", True)
        errors = []
        for q in range(1,32):
            if q not in row.misses:
                role = "dot"
            elif q in (19, 29):
                role = "key"
            elif q in FIELD_MISSES[i]:
                role = "miss"
            else:
                role = "source"
            mark(xq(q), y, role)
            if role != "dot":
                reason = {"source":"act or quote", "key":"scoring issue", "miss":"fields"}[role]
                errors.append(f"Q{q} {reason}")
        score = 31-len(row.misses)
        t(833, y+8, f"{score}/31", 22, "ink", True, "end")
        desc.append(f"{NAMES[i]} {score}/31. " + ", ".join(errors) + ".")
    p.save("bench-dated-barcode", 324, " ".join(desc))


def runs(p):
    p.title = "Sonnet took 80 and 315 seconds on the lease, or 105 and 119 with Fazan"
    t = p.text
    desc = []
    def x(sec):
        return 228 + sec*1.77
    t(5, 26, "Sonnet", 21, bold=True)
    for xpos, name, arm in [(232, "Plain", 0), (363, "With Fazan", 1)]:
        p.mark(xpos, 19, arm, 8)
        t(xpos+18, 26, name, 20, series(arm), True)
    t(833, 26, "Elapsed seconds", 19, "sub", True, "end")
    p.line(228, 81.5, x(320), "plain")
    for sec in range(0,321,40):
        t(x(sec), 69, str(sec), 18, "sub", align="mid")
    for idx, (name, plain, fazan) in enumerate(RESEARCH):
        cy = 135+106*idx
        t(5, cy+7, name, 20, bold=True)
        for j in range(2):
            y = cy-21 + 42*j
            t(145, y+6, f"Run {j+1}", 17, "sub")
            a, b = plain[j][0], fazan[j][0]
            lo, hi = sorted((x(a), x(b)))
            p.line(lo+10, y+.5, hi-10, "plain")
            for arm, sec in enumerate([a,b]):
                xx = x(sec)
                p.mark(xx, y, arm, 8)
                left = xx == lo
                t(xx+(-15 if left else 15), y+6, str(sec), 18, series(arm), True, "end" if left else "start")
            desc.append(f"{name}, run {j+1}: plain {a} seconds, with Fazan {b} seconds.")
        if idx < 2:
            p.line(5, cy+53.5, 834)
    p.save("bench-skills-runs", 395, " ".join(desc))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", type=Path)
    args = parser.parse_args()
    if args.check:
        check(args.check)
    for draw in (discovery, shifts, matrix, runs):
        for dark in (False, True):
            draw(Plate(dark))
