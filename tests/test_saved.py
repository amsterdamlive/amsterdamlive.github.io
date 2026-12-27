import contextlib, datetime, io, json, os, subprocess, sys, tempfile, unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
import saved, translate

ME = ["-c", "user.name=t", "-c", "user.email=t@example.org"]


def sh(cwd, *args): return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


class SavedBranch(unittest.TestCase):
    """The whole round on a small repository of its own: move off main, replace, get back."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.hub, first = os.path.join(self.tmp.name, "hub.git"), os.path.join(self.tmp.name, "first")
        sh(self.tmp.name, "init", "-q", "--bare", "-b", "main", self.hub)
        sh(self.tmp.name, "clone", "-q", self.hub, first)
        self.write(first, "venues.json", {f"v{i}": 1 for i in range(50)}); self.write(first, "districts.json", [1])
        open(os.path.join(first, "code.py"), "w").write("1")
        sh(first, "checkout", "-q", "-B", "main"); sh(first, "add", "."); sh(first, *ME, "commit", "-q", "-m", "one"); sh(first, "push", "-q", "origin", "main")

    def write(self, root, name, d): json.dump(d, open(os.path.join(root, name), "w"))

    def fresh(self, name):
        root = os.path.join(self.tmp.name, name)
        sh(self.tmp.name, "clone", "-q", "--branch", "main", self.hub, root)
        sh(root, "config", "user.name", "t"); sh(root, "config", "user.email", "t@example.org")
        return root

    def run_quiet(self, fn, root):
        with contextlib.redirect_stdout(io.StringIO()) as out: fn(root)
        return out.getvalue()

    def test_round(self):
        a = self.fresh("a")
        self.run_quiet(saved.load, a)                                   # no branch yet: the project's own copy is used
        self.write(a, "venues.json", {f"v{i}": 2 for i in range(60)}); self.write(a, "new_cache.json", {"x": 1})
        self.run_quiet(saved.save, a)
        self.assertEqual(sh(self.hub, "ls-tree", "--name-only", "main").split(), ["code.py", "districts.json"])   # moved off main, the rest untouched
        self.assertEqual(sh(self.hub, "ls-tree", "--name-only", "data").split(), ["new_cache.json", "venues.json"])
        self.assertEqual(sh(self.hub, "rev-list", "--count", "main"), "2")                                         # history kept

        b = self.fresh("b")
        self.assertFalse(os.path.exists(os.path.join(b, "venues.json")))
        self.run_quiet(saved.load, b)
        self.assertEqual(len(json.load(open(os.path.join(b, "venues.json")))), 60)
        self.write(b, "venues.json", {f"v{i}": 3 for i in range(61)})
        self.run_quiet(saved.save, b)
        self.assertEqual(sh(self.hub, "rev-list", "--count", "data"), "1")                                         # one commit, replaced
        self.assertIn('"v0": 2', sh(self.hub, "show", "data-previous:venues.json"))
        self.assertEqual(sh(self.hub, "rev-list", "--count", "main"), "2")                                         # main is left alone

        c = self.fresh("c"); self.run_quiet(saved.load, c)
        self.write(c, "venues.json", {"v0": 4}); open(os.path.join(c, "new_cache.json"), "w").write("{broken")
        out = self.run_quiet(saved.save, c)
        self.assertIn("keeping the last good copy", out)
        self.assertIn('"v0": 4', sh(self.hub, "show", "data:venues.json")); self.assertIn('"v1": 3', sh(self.hub, "show", "data:venues.json"))      # what was lost stays, what is new counts
        self.assertIn('"x": 1', sh(self.hub, "show", "data:new_cache.json"))

    def test_after_a_long_stop_new_answers_are_saved_again(self):
        """Most entries are out of date after a month and dropped in one go. The new ones have to be there the next day."""
        a = self.fresh("a"); self.run_quiet(saved.load, a)
        self.write(a, "venues.json", {f"old{i}": 1 for i in range(100)}); self.run_quiet(saved.save, a)
        for day in (1, 2):
            d = self.fresh(f"day{day}"); self.run_quiet(saved.load, d)
            have = json.load(open(os.path.join(d, "venues.json")))
            self.assertEqual(sum(k.startswith("new") for k in have), 10 * (day - 1))
            self.write(d, "venues.json", {**{k: v for k, v in have.items() if k.startswith("new")}, **{f"new{day}-{i}": 1 for i in range(10)}})
            self.run_quiet(saved.save, d)

    def test_the_copy_before_when_the_branch_is_gone(self):
        a = self.fresh("a"); self.run_quiet(saved.load, a); self.run_quiet(saved.save, a)
        self.write(a, "venues.json", {f"v{i}": 5 for i in range(50)}); self.run_quiet(saved.save, a)
        sh(self.hub, "update-ref", "-d", "refs/heads/data")
        b = self.fresh("b"); self.run_quiet(saved.load, b)
        self.assertEqual(json.load(open(os.path.join(b, "venues.json")))["v0"], 1)


class Forget(unittest.TestCase):
    def test_after_thirty_days(self):
        day = datetime.date(2027, 3, 1)
        c = saved.forget({"on": {"used": "2026-01-01"}, "gone": {"used": "2027-01-20"}, "recent": {"used": "2027-02-20"}, "unmarked": {}, "_pages": {}}, {"on"}, day)
        self.assertEqual(sorted(c), ["_pages", "on", "recent", "unmarked"])
        self.assertEqual(c["on"]["used"], "2027-03-01")

    def test_fixes_file_is_valid(self):
        self.assertTrue(all("lat" in v or v.get("skip") for v in saved.fixes("venues").values()))
        self.assertTrue(all(f.get("fix") for f in saved.fixes("films").values()))


class Translations(unittest.TestCase):
    def test_characters_the_model_does_not_know(self):
        self.assertEqual(translate.plain("15:30 – Zwijgen | Plein ‘40"), "15:30 - Zwijgen, Plein '40")
        self.assertEqual(translate.plain("📍 Dam, 🕰️ 18:00"), "Dam, 18:00")

    def test_rows_of_dots_are_not_kept(self):
        self.assertTrue(translate.broken("Flags . . . . ."))
        self.assertFalse(translate.broken("Wait... what? At 14.30."))


if __name__ == "__main__": unittest.main()
