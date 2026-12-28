import json, os, subprocess, tempfile, unittest
from unittest import mock

import server, moments   # server first: it puts the renderers on the path


def found(a, b, score=5):
    return {"start": a, "end": b, "title": "t", "why": "w", "score": score}


def drafted(**more):
    return {"start": 4, "end": 30, "bar": ["HE LOST IT ALL", "IN ONE TRADE"], "cam": [1500, 700, 380, 250], "face_fills_camera": False, "game_x": 0.4, "game_y": 0, "captions": ["oh no", "my {game}"], **more}


class Pure(unittest.TestCase):
    def test_picks_are_held_to_the_video_best_first(self):
        got = moments.clean([found(-5, 20, 6), found(10, 40, 9), found(50, 52), found(90, 130, 7), found(100, 300)], 5, 120)
        self.assertEqual([(m["start"], m["end"]) for m in got], [(10, 40), (90, 120)])

    def test_the_allowed_part(self):
        self.assertEqual([moments.part_of(t) for t in ("", "6:00-2:16:00", " 4:42:00 - END ")], [(0, None), (360, 8160), (16920, None)])
        for bad in ("abc", "5:00", "10:00-5:00"):
            with self.assertRaises(ValueError):
                moments.part_of(bad)

    def test_the_allowed_part_comes_from_the_rules(self):
        rules = ("SOURCE: twitch 2966101790 xChocoBars 6:00-2:16:00 | 2965886603 JoshSeki 4:42:00-END | 2966088493 Asta 22:52-2:24:20\n"
                 "SOURCE: Yt 1:00 \u2013 5:00 https://youtu.be/abc-DEF_123\nSOURCE: Two https://kick.com/x/videos/aaaa-bbbb 0:10 to 1:00 and 2:00-3:00\nFORMAT: 0:15-0:45")
        for link, want in (("https://www.twitch.tv/videos/2966101790?t=1h", ["6:00-2:16:00"]), ("https://www.twitch.tv/videos/2965886603/", ["4:42:00-end"]),
                           ("https://www.youtube.com/watch?v=abc-DEF_123&t=5", ["1:00-5:00"]), ("https://kick.com/x/videos/aaaa-bbbb", ["0:10-1:00", "2:00-3:00"]),
                           ("https://www.twitch.tv/videos/296610179", []), ("https://www.youtube.com/watch?v=DEF_123", []), ("C:/a/2966101790", []), ("", []), (None, [])):
            self.assertEqual(moments.parts_for(link, rules), want, link)
            for w in want:
                moments.part_of(w)

    def test_windows_that_touch_become_one(self):
        self.assertEqual(moments.merge([[50, 90], [0, 40], [30, 60], [200, 210]]), [[0, 90], [200, 210]])

    def test_curve_is_small_and_between_0_and_1(self):
        c = moments.curve([-90, -30, -20] * 2000)
        self.assertEqual((len(c), max(c) <= 1, min(c) >= 0), (600, True, True))
        self.assertEqual(len(moments.curve([-20] * 30)), 30)

    def test_words_go_back_to_their_own_time(self):
        with mock.patch.object(moments, "tool"), mock.patch.object(moments.clip_tools, "load_words", return_value=[(1, 2, "a"), (12, 13, "b")]):
            self.assertEqual(moments.listen("x", [[100, 110], [500, 520]], "."), [(101, 102, "a"), (502, 503, "b")])

    def test_a_wild_layout_is_pulled_into_the_picture(self):
        j = moments.to_job(drafted(cam=[1900, -50, 900, 5000], start=-3, end=999, game_x=7), "a.mp4", "Asta", "seam", (1920, 1080), 36, "w.json")
        self.assertEqual((j["cam"], j["segs"], j["game_x"]), ([1020, 0, 900, 1080], [[0, 36]], 1))
        self.assertEqual(j["caps"][1]["lines"], [["w", "my game"]])
        self.assertNotIn("src_h", j)
        self.assertEqual(moments.to_job(drafted(), "a.mp4", "A", "seam", (1280, 720), 36, "w")["src_h"], 720)

    def test_drafts_use_the_approved_sizes(self):
        size = lambda look, **d: (lambda j: (j.get("bar"), j.get("cam_h")))(moments.to_job(drafted(**d), "a.mp4", "A", look, (1920, 1080), 36, "w"))
        self.assertEqual(size("seam"), (240, [620, 800]))
        self.assertEqual(size("seam", face_fills_camera=True), (240, [680, 800]))
        self.assertEqual(size("iboclips"), (240, None))   # this template has camera sizes of its own
        self.assertEqual(size("pov"), (None, None))

    def test_a_turn_becomes_items_on_the_timeline(self):
        j = {"segs": [[0, 20]]}
        moments.add_turn(j, 7, 8, {"turn": 3, "music": "song.mp3", "music_level": 0.16}, ["song.mp3"])
        self.assertEqual(j, {"segs": [[0, 20]], "speed": [[7, 8, 0.3333]], "bw": [[8, 20]], "music": [[8, "song.mp3", 0.16, 12]]})
        j = {"segs": [[0, 20]]}
        moments.add_turn(j, 7, 8, {"turn": 2}, [])
        self.assertNotIn("music", j)

    def test_the_picture_follows_the_cuts(self):
        self.assertEqual(moments.frames_of(0.5, 1920, 1080, 1080, 420, 9), [[0, 10, 540, 960, 1920, 0, 1]])
        self.assertEqual(moments.frames_of(0, 1080, 1920, 1080, 240, 9), [[0, 10, 540, 780, 1080, 0.2188, 0.7812]])   # taller than the picture: rows are hidden
        self.assertEqual(moments.frames_of([[4, 0], [0, 1]], 1920, 1080, 1080, 420, 9), [[0, 4, 120, 960, 1920, 0, 1], [4, 10, 960, 960, 1920, 0, 1]])
        self.assertEqual(moments.on_cuts([[0, 2, 1], [2, 3, 2], [3, 4, 3], [4, 9, 4]], [2.04, 7, 4]), [[0, 2.035, 1], [2.035, 3.035, 2], [3.035, 3.995, 3], [3.995, 9, 4]])

    def test_heard_words_become_short_captions(self):
        words = [(i * 0.3, i * 0.3 + 0.2, w) for i, w in enumerate("What's for dinner? one two three four five six seven".split())] + [(9, 9.2, "Oh")]
        self.assertEqual(moments.phrases(words), ["What's for dinner?", "one two three four five six", "seven", "Oh"])

    def test_a_picture_template_keeps_its_hook_on_the_picture(self):
        keys = {k: ["Arial", 66, "101010", 0] for k in server.pov_style.KEYS}
        with mock.patch.dict(server.STYLES, show={"label": "Show", "keys": keys, "picture": 1080}), mock.patch.dict(server.pov_style.KEYED, show=keys):
            j = moments.to_job(drafted(bar=["Bro really took the money", "in front of everyone"], cam=[0, 0, 0, 0]), "a.mp4", "A", "show", (1080, 1920), 36, "w")
            moments.hook_on_picture(j)
            server.check(j, j)
            self.assertEqual((server.pov_style.bar_of(j), "words" in j, j["caps"][0]["end"]), (0, False, j["segs"][0][1]))
            self.assertEqual([l[1] for l in server.fit_pov(j)["caps"][0]["lines"]], j["pov"])

    def test_a_picture_template_with_captions_hangs_under_the_bar(self):
        with tempfile.TemporaryDirectory() as tmp:
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=red:s=640x360:d=8", "-f", "lavfi", "-i", "sine=d=8", f"{tmp}/a.mp4"], check=True)
            keys = {k: ["Arial", 56, "101010", 0] for k in server.pov_style.KEYS}
            tpl = {"label": "M", "keys": keys, "picture": 1350, "captions": ["w", 30], "cap_y": 400, "font": "Montserrat Black"}
            s = {"campaign": "c", "link": f"{tmp}/a.mp4", "from": 0, "to": 8, "creator": "A"}
            with mock.patch.object(server, "ROOT", tmp), mock.patch.dict(server.STYLES, m=tpl), mock.patch.dict(server.pov_style.KEYED, m=keys):
                name = moments.draft(s, {"title": "t", "start": 1, "end": 7}, "m", {"bar": ["One", "two"], "x": 0.5, "talk": False, "top": 0})
            with open(f"{tmp}/{name}", encoding="utf8") as f:
                j = json.load(f)
            self.assertEqual([j.get(k) for k in ("bar", "keep", "cap_y", "font", "no_bar", "bw", "speed")], [240, 1680, 400, "Montserrat Black", None, None, None])
            self.assertEqual((j["frames"][0][2:4], j["frames"][0][5:]), ([540, 240 + 1350 / 2], [0, 1]))
            self.assertAlmostEqual(j["frames"][0][4], 2400, delta=5)
            size = server.pov_style.measured(f"{tmp}/c/work/{j['src']}", 0)
            self.assertEqual((size["w"], size["h"]), (640, 360))   # the whole picture is kept

    def test_house_rules_come_from_the_sheet_and_may_be_missing(self):
        with tempfile.TemporaryDirectory() as tmp:
            sheet = os.path.join(tmp, "s.md")
            with open(sheet, "w") as f:
                f.write("# x\n\n## 1. The rules\none\n\n## 2. Numbers\ntwo\n\n## 3. Before\nthree\n")
            with mock.patch.object(server, "SHEET", sheet):
                self.assertEqual(server.house_rules(1, 3), "1. The rules\none\n\n3. Before\nthree")
            with mock.patch.object(server, "SHEET", sheet + "x"):
                self.assertEqual(server.house_rules(1), "")

    def test_a_vertical_video_uses_the_pov_template(self):
        j = moments.to_job(drafted(cam=[0, 0, 0, 0], captions=["this is a very long phrase for one line"]), "a.mp4", "A", "seam", (1080, 1920), 36, "w")
        self.assertEqual((j["look"], "cam" in j), ("pov", False))
        self.assertTrue(all(len(l[1]) <= 19 and l[1].isupper() for l in j["caps"][0]["lines"]))


class Files(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        p = mock.patch.object(server, "ROOT", self.tmp.name)
        p.start(); self.addCleanup(p.stop)
        os.makedirs(os.path.join(self.tmp.name, "Camp One", "work"))
        moments.doing.clear(); moments.doing["state"] = "idle"

    def test_a_search_is_kept_in_its_campaign(self):
        s = {"title": "T", "moments": [found(1, 20)], "campaign": "Camp One"}
        with mock.patch.object(moments, "scan", return_value=s) as scan:
            moments.find("https://youtu.be/x", "camp one", " Asta  Bush ").join()
            self.assertEqual(scan.call_args[0], ("https://youtu.be/x", "Camp One", "Asta Bush", 0, None))
        self.assertEqual(moments.doing["state"], "done", moments.doing)
        self.assertEqual(moments.get(moments.doing["scan"]), s)
        self.assertEqual(moments.scans()[0]["title"], "T")

    def test_bad_requests_are_refused(self):
        for a in (("nope", "c", "x"), ("https://youtu.be/x", "../..", "x")):
            with self.assertRaises(ValueError):
                moments.find(*a)
        for name in ("../x", "a/b/c", "", None):
            with self.assertRaises(ValueError):
                moments.get(name)
        self.assertEqual(moments.doing["state"], "idle")

    def test_the_campaign_is_found_from_the_link(self):
        def rules(camp, text):
            os.makedirs(os.path.join(self.tmp.name, camp), exist_ok=True)
            with open(os.path.join(self.tmp.name, camp, "rules.txt"), "w") as f:
                f.write(text)
        rules("Camp One", "SOURCE: A 1:00-5:00 https://www.twitch.tv/videos/1234567")
        rules("two", "https://youtu.be/abcdefghijk\nshared https://www.twitch.tv/videos/7777777")
        rules("three", "shared https://www.twitch.tv/videos/7777777")
        for link, want in (("https://www.twitch.tv/videos/1234567?t=1h", "Camp One"), ("https://www.youtube.com/watch?v=abcdefghijk", "two"), ("https://www.twitch.tv/videos/7777777", ""), ("https://www.twitch.tv/videos/9999999", ""), (None, "")):
            self.assertEqual(moments.campaign_of(link), want, link)

    def test_a_forbidden_part_is_never_the_allowed_one(self):
        link = "https://youtu.be/abcdefghijk"
        for text in (f"Do NOT use 13:58 - 15:09 of {link}", f"{link} except 1:00-2:00", f"BANNED: {link} 1:00-2:00", f"{link} don\u2019t clip 1:00-2:00"):
            self.assertEqual(moments.parts_for(link, text), [], text)

    def test_the_name_is_filled_in_unless_given(self):
        for given, claude, want in (("Asta", "Fuslie", "Asta"), ("", " Fuslie {&}  Squeex ", "Fuslie & Squeex"), ("", "", "chan"), ("", "\\", "chan")):
            with mock.patch.object(moments, "fetch", return_value=("T", "chan", 100, "a", [(1, 2, "hi")], [])), mock.patch.object(moments.clip_tools, "loudness", return_value=[-20] * 100), \
                    mock.patch.object(moments, "ask_claude", return_value={"creator": claude, "moments": [found(10, 30)]}) as ask:
                s = moments.scan("https://x.y/z", "Camp One", given)
            self.assertEqual(s["creator"], want)
            self.assertIn("Channel: chan", ask.call_args[0][0])
        with mock.patch.object(moments, "get", side_effect=lambda n: dict(s)), mock.patch.object(moments, "draft", return_value="c") as draft:
            for typed, want in (("New Name", "New Name"), (None, "chan")):
                moments.make("a/b", 0, "seam", typed).join()
                self.assertEqual(draft.call_args[0][0]["creator"], want)

    def test_a_failure_is_shown(self):
        with mock.patch.object(moments, "scan", side_effect=RuntimeError("no sound")):
            moments.find("https://youtu.be/x", "new camp", "A").join()
        self.assertEqual((moments.doing["state"], moments.doing["error"], moments.scans()), ("failed", "no sound", []))


if __name__ == "__main__":
    unittest.main()
