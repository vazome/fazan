# /// script
# dependencies = ["fonttools", "uharfbuzz"]
# ///
"""Writes outlines.ts: the letters of Besley as outlines, for text that is zoomed. Run it with `uv run src/outlines.py`.

A browser paints text at a few sizes and stretches it between them, so that text in a zoom turns soft and sharp by turns. An outline
is drawn anew at each size. Units are those of the font.
"""
from io import BytesIO
import json
from pathlib import Path
import string

from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont
import uharfbuzz as hb

HERE = Path(__file__).parent
FONT = HERE / "../../font/Besley.ttf"
LETTERS = string.ascii_letters + string.digits + " .,?!'-"
WEIGHTS = (600, 700)


def main() -> None:
    out = {}
    for weight in WEIGHTS:
        font = instantiateVariableFont(TTFont(FONT), {"wght": weight})
        glyphs, names = font.getGlyphSet(), font.getBestCmap()
        letters = {}
        for letter in LETTERS:
            pen = SVGPathPen(glyphs, ntos=lambda n: str(round(n)))
            glyphs[names[ord(letter)]].draw(pen)
            letters[letter] = [round(glyphs[names[ord(letter)]].width), pen.getCommands()]
        file = BytesIO()
        font.save(file)
        shaper = hb.Font(hb.Face(file.getvalue()))
        kerns = {}
        for first in LETTERS:
            for second in LETTERS:
                text = hb.Buffer()
                text.add_str(first + second)
                text.guess_segment_properties()
                hb.shape(shaper, text, {"liga": False, "clig": False, "calt": True})
                if len(text.glyph_positions) == 2 and (kern := round(text.glyph_positions[0].x_advance - letters[first][0])):
                    kerns[first + second] = kern
        out[weight] = {"letters": letters, "kerns": kerns}
    head = font["hhea"]
    lines = ["// Written by outlines.py. Of each weight: the width and outline of each letter, and what the distance between two letters differs by.",
             f"export const EM = {font['head'].unitsPerEm}, ASCENT = {head.ascent}, DESCENT = {-head.descent}; // hhea; line gap {head.lineGap}"]
    lines.append("export const OUTLINES: Record<number, { letters: Record<string, [number, string]>; kerns: Record<string, number> }> = " + json.dumps(out, separators=(",", ":")) + ";")
    (HERE / "outlines.ts").write_text("\n".join(lines) + "\n")


main()
