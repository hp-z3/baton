import json, subprocess, sys, os, unittest
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def cli(*args):
    r = subprocess.run([sys.executable, "-m", "engine.cli", *args], cwd=ROOT, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


class T(unittest.TestCase):
    def test_list_all(self):
        rows = cli("list", "--limit", "5")
        self.assertTrue(rows)
        self.assertTrue({r["source"] for r in rows} <= {"opencode", "dsh", "workbuddy", "antigravity"})

    def test_opencode_v2_has_content(self):
        rows = cli("list", "--agent", "opencode", "--limit", "5")
        s = cli("show", "opencode", rows[0]["session_id"])
        kinds = {b["kind"] for m in s["messages"] for b in m["blocks"]}
        self.assertIn("text", kinds)

    def test_workbuddy_show(self):
        rows = cli("list", "--agent", "workbuddy", "--limit", "1")
        s = cli("show", "workbuddy", rows[0]["session_id"])
        self.assertTrue(s["messages"])

    def test_dsh_filters_system_messages(self):
        rows = cli("list", "--agent", "dsh", "--limit", "3")
        s = cli("show", "dsh", rows[0]["session_id"])
        for m in s["messages"]:
            for b in m["blocks"]:
                self.assertNotIn("<system-reminder>", b.get("text", "")[:20])

    def test_antigravity_show(self):
        rows = cli("list", "--agent", "antigravity", "--limit", "50")
        self.assertTrue(rows)
        best = max(rows, key=lambda r: r["message_count"])
        s = cli("show", "antigravity", best["session_id"])
        kinds = {b["kind"] for m in s["messages"] for b in m["blocks"]}
        self.assertIn("text", kinds)
        self.assertNotIn(".gemini", s["meta"]["cwd"])

    def test_list_count_is_user_turns(self):
        for agent in ("opencode", "dsh", "workbuddy", "antigravity"):
            rows = [r for r in cli("list", "--agent", agent, "--limit", "40") if 1 <= r["message_count"] <= 30][:3]
            for r in rows:
                s = cli("show", agent, r["session_id"])
                users = sum(1 for m in s["messages"] if m["role"] == "user")
                self.assertEqual(r["message_count"], users, f"{agent} {r['session_id']}")

    def test_opencode_show(self):
        rows = cli("list", "--agent", "opencode", "--limit", "1")
        s = cli("show", "opencode", rows[0]["session_id"])
        self.assertIn("messages", s)


if __name__ == "__main__":
    unittest.main()
