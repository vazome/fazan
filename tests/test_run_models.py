"""The benchmark runner counts the tokens of helper agents, which a Codex run's own log leaves out."""
import json
from pathlib import Path
import tempfile
import unittest

from evals import run_models


class Helpers(unittest.TestCase):
    def test_only_the_helpers_of_this_run_are_counted_with_their_last_total(self):
        def spawned(parent):
            return {"subagent": {"thread_spawn": {"parent_thread_id": parent}}}
        sessions = (("a", "exec", 1), ("b", spawned("a"), 20), ("c", spawned("b"), 300), ("d", spawned("other"), 4000), ("e", {"subagent": "review"}, 50000))
        with tempfile.TemporaryDirectory() as folder:
            for name, source, tokens in sessions:
                rows = [{"type": "session_meta", "payload": {"id": name, "source": source}}]
                rows += [{"payload": {"info": {"total_token_usage": {"output_tokens": n}}}} for n in (tokens // 2, tokens)]
                Path(folder, f"rollout-{name}.jsonl").write_text("\n".join(map(json.dumps, rows)), encoding="utf-8")
            found = run_models.helpers([{"type": "thread.started", "thread_id": "a"}], Path(folder))
        self.assertEqual([t["output_tokens"] for t in found], [20, 300])


if __name__ == "__main__":
    unittest.main()
