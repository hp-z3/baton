"""DSH handoffs must be listed in DSH's workspace registry. Runs on temporary copies of DSH's files only."""
import json, os, shutil, tempfile, unittest
from engine import paths
from engine.uir import Session, SessionMeta, Message, Block
from engine.writers import dsh_writer as w


def _read(path):
    with open(path, encoding="utf8") as f:
        return json.load(f)


def _write(path, data):
    with open(path, "w", encoding="utf8") as f:
        json.dump(data, f)


def _session(cwd):
    meta = SessionMeta(source="opencode", session_id="x", title="t", cwd=cwd, created_ms=1, updated_ms=1)
    return Session(meta=meta, messages=[Message("user", [Block("text", "hello")], 1),
                                        Message("assistant", [Block("text", "hi")], 2, model="m", provider="p")])


class Registry(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.cwd = os.path.join(self.tmp, "project")
        os.makedirs(self.cwd)
        self.reg = os.path.join(self.tmp, "workspace.json")
        w.ROOT = os.path.join(self.tmp, "sessions")
        os.makedirs(w.ROOT)
        w.WORKSPACES = self.reg
        w.BACKUP_DIR = os.path.join(self.tmp, "backups")
        reg = {"unit": {"name": "workspace", "version": 2},
               "global": {"initialized": True, "workspaceIds": [], "archivedSessionIds": [], "pinnedSessionIds": []},
               "tables": {"workspaces": {}}}
        _write(self.reg, reg)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _listed(self, sid):
        reg = _read(self.reg)
        return [v["path"] for v in reg["tables"]["workspaces"].values() if sid in v["sessionIds"]]

    def test_write_registers_under_matching_workspace(self):
        res = w.write(_session(self.cwd), mode="native", cwd=self.cwd, make_backup=False, title_prefix="[from opencode] ")
        self.assertEqual(self._listed(res["id"]), [os.path.realpath(self.cwd)])

    def test_first_zstd_frame_is_exactly_the_header_line(self):
        """DSH lists a session from its first zstd frame alone; a single-frame log is treated as corrupt and skipped."""
        import subprocess
        res = w.write(_session(self.cwd), mode="native", cwd=self.cwd, make_backup=False)
        data = open(os.path.join(res["path"], "session.v4.jsonl.zstd"), "rb").read()
        second = data.find(b"\x28\xb5\x2f\xfd", 4)
        self.assertGreater(second, 0, "log must have more than one frame")
        first = subprocess.run(["zstd", "-dc"], input=data[:second], capture_output=True, check=True).stdout
        self.assertEqual(first.count(b"\n"), 1)
        self.assertTrue(first.endswith(b"\n"))
        self.assertEqual(json.loads(first)["type"], "session")
        whole = subprocess.run(["zstd", "-dc"], input=data, capture_output=True, check=True).stdout
        self.assertGreater(whole.count(b"\n"), 1)

    def test_new_workspace_created_for_unknown_directory(self):
        res = w.write(_session(self.cwd), mode="native", cwd=self.cwd, make_backup=False)
        reg = _read(self.reg)
        self.assertEqual(len(reg["global"]["workspaceIds"]), 1)

    def test_missing_directory_is_refused_without_writing(self):
        with self.assertRaises(ValueError):
            w.write(_session(self.cwd), cwd=os.path.join(self.tmp, "nope"), make_backup=False)
        self.assertEqual(os.listdir(w.ROOT), [])

    def test_uninitialised_registry_is_refused_without_writing(self):
        reg = _read(self.reg); reg["global"]["initialized"] = False; _write(self.reg, reg)
        with self.assertRaises(RuntimeError):
            w.write(_session(self.cwd), cwd=self.cwd, make_backup=False)
        self.assertEqual(os.listdir(w.ROOT), [])

    def test_delete_unregisters(self):
        res = w.write(_session(self.cwd), cwd=self.cwd, make_backup=False)
        w.delete(res["id"])
        self.assertEqual(self._listed(res["id"]), [])


if __name__ == "__main__":
    unittest.main()
