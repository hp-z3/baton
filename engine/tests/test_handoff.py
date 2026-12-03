"""Round-trip handoff tests across all writers. Each test writes real sessions and ALWAYS deletes them afterwards."""
import itertools, unittest
from engine.plugins.opencode import adapter as opencode, writer as opencode_writer
from engine.plugins.dsh import adapter as dsh, writer as dsh_writer
from engine.plugins.workbuddy import adapter as workbuddy, writer as workbuddy_writer

READ = {"opencode": opencode, "dsh": dsh, "workbuddy": workbuddy}
WRITE = {"opencode": opencode_writer, "dsh": dsh_writer, "workbuddy": workbuddy_writer}


def _pick(agent):
    """A small-but-real session with at least one tool call, for fast tests."""
    best = None
    for m in READ[agent].list_sessions(60):
        if 4 <= m.message_count <= 40:
            s = READ[agent].load(m.session_id)
            if any(b.kind == "tool" for x in s.messages for b in x.blocks):
                return s
            best = best or s
    return best


def _stats(s):
    tools = [b.tool for m in s.messages for b in m.blocks if b.kind == "tool"]
    texts = [b.text for m in s.messages for b in m.blocks if b.kind == "text"]
    return {"users": sum(1 for m in s.messages if m.role == "user"), "tools": len(tools),
            "tool_out": sum(1 for t in tools if t.output), "text": len(texts)}


class Handoff(unittest.TestCase):
    def test_all_pairs_native(self):
        for src, dst in itertools.permutations(READ, 2):
            with self.subTest(src=src, dst=dst):
                s = _pick(src)
                self.assertIsNotNone(s, f"no sample in {src}")
                r = WRITE[dst].write(s, mode="native", title_prefix="[test] ", make_backup=False)
                try:
                    back = READ[dst].load(r["id"])
                    a, b = _stats(s), _stats(back)
                    self.assertEqual(a["users"], b["users"])
                    self.assertEqual(a["tools"], b["tools"])
                    self.assertEqual(a["tool_out"], b["tool_out"])
                finally:
                    WRITE[dst].delete(r["id"])

    def test_inject_fallback(self):
        for dst in WRITE:
            with self.subTest(dst=dst):
                s = _pick("dsh")
                r = WRITE[dst].write(s, mode="inject", title_prefix="[test] ", make_backup=False)
                try:
                    back = READ[dst].load(r["id"])
                    self.assertEqual(sum(1 for m in back.messages if m.role == "user"), 1)
                finally:
                    WRITE[dst].delete(r["id"])


if __name__ == "__main__":
    unittest.main()
