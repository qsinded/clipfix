import copy, http.client, json, os, subprocess, sys, tempfile, threading, time, unittest
from unittest import mock

import server, live
from test_server import job


class Styles(unittest.TestCase):
    def test_only_links_the_user_wrote_are_studied(self):
        me = {"clip": "talk"}
        live.logs["talk"] = [{"kind": "ask", "text": "make one like https://x.com/a please"}, {"kind": "say", "text": "https://x.com/b"}]
        with mock.patch.object(live.template, "start") as go:
            for link in ("", "https://x.com/b"):
                with self.assertRaisesRegex(ValueError, "Only a link the user"):
                    live.style(me, {"action": "study", "name": "N", "link": link})
            live.style(me, {"action": "study", "name": "N", "link": "https://x.com/a"})
        go.assert_called_once()
        del live.logs["talk"]


class Edits(unittest.TestCase):
    """The test clip plays source 10-20 and 30-40, so clip second 12 is source second 32."""
    def setUp(self):
        self.job = job(guests=[{"src": "a.mp4", "at": 100, "start": 12, "end": 35, "cam": [0, 0, 9, 9]}], big=[[15]])
        self.ids = live.label(self.job)

    def do(self, action, **q):
        r = live.apply(self.job, self.ids, {"action": action, "why": "x", **q}, q.pop("heard", ()))
        server.check(self.job, job())
        return r

    def bad(self, text, action, **q):
        with self.assertRaisesRegex(ValueError, text):
            self.do(action, **q)

    def test_times_are_seconds_of_the_finished_clip(self):
        self.do("sound", start=12, name="pop")
        self.do("zoom", start=9, end=11, amount=1.3)
        self.do("flash", start=10, name="red")
        self.assertEqual((self.job["sfx"][1][0], self.job["zooms"], self.job["flashes"]), (32, [[19, 31, 1.3]], [[30, "red"]]))

    def test_changing_a_zoom_keeps_what_it_is_aimed_at(self):
        self.do("zoom", start=9, end=11, amount=1.3)
        self.job["zooms"][0] += [0.5, 1]
        self.do("zoom", id=self.ids["zooms"][0], amount=1.5)
        self.assertEqual(self.job["zooms"], [[19, 31, 1.5, 0.5, 1]])

    def test_a_trim_keeps_the_other_cuts(self):
        self.job["segs"] = [[10, 13], [13, 20], [30, 34], [34, 40]]
        self.do("trim", start=5, end=6)
        self.assertEqual(self.job["segs"], [[10, 13], [13, 15], [16, 20], [30, 34], [34, 40]])

    def test_graphics_can_be_added_changed_and_cut(self):
        self.do("overlay", start=2, end=5, name="list", lines=[{"text": "TO DO"}, {"text": "roll"}])
        self.assertEqual(self.job["graphics"], [[12, 15, "list", "TO DO\nroll", 540, 760, 1, "FFD23F"]])
        i = self.ids["graphics"][0]
        self.do("overlay", id=i, y=500, hex="00FF00")
        self.assertEqual(self.job["graphics"][0][5:], [500, 1, "00FF00"])
        self.assertIn(f"{i} overlay (list) 2.00-5.00: TO DO / roll", live.describe(self.job, self.ids))
        self.bad("Overlays:", "overlay", start=2, end=5, name="spin", lines=[{"text": "a"}])
        self.bad("needs lines", "overlay", start=2, end=5, name="title")
        self.do("trim", start=1.5, end=5.5)
        self.assertEqual((self.job["graphics"], self.ids["graphics"]), ([], []))

    def test_pictures_can_be_added_changed_and_cut(self):
        known = {"cat.png": {"w": 1080, "h": 1350, "secs": 0, "sound": False}, "dog.mp4": {"w": 500, "h": 500, "secs": 2, "sound": True}}
        with mock.patch.object(server.pov_style, "media", lambda: known), mock.patch.object(server, "music", lambda: ["song.mp3"]):
            self.do("music", start=1, name="song.mp3")
            self.do("picture", start=9, end=11, name="cat.png")
            self.assertEqual(self.job["media"], [[19, 31, "cat.png", 540, 960, 700, 1, 0]])
            i = self.ids["media"][0]
            self.assertNotIn(i, self.ids["music"])
            self.job["media"][0][6:] = [0.4, 1.5]   # the user's own volume and start
            self.do("picture", id=i, amount=1080, y=1000)
            self.assertEqual(self.job["media"], [[19, 31, "cat.png", 540, 1000, 1080, 0.4, 1.5]])
            self.assertIn(f"{i} picture 9.00-11.00: cat.png, middle at x 540, y 1000, 1080 wide", live.describe(self.job, self.ids))
            self.do("picture", id=i, name="dog.mp4")
            self.assertEqual(self.job["media"][0][6:], [0.4, 0])
            self.bad("Pictures on this PC: cat.png, dog.mp4", "picture", start=1, end=2, name="../x.png")
            self.bad("stay on the screen", "picture", id=i, x=5000)
            self.job["media"][0][3] = 540
            self.do("picture", start=2, end=3, name="cat.png")
            self.do("trim", start=8.5, end=11.5)
            self.assertEqual((len(self.job["media"]), len(self.ids["media"])), (1, 1))
            self.assertEqual(self.do("delete", id=self.ids["media"][0])[0], "Deleted cat.png")
            self.assertEqual((self.job["media"], self.ids["media"]), ([], []))
        self.assertNotIn("media", live.clean({**self.job, "media": [[11, 12, "cat.png", 540, 960, 700, 1, 0]]}, []))

    def test_claude_finishes_the_users_notes_but_writes_none(self):
        self.job["asks"] = [[12, 14, "make this louder"], [15, 16, ""]]
        self.ids = live.label(self.job)
        self.assertIn("n1 note from the user 2.00-4.00: “make this louder”", live.describe(self.job, self.ids))
        self.assertNotIn("n2", live.describe(self.job, self.ids))
        self.bad("Unknown action", "note", start=1, end=2)
        self.assertEqual(self.do("delete", id="n1")[0], "Finished your note")
        self.assertEqual(self.job["asks"], [[15, 16, ""]])

    def test_the_strength_of_an_effect(self):
        self.do("grey", start=9, end=12, amount=0.4)
        self.do("grey", id=self.ids["bw"][0], end=12.4)   # moving it keeps the strength
        self.do("flash", start=6, name="red", amount=0.5)
        self.do("flash", id=self.ids["flashes"][0], name="green")
        self.do("flash", id=self.ids["flashes"][0], name="white")
        self.assertEqual((self.job["bw"][0][2], self.job["flashes"][0][1:]), (0.4, ["white", 0.5]))
        text = live.describe(self.job, self.ids)
        self.assertIn("9.00-12.40, strength 0.4", text)
        self.assertIn("white, strength 0.5", text)
        self.bad("strength", "grey", start=9, end=12, amount=3)
        self.bad("strength", "flash", start=9, amount=0)

    def test_slow_motion(self):
        self.do("tempo", start=4, end=5, amount=0.25)            # source 14-15 now takes 4 s
        self.assertEqual(self.job["speed"], [[14, 15, 0.25]])
        self.assertIn("tempo 4.00-8.00: 4 times slower", live.describe(self.job, self.ids))
        self.do("sound", start=9, name="pop")
        self.assertEqual(self.job["sfx"][1][0], 16)
        self.do("flash", start=6)
        self.assertEqual(self.job["flashes"][0][0], 14.5)
        self.do("tempo", id=self.ids["speed"][0], amount=2)
        self.assertEqual(self.job["speed"], [[14, 15, 2]])
        self.bad("overlap", "tempo", start=4, end=6, amount=2)
        self.bad("between 0.1 and 8", "tempo", start=1, end=2, amount=1)
        self.do("trim", start=3, end=5)
        self.assertEqual((self.job["speed"], self.job["segs"]), ([], [[10, 13], [15.5, 20], [30, 40]]))

    def test_the_old_edit_is_cleared_for_another_template(self):
        old = {**self.job, "zooms": [[11, 12, 1.2]], "speed": [[14, 15, 0.5]], "bw": [[15, 20]], "vol": [[11, 12, 0]], "voice": 0.15, "font": "Anton", "cap_y": 700, "music": [[12, "s.mp3"]],
               "caps": [{"lines": [["red", "OH NO", [11, 11.5]]], "end": 13, "y": 900, "hot": True}]}
        before = json.dumps(old)
        new = live.clean({**old, "look": "iboclips"}, [])
        self.assertEqual(json.dumps(old), before)
        self.assertEqual({k: new[k] for k in new if k not in self.job}, {})   # nothing of the old effects
        self.assertEqual((new["sfx"], new["segs"], new["pov"], new["guests"]), ([], old["segs"], old["pov"], old["guests"]))
        self.assertEqual(new["caps"], [{"lines": [["w", "OH NO", [11, 11.5]]], "end": 13}])
        self.assertNotIn("big", new)
        self.assertEqual(live.clean({**old, "look": "seam"}, [])["cam_h"], [620, 800])   # the user's sizes, where the template has none
        server.check(new, job())

    def test_clearing_follows_the_new_templates_layout(self):
        keys = {k: ["Arial", 66, "101010", 0] for k in server.pov_style.KEYS}
        plain = {k: v for k, v in self.job.items() if k not in ("cam", "guests", "big")}
        with mock.patch.dict(server.STYLES, turn={"label": "T", "keys": keys, "picture": 1350, "turn": 3, "captions": ["gold", 30], "cap_y": 1240}, show={"label": "S", "keys": keys, "picture": 1080}):
            new = live.clean({**plain, "look": "turn"}, [])
            self.assertEqual((new["bar"], new["keep"], new["cap_y"], new["caps"][0]["lines"]), (240, 1680, 1240, [["gold", "OH NO", [11, 11]]]))
            hook = live.clean({**plain, "look": "show"}, [])
            self.assertEqual((hook["no_bar"], len(hook["caps"]), hook["caps"][0]["end"]), (True, 1, 40))
            back = live.clean({**hook, "look": "pov"}, plain["caps"])   # its hook was not a spoken caption: the first ones come back, and the bar
            self.assertEqual(("no_bar" in back, back["caps"][0]["lines"][0][1]), (False, "OH NO"))
            self.assertTrue(live.clean({**plain, "look": "pov", "no_bar": True}, [])["no_bar"])   # the user's own choice stays

    def test_volume_of_a_part(self):
        self.do("level", amount=1.5)
        self.do("volume", start=4, end=6, amount=0)
        self.do("volume", id=self.ids["vol"][0], end=5)
        self.assertEqual((self.job["voice"], self.job["vol"]), (1.5, [[14, 15, 0]]))
        self.assertIn("volume 4.00-5.00: the video's own sound at 0%", live.describe(self.job, self.ids))
        self.bad("overlap", "volume", start=4.5, end=6, amount=1)
        self.bad("between 0", "volume", start=1, end=2, amount=3)
        self.do("trim", start=3, end=6)
        self.assertEqual(self.job["vol"], [])

    def test_ids_survive_other_edits(self):
        self.do("caption", start=0, end=0.8, lines=[{"text": "wait"}])
        self.assertEqual((live.cap_text(self.job["caps"][0]), self.ids["caps"][1]), ("wait", "c1"))
        self.do("delete", id="c1")
        self.assertEqual([live.cap_text(c) for c in self.job["caps"]], ["wait"])
        self.bad("no c1", "delete", id="c1")
        self.bad("not a sound", "sound", id=self.ids["caps"][0], name="pop")

    def test_caption_words_land_when_they_were_said(self):
        heard = [(14.1, 0, "Did"), (14.4, 0, "you"), (15.2, 0, "quit")]
        self.do("caption", start=4, end=6, lines=[{"text": "did you quit"}], heard=heard)
        self.assertEqual(self.job["caps"][1]["lines"][0][2], [14.1, 14.4, 15.2])

    def test_a_caption_nobody_says_appears_quickly(self):
        self.do("caption", start=4, end=9, lines=[{"text": "what will I"}])
        self.assertEqual(self.job["caps"][1]["lines"][0][2], [14, 14.1, 14.2])

    def test_caption_changes_only_what_is_given(self):
        self.do("caption", id="c1", hot=True)
        self.do("caption", id="c1", start=2)
        self.assertEqual((self.job["caps"][0]["lines"], self.job["caps"][0]["end"], self.job["caps"][0]["hot"]), ([["w", "OH NO", [12, 12.5]]], 14, True))
        self.do("caption", id="c1", hot=False)
        self.assertNotIn("hot", self.job["caps"][0])

    def test_overlapping_captions_are_refused(self):
        self.bad("overlaps c1", "caption", start=2, end=5, lines=[{"text": "x"}])

    def test_trim_moves_the_cut_and_keeps_friends_in_sync(self):
        self.do("trim", start=1.5, end=6)   # source 11.5-16
        self.assertEqual(self.job["segs"], [[10, 11.5], [16, 20], [30, 40]])
        self.assertEqual(self.job["sfx"], [])                 # the boom at 12 was inside
        self.assertEqual([(g["start"], g["end"], g["at"]) for g in self.job["guests"]], [(16, 20, 104), (30, 35, 108)])
        self.assertEqual(len(self.job["caps"]), 1)            # half of it is still there
        self.bad("shorter than 5", "trim", start=0, end=12)

    def test_framing_stays_inside_the_picture(self):
        self.do("framing", cam=[4, 395, 412, 350], game_x=0.6)
        self.assertEqual((self.job["cam"], self.job["game_x"]), ([4, 395, 412, 350], 0.6))
        self.bad("inside the 1920x1080", "framing", cam=[1800, 0, 400, 300])
        self.bad("Give cam", "framing")

    def test_changing_a_cut_sound_keeps_its_cut(self):
        self.job["sfx"][0][2:] = [1, 0.7, 0.2]
        self.do("sound", id="s1", amount=0.5)
        self.assertEqual(self.job["sfx"][0][2:], [0.5, 0.7, 0.2])
        self.do("sound", id="s1", rate=0.5)
        self.assertEqual(self.job["sfx"][0][2:], [0.5, 1.4, 0.2, 0.5])   # the same part of the sound, twice as long
        self.assertIn("speed 0.5", live.describe(self.job, self.ids))
        self.do("sound", id="s1", rate=1)
        self.assertEqual(self.job["sfx"][0][2:], [0.5, 0.7, 0.2])
        self.do("sound", start=5, name="ding", rate=0.5)
        self.assertEqual(self.job["sfx"][-1][1:], ["ding", 1, None, 0, 0.5])
        self.bad("rate", "sound", id="s1", rate=20)

    @mock.patch.object(server, "music", lambda: ["song.mp3"])
    def test_circle_music_level_and_bar(self):
        self.do("arrow", start=9, end=12, x=300, y=700)
        self.do("arrow", id=self.ids["marks"][0], y=800)
        self.do("music", start=12, name="song.mp3")
        self.do("music", id=self.ids["music"][0], amount=0.5)
        self.bad("Music on this PC: song.mp3", "music", start=1, name="other.mp3")
        self.do("level", amount=0.15)
        self.do("bar", on=False)
        self.assertEqual((self.job["marks"], self.job["music"], self.job["voice"], self.job["no_bar"]), ([[19, 32, 300, 800]], [[32, "song.mp3", 0.5, 8, 0]], 0.15, True))
        for text in ("arrow (red circle) 9.00-12.00", "song.mp3, volume 0.5", "15%", "turned OFF"):
            self.assertIn(text, live.describe(self.job, self.ids))
        self.do("grey", start=9, end=12)
        self.do("grey", id=self.ids["bw"][0], end=12.4)
        self.assertIn("grey (black and white) 9.00-12.40", live.describe(self.job, self.ids))
        self.do("trim", start=8.5, end=12.5)   # the circle was inside; music that began there plays on
        self.assertEqual((self.job["marks"], self.job["bw"], len(self.job["music"])), ([], [], 1))
        self.do("level", amount=1)
        self.do("bar", on=True)
        self.do("bar", start=2, end=8)
        self.assertEqual(self.job["bar_at"], [[live.to_src(self.job["segs"], 2, True), live.to_src(self.job["segs"], 8)]])
        self.assertIn("only on the screen 2.0-8.0", live.describe(self.job, self.ids))
        self.do("bar", start=0, end=live.pov_style.out_time(self.job["segs"], self.job["segs"][-1][1]))   # the whole clip
        self.assertNotIn("bar_at", self.job)
        self.assertFalse({"voice", "no_bar"} & set(self.job))
        self.bad("goes between", "arrow", start=1, end=2, x=5)
        self.bad("between 0", "level", amount=2.5)

    def test_limits(self):
        self.bad("between 0 and 20", "sound", start=25, name="pop")
        self.bad("Sounds:", "sound", start=1, name="nope")
        self.bad("exactly 2 lines", "bar", lines=[{"text": "one"}])
        self.bad("Templates:", "template", name="../x")
        self.bad("Captions go between", "place", amount=50)
        self.bad("{ }", "bar", lines=[{"text": "{\\p1}"}, {"text": "b"}])


class Source(unittest.TestCase):
    """A chat that starts without a clip."""
    CHAT = "chat:12345678-abcd"

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        work = os.path.join(self.tmp.name, "camp", "work")
        os.makedirs(work)
        with open(os.path.join(work, "one.json"), "w") as f:
            json.dump(job(), f)
        with open(os.path.join(work, "a.mp4"), "wb") as f:
            f.write(b"x")
        for p in (mock.patch.object(server, "ROOT", self.tmp.name), mock.patch.dict(live.logs, clear=True), mock.patch.dict(live.runs, clear=True), mock.patch.dict(live.moved, clear=True),
                  mock.patch.object(live.moments, "recordings", lambda: [("C:/Videos/roll.mp4", 0)])):
            p.start(); self.addCleanup(p.stop)
        self.me = {"clip": self.CHAT, "token": "t", "job": None, "ids": {}, "heard": [], "edits": 0, "on": True, "opened": {}, "rules_warnings": [], "path": None}
        live.runs[self.CHAT] = self.me
        live.note(self.CHAT, kind="ask", text="use https://x.com/a", job=None)

    def test_the_chat_moves_to_the_clip_it_makes(self):
        with self.assertRaisesRegex(ValueError, "no clip in this chat"):
            live.use(self.me, "edit", {"action": "flash", "start": 1})
        said = live.use(self.me, "source", {"action": "copy", "clip": "camp/work/one.json"})[0]["text"]
        new = "camp/work/one-2.json"
        self.assertIn("Timeline now", said)
        self.assertEqual((self.me["clip"], list(live.runs), live.status(self.CHAT, 0)), (new, [new], {"moved": new}))
        self.assertEqual([e["kind"] for e in live.logs[new]], ["ask", "clip"])
        live.use(self.me, "edit", {"action": "sound", "start": 2, "name": "pop", "why": "x"})
        self.assertEqual((len(server.load(server.find(new))["sfx"]), len(server.load(server.find("camp/work/one.json"))["sfx"])), (2, 1))   # the first clip stays as it was
        said = live.use(self.me, "source", {"action": "copy", "clip": new})[0]["text"]   # another one in the same chat
        third = said.split("user: ")[1].split(". Times")[0]
        self.assertEqual((self.me["clip"], list(live.runs)), (third, [third]))
        self.assertEqual(([e["kind"] for e in live.logs[third]], [e["kind"] for e in live.logs[new]]), (["ask", "clip"], ["ask", "clip", "edit"]))
        self.assertEqual(live.status(new, 0), {"moved": third})
        self.me["started"] = 0; self.me["step"] = ""
        self.assertNotIn("moved", live.status(third, 0))
        with mock.patch.dict(live.views, {new: {}}):
            self.assertNotIn("moved", live.status(new, 0))   # only once: the older clip can still be opened

    def test_a_missed_jump_is_forgotten(self):
        live.use(self.me, "source", {"action": "copy", "clip": "camp/work/one.json"})
        first = self.me["clip"]
        live.use(self.me, "source", {"action": "copy", "clip": first})
        self.me.update(started=0, proc=None)
        live.finish(self.me)
        self.assertNotIn("moved", live.status(first, 0))

    def test_campaign_footage_can_be_used(self):
        os.makedirs(os.path.join(self.tmp.name, "camp", "source", "ep1"))
        for f in ("full.mp4", "ep1/part.mkv", "secret.txt"):
            open(os.path.join(self.tmp.name, "camp", "source", f), "w").close()
        self.assertEqual([os.path.basename(p) for p in live.footage()], ["part.mkv", "full.mp4"])
        self.assertIn("full.mp4", live.source(self.me, {"action": "videos"})[0]["text"])
        with mock.patch.object(live.moments, "find") as find:
            live.source(self.me, {"action": "moments", "video": live.footage()[1], "campaign": "camp"})
            with self.assertRaisesRegex(ValueError, "the user wrote"):
                live.source(self.me, {"action": "moments", "video": os.path.join(self.tmp.name, "camp", "source", "secret.txt"), "campaign": "camp"})
            self.assertEqual(find.call_count, 1)

    def test_only_videos_the_user_has_or_wrote(self):
        make = {"action": "make", "start": 1, "end": 21, "title": "T", "template": "roblox", "creator": "C", "facecam": False, "bar": ["A", "B"]}
        with mock.patch.object(live.moments, "background") as go, mock.patch.object(live.moments, "check_link", lambda v: v):
            for video in ("", "https://x.com/b", "C:/Windows/x.mp4"):
                with self.assertRaisesRegex(ValueError, "the user wrote"):
                    live.source(self.me, {**make, "video": video})
            for wrong, why in (({"end": 3}, "5 to 90"), ({"template": "no"}, "Templates"), ({"bar": []}, "give bar"), ({"creator": ""}, "creator"), ({"title": " "}, "title")):
                with self.assertRaisesRegex(ValueError, why):
                    live.source(self.me, {**make, "video": "https://x.com/a", **wrong})
            go.assert_not_called()
            for video in ("https://x.com/a", "C:\\Videos\\roll.mp4"):
                live.source(self.me, {**make, "video": video})
            self.assertEqual(go.call_count, 2)

    def test_another_chats_result_is_not_taken(self):
        self.me["waiting"] = 1
        with mock.patch.dict(live.moments.doing, {"state": "done", "started": 2, "clip": "camp/work/one.json"}), self.assertRaisesRegex(ValueError, "Something else"):
            live.source(self.me, {"action": "status"})
        self.assertIsNone(self.me["job"])

    def test_chats_work_side_by_side_but_not_endlessly(self):
        with self.assertRaisesRegex(ValueError, "still working in this chat"):
            live.start(self.CHAT, None, "again", 1)
        with self.assertRaisesRegex(ValueError, "what you want to make"):
            live.start("chat:other-one", None, " ", 1)
        live.runs.update(a={"token": "a"}, b={"token": "b"})
        with self.assertRaisesRegex(ValueError, "3 chats"):
            live.start("chat:other-one", None, "hi", 1)
        self.assertEqual(live.chats(), [{"id": self.CHAT, "title": "use https://x.com/a"}])


FAKE = """import http.client, json, sys, time
port, token = int(sys.argv[1]), sys.argv[2]
sys.stdin.read()
def call(tool, **a):
    c = http.client.HTTPConnection("127.0.0.1", port)
    c.request("POST", "/mcp/" + token, json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": tool, "arguments": a}}), {"Content-Type": "application/json"})
    r = c.getresponse(); return r.status, r.read().decode()
call("edit", action="sound", start=3, name="pop", why="a face appears")
call("edit", action="sound", start=99, name="pop", why="too late")
if sys.argv[3] == "slow":
    time.sleep(20)
print(json.dumps({"type": "assistant", "message": {"content": [{"type": "text", "text": "All done."}]}}), flush=True)
"""


class Run(unittest.TestCase):
    CLIP = "camp/work/one.json"

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        work = os.path.join(self.tmp.name, "camp", "work")
        os.makedirs(work)
        self.path = os.path.join(work, "one.json")
        with open(self.path, "w") as f:
            json.dump(job(), f)
        with open(os.path.join(work, "a.mp4"), "wb") as f:
            f.write(b"x")
        self.root, server.ROOT = server.ROOT, self.tmp.name
        self.srv = server.make(0)
        self.port = self.srv.server_address[1]
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        live.logs.clear(); live.moved.clear()

    def tearDown(self):
        live.stop()
        self.srv.shutdown(); self.srv.server_close(); server.ROOT = self.root; self.tmp.cleanup()

    def ask(self, method, path, body=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port)
        c.request(method, path, json.dumps(body) if body is not None else None, {"Content-Type": "application/json"})
        r = c.getresponse()
        data = r.read()
        return r.status, json.loads(data) if data else None

    def go(self, speed, body=None):
        def launch(me, port):
            return subprocess.Popen([sys.executable, "-c", FAKE, str(port), me["token"], speed], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        p = mock.patch.object(live, "launch", launch)
        p.start(); self.addCleanup(p.stop)
        self.assertEqual(self.ask("POST", "/api/live", {"clip": self.CLIP, **(body or {"text": "add a pop"})})[0], 200)

    def until(self, ok):
        for _ in range(100):
            s = self.ask("GET", f"/api/live?clip={self.CLIP}&since=0")[1]
            if ok(s):
                return s
            time.sleep(0.05)
        self.fail(s)

    def test_edits_land_with_a_reason_and_bad_ones_do_not(self):
        self.go("fast")
        s = self.until(lambda s: not s["running"])
        self.assertEqual([e["kind"] for e in s["events"]], ["ask", "edit", "say", "end"])
        self.assertEqual((s["events"][1]["what"], s["events"][1]["why"], s["events"][3]["error"]), ("Sound: pop", "a face appears", False))
        self.assertEqual([x[1] for x in s["view"]["job"]["sfx"]], ["boom", "pop"])
        self.assertEqual([x[1] for x in server.load(self.path)["sfx"]], ["boom", "pop"])
        self.assertEqual(len(server.read(self.path)["sfx"]), 1)   # the original is untouched

    def test_redo_clears_first_and_can_be_undone(self):
        self.go("fast", {"redo": True})
        s = self.until(lambda s: not s["running"])
        self.assertEqual([e["kind"] for e in s["events"]], ["ask", "edit", "edit", "say", "end"])
        self.assertEqual([x[1] for x in s["events"][0]["job"]["sfx"]], ["boom"])   # what "Undo all of it" goes back to
        self.assertEqual(([x[1] for x in s["view"]["job"]["sfx"]], s["events"][-1]["edits"]), (["pop"], 2))
        self.assertEqual(self.ask("POST", "/api/live", {"clip": "chat:abcdefgh1", "redo": True})[0], 400)

    def test_stop_ends_it_and_late_edits_are_refused(self):
        self.go("slow")
        self.until(lambda s: any(e["kind"] == "edit" for e in s["events"]))
        token, p = live.runs[self.CLIP]["token"], live.runs[self.CLIP]["proc"]
        self.assertEqual(self.ask("POST", "/api/save", {"clip": self.CLIP, "job": job()})[0], 400)   # no hand edits meanwhile
        self.assertEqual(self.ask("POST", "/api/live", {"clip": self.CLIP, "text": "x"})[0], 400)
        self.ask("POST", "/api/stop", {})
        self.assertIsNotNone(p.wait(5))
        call = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "edit", "arguments": {"action": "flash", "start": 1, "why": "x"}}}
        self.assertEqual(self.ask("POST", "/mcp/" + token, call)[0], 403)
        self.assertEqual(self.ask("POST", "/api/save", {"clip": self.CLIP, "job": job()})[0], 200)

    def terminal(self, tool, session="session-1", key="k" * 20, **a):
        code, d = self.ask("POST", f"/mcp/{key}.{session}", {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": tool, "arguments": a}})
        return code if code != 200 else (d["result"].get("isError", False), d["result"]["content"][0]["text"])

    def test_the_terminal_edits_while_the_user_can_too(self):
        p = mock.patch.object(live, "key", "k" * 20); p.start(); self.addCleanup(p.stop); live.sessions.clear()
        pop = {"action": "sound", "start": 3, "name": "pop", "why": "a face appears"}
        self.assertIn("Use open first", self.terminal("edit", **pop)[1])
        self.assertTrue(self.terminal("open", clip="../x.json")[0])
        bad, text = self.terminal("open", clip=self.CLIP)
        self.assertFalse(bad); self.assertIn("s1 sound", text); self.assertIn("Sounds:", text)
        self.assertFalse(self.terminal("edit", **pop)[0])
        s = self.ask("GET", f"/api/live?clip={self.CLIP}&since=0")[1]   # what the page hears
        self.assertEqual(([e["kind"] for e in s["events"]], s["running"], s["terminal"]["clip"]), (["clip", "edit"], False, self.CLIP))
        self.assertEqual([x[1] for x in s["view"]["job"]["sfx"]], ["boom", "pop"])

        mine = server.load(self.path); mine["title"] = "Mine"
        late = self.ask("POST", "/api/save", {"clip": self.CLIP, "job": mine, "since": 1})   # the page had not heard of the edit yet
        self.assertEqual(late[0], 400); self.assertIn("Do it again", late[1]["error"])
        self.assertEqual(self.ask("POST", "/api/save", {"clip": self.CLIP, "job": mine, "since": s["n"]})[0], 200)
        bad, text = self.terminal("edit", action="delete", id="s1", why="x")   # the ids may mean something else now
        self.assertTrue(bad); self.assertIn("names under it: Mine", text)
        self.assertFalse(self.terminal("edit", action="delete", id="s1", why="x")[0])
        self.assertEqual(([x[1] for x in server.load(self.path)["sfx"]], server.load(self.path)["title"]), (["pop"], "Mine"))

        self.assertFalse(self.terminal("open", session="session-2", clip=self.CLIP)[0])   # another terminal is another session
        self.assertFalse(self.terminal("edit", session="session-2", action="flash", start=1, why="x")[0])
        self.assertTrue(self.terminal("edit", action="flash", start=2, why="x")[0])
        self.go("slow")
        self.until(lambda s: s["running"])
        self.assertIn("in the app is working", self.terminal("edit", session="session-2", action="flash", start=2, why="x")[1])
        self.assertIn("in the app is working", self.terminal("render", session="session-2")[1])

    def test_the_terminal_needs_the_key(self):
        call = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
        self.assertEqual(self.ask("POST", "/mcp/.session-1", call)[0], 403)   # no key made: nobody gets in
        with mock.patch.object(live, "key", "k" * 20):
            for token in ("k" * 20, "k" * 20 + ".", "x.session-1", ".session-1"):
                self.assertEqual(self.ask("POST", "/mcp/" + token, call)[0], 403)
            self.assertEqual([t["name"] for t in self.ask("POST", "/mcp/" + "k" * 20 + ".session-1", call)[1]["result"]["tools"]], ["open", "look", "result", "edit", "style", "source", "render"])

    def test_the_terminal_renders(self):
        def fake(job, path):
            server.render.clear(); server.render.update(state="done", out="C:/x/one.mp4")
        with mock.patch.object(live, "key", "k" * 20), mock.patch.object(server, "start_render", fake), mock.patch.dict(server.render):
            live.sessions.clear()
            self.terminal("open", clip=self.CLIP)
            self.assertEqual(self.terminal("render")[0], False)
            self.assertIn("one.mp4", self.terminal("render", action="status")[1])

    def test_tools_need_the_token(self):
        for token in ("", "x", "-"):
            self.assertEqual(self.ask("POST", "/mcp/" + token, {"jsonrpc": "2.0", "id": 1, "method": "tools/list"})[0], 403)


if __name__ == "__main__":
    unittest.main()
