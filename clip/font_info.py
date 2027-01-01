"""Caption fonts: every .ttf in fonts/ plus a few that come with Windows. Drop a .ttf in fonts/ and it can be used by its name.
FONTS[name] = file, cap / up / low: capital height and average letter width (capitals, lower case) per unit of subtitle size,
wide: function, the average letter width of a text. above / below: the line's height over and under the baseline, in ems (subtitle sizes count this whole line)."""
import os, struct

HERE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fonts")
WINDOWS = [os.path.join(os.environ.get("WINDIR", "C:/Windows"), "Fonts", f) for f in ("impact.ttf", "ariblk.ttf", "arialbd.ttf", "georgiab.ttf", "CHILLER.TTF", "seguibl.ttf", "seguisb.ttf")]


def read(path):
    with open(path, "rb") as f:
        d = f.read()
    u16, i16 = lambda o: struct.unpack_from(">H", d, o)[0], lambda o: struct.unpack_from(">h", d, o)[0]
    at = {d[12 + 16 * i:16 + 16 * i].decode("latin1"): struct.unpack_from(">I", d, 20 + 16 * i)[0] for i in range(u16(4))}
    n = at["name"]
    names = [n + 6 + 12 * i for i in range(u16(n + 2))]
    r = next(r for r in names if u16(r) == 3 and u16(r + 6) == 1)   # the family name Windows and ffmpeg use
    family = d[n + u16(n + 4) + u16(r + 10):][:u16(r + 8)].decode("utf-16-be")
    c = at["cmap"]
    subs = [c + struct.unpack_from(">I", d, c + 8 + 8 * i)[0] for i in range(u16(c + 2))]
    m = next(s for s in subs if u16(s) == 4)
    k = u16(m + 6)   # twice the number of ranges

    def glyph(ch):
        for i in range(0, k, 2):
            if ch <= u16(m + 14 + i):
                first, delta, o = u16(m + 16 + k + i), u16(m + 16 + 2 * k + i), m + 16 + 3 * k + i
                if ch < first:
                    return 0
                return (ch + delta) & 65535 if not u16(o) else (u16(o + u16(o) + 2 * (ch - first)) + delta) & 65535
        return 0
    os2, last = at["OS/2"], u16(at["hhea"] + 34) - 1
    line, em = u16(os2 + 74) + u16(os2 + 76), u16(at["head"] + 18)
    wide = lambda s: round(sum(u16(at["hmtx"] + 4 * min(glyph(ord(x)), last)) for x in s) / len(s) / line, 3)
    loc, h = at["loca"], glyph(ord("H"))
    tall = i16(at["glyf"] + (struct.unpack_from(">I", d, loc + 4 * h)[0] if u16(at["head"] + 50) else 2 * u16(loc + 2 * h)) + 8)
    text = "the quick brown fox was here"
    return family, {"file": path, "cap": round(tall / line, 3), "up": wide(text.upper()), "low": wide(text), "above": u16(os2 + 74) / em, "below": u16(os2 + 76) / em, "wide": wide}


def load():
    out = {}
    for path in [os.path.join(HERE, f) for f in sorted(os.listdir(HERE)) if f.lower().endswith(".ttf")] + WINDOWS:
        try:
            name, info = read(path)
        except (OSError, KeyError, StopIteration, struct.error, UnicodeDecodeError, ZeroDivisionError):
            continue   # a missing or unusual font file must not stop the others
        out[name] = info
    return dict(sorted(out.items()))


FONTS = load()

if __name__ == "__main__":
    for k, v in FONTS.items():
        print(f"{k:20} {os.path.basename(v['file']):28}", *(v[x] for x in ("cap", "up", "low")), round(v["above"], 3), round(v["below"], 3))
