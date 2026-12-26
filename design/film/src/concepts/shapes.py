"""Writes shapes.ts: the words of Dive.tsx as outlines, so that they stay sharp and steady at any size.
Run in design/film: uv run --no-project --with fonttools --with uharfbuzz python src/concepts/shapes.py"""
import io, json
import uharfbuzz as hb
from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont
from fontTools.pens.recordingPen import DecomposingRecordingPen
from fontTools.pens.boundsPen import BoundsPen
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen

FONTS = {"besley": ("../font/Besley.ttf", 800), "mono": ("../font/JetBrainsMono.ttf", 700)}
WORDS = {"besley": ["I rented in", "February 2019.", "How long", "can I stay?", "Draft answer", "5 years.", "BLOCKED", "Wrong date", "Today", "2025", "2024", "2023", "2022", "2021", "2020",
                    "March 2019", "February 2019", "3 years.", "“tres años”", "BOE-A-1994-26003, article 9", "QUOTATIONS", "MATCH"],
         "mono": ["$ fazan check", "$ uv tool install fazan"]}
out = {}
for name, (file, weight) in FONTS.items():
    font = instantiateVariableFont(TTFont(file), {"wght": weight}); data = io.BytesIO(); font.save(data)
    shaper = hb.Font(hb.Face(data.getvalue())); glyphs = font.getGlyphSet(); k = 1000 / font["head"].unitsPerEm
    for text in WORDS[name]:
        run = hb.Buffer(); run.add_str(text); run.guess_segment_properties(); hb.shape(shaper, run, {"liga": False, "calt": False})
        x, svg, parts = 0, SVGPathPen(glyphs, ntos=lambda v: f"{v:.1f}".rstrip("0").rstrip(".")), []
        for info, place in zip(run.glyph_infos, run.glyph_positions):
            move = (k, 0, 0, -k, (x + place.x_offset) * k, 0); glyph = glyphs[font.getGlyphName(info.codepoint)]
            glyph.draw(TransformPen(svg, move))
            pen = DecomposingRecordingPen(glyphs); glyph.draw(pen); one = []
            for op, args in pen.value:
                one.append((op, args))
                if op in ("closePath", "endPath"):
                    replay = BoundsPen(None); t = TransformPen(replay, move)
                    for o, a in one: getattr(t, o)(*a)
                    parts.append([text[info.cluster], *(round(v, 1) for v in replay.bounds)]); one = []
            x += place.x_advance
        holes = [p for p in parts if p[0] in "?.O"]
        out[text] = {"d": svg.getCommands(), "w": round(x * k, 1), "parts": holes}
with open("src/concepts/shapes.ts", "w") as f:
    f.write("// Written by shapes.py. Words as outlines, 1000 units high, on the line y = 0. `parts`: the outlines of ? . and O, as letter, left, top, right, bottom.\n")
    f.write("export type Part = [string, number, number, number, number];\nexport const SHAPES: Record<string, { d: string; w: number; parts: Part[] }> = " + json.dumps(out, ensure_ascii=False) + " as never;\n")
for t, v in out.items(): print(t, v["w"], v["parts"][:6])
