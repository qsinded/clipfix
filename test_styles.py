"""Existing clips must come out exactly as before the styles moved into files. `python test_styles.py save` stores the reference."""
import copy, glob, hashlib, json, os, sys, unittest

SKILL = os.path.expanduser("~/.claude/skills/clip")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, SKILL)
import pov_style, stream_style


def outputs():
    out = {}
    for f in sorted(glob.glob("C:/Users/pcx/Videos/clips/*/work/*.json")):
        try:
            with open(f, encoding="utf8") as h:
                job = json.load(h)
        except ValueError:
            continue
        if f.endswith(".fix.json") or not isinstance(job, dict) or "segs" not in job or "caps" not in job:
            continue
        asked = hashlib.sha256(json.dumps(job).encode()).hexdigest()   # build() writes into the job
        os.chdir(os.path.dirname(f))
        try:
            text = repr((stream_style if "look" in job else pov_style).build(job))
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

    def job(self, **more):
        return {"look": "iboclips", "pov": ["A", "B"], "title": "T", "cam": [0, 0, 400, 300], "segs": [[0, 10]],
                "caps": [{"lines": [["w", "no face cam at all", [1, 1.2, 1.4, 1.6, 1.8]]], "end": 3}], **more}

    def texts(self, job):
        return [l.rsplit("}", 1)[1] for l in stream_style.build(job)[0].splitlines() if l.startswith("Dialogue: 3")]

    def test_flash_style_shows_two_words_at_a_time(self):
        self.assertEqual(self.texts(self.job()), ["NO FACE", "CAM AT", "ALL"])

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
