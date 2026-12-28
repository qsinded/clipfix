import base64, copy, http.client, json, os, re, shutil, subprocess, sys, tempfile, threading, time, unittest, urllib.request
from unittest import mock

import server


def job(**more):
    return {"look": "seam", "src": "a.mp4", "cam": [0, 0, 400, 300], "pov": ["POV: X", "Y"], "title": "AstaBush", "segs": [[10, 20], [30, 40]],
            "caps": [{"lines": [["w", "OH NO", [11, 11.5]]], "end": 13}], "sfx": [[12, "boom"]], **more}


class Rules(unittest.TestCase):
    def bad(self, **more):
        with self.assertRaises(ValueError):
            server.check(job(**more), job())

    def test_any_template_with_keys_needs_no_facecam_and_uses_its_own_captions(self):
        keys = {k: ["Bangers", 70, "FFFFFF", 1] for k in server.pov_style.KEYS}
        j = job(look="blocks", caps=[{"lines": [["gold", "HELLO", [11]]], "end": 12}], sfx=[[10, "boom"], [10, "ding"], [10, "pop"], [10, "song-open"]])
        del j["cam"]
        with mock.patch.dict(server.STYLES, blocks={"label": "Blocks", "keys": keys}), mock.patch.dict(server.pov_style.KEYED, blocks=keys), mock.patch.dict(server.pov_style.SFX, {"song-open": ("a.wav", 0, 1)}):
            server.check(j, j)
            self.assertIn("Bangers", server.pov_style.build(j))
            self.assertFalse([w for w in server.warnings(j, "") if "sound effects" in w])

    def test_a_missing_template_is_explained(self):
        with self.assertRaisesRegex(ValueError, "template “gone”"):
            server.view(job(look="gone"), "x")

    def test_music_is_added_under_a_safe_new_name(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(server.pov_style, "MUSIC", tmp + "/music/"):
            wav = subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=d=0.2", "-f", "wav", "-"], capture_output=True, check=True).stdout
            data = base64.b64encode(wav).decode()
            self.assertEqual([server.add_music(n, data) for n in ("..\\..\\My: Song.wav", "my song.mp3", "???")], ["My Song.mp3", "my song 2.mp3", "song.mp3"])
            with self.assertRaisesRegex(ValueError, "No sound"):
                server.add_music("x.mp3", base64.b64encode(b"text").decode())
            self.assertEqual((server.music(), len(os.listdir(tmp + "/music"))), (["My Song.mp3", "my song 2.mp3", "song.mp3"], 3))

    def test_added_pictures_and_videos_become_files_that_can_be_shown(self):
        make = lambda *a: base64.b64encode(subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", *a, "-"], capture_output=True, check=True).stdout).decode()
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(server.pov_style, "MEDIA", tmp + "/media/"):
            names = [server.add_media(n, d) for n, d in (("..\\My: cat.JPG", make("color=red:s=3000x1500", "-frames:v", "1", "-c:v", "mjpeg", "-f", "image2pipe")), ("loop.gif", make("testsrc=s=101x51:d=1", "-f", "gif")))]
            self.assertEqual(names, ["My cat.png", "loop.mp4"])
            got = server.pov_style.media()
            self.assertEqual([(m["w"], m["h"], m["sound"]) for m in got.values()], [(1080, 540, False), (100, 50, False)])
            self.assertEqual(got["My cat.png"]["secs"], 0)
            self.assertAlmostEqual(got["loop.mp4"]["secs"], 1, delta=0.1)
            for junk in (b"text", base64.b64decode(make("sine=d=0.2", "-f", "wav"))):
                with self.assertRaisesRegex(ValueError, "picture or video"):
                    server.add_media("x.png", base64.b64encode(junk).decode())
            self.assertEqual(sorted(os.listdir(tmp + "/media")), ["My cat.png", "loop.mp4", "media.json"])
            good = [11, 12, "My cat.png", 540, 900, 400, 1, 0]
            server.check(job(media=[good], vid_x=-50, cap_x=300), job())
            for i, v in ((1, 10), (2, "../x.png"), (3, 2000), (5, 10), (5, "1"), (6, 3), (7, -1)):
                self.bad(media=[[*good[:i], v, *good[i + 1:]]])
            self.bad(vid_x=3000)
            self.bad(cap_x="1")
        small, _ = server.frame_job(job(media=[[11, 19, "a", 540, 900, 400, 1, 0.5], [31, 32, "b", 540, 900, 400, 1, 0]]), 4)
        self.assertEqual(small["media"], [[13.5, 14.3, "a", 540, 900, 400, 0, 3.0]])

    def test_good_job_passes(self):
        server.check(job(), job())

    def test_white_bar_and_creator_name_are_required(self):
        self.bad(pov=["", ""])
        self.bad(title=" ")

    def test_when_the_white_bar_is_there(self):
        server.check(job(bar_at=[[12, 18]]), job())
        server.check(job(bar_at=[]), job())
        for wrong in ([[18, 12]], [[12]], [["a", 18]], [[12, 16], [15, 18]]):
            self.bad(bar_at=wrong)
        self.assertTrue(any("part of the clip" in w for w in server.warnings(job(bar_at=[[12, 18]]), "")))
        self.assertFalse(any("part of the clip" in w for w in server.warnings(job(bar_at=[]), "")))

    def test_word_count_must_match_times(self):
        self.bad(caps=[{"lines": [["w", "OH NO NO", [11, 11.5]]], "end": 13}])

    def test_unknown_sound_style_and_bad_numbers(self):
        self.bad(sfx=[[12, "nope"]])
        self.bad(look="nope")
        self.bad(sfx=[[float("nan"), "boom"]])
        self.bad(segs=[[20, 10]])
        self.bad(segs=[])

    def test_graphics_and_notes(self):
        g = [11, 12, "title", "HI\nYOU", 540, 800, 1, "FFD23F"]
        server.check(job(graphics=[g], asks=[[11, 12, "make it bigger"], [11, 12, ""]]), job())
        for at, wrong in ((1, 11), (2, "spin"), (3, ""), (3, "a\n" * 7), (3, "x" * 41), (3, 5), (4, -1), (5, 2000), (6, 3), (7, "red"), (7, "FFD23F&")):
            self.bad(graphics=[[*g[:at], wrong, *g[at + 1:]]])
        self.bad(graphics=[g[:5]])
        self.bad(asks=[[12, 11, "x"]])
        self.bad(asks=[[11, 12, "x" * 501]])

    def test_a_template_is_changed_or_copied_from_the_style_card(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(server.template, "STYLES", tmp), mock.patch.dict(server.STYLES), mock.patch.dict(server.stream_style.LOOKS):
            made = server.save_style({"key": "seam", "name": "Mine", "changes": {"color": "00FF00"}})
            self.assertEqual((made["key"], made["style"]["color"], server.STYLES["mine"]["font"]), ("mine", "00FF00", server.STYLES["seam"]["font"]))
            self.assertEqual(server.save_style({"key": "mine", "changes": {"zoom": 1.3}})["key"], "mine")
            self.assertEqual(server.STYLES["mine"]["zoom"], 1.3)
            for q in ({"key": "seam", "changes": {"zoom": 1.3}}, {"key": "gone", "changes": {"zoom": 1.3}}, {"key": "mine", "changes": {"zoom": 9}}):
                with self.assertRaises(ValueError):
                    server.save_style(q)

    def test_an_updated_app_starts_its_new_version_when_the_window_opens(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            app, data = os.path.join(tmp, "app"), os.path.join(tmp, "data")
            shutil.copytree(server.HERE, app, ignore=shutil.ignore_patterns(".git", "build", "dist", "__pycache__"))
            open(os.path.join(app, "packed"), "w").close()
            os.makedirs(os.path.join(tmp, "tools", "own"))
            os.makedirs(os.path.join(data, "tools"))
            open(os.path.join(data, "tools", "yt-dlp.exe"), "w").close()
            with open(os.path.join(data, "settings.json"), "w") as f:
                json.dump({"clips": os.path.join(tmp, "clips")}, f)
            first = subprocess.Popen([sys.executable, os.path.join(app, "server.py"), "--parent", str(os.getpid())], env={**os.environ, "CLIP_FIXER_DATA": data}, stderr=subprocess.DEVNULL)
            port = lambda: open(os.path.join(data, "port")).read()
            try:
                for _ in range(200):
                    if os.path.exists(os.path.join(data, "port")):
                        break
                    time.sleep(0.1)
                old = port()
                look = lambda: urllib.request.urlopen(f"http://127.0.0.1:{old}/", timeout=40).geturl()
                self.assertEqual(look(), f"http://127.0.0.1:{old}/")   # nothing changed: nothing happens
                with open(os.path.join(app, "live.py"), "a") as f:
                    f.write("\n# newer\n")
                new = look()
                self.assertEqual(new, f"http://127.0.0.1:{port()}/")
                self.assertNotEqual(port(), old)
                self.assertEqual(urllib.request.urlopen(new).geturl(), new)   # and it stays there
            finally:
                subprocess.run(["taskkill", "/T", "/F", "/PID", str(first.pid)], capture_output=True)

    def test_a_spoken_note_is_written_with_spaces(self):
        with tempfile.TemporaryDirectory() as tmp:
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=d=1", f"{tmp}/a.wav"], check=True)
            with open(f"{tmp}/a.wav", "rb") as f:
                data = base64.b64encode(f.read()).decode()
        with mock.patch.object(server.moments, "listen", return_value=[(0, 1, "cut"), (1, 2, "this")]) as listen:
            self.assertEqual(server.hear(data), "cut this")
        self.assertEqual(listen.call_args.kwargs, {"language": "en"})   # a few seconds are too short to guess it: English came back as Malay
        with self.assertRaisesRegex(ValueError, "Nothing was recorded"):
            server.hear(base64.b64encode(b"junk").decode())

    def test_zooms_flashes_and_font(self):
        server.check(job(zooms=[[11, 12, 1.2]], flashes=[[11, "red"], [11.5, "green"]], font="Anton"), job())
        server.check(job(zooms=[[11, 12, 1.2, 0.5, 1]]), job())
        for aim in ([0.5], [0.5, 1.1], [-0.1, 0], ["a", 0]):
            self.bad(zooms=[[11, 12, 1.2, *aim]])
        self.bad(zooms=[[12, 11, 1.2]])
        self.bad(zooms=[[11, 12, 1]])
        self.bad(flashes=[[11, "}{"]])
        self.bad(font="Nope")
        server.check(job(no_bar=True, sfx=[[12, "boom", 1, 0.5, 0.2]]), job())
        server.check(job(sfx=[[12, "boom", 1, None, 0, 0.5], [12, "boom", 1, 2, 0, 0.5]]), job())
        for s in ([12, "boom", 4], [12, "boom", 1, 0], [12, "boom", 1, 1, -1], [12, "boom", "1"], [12, "boom", 1, 1, 0, 0], [12, "boom", 1, 1, 0, 9], [12, "boom", 1, None, 0], [12, "boom", 1, 1, 0, None], [12, "boom", 1, 1, 0, 1, 1], ["12", "boom"]):
            self.bad(sfx=[s])
        self.bad(no_bar="yes")
        server.check(job(marks=[[0, 5, 975, 900]], voice=0.15), job())
        for m in ([5, 5, 975, 900], [0, 5, 20, 900], [0, 5, 975, 1900], [0, 5, 975], [0, 5, "975", 900]):
            self.bad(marks=[m])
        server.check(job(voice=2, vol=[[14, 15, 2], [12, 14, 0]]), job())
        for v in (-1, 2.5, "1", None):
            self.bad(voice=v)
        for w in ([12, 12, 1], [12, 14], [12, 14, -1], [12, 14, 2.1], [12, 14, "1"]):
            self.bad(vol=[w])
        self.bad(vol=[[12, 14, 0.5], [13, 15, 1]])
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(server.pov_style, "MUSIC", tmp + "/"):
            self.bad(music=[[12, "../boom.mp3", 1, 2, 0]])
            open(tmp + "/song.mp3", "w").close()
            server.check(job(music=[[12, "song.mp3", 1, 2, 0]]), job())
        server.check(job(cap_y=960), job())
        for y in (-1, 1921, "960", None, True, float("nan")):
            self.bad(cap_y=y)
        moved = lambda y: [{"lines": [["w", "OH NO", [11, 11.5]]], "end": 13, "y": y}]
        server.check(job(caps=moved(700)), job())
        self.assertTrue(any("very low" in w for w in server.warnings(job(caps=moved(1600)), "")))
        for y in (-1, 1921, "960", None, True, float("nan")):
            self.bad(caps=moved(y))
        server.check(job(vid_y=-300, bw=[[12, 20], [12, 20, 0.4]], flashes=[[11, "red", 0.4]]), job())
        self.bad(flashes=[[11, "red", 0]])
        self.bad(flashes=[[11, "red", "1"]])
        for w in ([12, 20, 0], [12, 20, 1.1], [12, 20, "1"], [12, 20, 1, 1], [12, 12], [-1, 5], [1], [1, "2"]):
            self.bad(bw=[w])
        for y in (-3841, 3841, "0", None, True, float("nan")):
            self.bad(vid_y=y)
        server.check(job(speed=[[14, 15, 2.5], [12, 14, 0.3333]]), job())
        for w in ([12, 12, 0.5], [12, 14], [12, 14, 0], [12, 14, 20], [12, 14, "2"], [-1, 4, 2]):
            self.bad(speed=[w])
        self.bad(speed=[[12, 14, 0.5], [13, 15, 2]])
        server.check(job(notes=[[12, 14, "later"]]), job())
        self.bad(notes=[[14, 12, "later"]])
        self.assertTrue(any("seizures" in w for w in server.warnings(job(flashes=[[11 + n / 5, "white"] for n in range(4)]), "")))
        self.assertEqual(server.warnings(job(flashes=[[11 + n / 2, "white"] for n in range(4)]), ""), [])

    def test_text_cannot_carry_subtitle_commands(self):
        self.bad(title="{\\fs900}x")
        self.bad(caps=[{"lines": [["w", "OH\nNO", [11, 11.5]]], "end": 13}])

    def test_file_paths_cannot_be_changed(self):
        self.bad(src="C:/Windows/win.ini")
        self.bad(guests=[{"src": "b.mp4", "at": 0, "start": 11, "end": 12, "cam": [0, 0, 10, 10]}])

    def test_stream_style_needs_a_camera(self):
        j = job(); del j["cam"]
        with self.assertRaises(ValueError):
            server.check(j, job())

    def test_warnings(self):
        self.assertEqual(server.warnings(job(), ""), [])
        self.assertTrue(any("sound" in w for w in server.warnings(job(sfx=[[12, "boom"]] * 4), "")))
        self.assertTrue(any("#ad" in w for w in server.warnings(job(), "Every post needs #ad on screen")))
        self.assertEqual(server.warnings(job(ad=True), "Every post needs #ad on screen"), [])
        self.assertEqual(server.warnings(job(), "Brief says nothing about length, music, swearing or #ad."), [])
        self.assertTrue(any("caption" in w for w in server.warnings(job(), "BANNED: AI edits, captions")))


class Frames(unittest.TestCase):
    def test_the_wave_follows_the_loudness(self):
        with tempfile.TemporaryDirectory() as tmp:
            for name, sound in (("a", ["-f", "lavfi", "-i", "sine=d=3", "-af", "volume='if(lt(t,1),0,1)':eval=frame"]), ("b", ["-f", "lavfi", "-i", "color=d=1:s=16x16"])):
                server.subprocess.run(["ffmpeg", "-v", "error", *sound, f"{tmp}/{name}.mkv"], check=True)
            w = server.wave(tmp + "/a.mkv", 0.5, 2.5)
            self.assertEqual((w["from"], w["rate"], len(w["peaks"])), (0.5, 50, 100))
            self.assertLess(max(w["peaks"][:22]), 5)
            self.assertGreater(min(w["peaks"][30:]), 90)
            self.assertEqual(server.wave(tmp + "/b.mkv", 0, 1)["peaks"], [])   # a video without sound

    def test_the_film_strip_has_a_picture_for_every_moment(self):
        for full in ("250", "3"):   # few full pictures in the video, or enough to use only those
            self.pictures(full)

    def test_glued_shots_open_as_pieces(self):
        with tempfile.TemporaryDirectory() as tmp:
            os.makedirs(tmp + "/c/work"); os.makedirs(tmp + "/c/source")
            server.subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=red:s=160x90:d=2:r=30[a];color=blue:s=160x90:d=1:r=30[b];testsrc=s=160x90:d=2:r=30[c];[a][b][c]concat=3", f"{tmp}/c/work/a.mp4"], check=True)
            server.shutil.copy(f"{tmp}/c/work/a.mp4", f"{tmp}/c/source/full.mp4")
            path, plain = f"{tmp}/c/work/x.json", {"src": "a.mp4", "look": "pov", "pov": ["A", "B"], "title": "T", "segs": [[0.5, 5]], "caps": [], "sfx": []}
            server.write(path, plain)
            got = server.opened(path)
            self.assertEqual([[round(t, 1) for t in s] for s in got["segs"]], [[0.5, 2], [2, 3], [3, 5]])
            self.assertEqual(server.slice_segs(got["segs"], 0, 99), [[0.5, 5]])   # renders as before
            self.assertFalse(os.path.exists(path[:-5] + ".fix.json"))             # only looking changes nothing
            got["segs"] = [[0.5, 5]]
            server.write(path[:-5] + ".fix.json", got)
            self.assertEqual(server.opened(path)["segs"], [[0.5, 5]])             # joined again by the user: stays
            self.assertEqual(list(server.own_footage(path)), ["clip:a.mp4", "clip:../source/full.mp4"])
            item = lambda f: {**plain, "media": [[1, 2, f, 540, 900, 1080, 0, 1]]}
            server.check(item("clip:a.mp4"), plain); server.check(item("clip:../source/full.mp4"), plain)
            for f in ("clip:other.mp4", "clip:../x.mp4", "clip:../source/../x.mp4", "clip:../source/a.txt", "clip:C:/x.mp4"):
                with self.assertRaisesRegex(ValueError, "gone from the media"):
                    server.check(item(f), plain)
            self.assertEqual(server.shots_of({"src": "a.mp4", "cam": [0, 0, 9, 9]}, path), [])

    def test_places_of_shots(self):
        good = job(frames=[[0, 5, 540, 800, 1920, 0, 1], [5, 30, 700.5, 800, 3360, 0.1, 0.7]])
        server.check(good, good)
        for f in ([0, 5, 540, 800, 1920, 0], [5, 5, 540, 800, 1920, 0, 1], [0, 5, 540, 800, 100, 0, 1], [0, 5, 540, 800, 1920, 0.5, 0.5], [0, 5, 540, "1", 1920, 0, 1], [0, 5, 99999, 800, 1920, 0, 1]):
            with self.assertRaises(ValueError):
                server.check(job(frames=[f]), good)
        with self.assertRaisesRegex(ValueError, "overlap"):
            server.check(job(frames=[[0, 5, 540, 800, 1920, 0, 1], [4, 6, 540, 800, 1920, 0, 1]]), good)
        with self.assertRaisesRegex(ValueError, "open it again"):   # a window from before the clip had its whole footage
            server.check(job(), good)

    def test_no_function_of_the_page_replaces_another(self):   # a second function with the same name silently wins: once it stopped all sound
        with open(os.path.join(os.path.dirname(os.path.abspath(server.__file__)), "index.html"), encoding="utf8") as f:
            names = re.findall(r"^(?:async )?function (\w+)|^(?:const|let) (\w+) =", f.read(), re.M)
        names = [a or b for a, b in names]
        self.assertEqual({n for n in names if names.count(n) > 1}, set())

    def pictures(self, full):
        with tempfile.TemporaryDirectory() as tmp:
            server.subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=red:s=160x90:d=2:r=30[a];color=blue:s=160x90:d=2:r=30[b];[a][b]concat", "-g", full, f"{tmp}/a.mp4"], check=True)
            jpg = server.strip(tmp + "/a.mp4", 1, 4, 24)   # 8 a second: one second red, then two seconds blue
            raw = server.subprocess.run(["ffmpeg", "-v", "error", "-i", "-", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], input=jpg, capture_output=True, check=True).stdout
            wide, high = 20 * 86, 2 * 48
            self.assertEqual(len(raw), wide * high * 3)
            at = lambda k: raw[((k // 20 * 48 + 24) * wide + k % 20 * 86 + 43) * 3:][:3]
            self.assertEqual("".join("r" if at(k)[0] > at(k)[2] else "b" for k in range(24)), "r" * 8 + "b" * 16)

    def test_a_split_without_a_gap_is_not_a_cut_in_the_finished_video(self):
        got, done = [], threading.Event()
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(server, "run", lambda job, *a: (got.append(job["segs"]), done.set())):
            server.start_render(job(segs=[[10, 12], [12, 20], [30, 40]]), os.path.join(tmp, "work", "x.json"))
            done.wait(5)
            with server.render_lock:
                self.assertEqual(got, [[[10, 20], [30, 40]]])

    def test_slice_crosses_a_cut(self):
        self.assertEqual(server.slice_segs([[10, 20], [30, 40]], 9.5, 10.5), [[19.5, 20], [30, 30.5]])

    def test_slice_inside_slow_motion(self):
        segs = server.pov_style.play({"segs": [[10, 20], [30, 40]], "speed": [[12, 13, 0.25]]})
        self.assertEqual(server.slice_segs(segs, 1, 4), [[11, 12.5]])   # one piece, not cut where the speed changes
        self.assertEqual(server.slice_segs(segs, 12.5, 13.5), [[19.5, 20], [30, 30.5]])
        j, t = server.frame_job(job(speed=[[12, 13, 0.25]]), 4)
        self.assertAlmostEqual(server.pov_style.out_time(server.pov_style.play(j), 12.5), t)   # still the same moment

    def test_guest_video_keeps_its_place(self):
        g = {"src": "b.mp4", "at": 5, "start": 12, "end": 18, "cam": [0, 0, 9, 9]}
        j, t = server.frame_job(job(guests=[g]), 4)
        self.assertEqual((j["segs"], round(t, 3)), ([[13.5, 14.3]], 0.5))
        self.assertEqual((j["guests"][0]["start"], j["guests"][0]["at"]), (13.5, 6.5))
        self.assertEqual(server.frame_job(job(guests=[g]), 9)[0]["guests"], [])

    def test_long_line_is_split_for_the_pov_style(self):
        j = job(look="pov", caps=[{"lines": [["w", "did you really just quit the game", [11, 12, 13, 14, 15, 16, 17]]], "end": 18}])
        lines = server.fit_pov(j)["caps"][0]["lines"]
        self.assertTrue(all(len(l[1]) <= 19 and len(l[1].split()) == len(l[2]) for l in lines))
        self.assertEqual([t for l in lines for t in l[2]], [11, 12, 13, 14, 15, 16, 17])


class Http(unittest.TestCase):
    def test_one_unreadable_file_does_not_hide_the_other_clips(self):
        work = os.path.join(self.tmp.name, "locked", "work")
        os.makedirs(work)
        for n in ("good", "locked"):
            open(os.path.join(work, n + ".mp4"), "w").close()
            with open(os.path.join(work, n + ".json"), "w") as f:
                json.dump({"src": n + ".mp4", "segs": [], "caps": [], "pov": ["x"], "title": "t"}, f)
        real = server.read

        def read(path):
            if path.endswith("locked.json"):
                raise PermissionError(path)
            return real(path)
        with mock.patch.object(server, "ROOT", self.tmp.name), mock.patch.object(server, "read", read):
            self.assertEqual([c["name"] for c in server.clips() if c["campaign"] == "locked"], ["good"])

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        work = os.path.join(self.tmp.name, "camp", "work")
        os.makedirs(work)
        self.path = os.path.join(work, "one.json")
        with open(self.path, "w") as f:
            json.dump(job(), f)
        with open(os.path.join(work, "a.mp4"), "wb") as f:
            f.write(bytes(range(100)))
        with open(os.path.join(work, "secret.txt"), "w") as f:
            f.write("secret")
        server.ROOT = self.tmp.name
        self.srv = server.make(0)
        self.port = self.srv.server_address[1]
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def tearDown(self):
        self.srv.shutdown(); self.srv.server_close(); self.tmp.cleanup()

    def ask(self, method, path, body=None, **headers):
        c = http.client.HTTPConnection("127.0.0.1", self.port)
        h = {"Content-Type": "application/json", **{k.replace("_", "-"): v for k, v in headers.items()}}
        c.request(method, path, json.dumps(body) if body is not None else None, h)
        r = c.getresponse()
        data = r.read()
        c.close()
        return r, data

    def test_open_and_save_leave_the_original_alone(self):
        with open(self.path) as f:
            before = f.read()
        r, d = self.ask("GET", "/api/open?clip=camp/work/one.json")
        self.assertEqual(r.status, 200)
        got = json.loads(d)
        got["job"]["title"] = "xChocoBars"
        r, d = self.ask("POST", "/api/save", {"clip": "camp/work/one.json", "job": got["job"]})
        self.assertEqual(r.status, 200, d)
        self.assertIn("xChocoBars", json.loads(d)["ass"])
        with open(self.path) as f:
            self.assertEqual(f.read(), before)
        self.assertEqual(json.loads(self.ask("GET", "/api/open?clip=camp/work/one.json")[1])["job"]["title"], "xChocoBars")
        self.assertEqual(json.loads(self.ask("GET", "/api/open?clip=camp/work/one.json&fresh=1")[1])["job"]["title"], "AstaBush")
        self.assertEqual(len(json.loads(self.ask("GET", "/api/clips")[1])), 1)

    def test_other_websites_are_refused(self):
        self.assertEqual(self.ask("GET", "/api/clips", Host="evil.com")[0].status, 403)
        self.assertEqual(self.ask("POST", "/api/save", {}, Origin="https://evil.com")[0].status, 403)
        self.assertEqual(self.ask("POST", "/api/save", {}, Content_Type="text/plain")[0].status, 403)

    def test_only_the_clips_own_videos_are_served(self):
        r, d = self.ask("GET", "/media?clip=camp/work/one.json&file=a.mp4", Range="bytes=10-19")
        self.assertEqual((r.status, d, r.headers["Content-Range"]), (206, bytes(range(10, 20)), "bytes 10-19/100"))
        self.assertEqual(self.ask("GET", "/media?clip=camp/work/one.json&file=a.mp4", Range="bytes=500-")[0].status, 416)
        self.assertEqual(self.ask("GET", "/media?clip=camp/work/one.json&file=secret.txt")[0].status, 404)
        for f in ("secret.txt", "../../secret.mp4", "../source/../secret.mp4"):
            self.assertEqual([self.ask("GET", f"/{at}?clip=camp/work/one.json&t=0&file={f}")[0].status for at in ("api/still", "media")], [404, 404])
        self.assertEqual(self.ask("GET", "/api/open?clip=../../x.json")[0].status, 404)

    def test_bad_edit_is_refused_with_a_reason(self):
        r, d = self.ask("POST", "/api/save", {"clip": "camp/work/one.json", "job": job(title="")})
        self.assertEqual(r.status, 400)
        self.assertIn("name", json.loads(d)["error"])


if __name__ == "__main__":
    unittest.main()
