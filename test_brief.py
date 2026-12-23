import os, tempfile, unittest
from unittest import mock

import server, brief, moments

PAGE = '<style>x</style><p>Read the <b>Rules</b> here: <a class="b" href="https://a.com/x?a=1&amp;b=2">open</a></p><a href="https://shop.com">Shop</a><script>bad()</script>'


class Brief(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        p = mock.patch.object(server, "ROOT", self.tmp.name)
        p.start(); self.addCleanup(p.stop)

    def test_page_to_text_keeps_links_and_finds_the_brief(self):
        t = brief.plain(PAGE)
        self.assertEqual(t, "Read the Rules here: open (https://a.com/x?a=1&b=2)\nShop (https://shop.com)")
        self.assertEqual(brief.leads(t + "\nmore https://b.com/brief/9."), ["https://a.com/x?a=1&b=2", "https://b.com/brief/9"])

    def test_own_network_is_refused(self):
        for bad in ("http://127.0.0.1:8765/api/clips", "http://localhost/", "http://192.168.1.1/", "http://[::1]/", "file:///C:/x", "http://"):
            with self.assertRaises(RuntimeError):
                brief.public(bad)

    def test_gather_follows_the_brief_once_and_keeps_pasted_text(self):
        pages = {"https://c.com/1": "The rules: https://c.com/brief/2", "https://c.com/brief/2": "No logos. Rules: https://c.com/1 and https://c.com/brief/3"}
        def fetch(link):
            if link not in pages:
                raise RuntimeError("closed")
            return pages[link]
        with mock.patch.object(brief, "fetch", side_effect=fetch) as f:
            t = brief.gather("Use #uefn\nhttps://c.com/1\n")
            self.assertEqual(f.call_count, 2)
            self.assertIn("Use #uefn", t); self.assertIn("No logos.", t)
            pages.pop("https://c.com/brief/2")
            self.assertIn("COULD NOT BE OPENED", brief.gather("https://c.com/1"))
            with self.assertRaises(RuntimeError):
                brief.gather("https://gone.com/x")

    def test_made_up_facts_are_pointed_out(self):
        self.assertEqual(brief.unsure("PAY: $750, 15-30 s, 6:00-2:16:00 #uefn #ad", "max $750 (6:00 - 2:16:00)", "#UEFN"), ["15", "30", "#ad"])

    def test_reading_saves_nothing_and_saving_keeps_the_old_file(self):
        with mock.patch.object(brief, "ask_claude", return_value={"is_brief": True, "rules": "MUST: #uefn"}):
            brief.start("New One", "use #uefn").join()
        self.assertEqual((moments.doing["state"], moments.doing["rules"], moments.doing["campaign"], os.listdir(self.tmp.name)), ("done", "MUST: #uefn", "new-one", []))
        for text in ("first é", "first é", "second"):
            brief.save("New One", text)
        home = os.path.join(self.tmp.name, "new-one")
        self.assertEqual(brief.saved("new-one"), "second\n")
        old = [f for f in os.listdir(home) if f.startswith("rules before")]
        self.assertEqual(len(old), 1)
        with open(os.path.join(home, old[0]), encoding="utf8") as f:
            self.assertEqual(f.read(), "first é\n")

    def test_bad_input(self):
        for bad in (lambda: brief.save("../..", "x"), lambda: brief.save("a", " "), lambda: brief.save("a", "x" * 6001), lambda: brief.start("a", ""), lambda: brief.start("", "x")):
            with self.assertRaises(ValueError):
                bad()
        with mock.patch.object(brief, "ask_claude", return_value={"is_brief": False, "rules": ""}):
            brief.start("a", "Log in").join()
        self.assertEqual(moments.doing["state"], "failed")


if __name__ == "__main__":
    unittest.main()
