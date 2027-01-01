"""Clip Fixer: fix /ytclips clips on a timeline. Only this PC can reach it.   python server.py  ->  http://127.0.0.1:8765
Every clip is a job file in Videos\\clips\\<campaign>\\work. Edits go to a copy (<name>.fix.json); the original is never written."""
import array, base64, copy, functools, glob, json, math, mimetypes, os, re, secrets, shutil, subprocess, sys, tempfile, textwrap, threading, time, webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlsplit

HERE = os.path.dirname(os.path.abspath(__file__))
import config   # first: it puts the renderers on the path
from config import SHEET, SKILL
import brief, font_info, live, moments, pov_style, stream_style, template

ROOT = config.ROOT
OURS = (".fix.json", ".render.json", ".frame.json")
STYLES = pov_style.load_styles()
brief.app = live.app = moments.app = sys.modules[__name__]
frame_lock, render_lock = threading.Lock(), threading.Lock()
render = {"state": "idle"}


def is_pov(job):
    """Drawn by pov_style.py: the templates with "keys", which need no facecam."""
    return "keys" in STYLES.get(job.get("look", "pov"), {})


# ---- checks -------------------------------------------------------------------------------------------------------------

def files(job):
    """Every video a job reads."""
    return ([job.get("src")] + [g.get("src") for g in job.get("guests", [])]
            + [w["face"][0] for w in job.get("who", {}).values() if w.get("face")])


def music():
    """The songs that can go on a timeline."""
    return sorted(f for f in os.listdir(pov_style.MUSIC) if f.endswith(".mp3")) if os.path.isdir(pov_style.MUSIC) else []


def add_music(name, data):
    """Keep the sound of a file the user picked, as an mp3 both the browser and ffmpeg can play. Returns its name."""
    base = " ".join(re.sub(r"[^\w '&()-]+", " ", os.path.splitext(name)[0]).split())[:60] or "song"
    os.makedirs(pov_style.MUSIC, exist_ok=True)
    have, n, new = {f.lower() for f in os.listdir(pov_style.MUSIC)}, 1, base
    while (new + ".mp3").lower() in have:
        n += 1
        new = f"{base} {n}"
    part = f"{pov_style.MUSIC}{new}.part"
    with tempfile.TemporaryDirectory() as tmp:
        with open(os.path.join(tmp, "in"), "wb") as f:
            f.write(base64.b64decode(data))
        r = subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", os.path.join(tmp, "in"), "-map", "0:a:0", "-ac", "2", "-ar", "48000", "-c:a", "libmp3lame", "-q:a", "2", "-f", "mp3", part], capture_output=True)
    if r.returncode or not os.path.getsize(part):
        if os.path.exists(part):
            os.remove(part)
        raise ValueError("No sound could be read from this file. Use an MP3, WAV, M4A or a video.")
    os.replace(part, f"{pov_style.MUSIC}{new}.mp3")
    return new + ".mp3"


media_lock = threading.Lock()


def add_media(name, data):
    """Keep a picture (as png) or a video (as mp4) the user picked, in a form both the browser and ffmpeg can show. Returns its name."""
    bad = "This is not a picture or video that can be used. Try a PNG, JPG, GIF or MP4."
    base = " ".join(re.sub(r"[^\w '&()-]+", " ", os.path.splitext(name)[0]).split())[:60] or "media"
    with media_lock, tempfile.TemporaryDirectory() as tmp:
        os.makedirs(pov_style.MEDIA, exist_ok=True)
        with open(f"{tmp}/in", "wb") as f:
            f.write(base64.b64decode(data))
        look = lambda file: json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=format_name,duration:stream=codec_type,width,height", "-of", "json", file], capture_output=True, text=True).stdout or "{}")
        kind = look(f"{tmp}/in").get("format", {}).get("format_name", "")
        still = kind.endswith("_pipe") or kind == "image2"
        fit = "scale='min(1080,iw)':'min(1920,ih)':force_original_aspect_ratio=decrease"
        made = f"{tmp}/made" + (".png" if still else ".mp4")
        # shortcut: a see-through GIF or video gets a black background; keep it as webm if somebody needs that
        how = ["-frames:v", "1", "-vf", fit] if still else ["-t", "600", "-map", "0:V:0", "-map", "0:a:0?", "-vf", fit + ":force_divisible_by=2,format=yuv420p", "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-g", "30", "-c:a", "aac", "-b:a", "192k"]
        if subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", f"{tmp}/in", *how, made], capture_output=True).returncode or not os.path.isfile(made) or not os.path.getsize(made):
            raise ValueError(bad)
        info, have, n = look(made), {f.lower() for f in os.listdir(pov_style.MEDIA)}, 1
        size, new, end = next(s for s in info["streams"] if s["codec_type"] == "video"), base, made[-4:]
        while (new + end).lower() in have:
            n += 1
            new = f"{base} {n}"
        shutil.copyfile(made, pov_style.MEDIA + new + end)
        write(pov_style.MEDIA + "media.json", {**pov_style.media(), new + end: {"w": size["width"], "h": size["height"], "secs": 0 if still else float(info["format"]["duration"]),
                                                                                  "sound": any(s["codec_type"] == "audio" for s in info["streams"])}})
    return new + end


VIDEO = (".mp4", ".mov", ".mkv", ".webm")


def own_footage(path):
    """The videos a clip was made from: its own files and the campaign's source folder. "clip:<file>" -> w, h, secs, sound."""
    work, out = os.path.dirname(path), {}
    source = os.path.join(work, "..", "source")
    names = [f for f in dict.fromkeys(files(read(path))) if f] + ["../source/" + f for f in (sorted(os.listdir(source)) if os.path.isdir(source) else []) if f.lower().endswith(VIDEO)]
    for f in names:
        file = os.path.join(work, f)
        try:
            out["clip:" + f] = pov_style.measured(os.path.abspath(file), os.path.getmtime(file))
        except (OSError, ValueError, KeyError, StopIteration, subprocess.CalledProcessError):
            pass   # gone, or not a video: it is just not offered
    return out


@functools.lru_cache(256)
def still(file, t, changed):
    """A small picture of one moment of a video."""
    return subprocess.run(["ffmpeg", "-v", "error", "-ss", str(t), "-i", file, "-frames:v", "1", "-vf", "scale=256:168:force_original_aspect_ratio=decrease", "-f", "image2pipe", "-c:v", "mjpeg", "-q:v", "4", "-"], capture_output=True, check=True).stdout


def is_own(name, original):
    return name in files(original) or bool(re.fullmatch(r"\.\./source/[^/\\:]+", name)) and name.lower().endswith(VIDEO)


@functools.lru_cache(64)
def shots(file, changed):
    """When the picture changes from one shot to the next: one frame that differs far more from the last than those around it."""
    kept = file + ".shots"   # looking takes seconds, so it is done once
    try:
        if os.path.getmtime(kept) >= changed:
            return read(kept)
    except (OSError, ValueError):
        pass
    r = subprocess.run(["ffmpeg", "-v", "error", "-an", "-i", file, "-vf", "scale=320:-2:flags=area,scdet=t=100,metadata=print:key=lavfi.scd.mafd:file=-", "-f", "null", "-"], capture_output=True, text=True)
    seen, out = [(float(t), float(d)) for t, d in re.findall(r"pts_time:([\d.]+)\s+lavfi\.scd\.mafd=([\d.]+)", r.stdout)], []
    for i, (t, d) in enumerate(seen):
        near = [x for s, x in seen[max(i - 15, 0):i + 16] if s != t and abs(s - t) <= 0.25]
        if d > 4 and near and d > 2.5 * max(near):
            out.append(round(t, 3))
    if not r.returncode:
        write(kept, out)
    return out


def shots_of(job, path):
    """Not for clips with a facecam (the game changes all the time) and not for long recordings."""
    file = os.path.join(os.path.dirname(path), job["src"])
    try:
        return [] if job.get("cam") or pov_style.measured(os.path.abspath(file), os.path.getmtime(file))["secs"] > 240 else shots(os.path.abspath(file), os.path.getmtime(file))
    except (OSError, ValueError, KeyError, StopIteration, subprocess.CalledProcessError):
        return []


def opened(path, fresh=False):
    """The clip with every shot as its own piece, also when the cuts were made before the video came here. Touching pieces render as one, so nothing changes.
    Done once ("cuts"): pieces the user joined or cut after that stay as they are."""
    job = load(path, fresh)
    if "cuts" not in job:
        at = sorted({*shots_of(job, path), *(f[0] for f in job.get("frames", []))})
        at = [t for t, before in zip(at, [-1, *at]) if t - before > 0.1]   # a found cut and a known one can be a picture apart
        for a, b in job.pop("segs"):
            edge = [a, *(t for t in at if a + 0.1 < t < b - 0.1), b]
            job.setdefault("segs", []).extend([x, y] for x, y in zip(edge, edge[1:]))
        job["cuts"] = True
    return job


def check(job, original):
    """Raise ValueError with a reason the user can read."""
    def need(ok, why):
        if not ok:
            raise ValueError(why)

    def walk(x):
        if isinstance(x, dict):
            for v in x.values():
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
        elif isinstance(x, float):
            need(math.isfinite(x), "A number is not valid")

    walk(job)
    # these texts end up inside a subtitle file, where { } \ are commands
    texts = [*job["pov"], job["title"], *(l[1] for c in job["caps"] for l in c["lines"]), *(n[2] for n in job.get("notes", [])),
             *job.get("hook", []), *job.get("end_line", []), job.get("credit", "")]
    need(all(isinstance(t, str) and not re.search(r"[{}\\\r\n]", t) for t in texts), "Text cannot contain { } \\ or a line break")
    need(len(job["pov"]) == 2 and job["pov"][0].strip(), "The white bar needs its POV line")
    need(job["title"].strip(), "The white bar needs the creator name")
    need(is_pov(job) or job["look"] in stream_style.LOOKS, "Unknown style")
    need(is_pov(job) or job.get("cam"), "This style needs a facecam, and this clip has none")
    need(job["segs"] and all(0 <= a < b for a, b in job["segs"]), "A cut ends before it starts")
    need(all(a[1] <= b[0] for a, b in zip(job["segs"], job["segs"][1:])), "Cuts must be in time order")
    for c in job["caps"]:
        need(c["lines"], "A caption is empty")
        for style, text, times in c["lines"]:
            need(style in pov_style.KEYS, "Unknown caption colour")
            need(text.split() and len(text.split()) == len(times), f"Caption words and times do not match: {text}")
        need("x" not in c or type(c["x"]) in (int, float) and 0 <= c["x"] <= 1080, "Captions must be on the screen")
        need("y" not in c or type(c["y"]) in (int, float) and 0 <= c["y"] <= 1920, "Captions must be on the screen")
        need(c["end"] > c["lines"][0][2][0], "A caption ends before it starts")
    songs = music() if job.get("music") else []
    for s in [*job.get("sfx", []), *job.get("music", [])]:
        full = len(s) == 6 and s[3] is None   # a slower or faster sound that is not cut
        need(2 <= len(s) <= 6 and all(type(x) in (int, float) for x in (s[0], s[2] if len(s) > 2 else 1, *s[4 if full else 3:])) and s[0] >= 0, "A sound has a wrong time")
        need(len(s) < 3 or 0 <= s[2] <= 3, "Sound volume must be between 0 and 300%")
        need(len(s) < 4 or full or 0.05 <= s[3] <= 3600, "A sound must last at least 0.05 seconds")
        need(len(s) < 5 or 0 <= s[4] <= 36000, "A sound cannot start before its beginning")
        need(len(s) < 6 or 0.25 <= s[5] <= 4, "A sound can play 4 times slower to 4 times faster")
    for s in job.get("sfx", []):
        need(s[1] in pov_style.SFX, f"Unknown sound: {s[1]}")
    for s in job.get("music", []):
        need(s[1] in songs, f"This song is gone from the music folder: {s[1]}")
    need(job.get("no_bar") in (None, True), "The white bar is on or off")
    for w in job.get("bar_at", []):
        need(len(w) == 2 and all(type(n) in (int, float) for n in w) and 0 <= w[0] < w[1], "The white bar must go away after it comes in")
    times = sorted(job.get("bar_at", []))
    need(all(a[1] <= b[0] for a, b in zip(times, times[1:])), "The white bar is already on the screen there")
    for a, b, z, *aim in job.get("zooms", []):
        need(0 <= a < b and 1 < z <= 2, "A zoom must end after it starts and be between 101% and 200%")
        need(len(aim) in (0, 2) and all(type(n) in (int, float) and 0 <= n <= 1 for n in aim), "A zoom must be aimed at a part of the video")
    for w in job.get("bw", []):
        need(len(w) in (2, 3) and all(type(n) in (int, float) for n in w) and 0 <= w[0] < w[1], "Black and white must end after it starts")
        need(len(w) == 2 or 0.1 <= w[2] <= 1, "The strength of black and white is between 10% and 100%")
    for w in job.get("speed", []):
        need(len(w) == 3 and all(type(n) in (int, float) for n in w) and 0 <= w[0] < w[1], "A speed change must end after it starts")
        need(0.1 <= w[2] <= 8, "A speed is between 0.1 (10 times slower) and 8 (8 times faster)")
    fast = sorted(job.get("speed", []))
    need(all(a[1] <= b[0] for a, b in zip(fast, fast[1:])), "Two speed changes cannot overlap. Move or shorten one first.")
    need(all(0 <= n[0] < n[1] for n in job.get("notes", [])), "A story note must end after it starts")
    need(all(0 <= g["start"] < g["end"] and g["at"] >= 0 for g in job.get("guests", [])), "A friend's camera must end after it starts")
    for t, name, *strong in job.get("flashes", []):
        need(name in pov_style.FLASH and t >= 0, f"Unknown flash: {name}")
        need(not strong or len(strong) == 1 and type(strong[0]) in (int, float) and 0.1 <= strong[0] <= 1, "The strength of a flash is between 10% and 100%")
    for m in job.get("marks", []):
        need(len(m) == 4 and all(type(n) in (int, float) for n in m) and 0 <= m[0] < m[1], "A circle must end after it starts")
        need(90 <= m[2] <= 990 and 90 <= m[3] <= 1830, "The circle must be on the screen")
    need("voice" not in job or type(job["voice"]) in (int, float) and 0 <= job["voice"] <= 2, "The video's own sound must be between 0 and 200%")
    for w in job.get("vol", []):
        need(len(w) == 3 and all(type(n) in (int, float) for n in w) and 0 <= w[0] < w[1] and 0 <= w[2] <= 2, "A volume change must end after it starts and be between 0 and 200%")
    parts = sorted(job.get("vol", []))
    need(all(a[1] <= b[0] for a, b in zip(parts, parts[1:])), "Two volume changes cannot overlap. Move or shorten one first.")
    need("cap_y" not in job or type(job["cap_y"]) in (int, float) and 0 <= job["cap_y"] <= 1920, "Captions must be on the screen")
    for z in [job.get("cap_z", 1), *(c.get("z", 1) for c in job["caps"])]:
        need(type(z) in (int, float) and 0.5 <= z <= 2, "Captions can be between 50% and 200% of their normal size")
    for k, low, high in (("cap_x", 0, 1080), ("vid_x", -2160, 2160), ("vid_z", 0.3, 3)):
        need(k not in job or type(job[k]) in (int, float) and low <= job[k] <= high, "Captions and video must stay on the screen")
    need(("frames" in job) == ("frames" in original), "This clip was made again with its whole footage. Close Clip Fixer and open it again.")
    for f in job.get("frames", []):
        need(len(f) == 7 and all(type(n) in (int, float) for n in f) and 0 <= f[0] < f[1], "The place of a shot must end after it starts")
        need(abs(f[2]) <= 9000 and abs(f[3]) <= 9000 and 200 <= f[4] <= 6480 and 0 <= f[5] and f[5] + 0.05 <= f[6] <= 1, "A shot must stay on the screen")
    places = sorted(job.get("frames", []))
    need(all(a[1] <= b[0] for a, b in zip(places, places[1:])), "Two places of a shot cannot overlap")
    have = pov_style.media() if job.get("media") else {}
    for m in job.get("media", []):
        need(len(m) == 8 and all(type(n) in (int, float) for n in (*m[:2], *m[3:])) and 0 <= m[0] < m[1], "A picture or video must end after it starts")
        need(is_own(m[2][5:], original) if str(m[2]).startswith("clip:") else m[2] in have, f"This file is gone from the media folder: {m[2]}")
        need(0 <= m[3] <= 1080 and 0 <= m[4] <= 1920 and 40 <= m[5] <= 3000, "A picture or video must stay on the screen")
        need(0 <= m[6] <= 2 and 0 <= m[7] <= 36000, "The volume of a video must be between 0 and 200%")
    for g in job.get("graphics", []):
        need(len(g) == 8 and all(type(n) in (int, float) for n in (*g[:2], *g[4:7])) and 0 <= g[0] < g[1], "A graphic must end after it starts")
        need(g[2] in pov_style.GRAPHICS, f"Unknown graphic: {g[2]}")
        lines = [l for l in g[3].split("\n") if l.strip()] if isinstance(g[3], str) else []
        need(1 <= len(lines) <= 6 and all(len(l) <= 40 for l in lines), "A graphic needs 1 to 6 lines of text, each at most 40 letters")
        need(0 <= g[4] <= 1080 and 0 <= g[5] <= 1920 and 0.3 <= g[6] <= 2, "A graphic must stay on the screen")
        need(re.fullmatch("[0-9A-Fa-f]{6}", str(g[7])), "A graphic needs a color")
    for n in job.get("asks", []):
        need(len(n) == 3 and all(type(t) in (int, float) for t in n[:2]) and 0 <= n[0] < n[1] and isinstance(n[2], str) and len(n[2]) <= 500, "A note is at most 500 letters")
    need("vid_y" not in job or type(job["vid_y"]) in (int, float) and -3840 <= job["vid_y"] <= 3840, "The video must stay on the screen")
    need(not job.get("font") or job["font"] in font_info.FONTS, "Unknown font")
    need(set(files(job)) <= set(files(original)), "The clip's video files cannot be changed here")


def warnings(job, rules):
    out = []
    effects = sum(not s[1].startswith("song-") for s in job.get("sfx", []))   # music is not an effect
    if effects > 3:
        out.append(f"{effects} sound effects. Pros use 1 to 3 per clip.")
    if any(c.get("y", job.get("cap_y", 0)) > 1500 for c in job["caps"]):
        out.append("The captions are very low. The title and buttons of Shorts or TikTok can cover them.")
    if job.get("no_bar"):
        out.append("Without the white bar, the creator’s name and #ad are not on the screen. Check that the campaign allows that.")
    elif job.get("bar_at"):
        out.append("The white bar, with the creator’s name and #ad, is only there for part of the clip. Check that the campaign allows that.")
    segs = pov_style.play(job)
    at = sorted(pov_style.out_time(segs, f[0]) for f in job.get("flashes", []))
    if any(d - a < 1 for a, d in zip(at, at[3:])):
        out.append("More than 3 flashes in one second can cause seizures. Remove some.")
    for line in rules.splitlines():
        if "#ad" in line.lower() and "nothing about" not in line.lower() and (not job.get("ad") or job.get("no_bar")):
            out.append(f"#ad is off, and the campaign rules mention it: “{line.strip()[:160]}”")
        # shortcut: plain word match, so it only warns; Claude reads the whole rules file once live editing exists
        if re.search(r"\b(ban|banned|not allowed|don't|do not|no)\b.*\b(caption|subtitle|overlay|edits?\b|editing)", line, re.I):
            out.append(f"The rules may ban edits or captions: “{line.strip()[:160]}”")
    return out


# ---- job files ----------------------------------------------------------------------------------------------------------

def find(clip):
    """Full path of a job file, or None if it is not one of ours."""
    root = os.path.realpath(ROOT)
    path = os.path.realpath(os.path.join(root, clip or ""))
    ok = path.startswith(root + os.sep) and os.path.basename(os.path.dirname(path)) == "work" and path.endswith(".json") and not path.endswith(OURS)
    return path if ok and os.path.isfile(path) else None


def read(path):
    with open(path, encoding="utf8") as f:
        return json.load(f)


def write(path, job):
    with open(path + ".tmp", "w", encoding="utf8") as f:
        json.dump(job, f, ensure_ascii=False, indent=1)
    os.replace(path + ".tmp", path)


def clips():
    out = []
    for camp in sorted(os.listdir(ROOT)):
        work = os.path.join(ROOT, camp, "work")
        for name in os.listdir(work) if os.path.isdir(work) else []:
            path = os.path.join(work, name)
            if not name.endswith(".json") or name.endswith(OURS):
                continue
            try:
                job = read(path)
            except (ValueError, OSError):   # one bad or locked file must not hide the others
                continue
            if isinstance(job, dict) and {"src", "segs", "caps", "pov", "title"} <= job.keys() and os.path.isfile(os.path.join(work, job["src"])):
                out.append({"clip": f"{camp}/work/{name}", "campaign": camp, "name": name[:-5], "pov": " ".join(job["pov"]), "at": os.path.getmtime(path),
                            "edited": os.path.isfile(path[:-5] + ".fix.json")})
    return sorted(out, key=lambda c: -c["at"])


def load(path, fresh=False):
    """The user's working copy, or the original with a written time for every caption word."""
    fix = path[:-5] + ".fix.json"
    if os.path.isfile(fix) and not fresh:
        return read(fix)
    job = read(path)
    if "words" in job:
        words = pov_style.load_words(os.path.join(os.path.dirname(path), job.pop("words")))
        shift = job.pop("shift", 0)
        pov_style.align(job["caps"], [(s + shift, e, t) for s, e, t in words], job["segs"])
    job.setdefault("look", "pov")
    return job


def fit_pov(job):
    """The POV style draws every line as it is, so long lines from the other styles are split."""
    if is_pov(job) and "picture" not in STYLES[job.get("look", "pov")]:   # those keep their two long lines
        for c in job["caps"]:
            lines = []
            for style, text, times in c["lines"]:
                parts, k = textwrap.wrap(text, 19, break_long_words=False, break_on_hyphens=False) if len(text) > 22 else [text], 0
                for p in parts:
                    n = len(p.split())
                    lines.append([style, p, times[k:k + n]])
                    k += n
            c["lines"] = lines
    return job


def house_rules(*sections):
    """Sections of the reference sheet by number, read fresh each time so a new comment counts at once. Empty if there is no sheet."""
    try:
        with open(SHEET, encoding="utf8") as f:
            parts = f.read().split("\n## ")
    except OSError:
        return ""
    return "\n\n".join(p.strip() for p in parts if p.split(".")[0] in map(str, sections))


def rules_of(path):
    f = os.path.join(os.path.dirname(os.path.dirname(path)), "rules.txt")
    if not os.path.isfile(f):
        return ""
    with open(f, encoding="utf8", errors="replace") as h:
        return h.read()


def view(job, path):
    """What the page needs to draw the clip: the renderer's own subtitles and its crop boxes."""
    look = job.get("look", "pov")
    if look not in STYLES:
        raise ValueError(f"This clip uses the template “{look}”, which this app does not have. If it is new, close Clip Fixer and open it again.")
    text = (pov_style.build if is_pov(job) else lambda j: stream_style.build(j)[0])(copy.deepcopy(job))
    cam, bar = job.get("cam"), pov_style.bar_of(job)
    gx = job.get("game_x", 0.5)
    if is_pov(job):
        gx = gx[0] if isinstance(gx, list) else gx
        ch = round(1080 * cam[3] / cam[2] / 2) * 2 if cam else 0
        boxes = [{"cam": cam, "h": ch, "gx": gx}] * 2
    else:
        gx = gx if isinstance(gx, list) else [gx, gx]
        bar, *sizes = stream_style.layout(job)
        boxes = [{"cam": [int(n) for n in reversed_crop(stream_style.fit(cam, 1080, h))], "h": h, "gx": x} for h, x in zip(sizes, gx)]
    rules = rules_of(path)
    return {"job": job, "ass": text, "bar": bar, "bar_times": pov_style.bar_times(job), "boxes": boxes, "keep": pov_style.keep_of(job), "graphics": [pov_style.graphic_parts(g, 1)[:2] for g in job.get("graphics", [])], "vid_y": pov_style.move_of(job), "vid_x": pov_style.slide_of(job), "vid_z": pov_style.size_of(job), "frames0": read(path).get("frames", []), "footage": own_footage(path), "shots": shots_of(job, path), "cap_y": job.get("cap_y", pov_style.CAP_Y if is_pov(job) else None), "rules": rules, "warnings": warnings(job, rules)}


def save_style(q):
    """Change a template from its card in the app, or, with a name, keep the changes as a new one."""
    if q["key"] not in STYLES:
        raise ValueError("This template is gone")
    with live.lock:
        key = template.save(None if q.get("name") else q["key"], q.get("name") or "", q["key"], q["changes"], STYLES)
    return {"key": key, "style": STYLES[key]}


def hear(data):
    """What is said in a short recording from the microphone. It is not kept."""
    with tempfile.TemporaryDirectory() as tmp:
        with open(os.path.join(tmp, "in"), "wb") as f:
            f.write(base64.b64decode(data))
        r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries", "stream=codec_type", "-of", "csv=p=0", os.path.join(tmp, "in")], capture_output=True, text=True)
        if "audio" not in r.stdout:
            raise ValueError("Nothing was recorded. Check the microphone.")
        text = " ".join(w.strip() for _, _, w in moments.listen(os.path.join(tmp, "in"), [(0, 120)], tmp, language="en"))
    if not text:
        raise ValueError("No words were heard. Try again closer to the microphone.")
    return text[:500]


def wave(video, a, b):
    """How loud the video's own sound is from a to b, 50 times a second, 0-100 of its loudest moment. Empty without sound."""
    r = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{a:.3f}", "-t", f"{b - a:.3f}", "-i", video, "-map", "0:a:0", "-af", "aresample=async=1:first_pts=0", "-ac", "1", "-ar", "8000", "-f", "s16le", "-"], capture_output=True)
    s = array.array("h", r.stdout[:len(r.stdout) // 2 * 2])
    tops = [max(max(s[i:i + 160]), -min(s[i:i + 160])) for i in range(0, len(s), 160)]
    most = max(tops, default=0) or 1
    return {"from": a, "rate": 50, "peaks": [round(100 * t / most) for t in tops]}


def strip(video, a, b, n):
    """n small pictures from a to b as one JPEG, 20 in a row, each 86x48."""
    flags = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-read_intervals", f"{a:.3f}%+4", "-show_entries", "packet=flags", "-of", "csv=p=0", video], capture_output=True, text=True).stdout
    quick = ["-discard", "nokey", "-skip_frame", "nokey"] if b - a > 300 or flags.count("K") >= 7 else []   # full pictures twice a second are enough. shortcut: in another long video each one can be some seconds off
    return subprocess.run(["ffmpeg", "-v", "error", *quick, "-ss", f"{a:.3f}", "-t", f"{b - a:.3f}", "-i", video, "-an", "-vf",
                           f"fps={n / (b - a):.6f}:round=down,scale=86:48:force_original_aspect_ratio=increase:flags=fast_bilinear,crop=86:48,tile=20x{math.ceil(n / 20)}",
                           "-frames:v", "1", "-q:v", "5", "-c:v", "mjpeg", "-f", "image2pipe", "-"], capture_output=True, check=True).stdout


def reversed_crop(text):
    w, h, x, y = text.removeprefix("crop=").split(":")
    return x, y, w, h


# ---- rendering ----------------------------------------------------------------------------------------------------------

def slice_segs(segs, start, end):
    """The parts of the source that play between two moments of the finished clip."""
    out, at = [], 0
    for a, b, *r in segs:
        r = r[0] if r else 1
        x, y = max(a, a + (start - at) * r), min(b, a + (end - at) * r)
        if y > x and out and out[-1][1] == x:   # only the speed changes here, it is not a cut
            out[-1][1] = y
        elif y > x:
            out.append([x, y])
        at += (b - a) / r
    return out


def frame_job(job, t):
    """A tiny job around one moment, and where that moment is in it. Half a second of run-up lets the animations settle."""
    job = copy.deepcopy(job)
    job.pop("card", None)
    segs = pov_style.play(job)
    t = min(max(t, 0), pov_style.out_time(segs, segs[-1][1]) - 0.05)
    first = max(t - 0.5, 0)
    cut = slice_segs(segs, first, t + 0.3)   # past the moment, or a caption would already be fading out
    if job.get("big"):
        job["big"] = stream_style.windows(job)
    guests = []
    for g in job.get("guests", []):
        start = max(g["start"], cut[0][0])
        if start < min(g["end"], cut[-1][1]):
            guests.append({**g, "start": start, "at": g["at"] + pov_style.out_time(segs, start) - pov_style.out_time(segs, g["start"])})
    media = [[max(m[0], cut[0][0]), min(m[1], cut[-1][1]), *m[2:6], 0, round(m[7] + pov_style.out_time(segs, max(m[0], cut[0][0])) - pov_style.out_time(segs, m[0]), 3)]
             for m in job.get("media", []) if m[0] < cut[-1][1] and m[1] > cut[0][0]]
    drawn = [[max(a - first, 0), b - first, *rest] for a, b, *rest in pov_style.graphics(job) if b > first and a < t + 0.3]
    bars = [[max(a - first, 0), b - first, come if a > first else 0, go] for a, b, come, go in pov_style.bar_times(job) if b - go > first]
    job.update(segs=cut, guests=guests, sfx=[], music=[], media=media, drawn=drawn, bar_shown=bars)
    return job, t - first


def run(job, path, kind, out):
    """Render with the same scripts /ytclips uses."""
    jobfile = f"{path[:-5]}.{kind}.json"
    write(jobfile, job)
    script = os.path.join(SKILL, "pov_style.py" if is_pov(job) else "stream_style.py")
    r = subprocess.run([sys.executable, script, jobfile, out], capture_output=True, text=True, errors="replace")
    if r.returncode:
        raise RuntimeError((r.stderr or "The render failed").strip()[-600:])


def exact_frame(job, path, t):
    small, at = frame_job(job, t)
    with frame_lock, tempfile.TemporaryDirectory() as tmp:
        run(small, path, "frame", os.path.join(tmp, "f.mp4"))
        return subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{at:.3f}", "-i", os.path.join(tmp, "f.mp4"), "-frames:v", "1", "-f", "image2pipe", "-c:v", "mjpeg", "-q:v", "2", "-"],
                              capture_output=True, check=True).stdout


def start_render(job, path):
    if not render_lock.acquire(blocking=False):
        raise ValueError("Another clip is still rendering")
    folder = os.path.join(os.path.dirname(os.path.dirname(path)), "fixed")
    os.makedirs(folder, exist_ok=True)
    out = os.path.join(folder, os.path.basename(path)[:-5] + ".mp4")
    render.clear()
    render.update(state="running", started=time.time(), out=out)

    def work():
        try:
            run({**job, "segs": slice_segs(job["segs"], 0, math.inf)}, path, "render", out)   # pieces that touch are one: no dip in the sound there
            render.update(state="done", took=round(time.time() - render["started"]))
        except Exception as e:
            render.update(state="failed", error=str(e))
        finally:
            render_lock.release()
    threading.Thread(target=work, daemon=True).start()


# ---- web ----------------------------------------------------------------------------------------------------------------

class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def reply(self, data, code=200, kind="application/json", **headers):
        if not isinstance(data, bytes):
            data = json.dumps(data, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        for k, v in headers.items():
            self.send_header(k.replace("_", "-"), v)
        self.end_headers()
        self.wfile.write(data)

    def file(self, path):
        """Send a file; video players ask for it in pieces."""
        size, m = os.path.getsize(path), re.fullmatch(r"bytes=(\d+)-(\d*)", self.headers.get("Range", ""))
        a = int(m[1]) if m else 0
        b = min(int(m[2]) if m and m[2] else size - 1, size - 1)
        if m and a > b:
            return self.reply(b"", 416, "text/plain", Content_Range=f"bytes */{size}")
        self.send_response(206 if m else 200)
        self.send_header("Content-Type", mimetypes.guess_type(path)[0] or "application/octet-stream")
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(b - a + 1))
        if m:
            self.send_header("Content-Range", f"bytes {a}-{b}/{size}")
        self.end_headers()
        with open(path, "rb") as f:
            f.seek(a)
            left = b - a + 1
            while left > 0 and (chunk := f.read(min(left, 1 << 18))):
                self.wfile.write(chunk)
                left -= len(chunk)

    def handle_one(self, post):
        # other websites open in the browser must not be able to use this server
        me = f"127.0.0.1:{self.server.server_address[1]}"
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0)) if post else b""
        if self.headers.get("Host") != me or self.headers.get("Origin", f"http://{me}") != f"http://{me}" \
                or (post and self.headers.get("Content-Type") != "application/json"):
            return self.reply({"error": "Refused"}, 403)
        url = urlsplit(self.path)
        q = {k: v[0] for k, v in parse_qs(url.query).items()}
        try:
            if post:
                q = json.loads(body)
            if url.path.startswith("/mcp/"):   # Claude's own calls; the token in the address changes with every request, or it is the key of this PC's terminal
                answer = live.mcp(url.path[5:], q) if post else None
                return self.reply(answer if answer else b"", 200 if answer else 202 if post else 405)
            self.route(url.path, q, post)
        except PermissionError:
            self.reply({"error": "Refused"}, 403)
        except (ValueError, KeyError, TypeError, IndexError, AssertionError, RuntimeError, subprocess.CalledProcessError) as e:
            self.reply({"error": str(e) or type(e).__name__}, 400)
        except (ConnectionError, TimeoutError):
            self.close_connection = True   # the player stopped reading: normal when seeking

    def do_GET(self):
        self.handle_one(False)

    def do_POST(self):
        self.handle_one(True)

    def route(self, at, q, post):
        if not post:
            if at == "/":
                if now := updated():
                    return self.reply(b"", 302, "text/html", Location=now)
                return self.file(os.path.join(HERE, "index.html"))
            if at == "/api/clips":
                return self.reply(clips())
            if at == "/api/setup":
                return self.reply({"styles": STYLES, "music": music(), "media": pov_style.media(), "packed": config.PACKED, "ours": template.OURS, "graphics": pov_style.GRAPHICS, "sfx": {k: {"lead": v[1], "vol": v[2]} for k, v in pov_style.SFX.items()},
                                   "fonts": {k: {"above": v["above"], "below": v["below"], "file": os.path.basename(v["file"]) if v["file"].startswith(font_info.HERE) else None}
                                             for k, v in font_info.FONTS.items()}})
            if at == "/api/render":
                return self.reply(render)
            if at == "/api/template":
                return self.reply(template.making)
            if at.startswith("/sfx/") and at[5:] in pov_style.SFX:
                return self.file(pov_style.SFX_DIR + pov_style.SFX[at[5:]][0])
            if at.startswith("/music/") and unquote(at[7:]) in music():
                return self.file(pov_style.MUSIC + unquote(at[7:]))
            if at.startswith("/library/") and unquote(at[9:]) in pov_style.media():
                return self.file(pov_style.MEDIA + unquote(at[9:]))
            if at.startswith("/font/") and at[6:] in os.listdir(font_info.HERE):
                return self.file(os.path.join(font_info.HERE, at[6:]))
        if config.PACKED and at == "/api/settings":
            if post and "open" in q:
                os.startfile({"clips": ROOT, "sounds": config.SOUNDS}[q["open"]])
            elif post:
                set_root(q["clips"])
            return self.reply({"clips": ROOT, "claude": config.claude_state()})
        if post and at == "/api/music":
            return self.reply({"file": add_music(q["name"], q["data"]), "music": music()})
        if post and at == "/api/media":
            return self.reply({"file": add_media(q["name"], q["data"]), "media": pov_style.media()})
        if post and at == "/api/style":
            return self.reply(save_style(q))
        if post and at == "/api/listen":
            return self.reply({"text": hear(q["data"])})
        if post and at == "/api/stop":
            live.stop(q.get("clip"))
            return self.reply({})
        if at == "/api/moments":
            if post and "scan" in q:
                moments.make(q["scan"], q["n"], q["look"], q.get("creator"))
            elif post:
                moments.find(q["link"], q["campaign"], q.get("creator"), q.get("part", ""))
            return self.reply(moments.get(q["scan"]) if not post and "scan" in q else
                              {"now": moments.doing, "scans": moments.scans(), "campaigns": [c for c in sorted(os.listdir(ROOT)) if os.path.isdir(os.path.join(ROOT, c, "work"))]})
        if at == "/api/rules":
            if post and "save" in q:
                return self.reply({"campaign": brief.save(q["campaign"], q["save"])})
            if post:
                brief.start(q["campaign"], q["brief"])
                return self.reply(moments.doing)
            folder = moments.folder_of(q["campaign"]) if q.get("campaign") else moments.campaign_of(q.get("link"))
            rules = brief.saved(folder) if folder else ""
            return self.reply({"campaign": folder, "rules": rules, "parts": moments.parts_for(q.get("link"), rules)})
        if post and at == "/api/template":
            template.start(q["name"], q["link"], STYLES)
            return self.reply(template.making)
        if at == "/api/chats":
            return self.reply(live.chats())
        if at == "/api/live" and re.fullmatch(r"chat:[\w-]{8,60}", str(q.get("clip"))):   # a chat without a clip yet
            if post:
                live.start(q["clip"], None, q.get("text"), self.server.server_address[1])
            return self.reply(live.status(q["clip"], int(q.get("since", 0))))
        path = find(q.get("clip"))
        if not path:
            return self.reply({"error": "Not found"}, 404)
        if not post and at == "/api/open":
            job = opened(path, "fresh" in q)
            return self.reply(view(job, path))
        if not post and at == "/api/wave":
            a, b = float(q["from"]), float(q["to"])
            if not 0 <= a < b <= a + 7200:
                raise ValueError("That part is too long to draw")
            return self.reply(wave(os.path.join(os.path.dirname(path), read(path)["src"]), a, b))
        if not post and at == "/api/strip":
            a, b, n = float(q["from"]), float(q["to"]), int(q["n"])
            if not (0 <= a < b <= a + 7200 and 1 <= n <= 400):
                raise ValueError("That part is too long to draw")
            return self.reply(strip(os.path.join(os.path.dirname(path), read(path)["src"]), a, b, n), kind="image/jpeg")
        if not post and at == "/api/still" and is_own(q["file"], read(path)):
            video = os.path.join(os.path.dirname(path), q["file"])
            return self.reply(still(video, max(float(q["t"]), 0), os.path.getmtime(video)), kind="image/jpeg")
        if not post and at == "/media":
            video = os.path.join(os.path.dirname(path), q.get("file", ""))
            return self.file(video) if is_own(q.get("file", ""), read(path)) and os.path.isfile(video) else self.reply({"error": "Not found"}, 404)
        if at == "/api/live":
            if post:
                live.start(q["clip"], path, q.get("text"), self.server.server_address[1], q.get("redo") is True)
            return self.reply(live.status(q["clip"], int(q.get("since", 0))))
        if post and at in ("/api/save", "/api/render") and q["clip"] in live.runs:
            raise ValueError("Claude is editing this clip. Press Stop first.")
        if post and at in ("/api/save", "/api/frame", "/api/render"):
            job = fit_pov(q["job"])
            check(job, read(path))
            if at == "/api/frame":
                return self.reply(exact_frame(job, path, float(q["t"])), kind="image/jpeg")
            seen = view(job, path)
            with live.lock:   # a terminal can edit too: never save over an edit the page has not heard of
                if "since" in q and any(e["kind"] == "edit" for e in live.logs.get(q["clip"], [])[int(q["since"]):]):
                    raise ValueError("Claude changed this clip at the same moment, so your change was not saved. Do it again.")
                write(path[:-5] + ".fix.json", job)
            if at == "/api/render":
                start_render(job, path)
                return self.reply(render)
            return self.reply(seen)
        if post and at == "/api/folder" and render.get("out") and os.path.isfile(render["out"]):
            subprocess.Popen(["explorer", "/select,", os.path.normpath(render["out"])])
            return self.reply({})
        self.reply({"error": "Not found"}, 404)


class Server(ThreadingHTTPServer):
    allow_reuse_address = False   # on Windows, True would let a second copy take the same port
    daemon_threads = True

    def handle_error(self, request, address):
        if not isinstance(sys.exc_info()[1], ConnectionError):   # a player or Claude hanging up is normal
            super().handle_error(request, address)


def set_root(folder):
    """Another folder for the clips. The clips in the old one stay there."""
    global ROOT
    folder = os.path.normpath((folder or "").strip().strip('"'))
    if not os.path.isabs(folder) or live.runs or render["state"] == "running" or moments.doing["state"] == "running":
        raise ValueError("Wait until Clip Fixer is done, then try again." if os.path.isabs(folder) else "Give the full path of a folder, like D:\\My clips")
    try:
        os.makedirs(folder, exist_ok=True)
        with tempfile.TemporaryFile(dir=folder):
            pass
    except OSError as e:
        raise ValueError(f"This folder cannot be used: {e.strerror}")
    config.save(clips=folder)
    ROOT = folder


def code():
    """When each file of the program was last changed."""
    return {f: os.path.getmtime(f) for d in (HERE, SKILL) for f in glob.glob(os.path.join(glob.escape(d), "*.py"))}


CODE, newer, newer_lock = code(), None, threading.Lock()   # newer: the address of the version that took over


def updated():
    """The page is read from the disk each time but this program is not. If it was updated since it started (a window that is closed and opened again
    quickly keeps it running), start the new version and give its address. This one stays for windows that are still open; it stops with Clip Fixer.exe."""
    global newer
    with newer_lock:
        busy = live.runs or render["state"] == "running" or moments.doing["state"] == "running"
        if newer or busy or "--parent" not in sys.argv or code() == CODE:
            return newer
        port = os.path.join(config.DATA, "port")

        def read():
            try:
                with open(port) as f:
                    return f.read()
            except FileNotFoundError:
                return ""
            except PermissionError:   # the new one is replacing it this very moment
                return was
        was = ""
        was = read()
        app = subprocess.Popen([sys.executable, *sys.argv], stdin=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW)
        for _ in range(300):
            if (now := read()) != was:
                newer = f"http://127.0.0.1:{now}/"
                break
            if app.poll() is not None:   # it cannot start: go on with this one
                break
            time.sleep(0.1)
        return newer


def make(port):
    return Server(("127.0.0.1", port), Handler)


if __name__ == "__main__" and "--parent" in sys.argv:   # started by Clip Fixer.exe, which opens the window
    config.follow(int(sys.argv[sys.argv.index("--parent") + 1]))
    key = os.path.join(config.DATA, "key")   # for connect.py
    if not os.path.isfile(key):
        with open(key, "w") as f:
            f.write(secrets.token_urlsafe(32))
    with open(key) as f:
        live.key = f.read()
    srv = make(0)
    with open(os.path.join(config.DATA, "port.tmp"), "w") as f:
        f.write(str(srv.server_address[1]))
    for left in range(50, -1, -1):
        try:
            os.replace(os.path.join(config.DATA, "port.tmp"), os.path.join(config.DATA, "port"))
            break
        except PermissionError:   # Windows: somebody is reading it this very moment
            if not left:
                raise
            time.sleep(0.02)
    threading.Thread(target=config.update_downloader, daemon=True).start()
    srv.serve_forever()
elif __name__ == "__main__":
    url = "http://127.0.0.1:8765"
    try:
        srv = make(8765)
    except OSError:   # already running: just show it
        webbrowser.open(url)
        sys.exit()
    if "--quiet" not in sys.argv:
        webbrowser.open(url)
    print("Clip Fixer is running at", url, "- close this window to stop it.")
    srv.serve_forever()
