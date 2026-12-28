"""Existing clips must come out exactly as before the styles moved into files. `python test_styles.py save` stores the reference."""
import array, copy, glob, hashlib, json, os, re, subprocess, sys, tempfile, unittest
from concurrent.futures import ThreadPoolExecutor
from unittest import mock

SKILL = os.path.expanduser("~/.claude/skills/clip")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, SKILL)
import pov_style, server, stream_style


def outputs():
    out = {}
    for f in sorted(glob.glob("C:/Users/pcx/Videos/clips/*/work/*.json")):
        try:
            with open(f, encoding="utf8") as h:
                job = json.load(h)
        except (ValueError, FileNotFoundError):   # another session may be deleting its test files
            continue
        if f.endswith(".fix.json") or not isinstance(job, dict) or "segs" not in job or "caps" not in job:
            continue
        asked = hashlib.sha256(json.dumps(job).encode()).hexdigest()   # build() writes into the job
        os.chdir(os.path.dirname(f))
        try:
            text = repr((stream_style if "look" in job else pov_style).build(job))
            text = re.sub(r"(Dialogue: \d,[^,]*,[^,]*,\w+),\d+,0,0,0,,", r"\1,,0,0,0,,", text)   # the caption's number is not drawn, and the saved hashes are older than it
            text = re.sub(r"(\('[^']*', [\d.]+, [\d.]+, [\d.]+), 540\)", r"\1)", text)   # nor is the usual middle of a caption, given with each round face
        except (AssertionError, OSError, KeyError) as e:
            text = type(e).__name__
        out[f.replace("\\", "/")] = [asked, hashlib.sha256(text.encode()).hexdigest() if len(text) > 40 else text]
    return out


class Styles(unittest.TestCase):
    def test_existing_clips_are_unchanged(self):
        with open(os.path.join(HERE, "styles_before.json")) as h:
            before = json.load(h)
        now = outputs()
        self.assertGreater(len(before), 10)
        same = [f for f in before if f in now and now[f][0] == before[f][0]]   # jobs edited or deleted since prove nothing
        self.assertGreater(len(same), 5, "most jobs were edited: check the renderers, then run `test_styles.py save`")
        for f in same:
            self.assertEqual(now[f][1], before[f][1], f)

    def test_the_white_bar_slides_in_and_out(self):
        job = {"look": "pov", "pov": ["A", "B"], "title": "T", "bar": 240, "segs": [[10, 20]], "caps": []}
        self.assertEqual(pov_style.bar_times(job), [(0, 10, 0, 0)])
        self.assertEqual(pov_style.bar_times({**job, "bar_at": []}), [(0, 10, 0, 0)])   # its item was deleted: the bar is always there
        self.assertEqual(pov_style.bar_times({**job, "bar_at": [[12, 18]]}), [(2, 8, 0.35, 0.35)])
        self.assertEqual(pov_style.bar_times({**job, "bar_at": [[10, 18]]}), [(0, 8, 0, 0.35)])   # only an outro
        self.assertEqual(pov_style.bar_times({**job, "bar_at": [[12, 20]]}), [(2, 10, 0.35, 0)])   # only an intro
        for build in (pov_style.build, lambda j: stream_style.build({**j, "look": "caps", "cam": [0, 0, 400, 300]})[0]):
            made = [l for l in build({**job, "bar_at": [[12, 18]]}).split("\n") if ",0,0,0,," in l and ("m 0 0 l 1080" in l or l.endswith("}A"))]
            self.assertEqual([re.search(r"(\d:[\d:.]+),(\d:[\d:.]+)", l).groups() for l in made if "m 0 0" in l],
                             [("0:00:02.00", "0:00:02.35"), ("0:00:02.35", "0:00:07.65"), ("0:00:07.65", "0:00:08.00")])
            self.assertEqual(len(made), 6)
            self.assertEqual(sum("\\move(" in l for l in made), 4)

    def test_one_exact_frame_slides_like_the_clip(self):
        job = {"look": "pov", "pov": ["A", "B"], "title": "T", "bar": 240, "segs": [[10, 20]], "caps": [], "bar_at": [[12, 18]]}
        shown = lambda t: [tuple(round(n, 2) for n in w) for w in pov_style.bar_times(server.frame_job(job, t)[0])]   # the moment itself is at 0.5
        self.assertEqual(shown(2.1), [(0.4, 6.4, 0.35, 0.35)])
        self.assertEqual(shown(5), [(0, 3.5, 0, 0.35)])
        self.assertEqual(shown(7.9), [(0, 0.6, 0, 0.35)])
        self.assertEqual((shown(1), shown(9)), ([(1.5, 7.5, 0.35, 0.35)], []))

    def test_an_emoji_on_the_white_bar_goes_with_it(self):
        with mock.patch.object(pov_style, "known_media", lambda job: {"e.png": {"w": 9, "h": 9, "secs": 0, "sound": False}}):
            job = {"bar": 240, "segs": [[0, 10]], "media": [[0, 10, "e.png", 500, 200, 60, 1, 0]]}
            self.assertNotIn("eval", pov_style.overlays(job, 1, "a", "b", 240)[1])
            self.assertIn("overlay=470:'170-240*(1-(", pov_style.overlays({**job, "bar_at": [[2, 8]]}, 1, "a", "b", 240)[1])

    def test_the_picture_fills_the_screen_without_the_bar(self):
        with tempfile.TemporaryDirectory() as tmp:
            for look, size in (("pov", "1080x1920"), ("caps", "1920x1080")):
                subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"color=red:s={size}:d=4:r=30", "-f", "lavfi", "-i", "anullsrc=d=4", "-pix_fmt", "yuv420p", f"{tmp}/{look}-src.mp4"], check=True)
            job = {"bar": 240, "keep": 1680, "pov": ["A", "B"], "title": "T", "segs": [[0, 4]], "caps": [], "bar_at": [[1, 3]]}
            def go(look):
                with open(f"{tmp}/{look}.json", "w") as f:
                    json.dump({**job, "look": look, "src": look + "-src.mp4", **({"cam": [0, 0, 400, 300]} if look == "caps" else {})}, f)
                r = subprocess.run([sys.executable, os.path.join(SKILL, "stream_style.py" if look == "caps" else "pov_style.py"), f"{tmp}/{look}.json", f"{tmp}/{look}.mp4"], capture_output=True, text=True)
                out = []
                for t in (0.5, 1.18, 2, 3.5):
                    b = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(t), "-i", f"{tmp}/{look}.mp4", "-frames:v", "1", "-vf", "scale=108:192:flags=neighbor,format=rgb24", "-f", "rawvideo", "-"], capture_output=True).stdout
                    dot = lambda y: "?" if len(b) < 62208 else "white" if min(p := b[(y // 10 * 108 + 2) * 3:][:3]) > 180 else "red" if p[0] > 150 else "black"
                    out.append([dot(y) for y in (20, 200, 300, 1900)])
                return r.stderr, out
            full, half, bar = ["red"] * 4, ["white", "red", "red", "red"], ["white", "white", "red", "red"]
            with ThreadPoolExecutor(2) as pool:
                for err, out in pool.map(go, ("pov", "caps")):
                    self.assertEqual((err, out), ("", [full, half, bar, full]))

    def test_red_word_and_snap(self):
        job = {"look": "pov", "pov": ["HE ATE WORMS", "B"], "pov_hot": ["worms"], "title": "T", "snap": True, "segs": [[0, 5]], "caps": [{"end": 2, "lines": [["w", "hello", [1]]]}]}
        lines = pov_style.build(job).split("\n")
        self.assertIn("&H2020E0&}WORMS{", next(l for l in lines if ",Pov," in l and "ATE" in l))
        self.assertFalse(any("move(" in l for l in lines))   # the bar's text is there from the first frame
        cap = [l for l in lines if "hello" in l]
        self.assertTrue(cap and not any("fad" in l or "alpha" in l for l in cap))

    def job(self, **more):
        return {"look": "iboclips", "pov": ["A", "B"], "title": "T", "cam": [0, 0, 400, 300], "segs": [[0, 10]],
                "caps": [{"lines": [["w", "no face cam at all", [1, 1.2, 1.4, 1.6, 1.8]]], "end": 3}], **more}

    def texts(self, job):
        return [l.rsplit("}", 1)[1] for l in stream_style.build(job)[0].splitlines() if l.startswith("Dialogue: 3")]

    def test_flash_style_shows_two_words_at_a_time(self):
        self.assertEqual(self.texts(self.job()), ["NO FACE", "CAM AT", "ALL"])

    def test_every_font_fits_the_screen_at_the_same_letter_height(self):
        from font_info import FONTS
        for name, f in FONTS.items():
            s = stream_style.style_of(self.job(font=name))
            self.assertLessEqual(s["limit"] * s["size"] * f["up"], 1010, name)
            self.assertLessEqual(s["size"] * f["cap"], 146 * 0.648 + 1, name)
            self.assertGreaterEqual(s["limit"], 11, name)

    def test_flash_fades_and_skips_moments_that_were_cut_out(self):
        text = stream_style.build(self.job(segs=[[0, 5], [6, 10]], flashes=[[2, "white"], [5.2, "red"], [9.9, "red"]]))[0]
        self.assertEqual([l.split(",")[1:3] for l in text.splitlines() if l.startswith("Dialogue: 1")], [["0:00:02.00", "0:00:02.30"], ["0:00:08.90", "0:00:09.00"]])

    def test_sounds_can_be_cut_and_the_bar_left_out(self):
        j = self.job(sfx=[[0, "boom"], [1, "ding", 0.5, 2, 0.5]], music=[[0, "a.mp3", 0.3, 5, 1]])
        files, f = pov_style.sounds(j, 1)
        self.assertEqual((len(files), files[-1]), (6, pov_style.MUSIC + "a.mp3"))
        self.assertIn("atrim=0.5:2.500", f); self.assertIn("atrim=1:6.000", f); self.assertIn("amix=inputs=4", f)
        self.assertNotIn("aloop", f.split("[s0]")[0]); self.assertNotIn("asetrate", f)
        pov = {"pov": ["AAA", "BBB"], "title": "TTT", "segs": [[0, 10]], "caps": [{"lines": [["w", "one line", [1, 1.2]]], "end": 3}], "no_bar": True}
        for text in (pov_style.build(pov), stream_style.build(self.job(look="caps", no_bar=True))[0]):
            self.assertNotIn("m 0 0 l 1080 0", text); self.assertNotIn("AAA", text)

    def test_a_sound_can_be_slower_or_faster(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(pov_style, "SFX_DIR", tmp + "/"), mock.patch.dict(pov_style.SFX, {"x": ["x.wav", 0, 1]}):
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=f=1000:d=1:r=48000", tmp + "/x.wav"], check=True)
            for sound, long, tone in (([1, "x"], 1, 1000), ([1, "x", 1, None, 0, 0.5], 2, 500), ([1, "x", 1, None, 0, 2], 0.5, 2000), ([1, "x", 1, 1.2, 0.2, 0.5], 1.2, 500)):
                files, f = pov_style.sounds(self.job(segs=[[0, 5]], sfx=[sound]), 1)
                raw = subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "anullsrc=r=48000:cl=mono:d=5", *files, "-filter_complex", "[0:a]anull[voice];" + f, "-map", "[a]", "-ac", "1", "-ar", "48000", "-f", "s16le", "-"], capture_output=True, check=True).stdout
                pcm = array.array("h", raw)
                on = [i / 48000 for i, v in enumerate(pcm) if abs(v) > 300]
                self.assertAlmostEqual(on[0], 1, delta=0.03, msg=sound)
                self.assertAlmostEqual(on[-1] - on[0], long, delta=0.05, msg=sound)
                part = pcm[int(1.1 * 48000):int(1.4 * 48000)]
                self.assertAlmostEqual(sum(a < 0 <= b for a, b in zip(part, part[1:])) / 0.3, tone, delta=tone * 0.03, msg=sound)

    def test_circle_stays_still_and_its_arrow_taps_it(self):
        j = self.job(segs=[[0, 2], [5, 10]], marks=[[1, 6, 975, 900], [3, 4, 540, 900]])   # the second one was cut out
        got = pov_style.marks(j)
        self.assertEqual([g[:2] for g in got[:3]], [(1, 3), (1, 1.3), (1.3, 1.6)])
        self.assertEqual((len(got), got[-1][1]), (8, 3))
        self.assertIn("move(0,0,-60,-60,", got[1][2]); self.assertIn("move(-60,-60,0,0,", got[2][2])
        self.assertIn("move(0,0,60,-60,", pov_style.marks(self.job(marks=[[0, 1, 200, 900]]))[1][2])
        for text in (stream_style.build(j)[0], pov_style.build({**j, "look": "pov"})):
            self.assertEqual(text.count("&H0000E6&"), 8)
        self.assertEqual((pov_style.own_sound({"voice": 0.15}), pov_style.own_sound({})), (",volume=0.15", ""))

    def test_captions_can_be_moved(self):
        y = lambda text, style: [float(l.split("pos(540,")[1].split(")")[0].split(",")[0]) for l in text.splitlines() if l.startswith("Dialogue: 3,") and "pos(540," in l and f",{style}," in l]
        for big in ([], [[2]]):
            for look in ("caps", "seam", "friends", "iboclips"):
                at = y(stream_style.build(self.job(look=look, big=big, cap_y=700))[0], "T")
                self.assertTrue(at and abs((min(at) + max(at)) / 2 - 700) < 200, (look, at))
                self.assertNotEqual(at, y(stream_style.build(self.job(look=look, big=big))[0], "T"))
        pov = {"pov": ["A", "B"], "title": "T", "segs": [[0, 10]], "caps": [{"lines": [["w", "one line", [1, 1.2]]], "end": 3}]}
        self.assertEqual((y(pov_style.build(dict(pov)), "Cap"), y(pov_style.build({**pov, "cap_y": 700}), "Cap")), ([1400.0], [700.0]))

    def test_picture_can_be_moved_but_not_off_the_screen(self):
        move = lambda **j: pov_style.move_of(j)
        self.assertEqual((move(), move(vid_y=-301), move(vid_y=100, cam=[0, 0, 4, 3])), (0, -300, 0))
        self.assertEqual((move(vid_y=-1900), move(vid_y=1900)), (-1190, 1390))
        self.assertEqual((move(vid_y=-1900, no_bar=True), move(vid_y=1900, no_bar=True)), (-1720, 1720))

    def test_one_caption_can_be_moved_alone(self):
        caps = [{"lines": [["w", "one", [1]]], "end": 9}, {"lines": [["w", "two", [2]]], "end": 9, "y": 500}]
        for build, look in ((pov_style.build, "pov"), (lambda j: stream_style.build(j)[0], "caps")):
            rows = [l.split(",", 9) for l in build(self.job(look=look, cap_y=900, caps=copy.deepcopy(caps))).splitlines() if l.startswith("Dialogue: 3,")]
            self.assertEqual({r[4]: float(r[9].split("pos(540,")[1].split(")")[0]) for r in rows}, {"0": 900, "1": 500})

    def test_black_and_white_follows_the_cuts(self):
        j = {"segs": [[0, 4], [10, 20]]}
        self.assertEqual(pov_style.grey(j), "")
        self.assertIn("'gte(t,2.000)*lt(t,6.000)'", pov_style.grey({**j, "bw": [[2, 12]]}))
        self.assertIn("'gte(t,6.000)'", pov_style.grey({**j, "bw": [[12, 20]]}))
        self.assertEqual(pov_style.grey({**j, "bw": [[5, 9]]}), "")   # all of it was cut out

    def test_effects_have_a_strength(self):
        j = {"segs": [[0, 20]]}
        full = pov_style.grey({**j, "bw": [[2, 12]]})
        self.assertEqual(pov_style.grey({**j, "bw": [[2, 12, 1]]}), full)
        half = pov_style.grey({**j, "bw": [[2, 12, 0.5]]})
        self.assertIn("hue=s=0.5:", half)
        self.assertIn("contrast=1.15:", half)
        both = pov_style.grey({**j, "bw": [[2, 12, 0.5], [8, 15]]})   # where two overlap only the stronger one counts
        self.assertIn("'gte(t,8.000)*lt(t,15.000)'", both)
        self.assertIn("'(gte(t,2.000)*lt(t,12.000))*not(gte(t,8.000)*lt(t,15.000))'", both)
        self.assertIn("40E020", pov_style.flashes({**j, "flashes": [[2, "green"]]}, 0)[0][2])
        see = lambda f: pov_style.flashes({**j, "flashes": [f]}, 0)[0][2].split("1a&H")[1][:2]
        self.assertEqual([see([2, "white"]), see([2, "white", 1]), see([2, "white", 0.5])], ["20", "20", "90"])

    def test_a_speed_change_moves_everything_after_it(self):
        j = {"segs": [[0, 4], [10, 20]], "speed": [[2, 12, 0.5]]}   # it runs across a cut
        self.assertEqual(pov_style.play(j), [[0, 2, 1], [2, 4, 0.5], [10, 12, 0.5], [12, 20, 1]])
        self.assertEqual([pov_style.out_time(pov_style.play(j), t) for t in (2, 3, 4, 11, 12, 20)], [2, 4, 6, 8, 10, 18])
        self.assertIn("'gte(t,10.000)'", pov_style.grey({**j, "bw": [[12, 20]]}))
        self.assertEqual(pov_style.splits(j, 0, 4), [(0, 2), (2, 4)])
        end = lambda s, job: [l.split(",")[2] for l in s.splitlines() if l.startswith("Dialogue: 3,")]
        caps = [{"lines": [["w", "one", [3]]], "end": 5}]
        for look, build in (("pov", pov_style.build), ("iboclips", lambda j: stream_style.build(j)[0])):
            made = build(self.job(look=look, speed=[[1, 2, 0.25]], caps=copy.deepcopy(caps)))
            self.assertEqual(end(made, None), ["0:00:08.00"])
            self.assertIn("0:00:13.00", made)   # the white bar stays to the new end

    def test_the_videos_own_sound_can_change_for_a_part(self):
        j = {"segs": [[0, 4], [10, 20]]}
        self.assertEqual([pov_style.own_sound(x) for x in (j, {**j, "voice": 0.5})], ["", ",volume=0.5"])
        with tempfile.TemporaryDirectory() as tmp:   # source 1-2 plays at 2-3 of the clip, after a slow part
            j = {"segs": [[0, 4]], "speed": [[0, 1, 0.5]], "voice": 0.5, "vol": [[1, 2, 0], [2, 3, 2]]}
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=d=5:r=48000", "-af", "anull" + pov_style.own_sound(j), "-f", "s16le", tmp + "/a"], check=True)
            with open(tmp + "/a", "rb") as f:
                s = array.array("h", f.read())
        loud = [max(s[int(t * 48000):int((t + 0.5) * 48000)]) for t in (1.2, 2.2, 3.2, 4.2)]
        self.assertEqual(loud[1], 0)
        for i, want in ((0, 0.5), (2, 2), (3, 0.5)):
            self.assertAlmostEqual(loud[i] / 4096, want, delta=0.03)

    def test_a_hole_in_the_sound_does_not_move_what_comes_after(self):   # screen recorders drop some sound when the PC is busy
        with tempfile.TemporaryDirectory() as tmp:
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "aevalsrc='if(gte(t,3),sin(2000*t),0)':d=5:s=48000", "-af", "aselect='not(between(t,1,1.5))'", tmp + "/a.mp4"], check=True)
            subprocess.run(["ffmpeg", "-v", "error", "-i", tmp + "/a.mp4", "-filter_complex", pov_style.own_audio({"segs": [[0, 5]]}, 0, 0, 5), "-map", "[a0]", "-ac", "1", "-f", "s16le", tmp + "/a"], check=True)
            with open(tmp + "/a", "rb") as f:
                s = array.array("h", f.read())
            self.assertAlmostEqual(next(i for i, x in enumerate(s) if abs(x) > 3000) / 48000, 3, delta=0.05)
            peaks = server.wave(tmp + "/a.mp4", 0.5, 4.5)["peaks"]
            self.assertAlmostEqual(next(i for i, x in enumerate(peaks) if x > 50) / 50, 2.5, delta=0.05)

    def test_the_video_can_be_resized_and_its_own_footage_laid_over_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=red:s=1080x1680:d=2:r=30[a];color=blue:s=1080x1680:d=2:r=30[b];[a][b]concat", "-f", "lavfi", "-i", "anullsrc=d=4", "-pix_fmt", "yuv420p", f"{tmp}/a.mp4"], check=True)
            def go(case):
                n, more = case
                with open(f"{tmp}/{n}.json", "w") as f:
                    json.dump({"look": "pov", "src": "a.mp4", "bar": 240, "keep": 1680, "pov": ["A", "B"], "title": "T", "segs": [[0, 1.5]], "caps": [], **more}, f)
                r = subprocess.run([sys.executable, os.path.join(SKILL, "pov_style.py"), f"{tmp}/{n}.json", f"{tmp}/{n}-o.mp4"], capture_output=True, text=True)
                b = subprocess.run(["ffmpeg", "-v", "error", "-ss", "0.7", "-i", f"{tmp}/{n}-o.mp4", "-frames:v", "1", "-vf", "scale=108:192:flags=neighbor,format=rgb24", "-f", "rawvideo", "-"], capture_output=True).stdout
                dot = lambda x, y: "none" if max(p := b[(y // 10 * 108 + x // 10) * 3:][:3]) < 40 else "rgb"[p.index(max(p))]
                return n, r.stderr, [dot(*p) for p in ((540, 1080), (300, 1080), (240, 1080), (540, 700), (540, 600), (1000, 1800))]
            cases = {"half": ({"vid_z": 0.5}, ["r", "r", "none", "r", "none", "none"]),                                # 270-810 across, 660-1500 down
                     "moved": ({"vid_z": 0.5, "vid_x": 260, "vid_y": 420}, ["r", "none", "none", "none", "none", "r"]),
                     "big": ({"vid_z": 2, "vid_x": 9999, "vid_y": -9999}, ["none"] * 6),                               # 200 pixels stay on the screen
                     "zoomed": ({"vid_z": 0.5, "zooms": [[0, 1.5, 1.5]]}, ["r", "r", "r", "r", "r", "none"]),
                     "own": ({"vid_z": 0.5, "media": [[0, 1.5, "clip:a.mp4", 540, 1080, 200, 1, 2.2]]}, ["b", "r", "none", "r", "none", "none"])}
            with ThreadPoolExecutor(3) as pool:
                for n, err, dots in pool.map(go, [(n, c[0]) for n, c in cases.items()]):
                    self.assertEqual((err, dots), ("", cases[n][1]), n)

    def test_every_shot_of_wide_footage_has_its_own_place(self):
        with tempfile.TemporaryDirectory() as tmp:
            # three pictures next to each other (red, green, blue), 640 wide each; the lowest 270 rows are white
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=red:s=640x1080:d=3:r=30[a];color=lime:s=640x1080:d=3:r=30[b];color=blue:s=640x1080:d=3:r=30[c];[a][b][c]hstack=3,drawbox=y=810:h=270:c=white:t=fill",
                            "-f", "lavfi", "-i", "anullsrc=d=3", "-pix_fmt", "yuv420p", f"{tmp}/a.mp4"], check=True)
            def go(frames, zooms=()):
                n = str(abs(hash(str((frames, zooms)))))
                with open(f"{tmp}/{n}.json", "w") as f:
                    json.dump({"look": "pov", "src": "a.mp4", "bar": 240, "pov": ["A", "B"], "title": "T", "segs": [[0, 1], [1, 2.5]], "caps": [], "frames": frames, "zooms": list(zooms)}, f)
                r = subprocess.run([sys.executable, os.path.join(SKILL, "pov_style.py"), f"{tmp}/{n}.json", f"{tmp}/{n}-o.mp4"], capture_output=True, text=True)
                self.assertEqual(r.stderr, "")
                def at(t, *spots):
                    b = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(t), "-i", f"{tmp}/{n}-o.mp4", "-frames:v", "1", "-vf", "scale=108:192:flags=neighbor,format=rgb24", "-f", "rawvideo", "-"], capture_output=True).stdout
                    p = [b[(y // 10 * 108 + x // 10) * 3:][:3] for x, y in spots]
                    return "".join("-" if max(q) < 40 else "w" if min(q) > 150 else "rgb"[q.index(max(q))] for q in p)
                return at
            spots = [(50, 600), (540, 600), (1030, 600), (540, 1200), (540, 1500)]
            at = go([[0, 1, 540, 780, 1920, 0, 1], [1, 2, 1180, 780, 1920, 0, 0.75]])   # the second is moved right and its white rows are hidden
            self.assertEqual([at(t, *spots) for t in (0.5, 1.5)], ["rgbw-", "-rg--"])
            self.assertEqual(at(2.2, (50, 400), (540, 400), (1030, 400), (540, 800), (540, 900)), "rgbw-")   # nothing set: the whole picture, as wide as the screen
            at = go([[0, 2.5, 540, 780, 1080, 0, 1]], [[1, 2.5, 1.5, 0, 0.5]])
            self.assertEqual(at(0.5, (50, 700), (540, 700), (1030, 700), (540, 460)), "rgb-")
            self.assertEqual(at(1.7, (50, 1000), (500, 1000), (900, 1000), (540, 460)), "rrg-")   # a zoom aimed at the left

    def test_media_is_rendered_where_and_when_it_should(self):
        run = subprocess.run
        with tempfile.TemporaryDirectory() as tmp:
            self.addCleanup(os.chdir, os.getcwd())
            os.makedirs(tmp + "/music")
            make = lambda *a: run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", *a], check=True)
            with mock.patch.object(pov_style, "MEDIA", tmp + "/media/"):
                make("color=green:s=200x100", "-frames:v", "1", tmp + "/p.png")
                make("color=blue:s=100x200:d=0.5:r=30", "-f", "lavfi", "-i", "sine=f=1000:d=0.5", tmp + "/v.mp4")
                pic, vid = (server.add_media(n, server.base64.b64encode(open(f"{tmp}/{n}", "rb").read()).decode()) for n in ("p.png", "v.mp4"))
            def go(case):
                look, script, size = case
                make(f"color=red:s={size}:d=5:r=30", "-f", "lavfi", "-i", "anullsrc=d=5", "-pix_fmt", "yuv420p", f"{tmp}/{look}.mp4")
                j = self.job(look=look, src=look + ".mp4", segs=[[0, 1], [1.5, 5]], caps=[], sfx=[], no_bar=True, media=[[0.5, 2, pic, 300, 900, 400, 1, 0], [2, 3, vid, 800, 1200, 200, 1, 0.2]])
                if look == "pov":
                    del j["cam"]
                    j["vid_x"] = 200
                with open(f"{tmp}/{look}.json", "w") as f:
                    json.dump(j, f)
                r = run([sys.executable, os.path.join(SKILL, script), f"{tmp}/{look}.json", f"{tmp}/{look}-o.mp4"], capture_output=True, text=True, env={**os.environ, "CLIP_SOUNDS": tmp})
                def dot(t, x, y):
                    b = run(["ffmpeg", "-v", "error", "-ss", str(t), "-i", f"{tmp}/{look}-o.mp4", "-vf", f"crop=2:2:{x}:{y},format=rgb24", "-frames:v", "1", "-f", "rawvideo", "-"], capture_output=True).stdout
                    return "none" if max(b[:3]) < 40 else "rgb"[b[:3].index(max(b[:3]))]
                pcm = run(["ffmpeg", "-v", "error", "-i", f"{tmp}/{look}-o.mp4", "-ac", "1", "-ar", "8000", "-f", "s16le", "-"], capture_output=True).stdout
                loud = lambda t: max(array.array("h", pcm[int(t * 8000) * 2:int((t + 0.2) * 8000) * 2]))
                # the picture: 0.5-1.5 of the clip, 100-500 wide, 800-1000 high. The video: 1.5-2.5, longer than its file, so it starts over
                return look, r.stderr, [dot(0.2, 300, 900), dot(1.2, 110, 810), dot(1.2, 490, 990), dot(1.2, 520, 900), dot(1.7, 300, 900), dot(2.3, 800, 1200), dot(1.2, 100, 1700)], loud(0.8) < 300, loud(1.7) > 1500, loud(2.2) > 1500
            with ThreadPoolExecutor(2) as pool:
                for look, err, dots, quiet, sound, again in pool.map(go, [("pov", "pov_style.py", "1080x1920"), ("iboclips", "stream_style.py", "1920x1080")]):
                    self.assertEqual((err, dots, quiet, sound, again), ("", ["r", "g", "g", "r", "r", "b", "none" if look == "pov" else "r"], True, True, True), look)

    def test_captions_and_video_can_move_sideways(self):
        xs = lambda text: {l.split("pos(")[1].split(",")[0] for l in text.splitlines() if l.startswith("Dialogue: 3,")}
        two = [{"lines": [["w", "one", [1]]], "end": 2}, {"lines": [["w", "two", [3]]], "end": 4, "x": 700}]
        for build in (lambda j: pov_style.build({**j, "look": "pov"}), lambda j: stream_style.build(j)[0]):
            self.assertEqual([xs(build(self.job(caps=two, **m))) for m in ({}, {"cap_x": 300})], [{"540", "700"}, {"300", "700"}])
        self.assertEqual([pov_style.slide_of(j) for j in ({}, {"vid_x": 101}, {"vid_x": -2000}, {"vid_x": 100, "cam": [0, 0, 4, 3]})], [0, 100, -880, 0])

    def test_a_zoom_fills_the_screen_and_shows_the_part_it_is_aimed_at(self):
        at = lambda *zoom, **more: [round(n) for n in pov_style.close_up({"look": "pov", "no_bar": True, **more}, [0, 1, *zoom])]
        self.assertEqual(at(1.5), [-270, -480])   # the middle, as always
        self.assertEqual(at(1.5, 0.5, 1), [-270, -960])   # the bottom edge of the video on the bottom edge of the screen
        self.assertEqual(at(1.1, vid_x=400, vid_y=-400), [0, -192])   # a moved video leaves no black beside a zoom
        self.assertEqual(at(1.1, 0, 0, vid_x=400), [0, 0])
        self.assertEqual(at(1.5, 0, 1, no_bar=None, bar=240, keep=1680), [0, -600])
        with tempfile.TemporaryDirectory() as tmp:
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=white:s=1080x1920:r=24:d=4", "-f", "lavfi", "-i", "sine=d=4", "-vf", "drawbox=y=1820:h=100:color=red:t=fill", "-pix_fmt", "yuv420p", "-preset", "ultrafast", f"{tmp}/a.mp4"], check=True)
            j = {"src": "a.mp4", "look": "pov", "no_bar": True, "pov": "", "segs": [[0, 4]], "caps": [], "vid_x": 100, "vid_y": -60, "zooms": [[1, 2, 1.5, 0.5, 1], [2, 3, 1.15]]}
            with open(f"{tmp}/a.json", "w") as f:
                json.dump(j, f)
            subprocess.run([sys.executable, os.path.join(SKILL, "pov_style.py"), f"{tmp}/a.json", f"{tmp}/o.mp4"], check=True)
            def seen(t):
                raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(t), "-i", f"{tmp}/o.mp4", "-frames:v", "1", "-pix_fmt", "rgb24", "-f", "rawvideo", "-"], capture_output=True).stdout
                self.assertEqual(len(raw), 1080 * 1920 * 3)
                return ["black" if max(p) < 60 else "red" if p[1] < 90 else "white" for p in (raw[(y * 1080 + x) * 3:][:3] for x, y in ((4, 900), (1075, 900), (540, 4), (540, 1780), (540, 1915)))]
            self.assertEqual(seen(0.5), ["black", "white", "white", "red", "black"])   # moved: black where it was
            self.assertEqual(seen(1.5), ["white", "white", "white", "red", "red"])
            self.assertNotIn("black", seen(2.5))

    def test_graphics(self):
        g = lambda kind, text, **k: {**self.job(), "segs": [[10, 40]], "graphics": [[10, 14, kind, text, 540, 800, k.get("size", 1), "FFD23F"]]}
        lines = lambda j: [l for l in pov_style.build({**j, "look": "pov"}).splitlines() if ",g0," in l]
        for kind in pov_style.GRAPHICS:
            j = g(kind, "Costs $1,250.5M {x}\nper second\nthree")
            self.assertTrue(lines(j), kind)
            self.assertEqual(len(lines(j)), sum(",g0," in l for l in stream_style.build(copy.deepcopy(j))[0].splitlines()), kind)
            self.assertNotIn("{x}", "".join(lines(j)))
            w, h = pov_style.graphic_parts(j["graphics"][0], 4)[:2]
            self.assertTrue(0 < w <= 1001 and 0 < h < 900, (kind, w, h))
            self.assertLessEqual(pov_style.graphic_parts(g(kind, "W" * 40, size=2)["graphics"][0], 4)[0], 1001, kind)
        count = lines(g("counter", "$1,250.5M"))
        self.assertIn("}$0.0M", count[0])
        self.assertIn("}$1,250.5M", count[-1])
        self.assertIn("}no number", "".join(lines(g("counter", "no number"))))
        self.assertEqual(lines({**g("title", "A"), "segs": [[20, 30]]}), [])   # its footage was cut out

    def test_the_exact_frame_shows_a_graphic_as_far_as_it_is(self):
        j = {**self.job(), "segs": [[10, 40]], "graphics": [[10, 20, "progress", "Loading", 540, 800, 1, "FFD23F"]]}
        text = lambda j, t: {l.split("}")[-1] for l in pov_style.build({**j, "look": "pov"}).splitlines() if ",g0," in l and "%" in l and l.split(",")[1] <= pov_style.ts(t) < l.split(",")[2]}
        small, at = server.frame_job(j, 5)
        self.assertEqual(text(j, 5), text(json.loads(json.dumps(small)), at))
        self.assertEqual(len(text(j, 5)), 1)

    def test_speed_is_rendered(self):
        run = subprocess.run
        with tempfile.TemporaryDirectory() as tmp:
            here = os.getcwd()
            self.addCleanup(os.chdir, here)
            for name, size in (("pov", "1080x1920"), ("iboclips", "1920x1080")):
                run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"testsrc=s={size}:r=24:d=3", "-f", "lavfi", "-i", "sine=d=3", "-pix_fmt", "yuv420p", "-preset", "ultrafast", f"{tmp}/{name}.mp4"], check=True)
            def go(case):
                look, script, rate = case
                j, name = self.job(look=look, src=look + ".mp4", segs=[[0, 3]], speed=[[1, 1.5, rate]]), f"{tmp}/{look}{rate}"
                j["caps"][0].update(end=2, lines=[["w", "no", [1]]])
                if look == "pov":
                    del j["cam"]
                with open(name + ".json", "w") as f:
                    json.dump(j, f)
                r = run([sys.executable, os.path.join(SKILL, script), name + ".json", name + ".mp4"], capture_output=True, text=True)
                return case, r.returncode, r.stderr, run(["ffprobe", "-v", "error", "-show_entries", "stream=duration", "-of", "csv=p=0", name + ".mp4"], capture_output=True, text=True).stdout.split()
            with ThreadPoolExecutor(2) as pool:
                for case, code, err, got in pool.map(go, [(*s, r) for s in (("pov", "pov_style.py"), ("iboclips", "stream_style.py")) for r in (0.3333, 2.5)]):
                    self.assertEqual((code, err, len(got)), (0, "", 2), case)
                    for d in got:   # picture and sound
                        self.assertAlmostEqual(float(d), 2.5 + 0.5 / case[2], delta=0.06, msg=f"{case} {got}")

    def test_the_sound_has_steady_time_stamps(self):
        """Loudnorm after holes were filled gave the first seconds stamps of one sample: Windows Media Player showed them in slow motion, then raced."""
        with tempfile.TemporaryDirectory() as tmp:
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "anoisesrc=r=44100:d=40:a=0.3", "-ac", "2", "-c:a", "aac", tmp + "/a.m4a"], check=True)
            j = {"segs": [[7.3, 10.95], [16.4, 20.75], [26.2, 38]]}
            f = "".join(pov_style.own_audio(j, i, a, b) for i, (a, b) in enumerate(j["segs"])) + f"[a0][a1][a2]concat=n=3:v=0:a=1,{pov_style.evened(19.8)}[a]"
            subprocess.run(["ffmpeg", "-v", "error", "-i", tmp + "/a.m4a", "-filter_complex", f, "-map", "[a]", "-c:a", "aac", tmp + "/b.m4a"], check=True)
            out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "packet=pts", "-of", "csv=p=0", tmp + "/b.m4a"], capture_output=True, text=True, check=True).stdout
            t = [int(x.strip(",")) for x in out.split()]
            self.assertEqual({b - a for a, b in zip(t, t[1:-1])}, {1024})

    def test_a_short_clip_keeps_its_end(self):
        run, here = subprocess.run, os.getcwd()
        self.addCleanup(os.chdir, here)
        with tempfile.TemporaryDirectory() as tmp:
            def go(case):
                look, script, size = case
                j, name = self.job(look=look, src=look + ".mp4", segs=[[3.5, 8.5]], caps=[], sfx=[]), f"{tmp}/{look}-o"
                if look == "pov":
                    del j["cam"]
                run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"testsrc=s={size}:r=24:d=14", "-f", "lavfi", "-i", "sine=d=14:r=48000", "-pix_fmt", "yuv420p", "-preset", "ultrafast", f"{tmp}/{look}.mp4"], check=True)
                with open(name + ".json", "w") as f:
                    json.dump(j, f)
                r = run([sys.executable, os.path.join(SKILL, script), name + ".json", name + ".mp4"], capture_output=True, text=True)
                return look, r.stderr, run(["ffprobe", "-v", "error", "-show_entries", "stream=duration", "-of", "csv=p=0", name + ".mp4"], capture_output=True, text=True).stdout.split()
            with ThreadPoolExecutor(2) as pool:
                for look, err, got in pool.map(go, [("pov", "pov_style.py", "1080x1920"), ("iboclips", "stream_style.py", "1920x1080")]):
                    self.assertEqual((err, len(got)), ("", 2), look)
                    for d in got:
                        self.assertAlmostEqual(float(d), 5, delta=0.06, msg=f"{look} {got}")
        even = pov_style.evened
        self.assertEqual(even(12), "loudnorm=I=-15:TP=-1.5:LRA=11,aresample=48000,asetpts=N/SR/TB")   # longer clips sound as they always did

    def test_a_picture_on_black_is_not_cut_by_the_bar(self):
        with mock.patch.object(pov_style, "PICTURED", {"show"}):
            self.assertEqual([pov_style.keep_of(j) for j in ({}, {"look": "show"}, {"look": "show", "keep": 1680}, {"no_bar": True})], [1390, 1920, 1680, 1920])

    def test_pov_captions_take_the_font(self):
        job = {"pov": ["A", "B"], "title": "T", "segs": [[0, 10]], "font": "Anton", "caps": [{"lines": [["red", "NO WAY", [1, 1.2]]], "end": 3}]}
        self.assertIn("\\fnAnton\\fs", pov_style.build(job)[0:] )

    def test_see_through_video_stays_see_through(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(pov_style, "MEDIA", tmp + "/"):
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=red@0:s=64x64:d=1,format=yuva420p", "-c:v", "libvpx-vp9", "-auto-alt-ref", "0", tmp + "/a.webm"], check=True)
            json.dump({"a.webm": {"w": 64, "h": 64, "secs": 1, "sound": False}}, open(tmp + "/media.json", "w"))
            more, laid = pov_style.overlays({"segs": [[0, 1]], "media": [[0, 1, "a.webm", 32, 32, 64, 1, 0]]}, 1, "b", "o")
            got = subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=white:s=64x64:d=1", *more, "-filter_complex", "[0:v]null[b];" + laid.rstrip(";"), "-map", "[o]", "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "gray", "-"], capture_output=True).stdout
            self.assertGreater(min(got), 230)   # the white behind it is still there

    def test_hot_caption_uses_the_accent_colour(self):
        job = self.job()
        self.assertNotIn("&HE6FF00&", stream_style.build(copy.deepcopy(job))[0])
        job["caps"][0]["hot"] = True
        self.assertIn("&HE6FF00&", stream_style.build(job)[0])


if __name__ == "__main__":
    if sys.argv[1:] == ["save"]:
        r = outputs()
        json.dump(r, open(os.path.join(HERE, "styles_before.json"), "w"), indent=1)
        print(len(r), "jobs,", sum(len(v[1]) == 64 for v in r.values()), "built", {v[1] for v in r.values() if len(v[1]) < 64})
    else:
        unittest.main()
