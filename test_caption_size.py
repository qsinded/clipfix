import copy, re, unittest

import live, server
from test_server import job

pov_style, stream_style = server.pov_style, server.stream_style


def sizes(ass, n=0):
    return [int(re.search(r"\\fs(\d+)", l)[1]) for l in ass.splitlines() if l.startswith("Dialogue: 3,") and l.split(",")[4] == str(n)]


def places(ass):
    return [float(re.search(r"\\pos\([\d.]+,([\d.]+)\)", l)[1]) for l in ass.splitlines() if l.startswith("Dialogue: 3,")]


class CaptionSize(unittest.TestCase):
    caps = [{"lines": [["w", "OH NO", [11, 11.5]], ["gold", "RUN", [12]]], "end": 13}, {"lines": [["w", "HEY", [14]]], "end": 15}]

    def build(self, look, **more):
        j = job(look=look, caps=copy.deepcopy(more.pop("caps", self.caps)), **more)
        return pov_style.build(j) if look == "pov" else stream_style.build(j)[0]

    def test_all_captions_and_one_on_its_own(self):
        for look in ("pov", "seam"):
            for font in ({}, {"font": "Anton"}):
                was, big = self.build(look, **font), self.build(look, cap_z=1.3, **font)
                for a, b in zip(sizes(was) + sizes(was, 1), sizes(big) + sizes(big, 1)):
                    self.assertAlmostEqual(b / a, 1.3, delta=0.02)
                caps = [self.caps[0], {**self.caps[1], "z": 0.6}]
                own = self.build(look, cap_z=1.3, caps=caps, **font)
                self.assertEqual(sizes(own), sizes(big))
                self.assertAlmostEqual(sizes(own, 1)[0] / sizes(was, 1)[0], 0.6, delta=0.02)
                self.assertEqual(self.build(look, cap_z=1, **font), was)

    def test_every_template_font_can_be_measured(self):
        used = {k[0] for s in pov_style.load_styles().values() for k in s.get("keys", {}).values()}
        self.assertEqual(used - set(pov_style.FONTS), set())

    def test_it_grows_around_its_middle(self):
        caps = [{"lines": [["w", "OH NO", [11, 11.5]], ["w", "RUN", [12]]], "end": 13}]   # two lines of the same height
        for z in (0.6, 1.4):
            a, b = places(self.build("pov", cap_y=900, caps=caps)), places(self.build("pov", cap_y=900, cap_z=z, caps=caps))
            self.assertAlmostEqual((b[1] - b[0]) / (a[1] - a[0]), z, delta=0.03)
            self.assertAlmostEqual(sum(b), sum(a), delta=3)

    def test_long_words_stay_on_the_screen(self):
        text = "WHAT ARE YOU EVEN DOING"
        ass = self.build("pov", font="Anton", cap_z=2, caps=[{"lines": [["w", text, [11] * 5]], "end": 13}])
        self.assertLessEqual(sizes(ass)[0] * pov_style.FONTS["Anton"]["wide"](text), 1060)
        ass = self.build("seam", cap_z=2, caps=[{"lines": [["w", "absolutely unbelievable", [11, 11.2]]], "end": 13}])
        said = [l.rsplit("}", 1)[1] for l in ass.splitlines() if l.startswith("Dialogue: 3,")]
        self.assertEqual([w.lower() for w in said], ["absolutely", "unbelievable"])   # a word is never cut in two
        font = stream_style.LOOKS["seam"]["font"]
        self.assertLessEqual(max(s * pov_style.FONTS[font]["wide"](w) for s, w in zip(sizes(ass), said)), 1080)

    def test_only_sizes_that_can_be_read(self):
        server.check(job(cap_z=0.5), job())
        server.check(job(caps=[{**self.caps[0], "z": 2}]), job())
        for bad in ({"cap_z": 0.4}, {"cap_z": "1"}, {"caps": [{**self.caps[0], "z": 2.1}]}, {"caps": [{**self.caps[0], "z": None}]}):
            with self.assertRaises(ValueError):
                server.check(job(**bad), job())

    def test_a_new_template_starts_at_its_own_size(self):
        new = live.clean(job(look="pov", cap_z=1.5, caps=[{**self.caps[0], "z": 2}]), [])
        self.assertFalse("cap_z" in new or "z" in new["caps"][0])

    def test_claude_can_change_all_or_one(self):
        j = job(look="pov", caps=copy.deepcopy(self.caps))
        ids = live.label(j)
        do = lambda **q: live.apply(j, ids, {"why": "x", **q})
        do(action="caption", id=ids["caps"][0], amount=1.5)
        self.assertEqual((j["caps"][0]["z"], "z" in j["caps"][1]), (1.5, False))
        do(action="size", amount=0.8)
        self.assertEqual((j["cap_z"], "z" in j["caps"][0]), (0.8, False))
        server.check(j, job())
        with self.assertRaisesRegex(ValueError, "0.5 and 2"):
            do(action="size", amount=3)


if __name__ == "__main__":
    unittest.main()
