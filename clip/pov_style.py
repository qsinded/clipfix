"""POV style (studied from youtube.com/shorts/TjTLPB3Jxhg): white top bar with a POV line, word-by-word
captions with a glowing key line, *story notes*. For 9:16 sources that have captions burned in low down.

  python pov_style.py job.json out.mp4     (all job times are seconds in the source file)
  python pov_style.py job.json out.mp4 --sound     (redo only the sound of an already rendered out.mp4)
job: src, keep (optional, 1300 if the source has 3-line captions), segs [[start,end]], card [start,end], hold, pov [line, line], title, end_line [line, line],
     caps [{"end": t, "lines": [[style, "TEXT", [one start time per word]]]}], notes [[start, end, "TEXT"]]
styles: w (plain white), red, gold, blue, green
Streams (/ytclips): "cam": [x,y,w,h] + "game_x": 0-1, "game_y": rows to cut off the top, stack the facecam over the gameplay (16:9 source). card/end_line/hold are optional.
"src_h": source height if not 1080. "ad": true prints #ad in the bar, ONLY when the campaign rules ask for it.
"cap_y": the middle of all captions, in pixels from the top; "y" in one caption moves only that one.
"cap_z": how big all captions are (1 = as in the template, 0.5-2); "z" in one caption is for only that one.
"no_bar": true = no white bar, the picture fills the screen. "music": like "sfx", with files from the sounds folder's music folder.
"bar": height of the white bar (330 if left out; 240 = the user's size); its text shrinks with it. With a smaller bar, keep = 1920 - bar.
"bar_at": [[start, end]]: the white bar is only on the screen then. It slides in and out at the top, and without it the picture grows until it fills the screen.
An emoji on the bar comes and goes with it.
Sound effects: "sfx": [[t, "boom"], [t, "whoosh", 1.3]] (names in SFX, optional loudness factor; t = when the hit is heard).
Zooms: "zooms": [[start, end, 1.2]] punches in on the camera (or on the whole picture without "cam"; two more numbers, 0-1 across and 0-1 down, aim it: [start, end, 1.2, 0.5, 1] shows the bottom middle). Flashes: "flashes": [[t, "white"], [t, "red"], [t, "green"]]; green = something good happens, red = something bad. A third number, 0.1-1, makes a flash weaker.
Black and white: "bw": [[start, end]] takes the colour out of the picture there (a third number, 0.1-1, is how much); bar, captions and flashes keep theirs.
Slow motion and fast parts: "speed": [[start, end, 0.33]] plays that part at that speed (0.33 = 3 times slower, 2 = twice as fast). Everything after it
moves along, because all other times are seconds of the source too. In slow motion the video's own sound sinks away.
Circle and arrow: "marks": [[start, end, x, y]] a red circle around that point of the screen, with an arrow tapping towards it.
"voice": loudness of the video's own sound under the effects and music (1 = normal, 0.15 = a whisper, 2 = twice as loud).
"vol": [[start, end, 0.5]] another loudness for the video's own sound in that part, instead of "voice" (0 = silent).
"graphics": [[start, end, kind, text, middle x, middle y, size, "RRGGBB"]]: motion graphics; kind is one of GRAPHICS, lines of text end in \\n.
  title: big lines, the last one in colour. list: a heading and things that get ticked off. counter: the number in line 1 counts up. name: a name tag. progress: a bar that fills.
"vid_y": pixels the picture is moved down (negative = up), black where it was. Only without "cam"; captions and circles stay where they are.
"frames": [[start, end, middle x, middle y, width, top, bottom], ...]: src is the whole wide footage, and this is where it is on the screen in each shot (pixels of 1080x1920).
Top and bottom (0-1) are the rows of it that show; middle y is the middle of those. Never crop footage into the file: what is cut away there can never come back. "vid_x", "vid_y", "vid_z" and "keep" do nothing then.
"vid_z": size of the picture, 0.3-3 (1 = as it was), around its middle; what does not fit is cut off, black where it does not reach.
A "media" name that starts with "clip:" is a video next to the job (or in ../source) instead of one from the media folder.
"pov_hot": ["WORMS"]: these words of the POV line are red. A "media" picture whose middle is inside the bar (an emoji) is drawn on top of it.
"snap": true = captions come and go at once, no fades (for one word at a time).
"font": caption font instead of the look's own (names in font_info.py); letters keep their height and long lines shrink to fit.
Auto word times: "words": transcript json, "shift": seconds added to its times -> caps may be [{"lines": [[style, "TEXT"]]}], no times.
"""
import difflib, functools, json, math, os, re, shutil, subprocess, sys

from clip_tools import load_words
import font_info
from font_info import FONTS

BAR, KEEP = 330, 1390          # bar height; source rows kept (burned-in captions start at about 1400)
CAP_Y, NOTE_Y = 1400, 1585
SFX_DIR = (os.environ.get("CLIP_SOUNDS") or os.path.expanduser("~/Music/clips")).replace("\\", "/") + "/"
# name: (file, seconds of silence before the hit, volume that sits under a -15 LUFS voice)
SFX = {"boom": ("vine-boom.mp3", 0.08, 0.5), "whoosh": ("whoosh-wind.mp3", 0.08, 0.9), "ding": ("ding-sound-effect_2.mp3", 0.14, 0.7),
       "pop": ("pop_7e9Is8L.mp3", 0.04, 0.8), "riser": ("popular-riser-metallic-sound-effect.mp3", 0.12, 0.45),
       "awkward": ("awkward-moment.mp3", 0.0, 0.9), "faaah": ("faaah.mp3", 0.1, 0.4), "wow": ("anime-wow-sound-effect.mp3", 0.17, 0.5),
       "rizz": ("blush-rizz-sound-effect.mp3", 0.2, 0.4), "correct": ("correct.mp3", 0.07, 0.4), "core": ("core-sound-effect.mp3", 0.05, 0.8),
       "pay": ("apple-pay-sound-effect-original.mp3", 0.09, 0.45)}
if os.path.isfile(SFX_DIR + "sounds.json"):   # Clip Fixer's download: sounds of its own, and any the user drops in the folder
    SFX = {k: tuple(v) for k, v in json.load(open(SFX_DIR + "sounds.json", encoding="utf8")).items() if os.path.isfile(SFX_DIR + v[0])}
    for f in sorted(os.listdir(SFX_DIR)):
        name = re.sub("[^a-z0-9]+", "-", os.path.splitext(f)[0].lower()).strip("-")[:30]
        if f.lower().endswith((".mp3", ".wav", ".m4a", ".ogg")) and name and name not in SFX and f not in [v[0] for v in SFX.values()]:
            SFX[name] = (f, 0.0, 0.6)
MUSIC = SFX_DIR + "music/"   # songs added in Clip Fixer
MEDIA = SFX_DIR + "media/"   # pictures and videos (memes) added in Clip Fixer; media.json says how big and long they are
# small facecams are blown up 2-3x: remove the stream's compression blocks first (plain filters, no AI)
DEBLOCK = "deblock=filter=strong:block=8:alpha=0.14:beta=0.09:gamma=0.08:delta=0.06,nlmeans=s=3.5:p=5:r=7"
STYLES = os.environ.get("CLIP_STYLES") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "styles")   # one file per look: fonts, colours, sizes, and the rules for using it


def load_styles():
    return {f[:-5]: json.load(open(os.path.join(STYLES, f), encoding="utf8")) for f in sorted(os.listdir(STYLES)) if f.endswith(".json")}


KEYED = {k: v["keys"] for k, v in load_styles().items() if "keys" in v}   # templates that need no facecam; all have the same colour names
PICTURED = {k for k, v in load_styles().items() if "picture" in v}   # templates with a picture on black: nothing is burned in low down
KEYS = KEYED["pov"]
FLASH = {"white": ("FFFFFF", "20", 0.3), "red": ("2020FF", "50", 0.5), "green": ("40E020", "50", 0.5)}   # colour (BGR), transparency at the start, seconds to fade out


def flashes(job, top):
    """[(start, end, tags, drawing)] in clip time: a colour over the picture that fades out, under the captions."""
    out, segs = [], play(job)
    for t, name, *strong in job.get("flashes", []):
        colour, see, last = FLASH[name]
        see = f"{round(255 - (255 - int(see, 16)) * (strong[0] if strong else 1)):02X}"
        a, b = out_time(segs, t), out_time(segs, t + last * rate_at(job, t))
        if b > a:
            out.append((a, b, f"\\an7\\pos(0,0)\\bord0\\shad0\\1c&H{colour}&\\1a&H{see}&\\fad(0,{round((b - a) * 1000)})\\p1", f"m 0 {top} l 1080 {top} 1080 1920 0 1920"))
    return out


def marks(job):
    """[(start, end, tags, drawing)] in clip time, like flashes: a still red circle and an arrow that taps it every 0.6 s (youtube.com/shorts/ClCu_WI3Grw)."""
    segs, out, dot = play(job), [], lambda r, k, x, y: f"{x + r * math.cos(k * math.pi / 24):.0f} {y + r * math.sin(k * math.pi / 24):.0f}"
    for s, e, x, y in job.get("marks", []):
        a, b, side = out_time(segs, s), out_time(segs, e), -1 if x >= 540 else 1   # the arrow comes from the middle of the screen
        tags = lambda place: f"\\an7\\{place}\\bord0\\shad0\\1c&H0000E6&\\p1"
        ring = [dot(90, k, x, y) for k in range(49)] + [dot(81, k, x, y) for k in range(48, -1, -1)]
        # along the arrow and across it, from its tip, then turned 45 degrees
        arrow = [(100 + u, v) for u, v in ((0, 0), (46, 21), (40, 5), (130, 5), (130, -5), (40, -5), (46, -21))]
        arrow = [f"{x + side * (u - v) * 0.7071:.0f} {y - (u + v) * 0.7071:.0f}" for u, v in arrow]
        if b > a:
            out.append((a, b, tags("pos(0,0)"), f"m {ring[0]} l " + " ".join(ring[1:])))
        for k in range(math.ceil(max(b - a, 0) / 0.3 - 1e-6)):
            near, far = "0,0", f"{side * 60},-60"
            out.append((a + 0.3 * k, min(a + 0.3 * (k + 1), b), tags(f"move({far},{near},0,300)" if k % 2 else f"move({near},{far},0,300)"), f"m {arrow[0]} l " + " ".join(arrow[1:])))
    return out


GRAPHICS, INK = ("title", "list", "counter", "name", "progress"), "Poppins ExtraBold"


def rounded(w, h, r):
    """The points of a box with round corners around 0,0."""
    w, h, r = w / 2, h / 2, min(r, w / 2, h / 2)
    corners = ((w - r, r - h, -90), (w - r, h - r, 0), (r - w, h - r, 90), (r - w, r - h, 180))
    at = [f"{x + r * math.cos(math.radians(d + 15 * k)):.0f} {y + r * math.sin(math.radians(d + 15 * k)):.0f}" for x, y, d in corners for k in range(7)]
    return f"m {at[0]} l " + " ".join(at[1:])


def graphic_parts(g, long, fit=1):
    """One motion graphic that is on for `long` seconds: (width, height, [(from, to, ASS tags, text or drawing)]), times from its own start.
    Only tags the preview in the app draws too: pos, move, fad and plain colours."""
    _, _, kind, text, cx, cy, k, colour = g
    k, accent, out = k * fit, colour[4:] + colour[2:4] + colour[:2], []
    lines = [re.sub(r"\s+", " ", l).strip() for l in text.replace("{", "(").replace("}", ")").replace("\\", "/").split("\n") if l.strip()]
    wide = lambda t, size: FONTS[INK]["wide"](t) * len(t) * size
    white, dark, dim = "FFFFFF", "17120F", "8C837C"

    def put(a, b, x, y, body, look, slide=(0, 0), fade=None):
        x, y = cx + x, cy + y
        place = f"\\move({x + slide[0]:.0f},{y + slide[1]:.0f},{x:.0f},{y:.0f},0,220)" if any(slide) else f"\\pos({x:.0f},{y:.0f})"
        into, away = fade if fade else (150, 150 if b >= long else 0)
        if b > a:
            out.append((a, b, f"{place}\\shad0\\blur0\\fsp0\\i0\\fad({into},{away}){look}", body))
    say = lambda a, b, x, y, t, size, c, left=False, edge=0, **more: put(a, b, x, y, t, f"\\an{4 if left else 5}\\fn{INK}\\b0\\fs{size:.0f}\\1c&H{c}&\\3c&H000000&\\bord{edge * k:.0f}", **more)
    box = lambda a, b, x, y, shape, c, **more: put(a, b, x, y, shape, f"\\an7\\bord0\\1c&H{c}&\\p1", **more)

    if kind == "title":
        sizes = [min(130 * k, 130 * k * 960 / wide(l, 130 * k)) for l in lines]
        w, h = max(wide(l, s) for l, s in zip(lines, sizes)) + 20 * k, sum(sizes)
        y = -h / 2
        for i, (l, s) in enumerate(zip(lines, sizes)):
            say(min(0.15 * i, long / 2), long, 0, y + s / 2, l, s, accent if i == len(lines) - 1 else white, edge=8, slide=(0, 60 * k))
            y += s
    elif kind == "list":
        head, items, s, row, pad = lines[0], lines[1:], 60 * k, 88 * k, 46 * k
        w, h = max(wide(head, 66 * k), *(wide(t, s) + 76 * k for t in items), 0) + 2 * pad, row * len(lines) + pad
        box(0, long, 0, 0, rounded(w + 10 * k, h + 10 * k, 34 * k), accent)
        box(0, long, 0, 0, rounded(w, h, 30 * k), dark)
        left, y = pad - w / 2, (pad + row - h) / 2
        say(0, long, left, y, head, 66 * k, accent, True)
        tick = "m " + " l ".join(f"{px * k:.0f} {py * k:.0f}" for px, py in ((-13, 1), (-8, -5), (-3, 1), (9, -12), (14, -6), (-3, 12)))
        for i, t in enumerate(items):
            y, on = y + row, 0.3 + i * min(0.7, long * 0.6 / len(items))
            box(0, on, left + 25 * k, y, rounded(50 * k, 50 * k, 25 * k), dim)
            say(0, on, left + 76 * k, y, t, s, dim, True)
            box(on, long, left + 25 * k, y, rounded(50 * k, 50 * k, 25 * k), accent, fade=(0, 150))
            box(on, long, left + 25 * k, y, tick, dark, fade=(0, 150))
            say(on, long, left + 76 * k, y, t, s, white, True, fade=(0, 150))
    elif kind == "counter":
        big, small, m = 190 * k, 70 * k, re.search(r"\d[\d,]*(?:\.(\d+))?", lines[0])
        w, h = max(wide(lines[0], big), *(wide(l, small) for l in lines[1:]), 0), big + small * len(lines[1:])
        y, steps = (big - h) / 2, max(round(min(1.2, long * 0.6) * 20), 1)
        for i in range(steps if m else 0):
            n = float(m[0].replace(",", "")) * (1 - (1 - i / steps) ** 3)
            now = f"{n:{',' if ',' in m[0] else ''}.{len(m[1] or '')}f}"
            say(i / 20, (i + 1) / 20, 0, y, lines[0][:m.start()] + now + lines[0][m.end():], big, accent, edge=9, fade=(150 if not i else 0, 0))
        say(steps / 20 if m else 0, long, 0, y, lines[0], big, accent, edge=9, fade=(0, 150))
        for i, l in enumerate(lines[1:]):
            say(0, long, 0, big - h / 2 + small * (i + 0.5), l, small, white, edge=6)
    elif kind == "name":
        sizes = [(76 if not i else 50) * k for i in range(len(lines))]
        w, h, come = max(wide(l, s) for l, s in zip(lines, sizes)) + 96 * k, sum(sizes) + 40 * k, {"slide": (-260, 0)}
        box(0, long, 0, 0, rounded(w, h, 20 * k), dark, **come)
        box(0, long, 24 * k - w / 2, 0, rounded(16 * k, h - 36 * k, 8 * k), accent, **come)
        y = 20 * k - h / 2
        for i, (l, s) in enumerate(zip(lines, sizes)):
            say(0, long, 56 * k - w / 2, y + s / 2, l, s, accent if i else white, True, **come)
            y += s
    else:
        label, s, thick = " ".join(lines), 64 * k, 44 * k
        w, h = max(780 * k, wide(label, s) + wide("100%", s) + 50 * k), s + thick + 16 * k
        y, steps, full = (h - thick) / 2, min(max(round(long * 0.85 * 15), 1), 150), long * 0.85
        say(0, long, -w / 2, (s - h) / 2, label, s, white, True, edge=6)
        box(0, long, 0, y, rounded(w + 12 * k, thick + 12 * k, thick), white)
        box(0, long, 0, y, rounded(w, thick, thick), dark)
        for i in range(steps + 1):
            a, b, part = full * i / steps, full * (i + 1) / steps if i < steps else long, i / steps
            wide_now = max(w * part, thick)
            box(a, b, (wide_now - w) / 2, y, rounded(wide_now, thick, thick), accent, fade=(0, 150 if b >= long else 0))
            now = f"{part * 100:.0f}%"
            say(a, b, w / 2 - wide(now, s), (s - h) / 2, now, s, accent, True, edge=6, fade=(0, 150 if b >= long else 0))
    return (w, h, out) if w <= 1000.5 else graphic_parts(g, long, fit * 1000 / w)


def graphics(job):
    """[(start, end, tags, body, name)] in clip time for every motion graphic. "drawn": made before, for a single frame (its clock is not the graphic's)."""
    if "drawn" in job:
        return job["drawn"]
    segs, out = play(job), []
    for n, g in enumerate(job.get("graphics", [])):
        a, b = out_time(segs, g[0]), out_time(segs, g[1])
        if b - a >= 0.05:
            out += [(a + x, a + y, tags, body, f"g{n}") for x, y, tags, body in graphic_parts(g, b - a)[2]]
    return out


def zoom_at(job, t):
    return next((z[2] for z in job.get("zooms", []) if z[0] <= t < z[1]), 1)


def rate_at(job, t):
    return next((r for a, b, r in job.get("speed", []) if a <= t < b), 1)


def play(job):
    """The segments as [start, end, speed], cut wherever the speed changes. out_time() needs these."""
    out = []
    for a, b in job["segs"]:
        cuts = sorted({a, b, *(t for s in job.get("speed", []) for t in s[:2] if a < t < b)})
        out += [[x, y, rate_at(job, x)] for x, y in zip(cuts, cuts[1:])]
    return out


def frame_rate(src):
    n, d = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=r_frame_rate", "-of", "csv=p=0", src], capture_output=True, text=True, check=True).stdout.strip().strip(",").split("/")
    return n + "/" + d, int(n) / int(d)


def paced(job, a, b, fps):
    """Filter that plays the trimmed picture a-b at its speed. Too few pictures for slow motion: the missing ones are made up."""
    r, long = rate_at(job, a), (b - a) / rate_at(job, a)
    if r == 1:
        return ""
    if fps[1] * r >= 19:
        return f",setpts=PTS/{r},fps={fps[0]},tpad=stop_mode=clone:stop_duration=1,trim=0:{long:.4f}"
    run_up = 3 / fps[1] / r   # minterpolate swallows the first and last pictures: give it copies to swallow
    return (f",tpad=start=3:stop=6:start_mode=clone:stop_mode=clone,setpts=PTS/{r},minterpolate=fps={fps[0]}:mi_mode=mci:mc_mode=aobmc:vsbmc=1,"
            f"trim={run_up:.4f}:{run_up + long:.4f},setpts=PTS-STARTPTS")


WHOLE = "aresample=async=1:first_pts=0,"   # recorders drop some sound when the PC is busy: silence there, or everything after it comes too early


def own_audio(job, i, a, b, card=False):
    """Filters for the video's own sound of part a-b, as [a<i>], with short fades at its cuts."""
    f, parts = "", [[a, b, 1]] if card else play({"segs": [[a, b]], "speed": job.get("speed", [])})
    many, long = len(parts) > 1, out_time(parts, b)
    fades = f"afade=t=in:d=0.04,afade=t=out:st={long - 0.05:.3f}:d=0.05[a{i}];"
    for k, (s, e, r) in enumerate(parts):
        last, left, tempo = (e - s) / r, r, ""
        while left < 0.5 or left > 2:   # one atempo does half to double
            step = 0.5 if left < 0.5 else 2
            tempo, left = tempo + f",atempo={step}", left / step
        if r != 1:
            tempo += f",atempo={left:.4f}" + (f",lowpass=f=900,volume=0.35,afade=t=out:st={last * 0.4:.3f}:d={last * 0.5:.3f}" if r < 1 else "") + f",apad,atrim=0:{last:.4f}"
        f += f"[0:a:0]{WHOLE}atrim={s}:{e},asetpts=PTS-STARTPTS{tempo}" + (f"[a{i}p{k}];" if many else f",{fades}")
    return f + ("".join(f"[a{i}p{k}]" for k in range(len(parts))) + f"concat=n={len(parts)}:v=0:a=1,{fades}" if many else "")


def zoomed(box, z):
    """The middle of a crop box, z times closer."""
    x, y, w, h = box
    return [x + w * (1 - 1 / z) / 2, y + h * (1 - 1 / z) / 2, w / z, h / z]


def even(box):
    x, y, w, h = box
    return f"{round(w / 2) * 2}:{round(h / 2) * 2}:{round(x)}:{round(y)}"


def splits(job, a, b, *more):
    """The part a-b cut wherever a zoom, a speed (or another change) starts or ends."""
    cuts = sorted({a, b, *(t for z in job.get("zooms", []) + job.get("speed", []) for t in z[:2] if a < t < b), *(t for t in more if a < t < b)})
    return list(zip(cuts, cuts[1:]))


def ts(t):
    c = round(t * 100)
    return f"{c // 360000}:{c // 6000 % 60:02}:{c // 100 % 60:02}.{c % 100:02}"


def out_time(segs, t):
    """Where a second of the source lands in the finished clip. segs: from play(), or plain [start, end] at normal speed."""
    at = 0
    for a, b, *r in segs:
        r = r[0] if r else 1
        if t <= b:
            return at + max(t - a, 0) / r
        at += (b - a) / r
    return at


def words(text, starts, t0):
    parts = text.split()
    assert len(parts) == len(starts), f"{len(parts)} words but {len(starts)} times: {text}"
    return " ".join(f"{{\\alpha&HFF&\\t({round((s - t0) * 1000)},{round((s - t0) * 1000) + 130},\\alpha&H00&)}}{p}"
                    for p, s in zip(parts, starts))


def norm(t):
    return re.sub(r"[^a-z0-9]", "", t.lower())


def align(caps, heard, segs):
    """Give every caption word the start time of the matching heard word; unheard words are spread between their neighbours."""
    heard = [(s, norm(t)) for s, _, t in heard if norm(t) and any(a <= s <= b for a, b in segs)]
    want = [norm(w) for c in caps for l in c["lines"] for w in l[1].split()]
    at = [None] * len(want)
    for m in difflib.SequenceMatcher(None, want, [t for _, t in heard], autojunk=False).get_matching_blocks():
        for k in range(m.size):
            at[m.a + k] = heard[m.b + k][0]
    known = [i for i, t in enumerate(at) if t is not None]
    assert len(known) >= 0.6 * len(want), f"only {len(known)} of {len(want)} caption words were heard: check the text, segs and shift"
    for i, t in enumerate(at):
        if t is None:
            p, n = max((k for k in known if k < i), default=None), min((k for k in known if k > i), default=None)
            at[i] = at[n] - 0.25 * (n - i) if p is None else at[p] + 0.25 * (i - p) if n is None else at[p] + (at[n] - at[p]) * (i - p) / (n - p)
    it = iter(at)
    for c in caps:
        for l in c["lines"]:
            t = [next(it) for _ in l[1].split()]
            l[2:] = l[2:] or [t]  # times written in the job win
    for c, nxt in zip(caps, caps[1:] + [None]):
        last = c["lines"][-1][2][-1]
        seg_end = next((b for a, b in segs if a <= last <= b), last + 1)
        c.setdefault("end", min(last + 1.2, seg_end, nxt["lines"][0][2][0] if nxt else seg_end))


def build(job):
    ev, segs, top = [], play(job), bar_of(job)
    keys = KEYED.get(job.get("look"), KEYS)
    k0 = top / BAR   # a smaller bar gets smaller text
    small = lambda size: f"\\fs{round(size * k0)}" if k0 != 1 else ""
    if "words" in job:
        align(job["caps"], [(s + job.get("shift", 0), e, t) for s, e, t in load_words(job["words"])], job["segs"])
    o = lambda t: out_time(segs, t)
    end = o(segs[-1][1])
    add = lambda layer, a, b, style, text, name="": ev.append(f"Dialogue: {layer},{ts(a)},{ts(b)},{style},{name},0,0,0,,{text}")
    hot = {norm(w) for w in job.get("pov_hot", [])}
    red = lambda line: " ".join(f"{{\\1c&H2020E0&\\3c&H2020E0&}}{w}{{\\1c&H000000&\\3c&H000000&}}" if norm(w) in hot else w for w in line.split(" "))
    for a, b, place in bar_moves(job, top) if top else []:   # there from the first frame: that one is the thumbnail
        add(5, a, b, "Bar", f"{{\\an7{place(0, 0)}\\p1}}m 0 0 l 1080 0 1080 {top - 6} 700 {top + 3} 300 {top - 5} 0 {top}{{\\p0}}")
        for k, line in enumerate(job["pov"]):
            add(6, a, b, "Pov", f"{{{place(540, round((142 + 70 * k) * k0))}{small(64)}}}{red(line)}")
        add(6, a, b, "Show", f"{{{place(540, round(284 * k0))}{small(48)}}}{job['title']}{'   #ad' if job.get('ad') else ''}")
    for a, b, tags, shape in flashes(job, 0 if job.get("bar_at") else top) + marks(job):   # the bar is drawn over them
        add(1, a, b, "Bar", f"{{{tags}}}{shape}")
    for a, b, tags, body, name in graphics(job):
        add(4, a, b, "Bar", f"{{{tags}}}{body}", name)
    def letters(s, text):
        """Font, size, space between letters and bold of a caption line."""
        font, size, _, sp = keys[s]
        if not job.get("font"):
            return font, size, sp, 1
        new = FONTS[job["font"]]   # these fonts are heavy already, so no extra bold
        return job["font"], round(min(size * FONTS[font]["cap"] / new["cap"], (1000 / len(text) - 2) / new["up"])), 2, 0

    for n, c in enumerate(job["caps"]):   # its number goes in the name field, for the app
        made = [(letters(s, text), text) for s, text, _ in c["lines"]]
        z = cap_size(job, c, min((1040 - sp * len(text)) / (size * FONTS[font]["wide"](text)) for (font, size, sp, _), text in made))
        hs = [keys[s][1] * z * (0.82 if s == "red" else 1.12) for s, _, _ in c["lines"]]
        y, t0, t1 = c.get("y", job.get("cap_y", CAP_Y)) - sum(hs) / 2, o(min(l[2][0] for l in c["lines"])), o(c["end"])
        glow = next((keys[s][2] for s, _, _ in c["lines"] if s != "w"), "101010")
        x = c.get("x", job.get("cap_x", 540))
        for (s, text, st), h in zip(c["lines"], hs):
            font, size, sp, bold = letters(s, text)
            size, edge = round(size * z), lambda n: f"{n * z:g}"
            body = words(text, [o(x) for x in st], t0)
            base = f"\\pos({x},{y + h / 2:.0f})\\fn{font}\\fs{size}\\fsp{sp}\\b{bold}\\fad(0,180)"
            if job.get("snap"):
                base, body = base.removesuffix("\\fad(0,180)"), text
            if s == "gold":
                base += "\\i1"
            add(2, t0, t1, "Cap", f"{{{base}\\1c&H{glow}&\\3c&H{glow}&\\bord{edge(11)}\\blur16}}{body}", n)
            add(3, t0, t1, "Cap", f"{{{base}\\3c&H000000&\\bord{edge(6 if s == 'red' else 2.5)}\\blur1}}{body}", n)
            y += h
    for a, b, text in job.get("notes", []):
        add(2, o(a), o(b), "Note", f"{{\\pos(540,{NOTE_Y})\\fad(250,250)\\bord9\\blur12}}*{text}*")
        add(3, o(a), o(b), "Note", f"{{\\pos(540,{NOTE_Y})\\fad(250,250)}}*{text}*")
    if "card" in job:
        total = end + job["card"][1] - job["card"][0] + job["hold"]
        add(6, end, total, "End", "{\\pos(540,470)}" + "\\N".join(job["end_line"]))
    st = lambda n, f, z, c, oc, b, i, sp, ob: f"Style: {n},{f},{z},&H00{c},&H00{c},&H00{oc},&H00000000,{b},{i},0,0,100,100,{sp},0,1,{ob},0,5,0,0,0,1"
    return "\n".join(["[Script Info]", "ScriptType: v4.00+", "PlayResX: 1080", "PlayResY: 1920", "WrapStyle: 2", "", "[V4+ Styles]",
        "Format: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,Bold,Italic,Underline,StrikeOut,ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,MarginV,Encoding",
        st("Bar", "Arial", 20, "FFFFFF", "000000", 0, 0, 0, 5), st("Pov", "Arial", 64, "000000", "000000", 1, 1, 1, 0.8),
        st("Show", "Arial", 48, "000000", "000000", 1, 0, 0, 0), st("Cap", "Arial", 58, "FFFFFF", "000000", 1, 0, 8, 2),
        st("Note", "Arial", 42, "FFFFFF", "000000", 1, 1, 5, 2), st("End", "Segoe UI Semibold", 72, "FFFFFF", "000000", 0, 0, 0, 2),
        "", "[Events]", "Format: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text"] + ev) + "\n"


def cap_size(job, c, room):
    """How many times its normal size a caption is. room: how many times fits on the screen; that only stops it from growing."""
    return min(c.get("z", job.get("cap_z", 1)), max(room, 1))


def bar_of(job):
    return 0 if job.get("no_bar") else job.get("bar", BAR)


def bar_times(job):
    """[(from, to, seconds of sliding in, seconds of sliding out)] of the white bar in clip time. At the very start and end of the clip it does not slide.
    "bar_shown": made before, for a single frame."""
    if "bar_shown" in job:
        return job["bar_shown"]
    segs = play(job)
    end, out = out_time(segs, segs[-1][1]), []
    if not job.get("bar_at"):
        return [(0, end, 0, 0)]
    for s, e in job["bar_at"]:
        a, b = round(out_time(segs, s), 2), round(out_time(segs, e), 2)   # the subtitles count in 0.01 s
        a, b = 0 if a < 0.05 else a, end if b > end - 0.05 else b
        slide = min(0.35, math.floor((b - a) * 50) / 100)
        if b > a:
            out.append((a, b, slide if a else 0, slide if b < end else 0))
    return out


def bar_moves(job, top):
    """[(from, to, place)]: place(x, y) is the tag that puts something of the bar there, also while the bar slides."""
    out = []
    for a, b, come, go in bar_times(job):
        out += [(a, a + come, lambda x, y, ms=round(come * 1000): f"\\move({x},{y - top},{x},{y},0,{ms})"),
                (a + come, b - go, lambda x, y: f"\\pos({x},{y})"),
                (b - go, b, lambda x, y, ms=round(go * 1000): f"\\move({x},{y},{x},{y - top},0,{ms})")]
    return [m for m in out if m[1] > m[0]]


def bar_there(job):
    """How much of the bar is on the screen at t, 0-1, for ffmpeg."""
    return "+".join(f"min({f'clip((t-{a:.3f})/{come},0,1)' if come else 1},{f'clip(({b:.3f}-t)/{go},0,1)' if go else 1})" for a, b, come, go in bar_times(job)) or "0"


def full_screen(job, top):
    """Filters that grow the picture under the bar until it fills the screen, for the times without the bar. The page's paint() does the same."""
    if not top or not job.get("bar_at"):
        return ""
    segs, there = play(job), bar_there(job)
    size = lambda n: f"'2*ceil({n}*(1920-{top}*({there}))/{1920 - top}/2)'"
    return (f"split[under][grow];[grow]crop=1080:{1920 - top}:0:{top},scale=w={size(1080)}:h={size(1920 - top)}:eval=frame:flags=bicubic,setsar=1[grown];"
            f"[under][grown]overlay=x='(W-w)/2':y='{top}*({there})':enable='lt({there},1)*lt(t,{out_time(segs, segs[-1][1]) + (0 if "card" in job else 1):.3f})',")


def keep_of(job):
    """Source rows shown under the bar."""
    return job.get("keep", 1920 if job.get("look") in PICTURED else KEEP) if bar_of(job) else 1920


def size_of(job):
    return 1 if job.get("cam") else min(max(job.get("vid_z", 1), 0.3), 3)


def slide_of(job):
    """How far to the right the picture is moved, by the same rules as move_of()."""
    most = 340 + 540 * size_of(job)
    return 0 if job.get("cam") else round(min(max(job.get("vid_x", 0), -most), most) / 2) * 2


def media():
    """The pictures and videos that can be laid over a clip: name -> w, h, secs (0 for a picture), sound."""
    try:
        with open(MEDIA + "media.json", encoding="utf8") as f:
            return {k: v for k, v in json.load(f).items() if os.path.isfile(MEDIA + k)}
    except OSError:
        return {}


def footage(name):
    """Where a picture or video over the clip is."""
    return name[5:] if name.startswith("clip:") else MEDIA + name


@functools.lru_cache(256)
def measured(file, changed):
    r = json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration:stream=codec_type,width,height", "-of", "json", file], capture_output=True, text=True, check=True).stdout)
    size = next(s for s in r["streams"] if s["codec_type"] == "video")
    return {"w": size["width"], "h": size["height"], "secs": float(r["format"]["duration"]), "sound": any(s["codec_type"] == "audio" for s in r["streams"])}


def known_media(job):
    """media(), and what the job uses from its own folder."""
    own = {m[2] for m in job.get("media", []) if m[2].startswith("clip:")}
    return {**media(), **{n: measured(os.path.abspath(footage(n)), os.path.getmtime(footage(n))) for n in own}}


def overlays(job, first, last, done, bar=0):
    """(ffmpeg inputs, filters) that lay "media" over [last], ending in [done]. An item is [start, end, name, middle x, middle y, width, volume, offset];
    a video that is shown longer than it lasts starts over. bar: these are on the white bar of that height, and come and go with it."""
    inputs, f, segs, known, rows = [], "", play(job), known_media(job), job.get("media", [])
    for k, (a, b, name, x, y, w, _, off) in enumerate(rows):
        t0, t1, m = out_time(segs, a), out_time(segs, b), known[name]
        w, h, out = round(w / 2) * 2, round(w * m["h"] / m["w"] / 2) * 2, done if k == len(rows) - 1 else f"m{k}"
        high, seen = round(y - h / 2), ""
        if bar and job.get("bar_at"):
            high, seen = f"'{high}-{bar}*(1-({bar_there(job)}))'", f"*gt({bar_there(job)},0)"
        off = off % m["secs"] if m["secs"] else 0
        seek = []
        if name.startswith("clip:") and off + t1 - t0 <= m["secs"]:   # these can be hours long: start reading at the right place
            seek, off = ["-ss", f"{off:.3f}"], 0
        inputs += seek + [*([] if seek else ["-stream_loop", "-1"] if m["secs"] else ["-loop", "1", "-framerate", "30"]), "-t", f"{off + t1 - t0 + 0.1:.3f}",
                   *(["-c:v", "libvpx-vp9"] if name.endswith(".webm") else []), "-i", footage(name)]   # ffmpeg's own decoder drops the see-through part
        f += (f"[{first + k}:v]trim={off:.3f},setpts=PTS-STARTPTS+{t0:.3f}/TB,scale={w}:{max(h, 2)}:flags=lanczos,setsar=1[q{first + k}];"
              f"[{last}][q{first + k}]overlay={round(x - w / 2)}:{high}:eof_action=pass:enable='gte(t,{t0:.3f})*lt(t,{t1:.3f}){seen}'[{out}];")
        last = out
    return inputs, f


def move_of(job):
    """How far down the picture is moved: whole even pixels, and at least 200 rows of it stay on the screen."""
    top, keep = bar_of(job), keep_of(job)
    grown = keep * (size_of(job) - 1) / 2
    return 0 if job.get("cam") else round(min(max(job.get("vid_y", 0), 200 - keep - grown), 1720 - top + grown) / 2) * 2


def close_up(job, zoom):
    """Where the left top corner of the whole picture is on the screen during a zoom (or None). A zoom always fills the screen when it is big enough."""
    top, z = bar_of(job), size_of(job) * (zoom[2] if zoom else 1)
    room, w, h = 1920 - top, 1080 * z, keep_of(job) * z
    left, up = ((1080 - w) * zoom[3], (room - h) * zoom[4]) if zoom and len(zoom) > 4 else (slide_of(job) + (1080 - w) / 2, move_of(job) + (keep_of(job) - h) / 2)
    if zoom and w >= 1080:
        left = min(max(left, 1080 - w), 0)
    if zoom and (h >= room or size_of(job) == 1):
        up = min(max(up, min(0, room - h)), max(0, room - h))
    return left, top + up


def frame_at(job, t):
    """[middle x, middle y, width, top, bottom] of the wide footage at a second of it: as wide as the screen where nothing is set."""
    size = measured(os.path.abspath(job["src"]), os.path.getmtime(job["src"]))
    whole = [540, bar_of(job) + 540 * size["h"] / size["w"], 1080, 0, 1]
    return next((f[2:] for f in job["frames"] if f[0] <= t < f[1]), whole), size


def framed(job, t, zoom=None):
    """A filter that puts the wide footage where its frame says, during a zoom or not. Same sums as closeUp() in the page."""
    (x, y, w, a, b), size = frame_at(job, t)
    top, k = bar_of(job), zoom[2] if zoom else 1
    h = w * size["h"] / size["w"] * (b - a)
    x, y = min(max(x, 200 - w / 2), 880 + w / 2), min(max(y, top + 100 - h / 2), 1820 + h / 2)
    left, up, wide, high = x - w / 2, y - h / 2, w * k, h * k
    if zoom:
        middle = (max(up, top) + min(up + h, 1920)) / 2
        inside = up >= top and up + h <= 1920
        left, up = ((1080 - wide) * zoom[3], top + (1920 - top - high) * zoom[4]) if len(zoom) > 4 else (540 + (left - 540) * k, middle + (up - middle) * k)
        if wide >= 1080:
            left = min(max(left, 1080 - wide), 0)
        if high >= 1920 - top:
            up = min(max(up, 1920 - high), top)
        elif inside:
            up = min(max(up, top), 1920 - high)
    x0, x1 = (round(min(max(n, 0), 1080) / 2) * 2 for n in (left, left + wide))
    y0, y1 = (round(min(max(n, top), 1920) / 2) * 2 for n in (up, up + high))
    sx, sy = size["w"] / wide, size["h"] * (b - a) / high   # pixels of the footage in one of the screen
    cw, ch = (min(max(round(n / 2) * 2, 2), most // 2 * 2) for n, most in (((x1 - x0) * sx, size["w"]), ((y1 - y0) * sy, size["h"])))
    cx, cy = min(max(round((x0 - left) * sx), 0), size["w"] - cw), min(max(round(size["h"] * a + (y0 - up) * sy), 0), size["h"] - ch)
    return f",crop={cw}:{ch}:{cx}:{cy},scale={x1 - x0}:{y1 - y0}:flags=lanczos,pad=1080:1920:{x0}:{y0}:black"


def grey(job):
    """Filters that make the picture black and white, with strong contrast and dark corners, during "bw"."""
    segs, on = play(job), {}
    o = lambda t: out_time(segs, t)
    end = o(job["segs"][-1][1])
    for a, b, *strong in job.get("bw", []):
        if o(b) > o(a):   # up to the end = the very last frame too, which can lie a hair after it
            on.setdefault(strong[0] if strong else 1, []).append(f"gte(t,{o(a):.3f})" + ("" if o(b) >= end and "card" not in job else f"*lt(t,{o(b):.3f})"))
    out, taken = "", ""
    for k in sorted(on, reverse=True):   # where two overlap, the stronger one counts
        now = "+".join(on[k])
        when = f":enable='({now})*not({taken})'" if taken else f":enable='{now}'"
        out += f"hue=s={1 - k:.4g}{when},eq=contrast={1 + 0.3 * k:.4g}:brightness={-0.03 * k:.4g}{when},vignette=PI/4.4*{k:.4g}{when},"
        taken += ("+" if taken else "") + now
    return out


def evened(long):
    """Filter that evens out the loudness of `long` seconds of sound. In a clip of a few seconds loudnorm loses the end, and the picture is cut to match:
    give it silence to lose."""
    even = "loudnorm=I=-15:TP=-1.5:LRA=11,aresample=48000,asetpts=N/SR/TB"   # loudnorm can stamp the first seconds wrong: some players then freeze and race
    return even if long >= 10 else f"apad=pad_dur=3,{even},atrim=0:{long:.4f}"


def own_sound(job):
    """Filter for the loudness of the video's own sound: "voice", and "vol" where it is different."""
    level = job.get("voice", 1)
    if not job.get("vol"):
        return f",volume={level}" if "voice" in job else ""
    segs = play(job)
    for a, b, v in job["vol"]:
        level = f"if(gte(t,{out_time(segs, a):.3f})*lt(t,{out_time(segs, b):.3f}),{v},{level})"
    return f",asetnsamples=480,volume='{level}':eval=frame"   # small steps, so it changes within 10 ms


def sounds(job, first):
    """(ffmpeg inputs, filters) for the sfx and music, as [s0], [s1]... Both are [t, name, gain, length, offset, speed]; the last four are optional.
    Length: how long it is heard (None = to its end); one that is longer than its file starts over. Offset: seconds of the file.
    Speed 0.5 = twice as slow, and deeper, like a tape."""
    rows = [(SFX_DIR + SFX[s[1]][0], *SFX[s[1]][1:], s) for s in job.get("sfx", [])] + [(MUSIC + s[1], 0, 1, s) for s in job.get("music", [])]
    inputs, f, segs, known = [], "", play(job), known_media(job) if job.get("media") else {}
    rows += [(footage(m[2]), 0, 1, [m[0], m[2], m[6], out_time(segs, m[1]) - out_time(segs, m[0]), m[7] % known[m[2]]["secs"]]) for m in job.get("media", []) if known[m[2]]["sound"] and m[6]]
    for k, (file, lead, vol, s) in enumerate(rows):
        gain, length, offset, rate = [*s[2:], *(1, None, 0, 1)[len(s) - 2:]]
        tape = f"aresample=48000,asetrate={round(48000 * rate)}," if rate != 1 else ""
        cut = f"aloop=loop=-1:size=2147483647,atrim={offset}:{offset + length * rate:.3f},asetpts=PTS-STARTPTS,{tape}afade=t=out:st={max(length - 0.04, 0):.3f}:d=0.04," if length else tape
        if str(s[1]).startswith("clip:") and offset + length <= known[s[1]]["secs"]:
            inputs, offset = inputs + ["-ss", f"{offset:.3f}", "-t", f"{length + 0.1:.3f}"], 0
        inputs += ["-i", file]
        f += f"[{first + k}:a]atrim={lead},asetpts=PTS-STARTPTS,{cut}aresample=48000,volume={vol * gain:.3f},adelay={round(out_time(segs, s[0]) * 1000)}:all=1[s{k}];"
    return inputs, f + "[voice]" + "".join(f"[s{k}]" for k in range(len(rows))) + f"amix=inputs={len(rows) + 1}:duration=first:normalize=0,alimiter=limit=0.84:level=0[a]"


def fonts_here():
    """ffmpeg's ass filter cannot take C:\\ paths, so the fonts are copied next to the job."""
    os.makedirs("fonts_tmp", exist_ok=True)
    for x in os.listdir(font_info.HERE):
        if x.lower().endswith(".ttf") and not os.path.exists(f"fonts_tmp/{x}"):
            shutil.copyfile(os.path.join(font_info.HERE, x), f"fonts_tmp/{x}")
    return ":fontsdir=fonts_tmp"


def main(jobfile, out, sound_only=False):
    job = json.load(open(jobfile, encoding="utf8"))
    os.chdir(os.path.dirname(os.path.abspath(jobfile)))
    ass = os.path.splitext(os.path.basename(jobfile))[0] + ".ass"
    open(ass, "w", encoding="utf8").write(build(job))
    parts, f = job["segs"] + ([job["card"]] if "card" in job else []), ""
    hold, cam, top = job.get("hold", 0), job.get("cam"), bar_of(job)
    fonts = fonts_here() if job.get("font") or graphics(job) else ""
    fps = frame_rate(job["src"]) if job.get("speed") else None
    for i, (a, b) in enumerate(parts):
        card = i >= len(job["segs"])
        pace = lambda s, e: "" if card else paced(job, s, e, fps)
        f += own_audio(job, i, a, b, card)
        if sound_only:
            continue
        cut = splits(job, a, b, *(t for q in job.get("frames", []) for t in q[:2])) if i < len(job["segs"]) else [(a, b)]
        bits = [(f"{i}z{k}" if len(cut) > 1 else str(i), s, e, zoom_at(job, s) if i < len(job["segs"]) else 1, f"v{i}z{k}" if len(cut) > 1 else f"v{i}") for k, (s, e) in enumerate(cut)]
        if cam:
            x, y, w, h = cam
            ch = round(1080 * h / w / 2) * 2
            gh = 1920 - top - ch
            gy, sh = job.get("game_y", 0), job.get("src_h", 1080)  # gy = rows cut off the top (game logo, HUD)
            gw = round((sh - gy) * 1080 / gh / 2) * 2
            for n, s, e, z, name in bits:
                box = even(zoomed(cam, z)) if z > 1 else f"{w}:{h}:{x}:{y}"
                f += (f"[0:v]trim={s}:{e},setpts=PTS-STARTPTS{pace(s, e)},split[c{n}][g{n}];[c{n}]crop={box},{DEBLOCK},scale=1080:{ch}:flags=spline,unsharp=9:9:0.8:5:5:0,noise=alls=4:allf=t[cc{n}];"
                      f"[g{n}]crop={gw}:{sh - gy}:(iw-{gw})*{job.get('game_x', 0.5)}:{gy},scale=1080:{gh}:flags=lanczos[gg{n}];"
                      f"[cc{n}][gg{n}]vstack,pad=1080:1920:0:{top}:black,setsar=1[{name}];")
        keep = keep_of(job)
        whole = "" if top else ",scale=1080:1920:force_original_aspect_ratio=increase:flags=lanczos,crop=1080:1920"   # no bar: the picture fills the screen
        if not cam:
            move = move_of(job)
            up, down, slide = max(-move, 0), max(move, 0), slide_of(job)
            shift = f",crop={1080 - abs(slide)}:{min(keep - up, 1920 - top - down)}:{max(-slide, 0)}:{up}" if move or slide or keep > 1920 - top else ""
            for n, s, e, z, name in bits:
                if i < len(job["segs"]) and "frames" in job:
                    view = framed(job, s, next((q for q in job.get("zooms", []) if q[0] <= s < q[1]), None))
                elif i < len(job["segs"]) and (z > 1 or size_of(job) != 1):
                    x, y = close_up(job, next((q for q in job.get("zooms", []) if q[0] <= s < q[1]), None))
                    z *= size_of(job)
                    low, cy = max(y, top), max(top - y, 0) / z   # low: where it starts on the screen
                    high, left = round(min(y + keep * z, 1920) - low), round(max(x, 0) / 2) * 2
                    wide = min(round((min(x + 1080 * z, 1080) - left) / 2) * 2, 1080 - left)
                    view = f"{whole},crop={even([max(-x, 0) / z, cy, wide / z, high / z])},scale={wide}:{high // 2 * 2}:flags=lanczos,pad=1080:1920:{left}:{round(low)}:black"
                else:
                    view = f"{whole or f',crop=1080:{keep}:0:0'}{shift},pad=1080:1920:{max(slide, 0)}:{top + down}:black" if i < len(job["segs"]) else ""
                f += f"[0:v]trim={s}:{e},setpts=PTS-STARTPTS{pace(s, e)}{view},setsar=1[{name}];"
        if len(bits) > 1:
            f += "".join(f"[{x[4]}]" for x in bits) + f"concat=n={len(bits)}:v=1:a=0[v{i}];"
    n = range(len(parts))
    f += "".join(f"[a{i}]" if sound_only else f"[v{i}][a{i}]" for i in n) + f"concat=n={len(parts)}:v={0 if sound_only else 1}:a=1{'' if sound_only else '[cv]'}[ca];"
    if not sound_only:
        in_bar = [m for m in job.get("media", []) if m[4] < top]
        on_top, laid = overlays({**job, "media": [m for m in job.get("media", []) if m[4] >= top]}, 1, "cm", "cw")
        more, badge = overlays({**job, "media": in_bar}, 1 + on_top.count("-i"), "vb", "ve", top)
        on_top += more
        f += f"[cv]{full_screen(job, top)}{grey(job)}tpad=stop_mode=clone:stop_duration={hold}{f'[cm];{laid}[cw]' if laid else ','}ass={ass}{fonts}{f'[vb];{badge}[ve]' if badge else ','}format=yuv420p[v];"
    long = out_time(play(job), job["segs"][-1][1]) + (job["card"][1] - job["card"][0] if "card" in job else 0)
    f += f"[ca]{evened(long)}{own_sound(job)},apad=pad_dur={hold}[voice];"
    before = ["-i", out] if sound_only else on_top   # sound_only: input 1 is the finished video
    files, mix = sounds(job, 1 + before.count("-i"))
    f += mix
    inputs = ["-i", job["src"]] + before + files
    video = ["-map", "1:v", "-c:v", "copy"] if sound_only else ["-map", "[v]", "-c:v", "libx264", "-preset", "fast", "-crf", "17"]
    tmp = os.path.splitext(out)[0] + ".part.mp4"  # a half-written file never carries the final name
    subprocess.run(["ffmpeg", "-v", "error", "-y", *inputs, "-filter_complex", f, *video, "-map", "[a]", "-c:a", "aac", "-b:a", "192k",
                    "-movflags", "+faststart", "-shortest", tmp], check=True)
    os.replace(tmp, out)


if __name__ == "__main__":
    assert out_time([[0, 8], [16, 20]], 17) == 9 and ts(61.5) == "0:01:01.50"
    demo = [{"lines": [["w", "OH NO"], ["red", "MY BRAINROT"]]}]
    align(demo, [(1, 1, "oh"), (1.5, 2, "no"), (2, 2, "my"), (2.4, 3, "brain")], [[0, 9]])
    assert demo[0]["lines"][0][2] == [1, 1.5] and demo[0]["lines"][1][2] == [2, 2.25] and demo[0]["end"] == 3.45
    main(sys.argv[1], os.path.abspath(sys.argv[2]), "--sound" in sys.argv)
