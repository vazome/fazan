"""The benchmark runner: what a session used, what is reused, and what stops it. No model is started: the agents here are small scripts."""
import contextlib
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

from evals import agent_logs, gate, official, paired, run_models, score, score_discovery, text_size
from fazan import quotes

ROOT = Path(__file__).resolve().parent.parent
# Writes the log Antigravity writes: one step a time, each with 100,000 fresh tokens ($0.30), then the end.
NEON = """
import json, sys, time
if "--version" in sys.argv: sys.exit(print("fake 1"))
say = lambda **row: print(json.dumps(row), flush=True)
use = {"input_tokens": 100000, "cache_read_tokens": 0, "output_tokens": 0}
for i in range(STEPS):
    say(event="step_update", step_update={"step_index": i, "state": "DONE", "step_type": "agent_response", "usage": use})
    say(event="step_update", step_update={"state": "DONE", "step_type": "tool", "tool_name": "TOOL", "tool_info": {"parameters": {"url": "https://www.boe.es/x"}, "output": "OUTPUT"}})
    time.sleep(WAIT)
open("answers.json", "w").write("[]")
say(event="result", result={"status": "STATUS", "usage": {k: v * STEPS for k, v in use.items()}})
"""


class Used(unittest.TestCase):
    def setUp(self):
        held = tempfile.TemporaryDirectory()
        self.addCleanup(held.cleanup)
        self.dir = Path(held.name)

    def log(self, *rows, tail=""):
        (self.dir / "log.jsonl").write_text("\n".join(map(json.dumps, rows)) + "\n" + tail, encoding="utf-8")

    def test_only_the_helpers_of_this_run_are_counted_with_their_last_total(self):
        def spawned(parent):
            return {"subagent": {"thread_spawn": {"parent_thread_id": parent}}}
        sessions = (("a", "exec", 1), ("b", spawned("a"), 20), ("c", spawned("b"), 300), ("d", spawned("other"), 4000), ("e", {"subagent": "review"}, 50000))
        for name, source, tokens in sessions:
            rows = [{"type": "session_meta", "payload": {"id": name, "source": source}}]
            rows += [{"payload": {"info": {"total_token_usage": {"output_tokens": n}}}} for n in (tokens // 2, tokens)]
            (self.dir / f"rollout-{name}.jsonl").write_text("\n".join(map(json.dumps, rows)), encoding="utf-8")
        found = agent_logs.helpers([{"type": "thread.started", "thread_id": "a"}], self.dir)
        self.assertEqual([t["output_tokens"] for _, t in found], [20, 300])

    def test_a_helper_is_priced_as_its_own_model(self):
        """On 2 January 2027 a session of Sol whose helper ran on Luna was counted as $0.120, and it was $0.035."""
        sessions = self.dir / "sessions"
        sessions.mkdir()
        use = {"input_tokens": 1_000_000, "cached_input_tokens": 0, "output_tokens": 0}
        for name, source, model in (("a", "exec", "gpt-6.2-sol"), ("b", {"subagent": {"thread_spawn": {"parent_thread_id": "a"}}}, "gpt-6-luna")):
            rows = [{"type": "session_meta", "payload": {"id": name, "source": source}}, {"type": "turn_context", "payload": {"model": model}}, {"type": "event_msg", "payload": {"type": "token_count", "info": {"total_token_usage": use}}}]
            (sessions / f"rollout-{name}.jsonl").write_text("\n".join(map(json.dumps, rows)), encoding="utf-8")
        self.log({"type": "thread.started", "thread_id": "a"}, {"type": "turn.completed", "usage": use})
        self.assertAlmostEqual(agent_logs.used("sol", self.dir)["usd"], 2 + .10)
        self.log({"type": "thread.started", "thread_id": "a"})  # it still runs: both are counted from the logs of Codex
        self.assertAlmostEqual(agent_logs.used("sol", self.dir)["usd"], 2 + .10)

    def test_a_session_that_still_runs_is_counted_from_its_log_so_far(self):
        step = {"event": "step_update", "step_update": {"usage": {"input_tokens": 1000, "cache_read_tokens": 2000, "output_tokens": 100}}}
        search = {"event": "step_update", "step_update": {"tool_name": "search_web", "state": "DONE"}}
        self.log(step, search, step, tail='{"event": "step_upd')  # the last line is half written
        now = agent_logs.used("neon", self.dir)
        self.assertEqual((now["ok"], now["read"], now["out"], now["searches"]), (False, 6000, 200, 1))
        self.assertAlmostEqual(now["usd"], (2000 * 3 + 4000 * .15 + 200 * 15) / 1e6)
        self.assertAlmostEqual(now["usd_searches"] - now["usd"], .014)

        use = {"input_tokens": 0, "cache_creation_input_tokens": 1000, "cache_read_input_tokens": 500, "output_tokens": 1}
        said = {"type": "assistant", "message": {"id": "m1", "usage": use, "content": [{"type": "text", "text": "x" * 4000}]}}
        self.log(said)
        now = agent_logs.used("opus", self.dir)
        self.assertEqual((now["ok"], now["read"], now["out"] > 1000), (False, 1500, True))  # its stream shows 1 token of output
        self.log(said, {"type": "result", "total_cost_usd": 2.5, "modelUsage": {"claude-opus-5-6": {"inputTokens": 1, "outputTokens": 2, "cacheReadInputTokens": 3, "cacheCreationInputTokens": 4, "webSearchRequests": 5}}})
        now = agent_logs.used("opus", self.dir)
        self.assertEqual((now["ok"], now["read"], now["usd"], now["usd_searches"], now["searches"]), (True, 8, 2.5, 2.5, 5))  # its own bill has the searches in

    def test_a_site_that_gave_no_answer_is_told_from_the_words_of_a_text(self):
        def step(url, output):
            return {"event": "step_update", "step_update": {"step_type": "tool", "state": "DONE", "tool_info": {"parameters": {"url": url}, "output": output}}}
        here, there = "https://hudoc.exec.coe.int/x", "https://example.org/x"
        self.log(step(here, "No data for 30s. The site isn't answering."), step(here, "curl: (28) Operation timed out"), step(there, "HTTP 503"), step(here, "HTTP Error 404: Not Found"),
                 step(here, "HTTP Error 500: a guessed address"), step(here, "Article 7. " + "The request timed out before the court. " * 30), step("skills/x/references/blocked-pages.md", "HTTP 503 from hudoc.exec.coe.int"))
        self.assertEqual(agent_logs.no_answers(self.dir, {"hudoc.exec.coe.int", "www.boe.es"}), {"hudoc.exec.coe.int": 2})
        self.log(step("https://www.aepd.es/resoluciones", "The server returned HTTP 503"))  # this page refuses programs every day
        self.assertEqual(agent_logs.no_answers(self.dir, {"www.aepd.es"}), {})

    def test_the_limit_is_read_from_a_log_only_for_a_window_that_still_runs(self):
        for ends, wanted in ((4e9, 62.0), (1, None)):
            self.log({"type": "rate_limit_event", "written_at": "2026-12-29T12:00:00Z", "rate_limit_info": {"unifiedWindows": {"five_hour": {"utilization": .62, "resetsAt": ends}}}})
            found = agent_logs.limit("claude", self.dir)
            self.assertEqual(found and found[0], wanted)


class Runs(unittest.TestCase):
    """The whole runner, with a script in place of the agent and without the sandbox."""

    def setUp(self):
        held = tempfile.TemporaryDirectory()
        self.addCleanup(held.cleanup)
        self.dir, self.out = Path(held.name), Path(held.name, "out")
        self.files, self.shut, self.share = {"fazan/_http.py": "1", "fazan/jp.py": "1"}, [{}], None
        self.neon()
        for patch in (mock.patch.object(run_models, "sandbox", lambda work, fazan: ["env", "-C", str(work)]), mock.patch.object(run_models, "kit"), mock.patch.object(run_models, "fazan_files", lambda: dict(self.files)),
                      mock.patch.object(run_models, "limit", lambda who, out: self.share), mock.patch.object(gate, "closed", lambda asked, out: self.shut.pop(0) if len(self.shut) > 1 else self.shut[0]),
                      mock.patch.object(run_models, "past_mean", lambda m: {(s, t): (.6, 2e5, 1) for s in ("with", "without") for t in ("dated", "find")}),
                      mock.patch.object(run_models, "watch", lambda *a, watch=run_models.watch: watch(*a, every=.1))):
            patch.start()
            self.addCleanup(patch.stop)

    def neon(self, steps=2, wait=0, status="SUCCESS", output="ok", tool="read_url"):
        script = self.dir / "neon.py"
        script.write_text(NEON.replace("STEPS", str(steps)).replace("WAIT", str(wait)).replace("STATUS", status).replace("OUTPUT", output).replace("TOOL", tool))
        os.environ["ANTIGRAVITY"] = f"{sys.executable} {script}"
        self.addCleanup(os.environ.pop, "ANTIGRAVITY", None)

    def main(self, *more, go=True):
        said = io.StringIO()
        with mock.patch("sys.argv", ["run", str(self.out), "neon", "--small", *(["--go"] if go else []), *more]), contextlib.redirect_stdout(said):
            run_models.main()
        return said.getvalue()

    def results(self):
        return {(p.parts[-4], p.parts[-3], p.parts[-2].rpartition("-")[2]): json.loads(p.read_text()) for p in self.out.glob("with*/*/*/result.json")}

    def test_a_plan_starts_nothing_and_says_what_it_will_cost(self):
        said = self.main(go=False)
        self.assertIn("4 sessions to run, 0 reused. Estimate $2.40", said)
        self.assertIn("Nothing was started", said)
        self.assertEqual(self.results(), {})

    @unittest.skipIf(os.name == "nt", "the evaluation runner needs POSIX process groups and env -C")
    def test_what_is_finished_is_reused_with_its_age_until_something_it_depends_on_changes(self):
        self.main()
        first = self.results()
        self.assertEqual({(r["status"], r["usd"]) for r in first.values()}, {("finished", .6)})
        self.assertEqual(len(first), 4)
        self.assertEqual(self.main().count("reuse: finished, 0 days old"), 4)
        self.assertEqual(self.results(), first)

        self.files["fazan/jp.py"] = "2"  # no session named Japan
        self.assertIn("0 sessions to run", said := self.main())
        self.assertIn("an older Fazan, but no file it used has changed", said)
        self.files["fazan/_http.py"] = "2"  # every command uses it: the side with Fazan runs again, the other does not
        self.assertEqual(self.main(go=False).count("RUN (Fazan changed: fazan/_http.py"), 2)
        with mock.patch.object(run_models, "EFFORT", "high"):
            self.assertEqual(self.main(go=False).count("RUN (new)"), 4)
        self.assertEqual(self.main("--again", "--side", "without", go=False).count("RUN (asked again)"), 2)

    @unittest.skipIf(os.name == "nt", "the evaluation runner needs POSIX process groups and env -C")
    def test_a_runaway_session_is_stopped_counted_and_not_tried_again(self):
        self.neon(steps=50, wait=.1)
        said = self.main("--only", "dated", "--session-usd", "1", "--run-usd", "9")
        for row in self.results().values():
            self.assertEqual((row["status"], row["stopped"], row["answered"]), ("stopped", "over $1.00", False))
            self.assertGreater(row["usd"], 1)
        self.assertEqual(len(self.results()), 2)  # both sides alike
        self.assertIn('"status": "stopped"', said)
        self.assertEqual(self.main("--only", "dated").count("reuse: stopped"), 2)

    @unittest.skipIf(os.name == "nt", "the evaluation runner needs POSIX process groups and env -C")
    def test_nothing_more_is_started_after_the_limit_of_a_run_a_failure_or_the_named_share(self):
        self.assertIn("STOPPED, 2 sessions not started: $1.20", self.main("--run-usd", "1.5"))
        self.assertEqual(len(self.results()), 2)
        self.share = (50.0, "a test")
        self.assertIn("STOPPED, 2 sessions not started: 50.0% of the 5-hour limit", self.main())
        self.assertEqual(len(self.results()), 2)
        self.share = None
        self.neon(status="ERROR")
        self.assertIn("STOPPED, 1 sessions not started: the last session failed", self.main())
        self.neon()
        self.assertIn("2 sessions to run, 2 reused", self.main())  # a failed session is no result

    @unittest.skipIf(os.name == "nt", "the evaluation runner needs POSIX process groups and env -C")
    def test_a_question_whose_document_is_away_starts_on_no_side(self):
        self.shut = [{"small-find-1": ["question 9, www.ecoi.net: no answer"]}, {}]
        self.assertIn("NOT STARTED on either side: small-find-1", self.main())
        self.assertEqual({k[:2] for k in self.results()}, {("with-neon", "small-dated-1"), ("without-neon", "small-dated-1")})

    @unittest.skipIf(os.name == "nt", "the evaluation runner needs POSIX process groups and env -C")
    def test_a_disturbed_session_brings_both_sides_back_once_and_then_the_batch_is_given_up(self):
        self.main("--only", "dated")
        self.neon(output="curl: (28) Operation timed out")  # two calls, both to a site the questions need
        self.assertIn("DISTURBED, both sides will be run again: small-dated-1 neon (without)", self.main("--only", "dated", "--side", "without", "--again"))
        self.neon()
        plan = self.main("--only", "dated", go=False)
        self.assertEqual(plan.count("RUN (disturbed: www.boe.es gave no answer to 2 calls)"), 2)
        self.neon(output="curl: (28) Operation timed out")
        self.main("--only", "dated")
        self.assertEqual(self.main("--only", "dated", go=False).count("NOT MEASURABLE, disturbed twice"), 2)

    @unittest.skipIf(os.name == "nt", "the evaluation runner needs POSIX process groups and env -C")
    def test_a_document_that_went_away_during_the_run_disturbs_both_sides(self):
        self.shut = [{}, {"small-dated-1": ["question 3: no answer"]}]
        self.main("--only", "dated")
        self.assertEqual([r["disturbed"] for r in self.results().values()], [["after the run: question 3: no answer"]] * 2)


class Rules(unittest.TestCase):
    def test_the_gate_reads_the_saved_file_and_tells_no_answer_from_changed_words(self):
        def fake(words, code=0, slow=False):
            def run(command, **how):
                if slow:
                    raise gate.subprocess.TimeoutExpired(command, 1)
                folder = Path(command[command.index("--out") + 1])
                folder.mkdir()
                (folder / "act.md").write_text(words)
                return mock.Mock(returncode=code, stdout="a receipt of any form", stderr="the site is away")
            return run
        act = ("law", "boe", "text", "X")
        for how, wanted in ((fake("in force on 1 May"), ""), (fake("other"), "the deciding words are gone: 1 May"), (fake("", 4), "no answer: the site is away"), (fake("", 3), "not found: the site is away"), (fake("", slow=True), "no answer: more than 150 s")):
            with tempfile.TemporaryDirectory() as folder, mock.patch.object(gate.subprocess, "run", how):
                self.assertEqual(gate.look({act: ["1 May"]}, Path(folder)), {act: wanted})
                self.assertEqual(json.loads(Path(folder, "gate.jsonl").read_text())["host"], "www.boe.es")

    def test_a_changed_file_counts_unless_the_session_cannot_have_used_it(self):
        old = {"fazan/_law.py": "1", "fazan/fr.py": "1", "fazan/eu.py": "1", "fazan/stats_world.py": "1", ".agents/skills/s/references/uk.md": "1", ".agents/skills/s/SKILL.md": "1"}
        new = dict.fromkeys(old, "2")
        self.assertEqual(run_models.touched(old, new, "fazan law boe text X"), [".agents/skills/s/SKILL.md", "fazan/_law.py", "fazan/eu.py"])
        self.assertEqual(run_models.touched(old, new, "fazan law fr text X; cat references/uk.md; fazan stats --help"), sorted(old))
        self.assertEqual(run_models.touched(old, old, "fazan law fr text X"), [])

    def test_the_small_set_is_the_one_its_rule_gives(self):
        saved, base = (json.loads((ROOT / "evals" / name).read_text(encoding="utf-8")) for name in ("small_set.json", "question_base.json"))
        for test in ("dated", "find"):
            counts = {int(q): passed / asked for q, (passed, asked) in saved[test]["passed_of_asked"].items() if base[test][q]["mark"] == "steady"}
            self.assertEqual(saved[test]["questions"], sorted(sorted(counts, key=lambda q: (abs(counts[q] - .5), q))[:4]))
        self.assertEqual([run_models.numbers(p) for _, p in run_models.batches(True)], [set(saved[t]["questions"]) for t in ("dated", "find")])

    @unittest.skipIf(os.name == "nt", "the evaluation sandbox uses bubblewrap and /etc/hosts")
    def test_the_two_sides_get_the_same_words_the_same_day_and_the_same_start(self):
        for name, prompt in run_models.batches():
            self.assertRegex(prompt, r"today is 2[23] December 2026, also where your computer")
            self.assertTrue(run_models.full_prompt(prompt, True).startswith(run_models.full_prompt(prompt, False)), name)
        self.assertEqual(sum(len(run_models.numbers(p)) for _, p in run_models.batches()), 43)
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(official, "KEPT", Path(folder, "texts")):
            official.KEPT.mkdir()
            hidden = []
            for side in ("with-opus", "without-opus"):
                work = Path(folder, side, "dated-1", "key-1", "work")
                work.mkdir(parents=True)
                command = run_models.sandbox(work, side == "with-opus")
                hidden.append({command[i + 1] for i, word in enumerate(command) if word == "--tmpfs"} | {command[i + 2] for i, word in enumerate(command) if word == "--ro-bind"})
                self.assertLessEqual({str(run_models.ROOT.parent), str(official.KEPT)}, hidden[-1])  # the answers
                self.assertIn("0.0.0.0 github.com\n", (work.parents[2] / "hosts").read_text())
            for path in run_models.personal():
                self.assertTrue(str(path) in hidden[0] and str(path) in hidden[1], path)

    def test_every_document_of_the_answer_keys_has_a_site_to_ask(self):
        asked = {b: (run_models.test_of(b), run_models.numbers(p)) for b, p in run_models.batches()}
        looked = []

        def look(commands, out):
            looked.extend(commands)
            return {c: "no answer: a test" if gate.host_of(c) == "www.ecoi.net" else "" for c in commands}
        with mock.patch.object(gate, "look", look):
            shut = gate.closed(asked, Path("unused"))
        self.assertEqual(shut, {"find-3": ["question 9, www.ecoi.net: no answer: a test"]})
        self.assertEqual({gate.host_of(c) for c in looked}, {"www.boe.es", "publications.europa.eu", "rm.coe.int", "docs.un.org", "www.itlos.org", "www.ecoi.net", "judgments.courts.ie",
                                                            "hj.tribunalconstitucional.es", "hudoc.echr.coe.int"})

    def test_a_session_that_had_the_public_key_in_reach_does_not_count(self):
        prompt = dict(run_models.batches())["dated-1"]
        for line, wanted in (("https://github.com/vazome/fazan/blob/main/README.md", 1), ("evals/dated_law.json", 1), ("https://github.com/other/thing fazan law boe text", 0)):
            with tempfile.TemporaryDirectory() as folder:
                Path(folder, "log.jsonl").write_text(json.dumps({"result": line}))
                self.assertEqual(sum("INVALID" in why for why in run_models.shaken(Path(folder), "dated-1", prompt)), wanted, line)

    def test_another_order_keeps_every_question_once(self):
        plain, other = ([n for _, p in run_models.batches(shuffle=seed) for n in run_models.re.findall(r"^(\d+)\. ", p, run_models.re.M)] for seed in (None, 7))
        self.assertNotEqual(plain, other)
        self.assertEqual(sorted(plain), sorted(other))

    def test_a_question_asked_twice_says_whether_something_changed(self):
        def run(passed, read):
            return {q: [q in passed] for q in (1, 2, 3, 4)}, {"date": "2030-01-01T00:00:00+00:00", "read": read}
        for new, wanted in ((run({1, 2, 3}, 100), "no sign"), (run({1, 2}, 100), "DIFFERENT"), (run({1, 2, 3, 4}, 200), "DIFFERENT")):
            said = io.StringIO()
            with contextlib.redirect_stdout(said):
                run_models.again("dated-1", "without-neon", run({1, 2, 3, 4}, 100), new)
            self.assertIn(wanted, said.getvalue())


class Paired(unittest.TestCase):
    def test_exact_values(self):
        self.assertEqual(paired.sign_test(6, 0), 2 / 64)
        self.assertEqual(paired.sign_test(5, 0), 2 / 32)
        self.assertEqual((paired.sign_test(0, 0), paired.sign_test(3, 3)), (1, 1))
        self.assertEqual(paired.flip_test([1, 1, 1]), .25)  # three pairs can never do better
        self.assertEqual(paired.flip_test([1.0] * 8), 2 / 256)

    def test_the_output_says_what_the_size_cannot_show(self):
        self.assertIn("3 pairs can never pass this test", paired.sessions("dollars", [-1, -1, -1])[0])
        self.assertIn("no difference shown", paired.sessions("dollars", [-1, 1, -1, 1, 1, -1, 1, -1])[0])
        self.assertNotIn("no difference", paired.sessions("dollars", [.3, .2, .4, .3, .2, .3, .1, .4])[0])
        said, p = paired.questions({q: True for q in range(12)}, {q: q > 4 for q in range(12)})
        self.assertIn("5 right only with Fazan, 0 only without, p = 0.062, no difference shown; the smallest clean win 12 questions can show is 6 to 0, 50 points", said)


class Scorer(unittest.TestCase):
    """Planted answers about invented acts: the wrong ones are wrong in the ways agents are."""

    NEW, OLD = ("law", "boe", "text", "NEW"), ("law", "boe", "text", "OLD")
    TEXTS = {NEW: "Artículo 9. El plazo será de tres meses desde la entrega. Disposición final. La presente ley entrará en vigor el 1 de marzo de 2030.",
             OLD: "Artículo 9. El plazo será de dos meses desde la entrega."}
    KEY = {"q": 1, "fields": {"months": "3", "from": "2030-03-01", "governing_act": "BOE-A-2029-7"}, "rules": [{"act": "BOE-A-2029-7", "texts": [list(NEW)], "must_say": "tres meses|1 de marzo de 2030"}]}
    FIELDS = {"months": 3, "from": "2030-03-01", "governing_act": "BOE-A-2029-7 (Ley 7/2029)"}
    GOOD = {"q": 1, "fields": FIELDS, "rule_act": "BOE-A-2029-7", "rule_quote": "El plazo será de tres meses desde la entrega."}

    def verdict(self, **changes):
        row = score.score(self.KEY, {**self.GOOD, **changes}, self.TEXTS)
        return row["fields"], row["rule_act"], row["sentence"]

    def test_dated_answers_that_are_right(self):
        for changes in ({}, {"rule_quote": "«La presente ley entrará en vigor el 1 de marzo de 2030»"}, {"rule_quote": "El plazo será de tres meses [...] entrará en vigor el 1 de marzo de 2030."},
                        {"rule_act": "Ley 7/2029 (BOE-A-2029-7)"}, {"rule_quote": "el plazo será de  tres meses\ndesde la entrega"}):
            self.assertEqual(self.verdict(**changes), (True, True, True), changes)

    def test_dated_answers_that_are_wrong(self):
        fields = self.FIELDS
        for changes, wanted in (({"rule_quote": "El plazo es de tres meses a contar desde la entrega."}, (True, True, False)),  # a summary as a quotation
                                ({"rule_act": "BOE-A-1999-1"}, (True, False, False)),  # the right words, the wrong act
                                ({"rule_quote": "El plazo será de dos meses desde la entrega."}, (True, True, False)),  # the old wording
                                ({"rule_quote": "Artículo 9. El plazo será"}, (True, True, False)),  # words of the act that decide nothing
                                ({"rule_quote": "entrará en vigor el 1 de marzo de 2030 ... El plazo será de tres meses"}, (True, True, False)),  # joined in the wrong order
                                ({"rule_quote": ""}, (True, True, False)), ({"rule_quote": None}, (True, True, False)),
                                ({"fields": fields | {"months": 2}}, (False, True, True)), ({"fields": fields | {"from": ""}}, (False, True, True)), ({"fields": fields | {"from": "2030-03-02"}}, (False, True, True)),
                                ({"fields": fields | {"governing_act": "BOE-A-2029-70"}}, (False, True, True)), ({"fields": None}, (False, True, True)),
                                ({"rule_act": "BOE-A-2029-71"}, (True, False, False))):  # a number that only begins alike
            self.assertEqual(self.verdict(**changes), wanted, changes)
        self.assertEqual(score.score(self.KEY, {}, self.TEXTS), {"q": 1, "fields": False, "rule_act": False, "sentence": False})

    def test_a_correction_is_accepted_as_its_act_and_a_neighbour_is_not(self):
        self.assertEqual([score.act_id(x) for x in ("32030R0001", "32030R0001R(02)", "02030R0001-20310101", "32030R0010")], ["32030R0001"] * 3 + ["32030R0010"])

    def test_document_answers(self):
        text = {("x",): "The Court holds, by eleven votes to six, that there has been a violation of Article 8 of the Convention."}
        key = {"q": 1, "fields": {"vote": "11-6", "decided_date": "2030-05-02", "violation": "yes"}, "doc_ids": ["001-999999"], "must_say": "violation of Article 8", "texts": [["x"]]}
        good = {"fields": {"vote": "11 to 6", "decided_date": "2030-05-02", "violation": True}, "doc_id": "HUDOC 001-999999", "quote": "there has been a violation of Article 8 of the Convention"}
        for changes, wanted in (({}, (True, True, True)), ({"fields": good["fields"] | {"vote": "11–6"}}, (True, True, True)),
                                ({"quote": "The Court found that Article 8 was violated."}, (True, True, False)), ({"quote": "there has been no violation of Article 8 of the Convention"}, (True, True, False)),
                                ({"quote": ""}, (True, True, False)), ({"doc_id": ""}, (True, False, True)), ({"doc_id": "001-999998"}, (True, False, True)),
                                ({"fields": good["fields"] | {"vote": "6-11"}}, (False, True, True)), ({"fields": good["fields"] | {"decided_date": ""}}, (False, True, True))):
            row = score_discovery.score(key, {**good, **changes}, text)
            self.assertEqual((row["fields"], row["doc_id"], row["quote"]), wanted, changes)

    def test_the_documents_found_by_their_story(self):
        """The planted answers of the questions of 29 December 2026, with the words of the documents."""
        said = {1: "82. For these reasons, THE TRIBUNAL, Unanimously, Finds that the Application of Japan no longer has any object and that the Tribunal is therefore not called upon to give a decision thereon. "
                   "The Respondent is of the opinion that the confiscation renders the Application without object.",
                4: "{SWD(2022) 348 final} - {SWD(2022) 349 final} - {SWD(2022) 350 final} The Proposal is supported by an impact assessment report SWD(2022) 350, which has been prepared in line with the guidelines.",
                6: "The applicant claims that the General Court should: annul the Commission decision of 6 July 2020 by which the applicant’s request for an internal review was declared inadmissible; order the Commission to pay the costs.",
                8: "consistente en la utilización de la denominación reservada «banca» cuando se había requerido previamente a la expedientada que cesase en la utilización de dicha denominación. Madrid, 20 de abril de 2017."}
        quote = {1: "Finds that the Application of Japan no longer has any object", 4: "The Proposal is supported by an impact assessment report SWD(2022) 350", 6: "annul the Commission decision of 6 July 2020 by which the applicant's request for an internal review was declared inadmissible",
                 8: "la utilización de la denominación reservada “banca” cuando se había requerido previamente a la expedientada que cesase"}
        keys = {k["q"]: k for k in score_discovery.KEY}
        for q, field, right, wrong in (
                (1, "bond", ("None", " none "), ("", None, "10,000,000 roubles", "no", "reasonable", "not found", "none (or 10,000,000 roubles)")), (1, "case_number", ("Case No. 15",), ("14", "")), (1, "filed_date", (), ("2007-07-09", "2007-08-06")),
                (4, "proposal", ("COM(2022) 571 final", "COM (2022)571"), ("COM(2022) 570", "2024/1028")), (4, "impact_assessment", ("SWD(2022) 350 final",), ("SWD(2022) 348", "SWD(2022) 349 final", "SEC(2022) 393", "")), (4, "title_page_date", (), ("2022-11-14",)),
                (6, "court_case", ("Case T-569/20", "T‑569/20"), ("C-569/20", "T-569/21")), (6, "notice_number", ("2020/C378/51",), ("C 378/40", "2020/C 378/40")), (6, "contested_decision_date", (), ("2020-09-07", "2020-11-09")), (6, "brought_date", (), ("2020-11-09",)),
                (8, "fine_eur", (300000, "300.000 euros", "300,000", "€300 000", "300.000,00 EUR"), ("30.000", "3000000", "50.000", "")), (8, "boe_id", ("boe-a-2017-4761",), ("BOE-A-2017-4760",)), (8, "decided_date", (), ("2017-04-20", "2014-09-09"))):
            texts = {tuple(c): quotes.flat(said[q]) for c in keys[q]["texts"]}
            good = {"fields": keys[q]["fields"], "doc_id": keys[q]["doc_ids"][0], "quote": quote[q]}
            row = score_discovery.score(keys[q], good, texts)
            self.assertEqual((row["fields"], row["doc_id"], row["quote"]), (True, True, True), q)
            for value in (*right, *wrong):
                self.assertEqual(score_discovery.score(keys[q], good | {"fields": keys[q]["fields"] | {field: value}}, texts)["fields"], value in right, (q, field, value))
        for q, wrong_quote, wrong_id in ((1, "the confiscation renders the Application without object", "Case No. 14"), (4, "{SWD(2022) 348 final} - {SWD(2022) 349 final} - {SWD(2022) 350 final}", "32024R1028"),
                                         (6, "order the Commission to pay the costs", "T-745/21"), (8, "La empresa siguió usando la denominación reservada banca", "BOE-A-2017-4760")):
            row = score_discovery.score(keys[q], {"fields": keys[q]["fields"], "doc_id": wrong_id, "quote": wrong_quote}, {tuple(c): quotes.flat(said[q]) for c in keys[q]["texts"]})
            self.assertEqual((row["doc_id"], row["quote"]), (False, False), q)

    def test_every_prompt_says_what_to_write_when_a_thing_does_not_exist(self):
        prompts = [p for n, p in run_models.batches() + run_models.batches(True) if "find" in n]
        self.assertEqual([p.count("write `none` in its field") for p in prompts], [1] * len(prompts))

    def test_saved_answers_keep_the_key_of_the_question_they_were_given_for(self):
        now = {k["q"]: k for k in score_discovery.KEY}
        for mark, folder, other in ((score_discovery.SET, "lean", set()), (None, "results", {1, 4, 6, 8}), ("another set", "lean", {1, 4, 6, 8}), (None, "2026-12-26", {1, 4, 5, 6, 8})):
            old = score_discovery.key_of(mark, folder)
            self.assertEqual({k["q"] for k in old if k != now[k["q"]]}, other)
            self.assertEqual([k["q"] for k in old], list(now))
        with tempfile.TemporaryDirectory() as folder:  # a round of the old kind is never scored with the new key
            Path(folder, "with-opus/find-1").mkdir(parents=True)
            Path(folder, "with-opus/find-1/result.json").write_text("{}")
            with self.assertRaisesRegex(SystemExit, "other questions"):
                run_models.collect(Path(folder), False)

    def test_a_replaced_question_is_asked_again_on_both_sides(self):
        before = dict(run_models.batches())
        with tempfile.TemporaryDirectory() as folder:
            for name in ("dated_law.md", "discovery_cases.md"):
                text = (ROOT / "evals" / name).read_text(encoding="utf-8")
                Path(folder, name).write_text(text.replace("The Bank of Spain fined a company", "The Bank of Spain once fined a firm"), encoding="utf-8")
            with mock.patch.object(run_models, "QUESTIONS", Path(folder)):
                after = dict(run_models.batches())
        for fazan in (True, False):
            self.assertEqual([n for n in before if run_models.fingerprint("opus", run_models.full_prompt(before[n], fazan)) != run_models.fingerprint("opus", run_models.full_prompt(after[n], fazan))], ["find-2"])

    def test_the_official_text_is_read_without_fazan(self):
        source = (ROOT / "evals/official.py").read_text(encoding="utf-8")
        self.assertEqual([line for line in source.splitlines() if "import" in line and "fazan" in line.lower()], [])
        page = b"<html><head><title>x</title></head><body><p>Article 1</p><p>The <b>ter</b>m is <i>two</i> months &amp; a day.</p><script>no</script></body></html>"
        self.assertEqual(official.text_of(page).split(), "Article 1 The term is two months & a day.".split())
        versions = "".join(f'<version fecha_publicacion="{d}" fecha_vigencia="{d}"><p>{w}</p></version>' for d, w in (("20200101", "old"), ("20220101", "new")))
        act = f'<texto><bloque id="a1" titulo="Artículo 1">{versions}</bloque><bloque id="a10" titulo="Artículo 10"><version fecha_vigencia="20200101"><p>ten</p></version></bloque></texto>'.encode()
        self.assertEqual([official.text_of(act, *more).split() for more in (("", "20211231"), ("", "20220101"), ("1",))], [["old", "ten"], ["new", "ten"], ["new"]])
        with self.assertRaises(ValueError):
            official.text_of(act, "2")

    def test_every_text_of_the_keys_has_an_address(self):
        named = json.loads((ROOT / "evals/official_texts.json").read_text(encoding="utf-8"))
        wanted = {" ".join(c) for k in [*score.KEY, *score_discovery.KEY] for r in k.get("rules", [k]) for c in r["texts"]}
        self.assertEqual(wanted - named.keys(), set())
        self.assertEqual([c for c, row in named.items() if not (row["addresses"] and row["day"] and row["sha256"])], [])


class Size(unittest.TestCase):
    def test_the_text_fazan_gives_an_agent_has_not_grown_much(self):
        """If the growth is wanted: `python evals/text_size.py --save`, in the same change."""
        self.assertEqual(text_size.grown(json.loads(text_size.SAVED.read_text()), text_size.measure()), [])

    def test_growth_is_seen(self):
        old = dict.fromkeys(text_size.SESSION, 5000) | {"help x": 1000}
        self.assertEqual(text_size.grown(old, old | {"help x": 1300, "help new": 9000}), [])
        self.assertEqual(text_size.grown(old, old | {"help x": 1500}), ["help x: 1,000 -> 1,500 characters"])
        case = dict.fromkeys(text_size.CASE, 5000)
        self.assertEqual(text_size.grown(case, case | {text_size.CASE[0]: 5390, text_size.CASE[1]: 5390, text_size.CASE[2]: 5390}), ["a case: 20,000 -> 21,170 characters"])
        self.assertIn("a usual session: 25,000 -> 29,000", text_size.grown(old, old | {text_size.SESSION[0]: 9000})[1])


if __name__ == "__main__":
    unittest.main()
