"""Draws the three pictures of the README: questions, dates and quote, for light and dark pages, and the social image. Run: design/build.sh"""
from functools import cache
from build import GREEN, RED, RED2, CREAM, W, SVGPathPen, TTFont, TransformPen, d, fill, instantiateVariableFont, mark, n, name as WORDMARK, save

LIGHT = {"ink": GREEN, "second": "#48665E", "red": RED, "fold": "#A11B1E"}
DARK = {"ink": CREAM, "second": "#9DB5AA", "red": RED2, "fold": "#A92A29"}


@cache
def font(weight):
    f = instantiateVariableFont(TTFont(W + "/font/Besley.ttf"), {"wght": weight})
    return f.getGlyphSet(), f.getBestCmap(), f["head"].unitsPerEm


def text(x, y, words, size, color, weight=400, anchor=0):
    """Words as outlines; anchor: 0 starts at x, .5 is centred on it, 1 ends there."""
    glyphs, cmap, upm = font(weight)
    k = size / upm
    x -= anchor * k * sum(glyphs[cmap[ord(c)]].width for c in words)
    out = ""
    for c in words:
        g, pen = glyphs[cmap[ord(c)]], SVGPathPen(glyphs, ntos=n)
        g.draw(TransformPen(pen, (k, 0, 0, -k, x, y)))
        out, x = out + pen.getCommands(), x + g.width * k
    assert x <= 841, f"{words!r} runs off the picture"
    return fill(color, out)


def polygon(color, *points):
    return fill(color, "M" + "L".join(f"{n(x)} {n(y)}" for x, y in points) + "z")


def questions(c):
    """The logo opened up: the lines on the pad are questions that people bring. The name and the last line end level with the photo."""
    k, top, bottom, left = .64, 12, 234, 256
    x, y = -4, top - 82.5 * k
    ink, line, face, _ = mark(-200, 712, text=False)
    out = fill(c["ink"], d(ink, k, x, y)) + fill(c["red"], d(line, k, x, y) + d(face, k, x, y))
    scale = 64 / 232  # the capital is 232 high in WORDMARK, and starts at (600, 140)
    out += f'<g transform="translate({left - 2 - 600 * scale:.1f} {top - 140 * scale:.1f}) scale({scale:.4f})">{fill(c["ink"], WORDMARK)}</g>'
    lines = ["Which law applies currently?", "When is the last day to appeal?", "Has the law changed since?"]
    return 246, "Fazan. " + " ".join(lines), out + "".join(text(left, bottom - 48 * (2 - i), q, 34, c["ink"]) for i, q in enumerate(lines))


def dates(c):
    """Article 9.1 of BOE-A-1994-26003 as a ribbon, 4.9 units a day from 15 November 2018; the last stretch goes on until today."""
    t, high, low = 26, 112, 196
    a, b, e = 167, 343, 544  # 19 December 2018, 24 January and 6 March 2019
    h = t / 2
    out = "".join(polygon(c["fold"], *p) for p in (
        [(a - h, high + t), (a + h, high), (a + h, low), (a - h, low + t)],
        [(b - h, high), (b + h, high + t), (b + h, low + t), (b - h, low)],
        [(e - h, high + t), (e + h, high), (e + h, low), (e - h, low + t)]))
    out += "".join(polygon(c["red"], *p) for p in (
        [(0, low), (a + h, low), (a - h, low + t), (0, low + t)],
        [(a + h, high), (b - h, high), (b + h, high + t), (a - h, high + t)],
        [(b - h, low), (e + h, low), (e - h, low + t), (b + h, low + t)],
        [(e + h, high), (840, high), (840, high + t), (e - h, high + t)]))
    for x, y, years in ((4, low, "3"), (a + 22, high, "5"), (b + 26, low, "3"), (e + 26, high, "5")):
        out += text(x, y - 14, years, 92, c["ink"], 700) + text(x + 62, y - 14, "years", 24, c["ink"])
    for x, day in ((a, "19 Dec 2018"), (b, "24 Jan 2019"), (e, "6 Mar 2019")):
        out += text(x, low + t + 30, day, 18, c["second"], anchor=.5)
    signed = 426  # 10 February 2019
    out += polygon(c["ink"], (signed - 1, low + t), (signed + 1, low + t), (signed + 1, 286), (signed - 1, 286))
    out += text(signed, 314, "Lease signed 10 February", 22, c["ink"], 700, .5) + text(840, high + t + 34, "Today’s text", 22, c["ink"], 700, 1)
    return 326, "Minimum term of a home lease in Spain: 3 years, 5 from 19 December 2018, 3 from 24 January 2019, 5 from 6 March 2019 until today", out


def quote(c):
    out = text(0, 52, "“durante un periodo de", 46, c["second"]) + text(0, 130, "quince", 78, c["red"], 700)
    out += text(300, 130, "días naturales", 46, c["second"]) + text(0, 194, "sin indicar el motivo”", 46, c["second"])
    return 214, "A quotation with a wrong word, quince; the law says catorce", out + text(840, 194, "The law says catorce.", 24, c["ink"], 700, 1)


for draw in (questions, dates, quote):
    for ending, colors in (("", LIGHT), ("-dark", DARK)):
        height, title, body = draw(colors)
        save(f"{draw.__name__}{ending}.svg", f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 840 {height}"><title>{title}</title>{body}</svg>\n')

# social image: the questions on the dark ground of GitHub, in the middle of the card. The red line runs from edge to edge.
_, title, body = questions(DARK)
k = 1100 / 782.6  # the picture is 782.6 wide up to its longest question
save("../design/social.svg", f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1280 640"><title>{title}</title>{fill("#0D1117", "M0 0h1280v640H0z")}<g transform="translate(90 {320 - 123 * k:.1f}) scale({k:.4f})">{body}</g></svg>\n')
