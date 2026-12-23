"""Transcript helpers for the clip skill.

  python clip_tools.py text <transcript>                       -> timestamped lines for picking moments
  python clip_tools.py ass  <transcript> <segments> <out.ass> ["Hook|text" [crop|zoom|bars [hook_secs [title]]]]
      <segments> = source ranges played back to back, e.g. "201.2-263.5#0.6" (one continuous scene is best)
      [hook_secs|- [title|- [censor|- [film|pop]]]]   pop = streamer word-by-word captions
  python clip_tools.py hype <video> [chat.json] [top]           -> loudest / chattiest moments of a long VOD
  python clip_tools.py join <out.json> <win.json>@<offset> ...  -> merge per-window whisper JSONs onto the VOD timeline
  python clip_tools.py selftest

<transcript> is either faster-whisper JSON (audio.json, needs --word_timestamps True)
or YouTube auto-subs (source.en.json3). Times are seconds or mm:ss / hh:mm:ss.
"""
import json
import math
import os
import re
import statistics
import subprocess
import sys


def to_sec(t):
    parts = [float(p) for p in str(t).split(":")]
    s = 0.0
    for p in parts:
        s = s * 60 + p
    return s


def load_words(path):
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    words = []
    if "events" in data:  # YouTube json3
        for ev in data["events"]:
            base = ev.get("tStartMs", 0) / 1000
            ev_end = base + ev.get("dDurationMs", 0) / 1000
            segs = [s for s in ev.get("segs", []) if s.get("utf8", "").strip()]
            for i, s in enumerate(segs):
                start = base + s.get("tOffsetMs", 0) / 1000
                end = base + segs[i + 1].get("tOffsetMs", 0) / 1000 if i + 1 < len(segs) else ev_end
                words.append((start, max(end, start + 0.05), s["utf8"].strip()))
    else:  # whisper JSON
        for seg in data.get("segments", []):
            if seg.get("words"):
                for w in seg["words"]:
                    words.append((w["start"], w["end"], w["word"].strip()))
            else:  # no word timestamps: treat the segment as one "word"
                words.append((seg["start"], seg["end"], seg["text"].strip()))
    words.sort(key=lambda w: w[0])
    # YouTube auto-subs carry ">>" speaker-change marks and [music]/[laughter] tags. Drop the tags; turn ">>"
    # into an invisible SPEAKER prefix on the next word so captions break there and never merge across it.
    out, new_speaker = [], False
    for a, b, t in words:
        new_speaker = new_speaker or ">>" in t
        t = NOISE.sub("", t).strip()
        if t:
            out.append((a, b, SPEAKER + t if new_speaker else t))
            new_speaker = False
    words = out
    fixes = os.path.join(os.path.dirname(os.path.abspath(path)), "caption_fixes.txt")
    return apply_fixes(words, fixes) if os.path.exists(fixes) else words


def apply_fixes(words, path):
    """caption_fixes.txt lines 'wrong words=right words' (same word count, case-insensitive),
    e.g. 'Max=Mack' or 'us too=us two', for names and phrases auto-subs mishear. Punctuation is kept."""
    rules = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            if "=" in line and not line.startswith("#"):
                a, b = (x.split() for x in line.strip().split("=", 1))
                if len(a) == len(b):
                    rules.append(([_norm(x) for x in a], b))
    words = list(words)
    for i in range(len(words)):
        for src, dst in rules:
            seq = words[i:i + len(src)]
            if [_norm(w[2]) for w in seq] == src:
                for k, (s, e, t) in enumerate(seq):
                    mark = SPEAKER if t.startswith(SPEAKER) else ""
                    # keep the original trailing punctuation unless the fix supplies its own ("AI..." / "robot.")
                    tail = "" if re.search(r"[^\w']$", dst[k]) else re.sub(r"^[\w']+", "", t.lstrip(SPEAKER))
                    words[i + k] = (s, e, mark + dst[k] + tail)
    return words


NOISE = re.compile(r">>|\[[^\]]*\]")
SPEAKER = "⁣"  # invisible separator: marks a word that starts a new speaker's turn


def fmt_mmss(s):
    s = int(s)
    return f"{s // 3600:02d}:{s % 3600 // 60:02d}:{s % 60:02d}"


def text_lines(words, every=8.0):
    lines, cur, cur_start = [], [], None
    for st, _, w in words:
        if cur_start is None:
            cur_start = st
        cur.append(w)
        if st - cur_start >= every or w.endswith((".", "?", "!")) and st - cur_start >= 3:
            lines.append(f"[{fmt_mmss(cur_start)}] {' '.join(cur)}")
            cur, cur_start = [], None
    if cur:
        lines.append(f"[{fmt_mmss(cur_start)}] {' '.join(cur)}")
    return lines


def _norm(t):
    return re.sub(r"[^\w']", "", t.lower())


# Capitalised words that open a sentence in speech. A capital on anything else (Earth, Atlas, Janna) is a name,
# not a sentence start, so it must not split a caption line.
STARTERS = set("""why what who where when how can could is are was were do does did don't the it it's this that
these those we you he she they so but and no yes well oh okay then because look not just please there here if
let's now hey wait my your our his her their one every soon guys stop come listen""".split())


def starts_sentence(t):
    # a ">>" speaker change, or a capitalised sentence-opening word (auto-subs capitalise sentence starts).
    # SHOUTED words come through all-caps, so caps alone isn't a sentence start there.
    if t.startswith(SPEAKER):
        return True
    return t[:1].isupper() and not t.isupper() and _norm(t) in STARTERS


def destutter(words):
    """Drop stammers: 'it's it's' -> 'it's', 'I I'm' -> 'I'm', 'she she' -> 'she'.
    The kept word inherits the dropped one's speaker mark and capital ('What what the' -> 'What the')."""
    out, words = [], list(words)
    for i, w in enumerate(words):
        nxt = _norm(words[i + 1][2]) if i + 1 < len(words) else ""
        cur = _norm(w[2])
        gap = words[i + 1][0] - w[0] if i + 1 < len(words) else 99
        if cur and ((gap < 0.7 and cur == nxt) or (gap < 1.5 and nxt.startswith(cur + "'"))):
            # "Jada... Jada..." calls (slow) aren't stammers; "I ... I've" is
            s, e, t = words[i + 1]
            mark = SPEAKER if w[2].startswith(SPEAKER) and not t.startswith(SPEAKER) else ""
            t = t.lstrip(SPEAKER)
            if w[2].lstrip(SPEAKER)[:1].isupper() and t:
                t = t[0].upper() + t[1:]
            words[i + 1] = (s, e, (SPEAKER if words[i + 1][2].startswith(SPEAKER) else mark) + t)
            continue
        if cur in ("i", "um", "uh") and gap > 1.0 and not w[2].endswith(("?", "!")):  # dangling filler before a pause ("should I?" is not)
            continue
        out.append(w)
    return out


# Violent words starred out in subtitles when censoring is on (user request: keep Shorts clear of kill/violence text)
CENSOR = {"kill": "k*ll", "kills": "k*lls", "killed": "k*lled", "killing": "k*lling", "killer": "k*ller",
          "shoot": "sh**t", "shooting": "sh**ting", "shot": "sh*t", "gun": "g*n", "guns": "g*ns", "dead": "d*ad",
          "die": "d*e", "died": "d*ed", "death": "d*ath", "murder": "m*rder", "bullet": "b*llet",
          "bullets": "b*llets", "trigger": "tr*gger", "blood": "bl**d", "bloody": "bl**dy", "weapon": "w*apon"}
CENSOR["shot"] = "s*ot"  # "sh*t" would read as a swear word


def censor(text):
    def fix(m):
        w = m.group(0)
        rep = CENSOR.get(w.lower())
        if not rep:
            return w
        return rep.upper() if w.isupper() and len(w) > 1 else (rep[0].upper() + rep[1:] if w[0].isupper() else rep)
    return re.sub(r"[A-Za-z]+", fix, text)


KEEP_CAPS = {"i": "I", "i'm": "I'm", "i'll": "I'll", "i've": "I've", "i'd": "I'd", "ai": "AI", "ok": "OK"}


def sentence_case(text):
    """Film-subtitle look: SHOUTED auto-sub chunks -> sentence case (keeps I / AI / OK); mixed case untouched."""
    letters = [c for c in text if c.isalpha()]
    if not letters or len(letters) < 2:
        return text
    if not all(c.isupper() for c in letters):  # mixed line: only lone SHOUTED words ("No, STOP.") come down
        def fix(m):
            w = m.group(0)
            letters_ = [c for c in w if c.isalpha()]
            if len(letters_) < 2 or not all(c.isupper() for c in letters_) or w.lower() in KEEP_CAPS:
                return w  # "I'm", "AI", "OK", normal words stay
            return w.lower()
        return re.sub(r"[A-Za-z']+", fix, text)  # whole words only, so "I'm" is never split into "I'" + "m"
    out, cap_next = [], True
    for tok in text.lower().split(" "):
        core = re.sub(r"[^\w']", "", tok)
        if core in KEEP_CAPS:
            tok = tok.replace(core, KEEP_CAPS[core], 1)
        elif cap_next and tok:
            tok = tok[0].upper() + tok[1:]
        out.append(tok)
        cap_next = tok.endswith((".", "?", "!"))
    return " ".join(out)


def chunks(words, start, end, max_words=12, max_dur=3.5, linger=1.2, max_chars=50, min_show=1.0, prev_text=""):
    """Caption chunks as (clip_start, clip_end, text), times relative to the clip, styled like real film
    subtitles (pro movie-clip Shorts, measured): one spoken line per caption, sentence case, >= 1 s on screen.
    A line closes at a sentence end, a speaker change, a pause > 0.6 s, max_chars, or max_dur; at a comma only
    once it has 4+ words. It stays up until the next line, but at most `linger` s past its last word."""
    inside = destutter([w for w in words if w[0] >= start - 0.05 and w[0] < end])
    groups, cur = [], []
    for w in inside:
        pause = cur and w[0] - cur[-1][0] > 1.0
        long_ = cur and len(" ".join(x[2] for x in cur + [w])) > max_chars
        if cur and (len(cur) >= max_words or w[0] - cur[0][0] > max_dur or pause or long_
                    or starts_sentence(w[2]) or cur[-1][2].endswith((".", "?", "!"))
                    or (cur[-1][2].endswith(",") and len(cur) >= 4)):
            groups.append(cur)
            cur = []
        cur.append(w)
    if cur:
        groups.append(cur)
    out = []
    for i, g in enumerate(groups):
        a = max(g[0][0] - start, 0)
        nxt = (groups[i + 1][0][0] if i + 1 < len(groups) else end) - start
        b = min(nxt, g[-1][1] - start, g[-1][0] - start + linger, end - start)
        b = max(b, min(a + min_show, nxt))  # readable: at least min_show s where the next line allows
        if nxt - b < 0.25:  # tiny gap would flicker: run on to the next line
            b = nxt
        text = " ".join(w[2] for w in g).replace(SPEAKER, "")
        # a line shorter than 0.8 s joins the previous one if they run back to back, the result stays short,
        # and this line doesn't open a new sentence (likely a new speaker)
        if (out and a - out[-1][1] < 0.05 and not starts_sentence(g[0][2])
                and (b - a < 0.8 or out[-1][1] - out[-1][0] < 0.8)
                and len(out[-1][2].split()) + len(g) <= 9 and len(out[-1][2]) + 1 + len(text) <= max_chars + 10):
            pa, _, pt = out.pop()
            a, text = pa, f"{pt} {text}"
        out.append((a, b, text))
    final, prev = [], prev_text  # prev_text: last caption before a trim, so mid-sentence lines stay lowercase
    for a, b, t in out:
        t = sentence_case(t)
        if (not prev or (prev.endswith((".", "?", "!")) and not prev.endswith("..."))) and t[:1].islower():
            t = t[0].upper() + t[1:]  # a line that opens a sentence starts with a capital
        final.append((a, b, t))
        prev = t
    return final


def ass_time(s):
    cs = int(round(max(s, 0) * 100))
    return f"{cs // 360000}:{cs % 360000 // 6000:02d}:{cs % 6000 // 100:02d}.{cs % 100:02d}"


def ass_text(t):
    # no override-tag injection; "|" in a hook is a forced line break
    return t.replace("\\", "").replace("{", "(").replace("}", ")").replace("|", "\\N")


# Margins on the 1080x1920 canvas (from measured pro movie-clip Shorts):
#   crop = full-frame 9:16 (hook in a box at the top for 3 s), zoom = 1:1 film at y 420-1500 in black bars,
#   bars = 16:9 film in black bars. In zoom/bars the hook + title live in the top bar, never on the picture.
#   stack = streamer: facecam 1080x672 on top, gameplay below; captions sit on the seam (y ~720), hook over the cam 3 s.
#   "pop" = MarginV for word-by-word streamer captions (higher than film subtitles, clear of the Shorts UI).
LAYOUT = {"crop": {"hook": 250, "cap": 470, "title": 460, "pop": 640},
          "zoom": {"hook": 1560, "cap": 500, "title": 1515, "pop": 560},
          "bars": {"hook": 1325, "cap": 500, "title": 1270, "pop": 560},
          "stack": {"hook": 90, "cap": 1190, "title": 60, "pop": 1190}}
HILITE = "&H00E6FF&"  # spoken-word highlight in pop captions (ASS colours are BGR: this is the hook's yellow)


def _pop_word(t):
    t = t.replace(SPEAKER, "").strip()
    return re.sub(r"[.,;:]+$", "", t).upper()  # pop captions drop , . but keep ? ! and apostrophes


def pop_chunks(words, start, end, max_words=3, max_chars=16, censor_words=False):
    """Streamer word-by-word captions: groups of <= 3 words, ALL CAPS, the spoken word highlighted.
    Returns (clip_start, clip_end, ass_text) events; the first event of a group pops in (80% -> 100%)."""
    inside = destutter([w for w in words if w[0] >= start - 0.05 and w[0] < end])
    groups, cur = [], []
    for w in inside:
        if cur and (len(cur) >= max_words or w[0] - cur[-1][1] > 0.5 or starts_sentence(w[2])
                    or cur[-1][2].endswith((".", "?", "!"))
                    or len(" ".join(_pop_word(x[2]) for x in cur + [w])) > max_chars):
            groups.append(cur)
            cur = []
        cur.append(w)
    if cur:
        groups.append(cur)
    out = []
    for gi, g in enumerate(groups):
        nxt = groups[gi + 1][0][0] if gi + 1 < len(groups) else end
        g_end = min(nxt, max(g[-1][1] + 0.4, g[-1][0] + 0.3), end)
        shown = [_pop_word(censor(w[2]) if censor_words else w[2]) for w in g]
        for k, w in enumerate(g):
            a = g[0][0] if k == 0 else w[0]
            b = g[k + 1][0] if k + 1 < len(g) else g_end
            if b - a < 0.02:
                continue
            body = " ".join("{\\c" + HILITE + "}" + ass_text(t) + "{\\r}" if i == k else ass_text(t)
                            for i, t in enumerate(shown))
            pop = "{\\fscx80\\fscy80\\t(0,90,\\fscx100\\fscy100)}" if k == 0 else ""
            out.append((max(a - start, 0), max(b - start, 0), pop + body))
    return out


def parse_segments(spec):
    """'*58-59.5,19.5-66' -> [(58.0, 59.5, False), (19.5, 66.0, True)]: source ranges played back to back.
    A leading * marks a visual-only flash (no captions); "V@A" = picture from V over sound + captions of A;
    a "#0.62" suffix is the crop focus (subject's x as a fraction of the frame) and is ignored here."""
    out = []
    for part in spec.split(","):
        caps = not part.startswith("*")
        part = part.lstrip("*").split("#")[0].split("@")[-1]
        s, e = (to_sec(x) for x in part.split("-"))
        out.append((s, e, caps))
    return out


def make_ass(words, segments, hook="", layout="crop", hook_secs=None, title="", censor_words=False, cap_style="film"):
    L = LAYOUT[layout]
    boxed = layout in ("crop", "stack")  # hook over the picture (top, 3 s); in a bar layout it stays the whole clip
    if hook_secs is None and boxed:
        hook_secs = 3.0  # pros: text over the film is brief; bars keep it the whole clip
    head = f"""[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Cap,Segoe UI Semibold,{58 if boxed else 56},&H00FFFFFF,&H00FFFFFF,&H00000000,&H64000000,0,0,0,0,100,100,0,0,1,3.5,1.5,2,140,140,{L['cap']},1
Style: Hook,Segoe UI Black,88,&H0000E6FF,&H00FFFFFF,&H00000000,&H00000000,-1,0,0,0,100,100,0,0,1,6,0,{8 if boxed else 2},80,80,{L['hook']},1
Style: Title,Segoe UI Semibold,36,&H00E6E6E6,&H00FFFFFF,&H00000000,&H64000000,0,0,0,0,100,100,1,0,1,2,1,{8 if boxed else 2},110,110,{L['title']},1
Style: Pop,Segoe UI Black,80,&H00FFFFFF,&H00FFFFFF,&H00000000,&H96000000,-1,0,0,0,100,100,0,0,1,7,3,2,90,90,{L['pop']},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    # back-to-back pieces (per-shot reframing of one continuous range) caption as ONE range, so a sentence
    # is never chopped at the film's own shot changes
    runs = []
    for s, e, caps in segments:
        if runs and caps == runs[-1][2] and abs(s - runs[-1][1]) < 0.05:
            runs[-1][1] = e
        else:
            runs.append([s, e, caps])
    lines, off, last = [], 0.0, ""
    for s, e, caps in runs:
        if cap_style == "pop":
            for a, b, t in (pop_chunks(words, s, e, censor_words=censor_words) if caps else []):
                lines.append(f"Dialogue: 0,{ass_time(a + off)},{ass_time(b + off)},Pop,,0,0,0,,{t}")
            off += e - s
            continue
        for a, b, t in (chunks(words, s, e, prev_text=last) if caps else []):
            last = t
            if censor_words:
                t = censor(t)
            lines.append(f"Dialogue: 0,{ass_time(a + off)},{ass_time(b + off)},Cap,,0,0,0,,{ass_text(t)}")
        off += e - s
    hook_end = ass_time(min(hook_secs or off, off))
    if title:  # small movie-name line: with the hook in crop, whole clip in a bar layout
        lines.insert(0, f"Dialogue: 1,{ass_time(0)},{hook_end if boxed else ass_time(off)},Title,,0,0,0,,{ass_text(title)}")
    if hook:  # hook_secs: take it down early when it would cover a key face
        lines.insert(0, f"Dialogue: 1,{ass_time(0)},{hook_end},Hook,,0,0,0,,{ass_text(hook)}")
    return head + "\n".join(lines) + "\n"


# ---------- streamer mode: find the hype moments of a long VOD without transcribing all of it ----------

def loudness(path):
    """Per-second RMS level in dB (index = second) of a video/audio file, via ffmpeg astats. Fast: audio only."""
    af = ("aresample=8000,aformat=channel_layouts=mono,asetnsamples=8000,"
          "astats=metadata=1:reset=1,ametadata=print:key=lavfi.astats.Overall.RMS_level:file=-")
    p = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-vn", "-af", af, "-f", "null", "-"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    levels = []
    for line in p.stdout.splitlines():
        if line.startswith("lavfi.astats.Overall.RMS_level="):
            v = line.split("=", 1)[1].strip()
            try:
                levels.append(max(float(v), -90.0))
            except ValueError:  # -inf / nan = silence
                levels.append(-90.0)
    if not levels:
        raise SystemExit("no audio levels read: " + p.stderr[-400:])
    return levels


HYPE_TOKENS = {"lol", "lmao", "lmfao", "kekw", "lul", "omegalul", "w", "ww", "www", "clip", "clipit", "pog",
               "poggers", "holy", "bro", "nooo", "noway", "insane", "wtf", "omg", "😂", "🤣", "💀", "😭", "🔥"}


def load_chat(path):
    """Chat as [(second, weight)]. Reads yt-dlp YouTube live_chat.json (JSON lines), TwitchDownloaderCLI JSON
    (comments[].content_offset_seconds) or a plain text file with one time per line. A message with a hype
    token (LOL, KEKW, W, CLIP, 💀...) weighs 2. Message text is only counted, never printed."""
    out = []

    def add(t, text):
        toks = set(re.findall(r"\w+|[^\w\s]", (text or "").lower()))
        out.append((float(t), 2.0 if toks & HYPE_TOKENS else 1.0))

    with open(path, encoding="utf-8-sig", errors="replace") as f:  # -sig: PowerShell writes a BOM
        raw = f.read()
    try:
        data = json.loads(raw)
    except ValueError:
        data = None
    if isinstance(data, dict) and "comments" in data:  # TwitchDownloader
        for c in data["comments"]:
            msg = c.get("message", {})
            add(c.get("content_offset_seconds", 0), msg.get("body", "") if isinstance(msg, dict) else str(msg))
        return sorted(out)
    for line in raw.splitlines():
        line = line.strip()
        if not line:
            continue
        if line.startswith("{"):  # YouTube live_chat: one replay action per line
            try:
                ev = json.loads(line).get("replayChatItemAction", {})
            except ValueError:
                continue
            t = int(ev.get("videoOffsetTimeMsec", 0)) / 1000
            for act in ev.get("actions", []):
                item = act.get("addChatItemAction", {}).get("item", {})
                r = item.get("liveChatTextMessageRenderer") or item.get("liveChatPaidMessageRenderer")
                if r:
                    runs = r.get("message", {}).get("runs", [])
                    add(t, " ".join(x.get("text", "") or x.get("emoji", {}).get("shortcuts", [""])[0] for x in runs))
        else:
            try:
                add(to_sec(line.split()[0]), "")
            except ValueError:
                pass
    return sorted(out)


def _rolling_median(xs, half):
    return [statistics.median(xs[max(0, i - half):i + half + 1]) for i in range(len(xs))]


def hype(levels, chat=None, top=12, gap=90):
    """Rank moments. Loud = 3 s peak level above the rolling 2-min median (6 dB = 1 point). Chat = message weight
    in the 20 s after the moment (chat lags the stream) vs. its 5-min median, as log2 of the ratio.
    Returns [(sec, score, loud_db, chat_x)] best first, at least `gap` s apart."""
    n = len(levels)
    if n < 10:
        return []
    # medians over a sampled grid (every 5 s) keeps a 6 h VOD fast
    grid = list(range(0, n, 5))
    med_g = _rolling_median([levels[i] for i in grid], 12)
    base = [med_g[min(i // 5, len(med_g) - 1)] for i in range(n)]
    peak = [max(levels[max(0, i - 1):i + 2]) for i in range(n)]
    loud = [peak[i] - base[i] for i in range(n)]
    chat_x = [1.0] * n
    if chat:
        rate = [0.0] * (n + 1)
        for t, w in chat:
            if 0 <= t < n:
                rate[int(t)] += w
        after = [sum(rate[i:i + 20]) for i in range(n)]
        med = _rolling_median([after[i] for i in grid], 30)
        chat_x = [(after[i] + 1) / (med[min(i // 5, len(med) - 1)] + 1) for i in range(n)]
    score = [max(loud[i], 0) / 6 + (max(math.log2(chat_x[i]), 0) if chat else 0) for i in range(n)]
    picks = []
    for i in sorted(range(n), key=lambda i: -score[i]):
        if score[i] <= 0.3 or len(picks) >= top:
            break
        if all(abs(i - p[0]) >= gap for p in picks):
            picks.append((i, round(score[i], 2), round(loud[i], 1), round(chat_x[i], 1)))
    return picks


def hype_report(picks, has_chat):
    rows = ["#   moment    score  loud    chat   window to read (setup 30 s before, payoff 20 s after)"]
    for k, (s, sc, ld, cx) in enumerate(picks, 1):
        rows.append(f"{k:<3} {fmt_mmss(s)}  {sc:<5}  +{ld:<4}dB {(str(cx) + 'x') if has_chat else '-':<6} "
                    f"{fmt_mmss(max(s - 30, 0))} - {fmt_mmss(s + 20)}")
    return "\n".join(rows)


def join_transcripts(parts):
    """parts = [(whisper_json_path, offset_seconds)] -> one whisper JSON on the source timeline."""
    segs = []
    for path, off in parts:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        for seg in data.get("segments", []):
            seg = dict(seg, start=seg["start"] + off, end=seg["end"] + off)
            if seg.get("words"):
                seg["words"] = [dict(w, start=w["start"] + off, end=w["end"] + off) for w in seg["words"]]
            segs.append(seg)
    segs.sort(key=lambda s: s["start"])
    return {"segments": segs}


def selftest():
    import os
    assert [w[2] for w in destutter([(0, .2, "should"), (.2, 3, "I?")])] == ["should", "I?"]  # clip-final question kept
    import tempfile
    wj = {"segments": [{"start": 0, "end": 3, "text": "x", "words": [
        {"start": 10.0, "end": 10.4, "word": " hello"}, {"start": 10.4, "end": 10.8, "word": " there"},
        {"start": 10.8, "end": 11.2, "word": " my"}, {"start": 11.2, "end": 11.6, "word": " friend."},
        {"start": 20.0, "end": 20.5, "word": " outside"}]}]}
    yj = {"events": [{"tStartMs": 10000, "dDurationMs": 2000, "segs": [
        {"utf8": "hello"}, {"utf8": " there", "tOffsetMs": 400}, {"utf8": " >>", "tOffsetMs": 600},
        {"utf8": " [music]", "tOffsetMs": 700}]}, {"tStartMs": 11000, "segs": [{"utf8": "\n"}]}]}
    d = tempfile.mkdtemp()
    for name, obj in (("w.json", wj), ("y.json3", yj)):
        p = os.path.join(d, name)
        with open(p, "w", encoding="utf-8") as f:
            json.dump(obj, f)
        words = load_words(p)
        assert words[0] == (10.0, 10.4, "hello"), words
        assert all(w[2] not in (">>", "[music]") for w in words), words
    words = load_words(os.path.join(d, "w.json"))
    ch = chunks(words, to_sec("0:10"), 15)
    # one spoken line per caption; it must not hang to clip end
    assert len(ch) == 1 and ch[0][2] == "Hello there my friend." and abs(ch[0][1] - 1.6) < 1e-9, ch
    st = destutter([(0, .3, "It's"), (.3, .6, "it's"), (.6, 1, "her."), (2, 2.2, "I"), (2.2, 2.5, "I'm"), (2.5, 3, "fine")])
    assert [w[2] for w in st] == ["It's", "her.", "I'm", "fine"], st  # kept word inherits the capital
    ass = make_ass(words, [(20, 21, True), (10, 15, True)], hook="One {\\b0}hook", title="Film")
    assert "Dialogue: 1,0:00:00.00,0:00:03.00,Hook,,0,0,0,,One (b0)hook" in ass, ass  # crop: hook 3 s by default
    assert "Dialogue: 1,0:00:00.00,0:00:03.00,Title,,0,0,0,,Film" in ass, ass
    assert "Dialogue: 0,0:00:00.00,0:00:01.00,Cap,,0,0,0,,Outside" in ass, ass  # >= 1 s on screen
    # offset by 1 s; "Outside" had no full stop, so the line after the trim continues the sentence (lowercase)
    assert "Dialogue: 0,0:00:01.00,0:00:02.60,Cap,,0,0,0,,hello there my friend." in ass, ass
    assert "0:00:00.00,0:00:06.00,Hook" in make_ass(words, [(20, 21, True), (10, 15, True)], hook="H", layout="zoom")
    ass = make_ass(words, parse_segments("*20-21,10-15"), hook="H", hook_secs=2)
    assert "Outside" not in ass and "0:00:00.00,0:00:02.00,Hook" in ass, ass
    assert [c[2] for c in chunks([(0, .2, "on"), (.2, .6, "Earth.")], 0, 1)] == ["On Earth."]  # names don't split
    assert [c[2] for c in chunks([(0, .3, "AI..."), (1.5, 2, "robot.")], 0, 3)] == ["AI...", "robot."]
    assert [w[2] for w in destutter([(0, .2, SPEAKER + "What"), (.2, .4, "what"), (.4, .6, "the")])] == [SPEAKER + "What", "the"]
    assert parse_segments("*58-59.5,1:00-1:06") == [(58, 59.5, False), (60, 66, True)]
    assert parse_segments("10-11.5@20-21.5") == [(20, 21.5, True)]  # cutaway: captions follow the audio range
    assert parse_segments("10-20#0.62") == [(10, 20, True)]  # crop focus suffix
    split = make_ass(words, parse_segments("10-10.6#0.4,10.6-15#0.6"))  # one sentence across a reframe join
    assert "Cap,,0,0,0,,Hello there my friend." in split, split
    assert sentence_case("I'M COOL. NOW LISTEN.") == "I'm cool. Now listen." and sentence_case("AI ROBOT") == "AI robot"
    assert sentence_case("Mixed Case stays") == "Mixed Case stays"
    assert sentence_case("No, STOP. The AI said OK.") == "No, stop. The AI said OK."  # lone shout comes down
    assert censor("So shoot her. Kill it, KILL THE ROBOT. One shot, the gun.") == \
        "So sh**t her. K*ll it, K*LL THE ROBOT. One s*ot, the g*n."
    assert "Cap,,0,0,0,,Sh**t" in make_ass([(0, .5, "shoot")], [(0, 1, True)], censor_words=True)
    assert "Cap,,0,0,0,,Shoot" in make_ass([(0, .5, "shoot")], [(0, 1, True)])  # off by default
    assert sentence_case("I just did what you said I'm I'd I'll") == "I just did what you said I'm I'd I'll"
    assert chunks([(0, .3, "Hi.")], 0, 5) == [(0, 1.0, "Hi.")]  # min 1 s on screen
    assert [w[2] for w in destutter([(0, 1, "Jada"), (2, 3, "Jada"), (3, 3.2, "she"), (3.3, 4, "she")])] == ["Jada", "Jada", "she"]
    assert [w[2] for w in destutter([(0, .2, "I"), (1.2, 1.5, "I've"), (1.6, 2, "got"), (2.1, 2.2, "I"), (5, 6, "Do")])] == ["I've", "got", "Do"]
    ch = chunks([(0, .3, "I'm"), (.3, .6, "64"), (.6, 1.0, "years"), (1.0, 1.2, "old.")], 0, 1.2)
    assert [c[2] for c in ch] == ["I'm 64 years old."], ch
    ch = chunks([(0, .5, "purple"), (2, 2.1, "Can"), (2.1, 2.2, "Why"), (2.2, 2.3, "is"), (2.3, 2.4, "I")], 0, 3)
    assert [c[2] for c in ch] == ["Purple", "Can", "Why is"], ch  # speakers never merged; dangling "I" dropped
    ch = chunks([(0, .1, "IF"), (.1, .2, "YOU"), (.2, .4, "WANT"), (.4, .6, "TO"), (.6, 1, "LEAVE,")], 0, 1)
    assert [c[2] for c in ch] == ["If you want to leave,"], ch  # shouting -> one sentence-case line
    ch = chunks([(0, .2, "EVERYBODY"), (.2, .5, "DOWN."), (.5, .6, SPEAKER + "JESUS,"), (.6, 1, "MAN.")], 0, 1)
    assert [c[2] for c in ch] == ["Everybody down.", "Jesus, man."], ch  # never merge across a speaker change
    ch = chunks([(0, .2, "So,"), (.2, .5, "she's"), (.5, .7, "a"), (.7, 1.5, "surgeon,")], 0, 2)
    assert [c[2] for c in ch] == ["So, she's a surgeon,"], ch
    assert ass_text("A|B") == "A\\NB"
    fx = os.path.join(d, "caption_fixes.txt")
    with open(fx, "w", encoding="utf-8") as f:
        f.write("# names\nMax=Mack\nus too=us two\n")
    assert apply_fixes([(0, 1, SPEAKER + "Max.")], fx)[0][2] == SPEAKER + "Mack."
    fixed = apply_fixes([(0, 1, "Max,"), (1, 2, "one"), (2, 3, "of"), (3, 4, "us"), (4, 5, "too."), (5, 6, "too")], fx)
    assert [w[2] for w in fixed] == ["Mack,", "one", "of", "us", "two.", "too"], fixed
    assert to_sec("1:02:03") == 3723 and to_sec("75.5") == 75.5
    assert text_lines(words)[0].startswith("[00:00:10] hello")
    # --- streamer mode ---
    pw = [(0, .3, "no"), (.3, .6, "way,"), (.6, 1.0, "bro."), (1.1, 1.4, "Look"), (1.4, 1.6, "at"), (1.6, 1.8, "this"),
          (1.8, 2.2, "guy!"), (3.5, 4, "shoot")]
    pc = pop_chunks(pw, 0, 5, censor_words=True)
    texts = [re.sub(r"\{[^}]*\}", "", t) for _, _, t in pc]
    assert texts[:3] == ["NO WAY BRO"] * 3 and texts[3] == "LOOK AT THIS" and texts[6] == "GUY!", texts
    assert texts[-1] == "SH**T", texts  # pause > 0.5 s starts a new group; censor applies
    assert pc[0][2].startswith("{\\fscx80") and "{\\c" + HILITE + "}NO{\\r}" in pc[0][2], pc[0]
    assert "{\\c" + HILITE + "}WAY{\\r}" in pc[1][2] and not pc[1][2].startswith("{\\fscx"), pc[1]
    assert pc[0][0] == 0 and pc[0][1] == .3 and pc[2][1] == 1.1, pc  # last word holds to the next group
    ass = make_ass(pw, [(0, 5, True)], hook="H", layout="stack", cap_style="pop")
    assert ",Pop,,0,0,0,," in ass and ",Cap,,0" not in ass and "0:00:00.00,0:00:03.00,Hook" in ass, ass
    inj = make_ass([(0, 1, "N{O}")], [(0, 1, True)], cap_style="pop")
    assert "N(O)" in inj and "N{O}" not in inj, inj  # no tag injection from transcript text
    lv = [-40.0] * 600
    for t in range(200, 203):
        lv[t] = -16.0
    for t in range(450, 452):
        lv[t] = -28.0
    picks = hype(lv)
    assert picks[0][0] in range(198, 205) and picks[1][0] in range(448, 454) and picks[0][2] >= 20, picks
    chat = [(455 + k * .1, 2.0) for k in range(80)] + [(t, 1.0) for t in range(0, 600, 10)]
    assert hype(lv, chat)[0][0] in range(445, 456), hype(lv, chat)[:2]  # big chat spike outranks the louder yell
    yc = os.path.join(d, "live_chat.json")
    with open(yc, "w", encoding="utf-8") as f:
        f.write(json.dumps({"replayChatItemAction": {"videoOffsetTimeMsec": "61500", "actions": [{"addChatItemAction":
                {"item": {"liveChatTextMessageRenderer": {"message": {"runs": [{"text": "LMAO no way"}]}}}}}]}}) + "\n")
    tc = os.path.join(d, "twitch.json")
    with open(tc, "w", encoding="utf-8") as f:
        json.dump({"comments": [{"content_offset_seconds": 12.5, "message": {"body": "hi"}}]}, f)
    assert load_chat(yc) == [(61.5, 2.0)] and load_chat(tc) == [(12.5, 1.0)]
    j = join_transcripts([(os.path.join(d, "w.json"), 100)])
    assert j["segments"][0]["words"][0]["start"] == 110.0
    print("selftest ok")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "text":
        print("\n".join(text_lines(load_words(sys.argv[2]))))
    elif cmd == "ass":
        hook = sys.argv[5] if len(sys.argv) > 5 else ""
        layout = sys.argv[6] if len(sys.argv) > 6 else "crop"
        # "-" = default (PowerShell 5 drops empty-string args to native programs)
        hook_secs = float(sys.argv[7]) if len(sys.argv) > 7 and sys.argv[7] not in ("", "-") else None
        title = sys.argv[8] if len(sys.argv) > 8 and sys.argv[8] != "-" else ""
        cens = len(sys.argv) > 9 and sys.argv[9] == "censor"
        style = sys.argv[10] if len(sys.argv) > 10 and sys.argv[10] in ("film", "pop") else "film"
        ass = make_ass(load_words(sys.argv[2]), parse_segments(sys.argv[3]), hook, layout, hook_secs, title, cens, style)
        with open(sys.argv[4], "w", encoding="utf-8") as f:
            f.write(ass)
    elif cmd == "hype":
        chat_path = next((a for a in sys.argv[3:] if not a.isdigit()), None)
        top = next((int(a) for a in sys.argv[3:] if a.isdigit()), 12)
        chat = load_chat(chat_path) if chat_path else None
        print(hype_report(hype(loudness(sys.argv[2]), chat, top), bool(chat)))
    elif cmd == "join":
        parts = [(p.rsplit("@", 1)[0], to_sec(p.rsplit("@", 1)[1])) for p in sys.argv[3:]]
        with open(sys.argv[2], "w", encoding="utf-8") as f:
            json.dump(join_transcripts(parts), f)
    elif cmd == "selftest":
        selftest()
    else:
        print(__doc__)
        sys.exit(1)
