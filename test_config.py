import json, os, tempfile, unittest
from unittest import mock

import server, config, live, moments


class Config(unittest.TestCase):
    def test_new_files_are_added_and_changed_ones_kept(self):
        with tempfile.TemporaryDirectory() as tmp:
            a, b = os.path.join(tmp, "a"), os.path.join(tmp, "x", "b")
            os.makedirs(a)
            for n in "12":
                open(os.path.join(a, n), "w").close()
            config.copy_new(a, b)
            with open(os.path.join(b, "1"), "w") as f:
                f.write("mine")
            os.remove(os.path.join(b, "2"))
            config.copy_new(a, b)
            with open(os.path.join(b, "1")) as f:
                self.assertEqual((f.read(), sorted(os.listdir(b))), ("mine", ["1", "2"]))

    def test_folders_from_the_settings_are_left_alone(self):
        with tempfile.TemporaryDirectory() as tmp:
            mine, new, own = (os.path.join(tmp, x) for x in ("mine", "new", "own"))
            os.mkdir(mine); os.mkdir(new)
            open(os.path.join(new, "sounds.json"), "w").close()
            with mock.patch.object(config, "settings", {"sounds": mine, "styles": tmp + "/gone"}, create=True):
                self.assertEqual((config.theirs("sounds", own, new), os.listdir(mine), os.path.exists(own)), (mine, [], False))
                self.assertEqual((config.theirs("styles", own, new), os.listdir(own)), (own, ["sounds.json"]))

    def test_claude_gets_only_the_tools_of_this_app(self):
        with mock.patch.object(config, "claude", return_value="claude.exe"), mock.patch.object(live.subprocess, "Popen") as run:
            live.launch({"token": "abc"}, 99)
        cmd = run.call_args[0][0]
        self.assertEqual(cmd[0], "claude.exe")
        self.assertEqual(json.loads(cmd[cmd.index("--mcp-config") + 1])["mcpServers"]["clip"]["url"], "http://127.0.0.1:99/mcp/abc")
        self.assertEqual(cmd[cmd.index("--tools") + 1], "")

    def test_missing_claude_is_said_at_once(self):
        with mock.patch.object(config.shutil, "which", return_value=None):
            self.assertEqual(config.claude_state(), "missing")
            with self.assertRaisesRegex(RuntimeError, "not found"):
                moments.background(lambda: {})
        self.assertFalse(moments.lock.locked())

    def test_clips_folder(self):
        saved = {}
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(server, "ROOT", tmp), mock.patch.object(config, "save", side_effect=saved.update):
            for bad in ("", "clips", "Z:\\no\\such"):
                with self.assertRaises(ValueError):
                    server.set_root(bad)
            new = os.path.join(tmp, "new place")
            server.set_root(f' "{new}" ')
            self.assertEqual((saved, server.ROOT, os.listdir(new)), ({"clips": new}, new, []))


if __name__ == "__main__":
    unittest.main()
