"""Generate Lanes Dots from our original five-column grid. FontTools is only needed to redraw it."""
from pathlib import Path
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen

rows = """
0e11111f111111 1e11111e11111e 0f10101010100f 1e11111111111e 1f10101e10101f
1f10101e101010 0f10101311110f 1111111f111111 1f04040404041f 0702020212120c
11121418141211 1010101010101f 111b1515111111 11191513111111 0e11111111110e
1e11111e101010 0e11111115120d 1e11111e141211 0f10100e01011e 1f040404040404
1111111111110e 11111111110a04 1111111515150a 11110a040a1111 11110a04040404
1f01020408101f 0e11131519110e 040c040404040e 0e11010204081f 1e01010e01011e
02060a121f0202 1f10101e01011e 0e10101e11110e 1f010204080808 0e11110e11110e
0e11110f01010e 0000001f000000 00000000000404 00040000000400 00000000000000
""".split()
chars = "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-.: "
names = ["uni%04X" % ord(c) for c in chars]
font = FontBuilder(1000, isTTF=True)
font.setupGlyphOrder([".notdef"] + names)
font.setupCharacterMap({ord(c): name for c, name in zip(chars, names)})
glyphs, widths = {}, {}
for name, pattern in zip([".notdef"] + names, ["1f11111111111f"] + rows, strict=True):
    pen = TTGlyphPen(None)
    for row, bits in enumerate(bytes.fromhex(pattern)):
        for col in range(5):
            if bits & (16 >> col):
                x, y = 60 + col*100, 650 - row*100
                pen.moveTo((x+44,y))
                pen.qCurveTo((x+44,y-44),(x,y-44))
                pen.qCurveTo((x-44,y-44),(x-44,y))
                pen.qCurveTo((x-44,y+44),(x,y+44))
                pen.qCurveTo((x+44,y+44),(x+44,y))
                pen.closePath()
    glyphs[name] = pen.glyph()
    widths[name] = (360 if name in ("uni0020","uni002E","uni003A") else 600, 16)
font.setupGlyf(glyphs)
font.setupHorizontalMetrics(widths)
font.setupHorizontalHeader(ascent=850, descent=-150)
font.setupNameTable(dict(familyName="Lanes Dots", styleName="Regular", psName="LanesDots-Regular", fullName="Lanes Dots Regular", licenseDescription="MIT License, see Lanes LICENSE"))
font.setupOS2(sTypoAscender=850, sTypoDescender=-150, usWinAscent=850, usWinDescent=150)
font.setupPost()
font.font.recalcTimestamp = False
font.font["head"].created = font.font["head"].modified = 3850070400
font.save(Path(__file__).resolve().parents[1] / "web/fonts/LanesDots.ttf")
