"""Plugin registry: enabled state and manifest validation. Uses a temporary store and temporary plugin
roots, so it never writes the user's meta.db and never touches an agent's data."""
import io, json, os, shutil, tempfile, unittest
from contextlib import redirect_stdout

from engine import store, registry, cli


class _TempStore(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self._db = store.DB
        store.DB = os.path.join(self.tmp, "meta.db")

    def tearDown(self):
        store.DB = self._db
        shutil.rmtree(self.tmp, ignore_errors=True)


class Enabled(_TempStore):
    def test_first_run_defaults_to_detected(self):
        self.assertTrue(registry.first_run())
        for pid, s in registry.settings().items():
            self.assertFalse(s["chosen"])
            self.assertEqual(s["enabled"], registry.adapter(pid).available())

    def test_choice_overrides_detection_and_ends_first_run(self):
        store.set_plugin("dsh", False)
        self.assertFalse(registry.first_run())
        s = registry.settings()["dsh"]
        self.assertTrue(s["chosen"])
        self.assertFalse(s["enabled"])
        self.assertNotIn("dsh", registry.enabled_ids())

        store.set_plugin("dsh", True)
        self.assertIn("dsh", registry.enabled_ids())

    def test_reading_settings_does_not_create_table(self):
        registry.settings()
        self.assertNotIn("plugin", self._tables())

    def _tables(self):
        import sqlite3
        c = sqlite3.connect(store.DB)
        try:
            return {r[0] for r in c.execute("select name from sqlite_master where type='table'")}
        finally:
            c.close()

    def test_disabled_agent_is_refused_by_show(self):
        store.set_plugin("opencode", False)
        buf = io.StringIO()
        with redirect_stdout(buf), self.assertRaises(SystemExit) as cm:
            cli.cmd_show(type("A", (), {"agent": "opencode", "id": "x", "full": False})())
        self.assertEqual(cm.exception.code, 2)
        self.assertIn("not enabled", json.loads(buf.getvalue())["error"])


class About(_TempStore):
    def _tables(self):
        import sqlite3
        c = sqlite3.connect(store.DB)
        try:
            return {r[0] for r in c.execute("select name from sqlite_master where type='table'")}
        finally:
            c.close()

    def test_about_reports_facts_and_writes_no_settings(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            cli.cmd_about(None)
        d = json.loads(buf.getvalue())
        from engine import version
        self.assertEqual(d["version"], version.VERSION)
        self.assertEqual({p["id"] for p in d["plugins"]}, set(registry.manifests()))
        self.assertNotIn("plugin", self._tables(), "about only reads: the plugin table is created by 'plugins set'")


def _write_plugin(root, name, manifest, adapter=True, writer=False):
    d = os.path.join(root, name)
    os.makedirs(d)
    with open(os.path.join(d, "plugin.json"), "w", encoding="utf8") as f:
        json.dump(manifest, f)
    if adapter:
        open(os.path.join(d, "adapter.py"), "w").close()
    if writer:
        open(os.path.join(d, "writer.py"), "w").close()


GOOD = {"api": 1, "id": "good", "name": "Good", "color": "#000000", "aliases": [], "writable": False,
        "native": False, "backup": "none"}


class Discovery(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def test_bad_plugins_are_reported_and_skipped(self):
        _write_plugin(self.root, "good", GOOD)
        _write_plugin(self.root, "nofields", {"api": 1, "id": "nofields"})
        _write_plugin(self.root, "wrongapi", {**GOOD, "id": "wrongapi", "api": 99})
        _write_plugin(self.root, "wrongid", {**GOOD, "id": "other"})
        _write_plugin(self.root, "noadapter", {**GOOD, "id": "noadapter"}, adapter=False)
        _write_plugin(self.root, "nowriter", {**GOOD, "id": "nowriter", "writable": True})
        _write_plugin(self.root, "badbackup", {**GOOD, "id": "badbackup", "backup": "cloud"})
        os.makedirs(os.path.join(self.root, "__pycache__"))
        manifests, errors = registry.discover(self.root)
        self.assertEqual(list(manifests), ["good"])
        self.assertEqual(set(errors), {"nofields", "wrongapi", "wrongid", "noadapter", "nowriter", "badbackup"})


if __name__ == "__main__":
    unittest.main()
