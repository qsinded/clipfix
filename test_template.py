import json, os, tempfile, unittest
from unittest import mock

import server, template


def seen(**more):
    return {"font": "Impact", "capitals": True, "letter_height": 0.05, "words_at_once": 2, "outline": 0.007, "text_color": "FFFFFF", "outline_color": "000000",
            "accent": "00FFE6", "on_seam": True, "camera_share": [0.52, 0.6], "zoom": 1.2, "flash": "red", "rules": "Two words at a time.", "not_copied": ["red flash"], **more}


class Style(unittest.TestCase):
    def test_measurements_become_a_style(self):
        s = template.to_style("My look", "https://youtu.be/x", seen(), 20, 9)
        self.assertEqual((s["size"], s["limit"], s["words"], s["edge"]), (148, 17, 2, 7))   # the hand-made iboclips style has 146, 18, 2
        self.assertEqual((s["label"], s["source"], s["cuts_per_10s"], s["cam_h"]), ("My look", "https://youtu.be/x", 4.5, [826, 954]))

    def test_zoom_and_flash(self):
        s = template.to_style("x", "", seen(zoom=9), 20, 0)
        self.assertEqual((s["zoom"], s["flash"]), (1.6, "red"))
        self.assertFalse({"zoom", "flash"} & template.to_style("x", "", seen(zoom=None, flash=None), 20, 0).keys())

    def test_no_facecam_and_no_accent_keep_the_defaults(self):
        s = template.to_style("x", "", seen(camera_share=None, accent=None, words_at_once=None), 20, 0)
        self.assertFalse({"cam_h", "accent", "words"} & s.keys())

    def test_wild_numbers_stay_renderable(self):
        for n in (0, 9):
            s = template.to_style("x", "", seen(letter_height=n, outline=n, camera_share=[n, n], words_at_once=n), 20, 0)
            self.assertTrue(60 <= s["size"] <= 200 and 8 <= s["limit"] <= 26 and 0 <= s["edge"] <= 16 and 1 <= s["words"] <= 8, s)
            self.assertTrue(all(500 <= h <= 980 and h % 2 == 0 for h in s["cam_h"]), s)

    def test_bad_answers_are_refused(self):
        for bad in ({"font": "Comic Sans"}, {"accent": "}{\\p1"}, {"text_color": "red"}):
            with self.assertRaises(ValueError):
                template.to_style("x", "", seen(**bad), 20, 0)


class Ask(unittest.TestCase):
    def test_claude_is_told_the_names_of_the_pictures(self):
        done = mock.Mock(stdout='{"structured_output": {"x": 1}}')
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(template, "tool", return_value=done) as tool, mock.patch.object(template.shutil, "which", return_value="claude"):
            open(os.path.join(tmp, "frame-05.0s.jpg"), "w").close()
            self.assertEqual(template.ask_claude("Look.", {}, tmp, "no"), {"x": 1})
            self.assertIn("frame-05.0s.jpg", tool.call_args[1]["input"])

    def test_names(self):
        self.assertEqual(template.key_of("  My Cool_Style! "), "my-cool-style")
        for bad in ("", "!!!", "friends", "Friends"):
            with self.assertRaises(ValueError):
                template.start(bad, "https://youtu.be/x", {"friends": {}})
        self.assertEqual(template.making["state"], "idle")

    def test_only_web_links_or_real_files(self):
        for bad in ("", "--exec calc", "file:///C:/x", "C:/no/such/file.mp4"):
            with self.assertRaises(ValueError):
                template.check_link(bad)
        self.assertEqual(template.check_link(" https://youtu.be/x "), "https://youtu.be/x")
        self.assertEqual(template.check_link(f'"{__file__}"'), __file__)

    def test_saved_and_usable_without_a_restart(self):
        styles = {}
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(template, "STYLES", tmp), \
                mock.patch.object(template, "study", return_value=template.to_style("New one", "u", seen(), 20, 9)):
            template.start("New one", "https://youtu.be/x", styles).join()
            self.assertEqual(template.making["state"], "done", template.making)
            with open(os.path.join(tmp, "new-one.json"), encoding="utf8") as f:
                self.assertEqual(json.load(f), styles["new-one"])
        self.assertIn("new-one", server.stream_style.LOOKS)
        del server.stream_style.LOOKS["new-one"]

    def test_a_failure_is_shown_and_nothing_is_saved(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(template, "STYLES", tmp), mock.patch.object(template, "study", side_effect=RuntimeError("no video")):
            template.start("bad one", "https://youtu.be/x", {}).join()
            self.assertEqual((template.making["state"], template.making["error"], os.listdir(tmp)), ("failed", "no video", []))
        template.making.clear(); template.making["state"] = "idle"


if __name__ == "__main__":
    unittest.main()
