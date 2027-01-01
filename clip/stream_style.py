"""Streamer looks studied from the creators' own Shorts (fortnite_research\\REPORT.md): facecam over gameplay, under the white bar.
What makes them work is the PUNCH: at the punchline the hook goes away, the camera grows, one boom hits, friends' faces come in.

  python stream_style.py job.json out.mp4     (job times are seconds in the source file)
Reads the same job as pov_style.py (src, segs, cam, game_x, game_y, src_h, caps, words, shift) plus:
  pov, title, ad   the white bar (user's rule: always there; it carries the POV line, creator names and whatever the campaign requires).
         It never leaves the screen. With a bar, `hook` is not drawn. game_x may be [small camera, big camera]
  no_bar true = no white bar: camera and gameplay fill the screen
  bar_at [[start, end]] = the white bar is only on the screen then, as in pov_style.py
  bar    height of the white bar (330 if left out; 240 = the user's size)      cam_h  [camera height before the punch, after it]; the gameplay gets the rest
  look   "seam" (JoshSeki: rounded lower case, hook on the seam) | "friends" (xChocoBars: colour per speaker) | "caps" (Jynxzi: tall capitals)
  credit small creator name (campaigns usually need it on screen or in the caption)
  hook   [line, line]; "caps" look: wrap words in *stars* to colour them
  big    [[start, end], ...] times when the camera is large. The hook goes away at the first one. Omit end = to the end of the clip
  who    {"josh": {"color": "RRGGBB", "face": [file, second, [x,y,w,h]]}}; a caption with "who": "josh" gets that colour and round face
  guests [{"src": file, "at": source second in that file for start, "start": t, "end": t, "cam": [x,y,w,h]}] friends' cameras, bottom half
  music  songs from the sounds folder's music folder, [t, file, volume, length, offset] like sfx
  sfx    1-3 only: boom on the punch, pop when a face or message appears
  cap_z  how big all captions are (1 = as in the look, 0.5-2); "z" in one caption is for only that one
  cap_y  middle of every caption, in pixels from the top (0-1920). Left out: the look decides
  zooms, flashes, speed, font   as in pov_style.py; a zoom punches in on the camera
Caption "shout": true = capitals and bigger. Caption "hot": true = the style's accent colour.
"""
import json, os, re, subprocess, sys, textwrap

from font_info import FONTS
from pov_style import BAR, DEBLOCK, align, bar_moves, bar_of, cap_size, evened, flashes, frame_rate, full_screen, graphics, grey, fonts_here, load_styles, marks, out_time, own_audio, own_sound, paced, play, sounds, splits, ts, zoom_at, zoomed, overlays
from clip_tools import load_words

# styles/<look>.json: font, size, hook_size, upper, limit (characters per line), line_h (line height).
# Optional: words (at most this many on screen at a time), edge (outline), accent (RRGGBB of a "hot" caption), color, edge_color, on_seam, cam_h [small, big]
LOOKS = {k: v for k, v in load_styles().items() if "font" in v}
HOOK_COLOURS = ("40FF40", "FFF000")


def layout(job):
    """(top of the picture, camera height before the punch, after it)"""
    top = bar_of(job) if job.get("pov") else 0
    return (top, *(job.get("cam_h") or LOOKS[job["look"]].get("cam_h", (700, 886 if top else 980))))


def style_of(job):
    """The look, with the job's own font if it has one: letters keep their height, lines keep their width."""
    style, name = LOOKS[job["look"]], job.get("font")
    if not name or name == style["font"]:
        return style
    old, new, w = FONTS[style["font"]], FONTS[name], "up" if style["upper"] else "low"
    k = old["cap"] / new["cap"]
    limit = style["limit"] * old[w] / new[w] / k
    small = min(limit / 12, 1)   # very wide fonts get smaller, so that long words still fit
    return {**style, "font": name, "size": round(style["size"] * k * small), "hook_size": round(style["hook_size"] * k * small),
            "line_h": round(style["line_h"] * small), "limit": min(int(limit / small + 0.001), 26)}


def bgr(rgb):
    return rgb[4:6] + rgb[2:4] + rgb[0:2]


def phrases(cap, limit, most=99):
    """Whole phrases that appear when their first word is spoken, two lines at most: [(start, [line, ...])]."""
    out = []
    for w, t in ((w, t) for line in cap["lines"] for w, t in zip(line[1].split(), line[2])):
        if not out or t - out[-1][2] > 2.5 or len(out[-1][1]) >= most or len(textwrap.wrap(" ".join(out[-1][1] + [w]), limit)) > 2:
            out.append([t, [w], t])
        else:
            out[-1][1].append(w)
            out[-1][2] = t
    done = []
    for t, ws, _ in out:
        text = " ".join(ws)
        width = limit if len(text) <= limit else next(n for n in range(len(text) // 2, limit + 1) if len(textwrap.wrap(text, n)) <= 2)
        done.append((t, textwrap.wrap(text, width)))   # two lines of about the same length
    return done


def windows(job):
    end = job["segs"][-1][1]
    return [[w[0], w[1] if len(w) > 1 else end] for w in job.get("big", [])]


def pieces(job):
    """Split the segments wherever the camera changes size or zooms: [(start, end, is_big)]."""
    out = []
    for a, b in job["segs"]:
        out += [(x, y, any(s <= x < e for s, e in windows(job))) for x, y in splits(job, a, b, *(t for w in windows(job) for t in w))]
    return out


def build(job):
    style = style_of(job)
    font, size, hook_size, upper, limit, line_h = (style[k] for k in ("font", "size", "hook_size", "upper", "limit", "line_h"))
    segs, ev = play(job), []
    top, SMALL, BIG = layout(job)
    o = lambda t: out_time(segs, t)
    if "words" in job:
        align(job["caps"], [(s + job.get("shift", 0), e, t) for s, e, t in load_words(job["words"])], job["segs"])
    end = o(segs[-1][1])
    big = windows(job)
    add = lambda layer, a, b, tags, text, name="": ev.append(f"Dialogue: {layer},{ts(a)},{ts(b)},T,{name},0,0,0,,{{{tags}}}{text}")
    case = str.upper if upper else str.lower
    if top:
        bar_parts = bar_moves(job, top)
        for a, b, place in bar_parts:
            add(5, a, b, f"\\an7{place(0, 0)}\\bord0\\shad0\\p1", f"m 0 0 l 1080 0 1080 {top - 6} 700 {top + 3} 300 {top - 5} 0 {top}")
        k0 = top / BAR   # a smaller bar gets smaller text; the lines keep their places in it
        at = lambda a, y, place: place(540, round(y * k0)) if a else f"\\move(540,{round(y * k0) - top},540,{round(y * k0)},0,280)"
        fs = lambda n: round(n * max(k0, 0.85))   # below this the text is hard to read on a phone
        ink = "\\fnArial\\b1\\1c&H000000&\\bord0.8\\shad0\\3c&H000000&"
        for a, b, place in bar_parts:
            for k, line in enumerate(job["pov"]):
                add(6, a, b, f"{at(a, 142 + 70 * k, place)}{ink}\\i1\\fs{fs(64)}", line)
            add(6, a, b, f"{at(a, 284, place)}{ink}\\fs{fs(48)}", job["title"] + ("   #ad" if job.get("ad") else ""))
    elif job.get("hook"):
        colours, stop = iter(HOOK_COLOURS), o(big[0][0]) if big else end
        for k, line in enumerate(job["hook"]):
            text = re.sub(r"\*(.+?)\*", lambda m: f"{{\\1c&H{bgr(next(colours))}&}}{m[1]}{{\\1c&HFFFFFF&}}", line.upper() if upper else line)
            y = SMALL + (k - (len(job["hook"]) - 1) / 2) * line_h * hook_size / size
            add(4, 0, stop, f"\\pos(540,{y:.0f})\\fs{hook_size}\\bord9\\shad3", text)
    for a, b, tags, shape in flashes(job, 0 if job.get("bar_at") else top) + marks(job):
        add(1, a, b, tags, shape)
    for a, b, tags, body, name in graphics(job):
        add(4, a, b, tags, body, name)
    if job.get("credit"):
        add(4, 0, end, "\\pos(540,1500)\\fs44\\bord4\\1a&H40&", job["credit"])
    faces = []
    for n, c in enumerate(job["caps"]):   # its number goes in the name field, for the app
        who = job.get("who", {}).get(c.get("who"), {})
        long = max(len(w) for l in c["lines"] for w in l[1].split())
        z = cap_size(job, c, limit / long)
        ph = phrases(c, min(limit, max(int(limit / z + 0.001), long)), style.get("words", 99))   # bigger letters: fewer on a line
        high = round(line_h * z)
        for i, (t, lines) in enumerate(ph):
            stop = ph[i + 1][0] if i + 1 < len(ph) else c["end"]
            a, b, mid = o(t), o(stop), (t + stop) / 2   # a phrase that starts just before the punch belongs to the big layout
            seam = BIG if any(s <= mid < e for s, e in big) else SMALL
            y = top + seam + (210 if job.get("hook") and not top and seam == SMALL else 80) + (150 if who.get("face") else 0)
            if any(g["start"] <= mid < g["end"] for g in job.get("guests", [])):
                y = top + seam - 15   # on the line between the two cameras, clear of both faces
            if style.get("on_seam"):
                y = top + seam - (len(lines) - 1) * high / 2
            if "y" in c or "cap_y" in job:
                y = c.get("y", job.get("cap_y")) - (len(lines) - 1) * high / 2
            x = c.get("x", job.get("cap_x", 540))
            fs = round((round(size * 1.12) if c.get("shout") else size) * z)
            fill, edge = ("FFFFFF", bgr(who["color"])) if who else (bgr(style.get("accent", "FFFFFF") if c.get("hot") else style.get("color", "FFFFFF")), bgr(style.get("edge_color", "000000")))
            pop = f"\\fscx82\\fscy82\\t(0,90,\\fscx104\\fscy104)\\t(90,150,\\fscx100\\fscy100)"
            for k, text in enumerate(lines):
                add(3, a, b, f"\\pos({x},{y + k * high})\\fs{fs}\\1c&H{fill}&\\3c&H{edge}&\\bord{style.get('edge', 8) * z:g}\\shad0{pop}", text.upper() if c.get("shout") else case(text), n)
            if who.get("face"):
                faces.append((c["who"], a, b, y - 140, x))
    head = ["[Script Info]", "ScriptType: v4.00+", "PlayResX: 1080", "PlayResY: 1920", "WrapStyle: 2", "", "[V4+ Styles]",
            "Format: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,Bold,Italic,Underline,StrikeOut,ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,MarginV,Encoding",
            f"Style: T,{font},{size},&H00FFFFFF,&H00FFFFFF,&H00000000,&H80000000,0,0,0,0,100,100,0,0,1,8,0,5,0,0,0,1", "",
            "[Events]", "Format: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text"]
    return "\n".join(head + ev) + "\n", faces


def fit(cam, w, h):
    """Largest centred box of shape w:h inside the camera rectangle."""
    x, y, cw, ch = cam
    nw, nh = (cw, cw * h / w) if cw * h / w <= ch else (ch * w / h, ch)
    return f"crop={round(nw / 2) * 2}:{round(nh / 2) * 2}:{round(x + (cw - nw) / 2)}:{round(y + (ch - nh) / 2)}"


def main(jobfile, out):
    job = json.load(open(jobfile, encoding="utf8"))
    os.chdir(os.path.dirname(os.path.abspath(jobfile)))
    text, faces = build(job)
    ass = os.path.splitext(os.path.basename(jobfile))[0] + ".ass"
    open(ass, "w", encoding="utf8").write(text)
    segs, sh, gy = play(job), job.get("src_h", 1080), job.get("game_y", 0)
    o = lambda t: out_time(segs, t)
    total, fps = o(segs[-1][1]), frame_rate(job["src"]) if job.get("speed") else None
    f, inputs, pcs = "", ["-i", job["src"]], pieces(job)
    top, SMALL, BIG = layout(job)
    gx = job.get("game_x", 0.5)
    gx = gx if isinstance(gx, list) else [gx, gx]
    for i, (a, b, is_big) in enumerate(pcs):
        ch = BIG if is_big else SMALL
        gh = 1920 - top - ch
        gw = round((sh - gy) * 1080 / gh / 2) * 2
        f += (f"[0:v]trim={a}:{b},setpts=PTS-STARTPTS{paced(job, a, b, fps)},fps=60,split[c{i}][g{i}];[c{i}]{fit(zoomed(job['cam'], zoom_at(job, a)), 1080, ch)},{DEBLOCK},scale=1080:{ch}:flags=spline,unsharp=9:9:0.8:5:5:0,noise=alls=4:allf=t[cc{i}];"
              f"[g{i}]crop={gw}:{sh - gy}:(iw-{gw})*{gx[is_big]}:{gy},scale=1080:{gh}:flags=lanczos[gg{i}];[cc{i}][gg{i}]vstack,pad=1080:1920:0:{top}:black,setsar=1[v{i}];")
    f += "".join(f"[v{i}]" for i in range(len(pcs))) + f"concat=n={len(pcs)}:v=1:a=0[base];"
    last, n = "base", 1
    guests = job.get("guests", [])
    for k, g in enumerate(guests):
        side = [h for h in guests if h["start"] < g["end"] and g["start"] < h["end"]]   # guests on screen together share the width
        w, t0, t1 = 1080 // len(side), o(g["start"]), o(g["end"])
        y0 = top + (BIG if any(s <= g["start"] < e for s, e in windows(job)) else SMALL)
        inputs += ["-ss", str(g["at"]), "-t", f"{t1 - t0:.3f}", "-i", g["src"]]
        f += (f"[{n}:v]{fit(g['cam'], w, 1920 - y0)},{DEBLOCK},scale={w}:{1920 - y0}:flags=spline,unsharp=9:9:0.8:5:5:0,setsar=1,fps=60,setpts=PTS-STARTPTS+{t0:.3f}/TB[q{k}];"
              f"[{last}][q{k}]overlay={w * side.index(g)}:{y0}:eof_action=pass:enable='between(t,{t0:.3f},{t1:.3f})'[o{k}];")
        last, n = f"o{k}", n + 1
    if full_screen(job, top):
        f += f"[{last}]{full_screen(job, top)}null[full];"
        last = "full"
    for k, name in enumerate(dict.fromkeys(x[0] for x in faces)):
        src, at, cam = job["who"][name]["face"]
        inputs += ["-ss", str(at), "-i", src]
        spots = [x for x in faces if x[0] == name]
        # round picture with a ring in the speaker's colour
        r, g, b = (int(job["who"][name]["color"][i:i + 2], 16) for i in (0, 2, 4))
        ring = lambda ch, v: f"if(gt(hypot(X-90,Y-90),80),{v},{ch}(X,Y))"
        f += (f"[{n}:v]trim=end_frame=1,{fit(cam, 180, 180)},scale=180:180:flags=spline,format=gbrap,"
              f"geq=r='{ring('r', r)}':g='{ring('g', g)}':b='{ring('b', b)}':a='255*clip(90-hypot(X-90,Y-90),0,1)',loop=-1:1:0,fps=60,trim=duration={total:.3f},setpts=PTS-STARTPTS[f{k}];")
        ys = "+".join(f"{y - 90}*between(t,{a:.3f},{b - 0.017:.3f})" for _, a, b, y, _ in spots)
        xs = "+".join(f"{x - 90}*between(t,{a:.3f},{b - 0.017:.3f})" for _, a, b, _, x in spots) if any(s[4] != 540 for s in spots) else 450
        on = "+".join(f"between(t,{a:.3f},{b - 0.017:.3f})" for _, a, b, *_ in spots)
        f += f"[{last}][f{k}]overlay={f"'{xs}'" if xs != 450 else 450}:'{ys}':eval=frame:enable='gt({on},0)'[p{k}];"
        last, n = f"p{k}", n + 1
    on_top, laid = overlays(job, n, "cm", "cw")
    inputs, n = inputs + on_top, n + on_top.count("-i")
    f += f"[{last}]{grey(job)}{f'null[cm];{laid}[cw]' if laid else ''}ass={ass}:fontsdir=fonts_tmp,format=yuv420p[v];"
    for i, (a, b) in enumerate(job["segs"]):
        f += own_audio(job, i, a, b)
    f += "".join(f"[a{i}]" for i in range(len(job["segs"]))) + f"concat=n={len(job['segs'])}:v=0:a=1,{evened(out_time(play(job), job['segs'][-1][1]))}{own_sound(job)}[voice];"
    files, mix = sounds(job, n)
    inputs += files
    f += mix
    fonts_here()
    tmp = os.path.splitext(out)[0] + ".part.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", *inputs, "-filter_complex", f, "-map", "[v]", "-map", "[a]", "-t", f"{total:.3f}", "-c:v", "libx264", "-preset", "fast",
                    "-crf", "18", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", tmp], check=True)
    os.replace(tmp, out)


if __name__ == "__main__":
    demo = {"segs": [[0, 10], [20, 30]], "big": [[5, 8], [25]]}
    assert pieces(demo) == [(0, 5, False), (5, 8, True), (8, 10, False), (20, 25, False), (25, 30, True)]
    assert phrases({"lines": [["w", "OH NO, MY GAME", [1, 1.2, 1.4, 1.6]]]}, 22) == [(1, ["OH NO, MY GAME"])]
    assert phrases({"lines": [["w", "WAIT WHY ARE WE STACKED HERE", [1, 1, 1, 1, 1, 1]]]}, 20) == [(1, ["WAIT WHY ARE WE", "STACKED HERE"])]
    assert "&H40FF40&}$0" in build({"look": "caps", "segs": [[0, 1]], "caps": [], "hook": ["a *$0* b"]})[0]
    assert pieces({"segs": [[0, 10]], "zooms": [[2, 4, 1.2]]}) == [(0, 2, False), (2, 4, False), (4, 10, False)]
    assert zoomed([0, 0, 400, 200], 2) == [100, 50, 200, 100]
    assert fit([0, 0, 400, 260], 1080, 1080) == "crop=260:260:70:0" and bgr("112233") == "332211"
    main(sys.argv[1], os.path.abspath(sys.argv[2]))
