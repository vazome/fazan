# /// script
# requires-python = ">=3.11"
# dependencies = ["fonttools==4.69.1", "uharfbuzz==0.57.0"]
# ///
"""Draws the figures of docs/benchmarks.md, light and dark, from evals/results/lean/scores.json and, for the command /fazan, from
evals/results/sealed/scores.json: 'uv run design/benchmarks.py'."""
from functools import cache
from itertools import combinations
import json
from math import log2
from pathlib import Path
from xml.sax.saxutils import escape

from fontTools.pens.boundsPen import BoundsPen
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.ttLib import TTFont
import uharfbuzz as hb

HERE = Path(__file__).resolve().parent
OUT = HERE.parent / "assets"
DATA = json.loads((HERE.parent / "evals/results/lean/scores.json").read_text(encoding="utf-8"))
DATA["with-luna"] = json.loads((HERE.parent / "evals/results/after-quoting-rule/round-2/scores.json").read_text(encoding="utf-8"))["with-luna"]  # its last run
SEALED = json.loads((HERE.parent / "evals/results/sealed/scores.json").read_text(encoding="utf-8"))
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
WIDE = 640  # narrow, so that the words stay large enough on a phone
LIGHT = dict(ink="#12382F", sub="#48665E", rule="#C9D6D0", red="#D92B2B", pale="#7E998D", ground="#FFFFFF")
DARK = dict(ink="#FCF5F5", sub="#9DB5AA", rule="#3A544C", red="#E8423E", pale="#48665E", ground="#0D1117")


def side(model, fazan):
    return DATA[f"{'with' if fazan else 'without'}-{model}"]


def pairs(test, model):
    """How each question went: 'both', 'gained' (right only with Fazan), 'lost' (right only without) or 'never'."""
    plain, fazan = ({int(q): all(v) for q, v in side(model, one)[test]["checks"].items()} for one in (0, 1))
    assert plain.keys() == fazan.keys() and len(plain) == TESTS[test][1], (test, model)
    return {q: {(1, 1): "both", (0, 1): "gained", (1, 0): "lost", (0, 0): "never"}[plain[q], fazan[q]] for q in sorted(plain)}


def right(model, fazan):
    return sum(way in ("both", "gained" if fazan else "lost") for test in TESTS for way in pairs(test, model).values())


def total(model, fazan, key, tests=TESTS):
    return sum(side(model, fazan)[test]["totals"][key] for test in tests)


# The same order in every figure: the most right answers won with Fazan first.
ORDER = sorted(MODELS, key=lambda m: right(m, 0) - right(m, 1))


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
            index, shift = g.codepoint, 0
            assert index, words
            if bold and font.getGlyphName(index) == "uniFF10":  # Besley's zero for tables has no bold
                index = font.getGlyphID("zero")
                shift = (pos.x_advance - shaped.get_glyph_h_advance(index)) / 2
            path, box = glyph(bold, index)
            if path:
                key = f'{"b" if bold else "r"}{index}'
                self.defs[key] = path
                dx = cursor + pos.x_offset + shift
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

    def arrow(self, x, y, long=24):
        """Besley has no arrow."""
        self.parts.append(f'<path d="M{x:.2f} {y:.2f}h{long}m-7 -6l7 6l-7 6" fill="none" stroke="{self.c["sub"]}" stroke-width="2.2" stroke-linejoin="round" stroke-linecap="round"/>')

    def save(self, stem, height, title, about):
        for item, x, y, right, bottom in self.labels:
            assert -1 < x < right < WIDE + 1 and 0 < y < bottom < height, (stem, item, x, y, right, bottom)
        for a, b in combinations(self.labels, 2):
            assert a[3] + 3 < b[1] or b[3] + 3 < a[1] or a[4] < b[2] or b[4] < a[2], (stem, a, b)
        defs = "".join(f'<path id="{k}" d="{v}"/>' for k, v in self.defs.items())
        (OUT / f"{stem}{'-dark' if self.dark else ''}.svg").write_text("\n".join([
            '<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" '
            f'viewBox="0 0 {WIDE} {height:.0f}" role="img" aria-labelledby="title description">',
            f'<title id="title">{escape(title)}</title>', f'<desc id="description">{escape(about)}</desc>',
            f"<defs>{defs}</defs>", '<g aria-hidden="true">', *self.parts, "</g>", "</svg>", ""]), encoding="utf-8")
        if not self.dark:
            print(f"{stem}: {title} {about}\n")


def cell(p, x, y, way, size=10.6):
    """One question. The four ways differ in shape and weight, so they can be told apart without colour."""
    if way == "lost":
        p.box(x, y + size * .2, size, size * .6, "red")
    elif way == "never":
        p.box(x, y, size, size, "sub", True)
    else:
        p.box(x, y, size, size, "ink" if way == "gained" else "pale")


def answers(p):
    """Every question is one mark, the two sides compared question by question."""
    t, about = p.text, []
    for k, (way, words) in enumerate((("both", "Right both times"), ("gained", "Only with Fazan"), ("lost", "Only without"), ("never", "Never right"))):
        x, y = k % 2 * 230, 20 + k // 2 * 30
        cell(p, x, y - 15, way, 16)
        t(x + 25, y, words, 19)
    step, gap, row, top = 14.4, 640 - 43 * 14.4 + 3.8, 80, 140
    p.arrow(t(0, 98, "Without", 19, "sub") + 9, 92)
    t(118, 98, "with Fazan", 19, "sub")
    t(410, 98, "Out of 43", 19, "sub", align="end")
    t(WIDE, 98, "Cost", 19, "sub", align="end")
    p.line(0, 110, WIDE, 110)
    for m, model in enumerate(ORDER):
        y, (a, b), (paid, pays) = top + m * row, (right(model, 0), right(model, 1)), (total(model, 0, "usd"), total(model, 1, "usd"))
        t(0, y, MODELS[model], 23, bold=True)
        for x, words, size, bold in ((334, a, 25, True), (410, b, 25, True), (537, f"${paid:.2f}", 20, False), (WIDE, f"${pays:.2f}", 20, False)):
            t(x, y, words, size, bold=bold, align="end")
        p.arrow(344, y - 8)
        p.arrow(547, y - 7)
        x, counts = 0, []
        for test, (name, n) in TESTS.items():
            ways = sorted(pairs(test, model).values(), key=("both", "gained", "lost", "never").index)
            for way in ways:
                cell(p, x, y + 15, way)
                x += step
            x += gap
            counts.append(f"{name.lower()}, {ways.count('gained')} only with Fazan and {ways.count('lost')} only without")
        about.append(f"{MODELS[model]}: {a} right without Fazan, {b} with it; {'; '.join(counts)}; ${paid:.2f} and ${pays:.2f}.")
    low, split = top + len(ORDER) * row - 34, TESTS["find"][1] * step
    for x, to, words in ((0, split - 3.8, "12 documents"), (split + gap, WIDE, "31 law questions with a date")):
        p.line(x, low, to, low, "sub")
        t(x, low + 24, words, 19, "sub")
    p.save("bench-answers", low + 34, "43 questions, each asked once without and once with Fazan.", " ".join(about))


# What is asked -> the rounds of Opus alone and of the command /fazan, and how many of a round count. Lists have no planted faults.
JUDGED = {
    "Questions on little-known Spanish law": (["little-known law / Opus alone"], ["little-known law / typed"]),
    "Hard questions: Spain, the EU, 13 other countries": (["hard questions / Opus alone"], ["hard questions / typed"]),
    "Faults planted in letters": (["jobs / Opus alone", "new letters / Opus alone"], ["jobs / typed, version 4 (with the judge)", "new letters / typed"]),
}


def judged(p):
    """Opus alone beside Haiku with Opus as its judge: a square for each answer or fault, and the mean cost of one question or letter."""
    t, about, y = p.text, [], 20
    means = {}
    for name, rounds in JUDGED.items():
        for n, names in enumerate(rounds):
            rows = [r for one in names for r in SEALED.get(one, {}).values() if "planted" in r or "jobs" not in one]
            total = sum(r.get("planted", 1) for r in rows)
            means[name, n] = (round(sum(r["right"] * r.get("planted", 1) for r in rows)), total, sum(r["usd_searches"] for r in rows) / len(rows), len(rows))
    most = max(usd for *_, usd, _ in means.values())
    for name in JUDGED:
        t(0, y, name, 20, bold=True)
        for n, who in enumerate(("Opus alone", "/fazan")):
            good, total, usd, _ = means[name, n]
            at, step = y + 32 + n * 30, 256 / total
            t(0, at, who, 19)
            for k in range(total):
                p.box(112 + k * step, at - 14, step * .78, 15, "pale" if not n else "ink", k >= good) if k < good or step > 8 else p.box(112 + k * step, at - 1, step * .78, 2, "sub")
            end = t(380, at, f"{good} of {total}", 19)
            assert end < 462
            wide = 110 * usd / most
            p.box(468, at - 14, max(wide, 2), 15, "pale" if not n else "ink")
            t(468 + wide + 7, at, f"${usd:.2f}", 19)
            about.append(f"{name}, {who}: {good} of {total} right, ${usd:.3f} each.")
        y += 110
    p.save("bench-judge", y - 24, "Opus 5.6 alone beside the command /fazan, where Haiku 5.5 does the work and Opus judges it.", " ".join(about))


def ratios(p, stem, title, less, more, panels):
    """With Fazan divided by without, all sessions together. Half and double take the same distance."""
    t, about, row, scale = p.text, [], 40, 48
    p.box(0, 4, 16, 16, "ink")
    x = t(25, 20, f"{less} with Fazan", 19) + 28
    p.box(x, 4, 16, 16, "red")
    t(x + 25, 20, f"{more} with Fazan", 19)
    low = 134 + row * len(ORDER) - 20
    for g, (name, key, tests) in enumerate(panels):
        same = 262 + g * 244
        t(same, 66, name, 20, bold=True, align="mid")
        for shift, words in ((-scale, "−50%"), (0, "0"), (scale, "+100%")):
            t(same + shift, 94, words, 18, "sub", align="mid")
            p.line(same + shift, 102, same + shift, low if not shift else 109, "sub", 1 if shift else 1.5)
        for m, model in enumerate(ORDER):
            y = 128 + m * row
            if not g:
                t(0, y + 7, MODELS[model], 20, bold=True)
            share = total(model, 1, key, tests) / total(model, 0, key, tests)
            change, end = 100 * (share - 1), same + log2(share) * scale
            words = f"{'+' if change > 0 else '−'}{abs(change):.{int(abs(change) < 1)}f}%"
            p.box(min(same, end), y - 8, abs(end - same), 16, "red" if change > 0 else "ink")
            t(end + (8 if change > 0 else -8), y + 7, words, 20, align="start" if change > 0 else "end")
            about.append(f"{name}, {MODELS[model]}: {words}.")
    p.save(stem, low + 8, title, " ".join(about))


def cost(p):
    ratios(p, "bench-cost", "Cost of all 43 questions with Fazan, compared with the same model without it.", "Costs less", "Costs more",
           (("AI tokens only", "usd", TESTS), ("AI + web search", "usd_searches", TESTS)))


def time(p):
    ratios(p, "bench-time", "Time with Fazan, compared with the same model without it.", "Faster", "Slower",
           (("12 documents", "sec", ("find",)), ("31 law questions", "sec", ("dated",))))


def changed():
    """The table of docs/benchmarks.md that names the dated questions which went differently."""
    for model in ORDER:
        ways = pairs("dated", model)
        names = ["; ".join(DATED[q] for q, one in ways.items() if one == way) or "–" for way in ("gained", "lost", "never")]
        print("|", MODELS[model], "|", " | ".join(names), "|")


if __name__ == "__main__":
    for draw in (judged, answers, cost, time):
        for dark in (False, True):
            draw(Plate(dark))
    changed()
