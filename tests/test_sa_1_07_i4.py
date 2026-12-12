import asyncio
import json
import tempfile
import unittest
from pathlib import Path

import englishscript
from englishscript import EnglishError, compile_source, models, prove_source


def run_src(src, *, model=None, judge=None, judges=None, folder=None):
    out = []
    prog = compile_source(src, folder=folder)
    world = prog.run(out=out.append, model=model, judge=judge, judges=judges)
    return out, world


class ScriptedToolModel:
    def __init__(self, turns):
        self.turns = list(turns)
        self.seen_shapes = []
        self.seen_complaints = []

    def __call__(self, question, state, shape, complaint=None):
        json.dumps(shape)
        self.seen_shapes.append(shape)
        self.seen_complaints.append(complaint)
        if not self.turns:
            return "$10"
        nxt = self.turns.pop(0)
        return nxt(question, state, shape, complaint) if callable(nxt) else nxt


class TestSA107I4ToolCalling(unittest.TestCase):
    def test_version_1_7_0_and_header(self):
        ver = tuple(int(x) for x in englishscript.__version__.split("."))
        self.assertGreaterEqual(ver, (1, 7, 0))
        self.assertEqual(englishscript.SYNTAX_VERSION, englishscript.__version__)
        out, _ = run_src('EnglishScript 1.7.\nSay "ok".\n')
        self.assertEqual(out, ["ok"])

    def test_i4_canonical_workout_tool_call_and_json_contract(self):
        src = (
            "EnglishScript 1.7.\n"
            "To work out the shipping fee (USD) for a weight (number):\n"
            "  This value works only when the weight is at least 0.\n"
            "  The answer is $5 + $2 * the weight.\n"
            'Ask the model "Estimate total order cost for a 3-unit parcel."\n'
            "  and let quote (USD) be the reply\n"
            "  where quote is at least $5,\n"
            "  allowing up to 4 calls to:\n"
            "    Work out the shipping fee for a weight.\n"
            "Say quote.\n"
        )

        def turn2(q, st, shape, comp):
            hist = shape["tool_history"]
            self.assertEqual(len(hist), 1)
            self.assertEqual(hist[0]["result"], "$11")
            self.assertIsNone(hist[0]["error"])
            return "$11"

        m = ScriptedToolModel([
            {"tool_call": {"name": "work out the shipping fee", "args": {"weight": 3}}},
            turn2,
        ])
        out, world = run_src(src, model=m)
        self.assertEqual(out, ["$11"])
        self.assertEqual(len(m.seen_shapes), 2)
        self.assertEqual(m.seen_shapes[0]["max_tool_calls"], 4)
        self.assertEqual(m.seen_shapes[1]["max_tool_calls"], 3)
        self.assertTrue(world.tool_traces)
        self.assertEqual(world.tool_traces[-1]["tool_trace"][0]["result"], "$11")

    def test_i4_bad_args_precondition_and_unlisted_tool_errors(self):
        src = (
            "EnglishScript 1.7.\n"
            "To work out the shipping fee (USD) for a weight (number):\n"
            "  This value works only when the weight is at least 0.\n"
            "  The answer is $5 + $2 * the weight.\n"
            'Ask the model "Quote"\n'
            "  and let quote (USD) be the reply,\n"
            "  allowing up to 4 calls to:\n"
            "    Work out the shipping fee for a weight.\n"
            "Say quote.\n"
        )
        m = ScriptedToolModel([
            {"tool_call": {"name": "delete everything", "args": {}}},
            {"tool_call": {"name": "work out the shipping fee", "args": {"weight": -5}}},
            {"tool_call": {"name": "work out the shipping fee", "args": {"weight": "not-a-number"}}},
            "$15",
        ])
        out, _ = run_src(src, model=m)
        self.assertEqual(out, ["$15"])
        self.assertIn("not an allowed tool", m.seen_complaints[1])
        self.assertIn("rejected those arguments", m.seen_complaints[2])
        self.assertIsNotNone(m.seen_complaints[3])

    def test_i4_budget_exhausted_raises_model_budget(self):
        src = (
            "To work out the fee (USD) for a weight (number):\n"
            "  The answer is $5 + $2 * the weight.\n"
            'Ask the model "Quote"\n'
            "  and let quote (USD) be the reply,\n"
            "  allowing up to 2 calls to:\n"
            "    Work out the fee for a weight.\n"
            "Say quote.\n"
        )
        m = ScriptedToolModel([
            {"tool_call": {"name": "work out the fee", "args": {"weight": 1}}},
            {"tool_call": {"name": "work out the fee", "args": {"weight": 2}}},
            {"tool_call": {"name": "work out the fee", "args": {"weight": 3}}},
        ])
        with self.assertRaises(EnglishError) as ctx:
            run_src(src, model=m)
        self.assertEqual(ctx.exception.problem, "model budget")

        src_recover = (
            "To work out the fee (USD) for a weight (number):\n"
            "  The answer is $5 + $2 * the weight.\n"
            "Try:\n"
            '  Ask the model "Quote"\n'
            "    and let quote (USD) be the reply,\n"
            "    allowing up to 1 calls to:\n"
            "      Work out the fee for a weight.\n"
            "If that fails because of a model budget:\n"
            '  Say "caught budget".\n'
        )
        m2 = ScriptedToolModel([
            {"tool_call": {"name": "work out the fee", "args": {"weight": 1}}},
            {"tool_call": {"name": "work out the fee", "args": {"weight": 2}}},
        ])
        out2, _ = run_src(src_recover, model=m2)
        self.assertEqual(out2, ["caught budget"])

    def test_i4_compile_time_safety_refusals(self):
        bad_limit_0 = (
            "To work out the fee (USD) for a weight (number):\n"
            "  The answer is $5.\n"
            'Ask the model "Q" and let r (USD) be the reply, allowing up to 0 calls to:\n'
            "  Work out the fee for a weight.\n"
        )
        with self.assertRaises(EnglishError):
            compile_source(bad_limit_0)

        bad_limit_33 = (
            "To work out the fee (USD) for a weight (number):\n"
            "  The answer is $5.\n"
            'Ask the model "Q" and let r (USD) be the reply, allowing up to 33 calls to:\n'
            "  Work out the fee for a weight.\n"
        )
        with self.assertRaises(EnglishError):
            compile_source(bad_limit_33)

        bad_mutating_without_actor = (
            "Let counter be 0.\n"
            "To bump:\n"
            "  Add 1 to counter.\n"
            'Ask the model "Q" and let r (text) be the reply, allowing up to 2 calls to:\n'
            "  Bump.\n"
        )
        with self.assertRaises(EnglishError) as ctx:
            compile_source(bad_mutating_without_actor)
        self.assertEqual(ctx.exception.key, "authority")

        bad_private_return = (
            "A user has a private secret (text).\n"
            'There is a user called Ada whose secret is "s3cr3t".\n'
            "To work out the leaked (text):\n"
            "  The answer is Ada's secret.\n"
            'Ask the model "Q" and let r (text) be the reply, allowing up to 2 calls to:\n'
            "  Work out the leaked.\n"
        )
        with self.assertRaises(EnglishError) as ctx:
            compile_source(bad_private_return)
        self.assertEqual(ctx.exception.key, "privacy")

        bad_web_tool = (
            "Use the web library.\n"
            "To fetch rate, giving (text):\n"
            '  Ask the web for "https://example.test" and let t (text) be the reply.\n'
            "  The answer is t.\n"
            'Ask the model "Q" and let r (text) be the reply, allowing up to 2 calls to:\n'
            "  Fetch rate.\n"
        )
        with self.assertRaises(EnglishError) as ctx:
            compile_source(bad_web_tool)
        self.assertEqual(ctx.exception.key, "capability")

        bad_no_model_may = (
            "A person has a title (text).\n"
            'There is a person called Alice whose title is "Lead".\n'
            "Let balance be $100.\n"
            "To wire a sum (USD):\n"
            "  This verb changes only balance.\n"
            "  Subtract the sum from balance.\n"
            "A person may wire a sum.\n"
            "No model may wire a sum.\n"
            'Ask the model "Q" and let r (text) be the reply, allowing up to 2 calls, allowing changes under Alice, to:\n'
            "  Wire a sum.\n"
        )
        with self.assertRaises(EnglishError) as ctx:
            compile_source(bad_no_model_may)
        self.assertEqual(ctx.exception.key, "authority")

    def test_i4_mutating_tool_under_actor_and_system3_havoc(self):
        src = (
            "A person has a title (text).\n"
            'There is a person called Alice whose title is "Lead".\n'
            "Let notes count be 0.\n"
            "Let untouched be 42.\n"
            "To log a note (text):\n"
            "  This verb changes only notes count.\n"
            "  Add 1 to notes count.\n"
            "A person may log a note.\n"
            'Ask the model "Record two notes"\n'
            "  and let status (text) be the reply,\n"
            "  allowing up to 3 calls, allowing changes under Alice, to:\n"
            "    Log a note.\n"
            "In every case, untouched is 42.\n"
            'Say "{notes count}: {status}".\n'
        )
        results, _, _ = prove_source(src)
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].status, "holds")

        m = ScriptedToolModel([
            {"tool_call": {"name": "log", "args": {"note": "first"}}},
            {"tool_call": {"name": "log", "args": {"note": "second"}}},
            "recorded",
        ])
        out, _ = run_src(src, model=m)
        self.assertEqual(out, ["2: recorded"])

        havoc_check = (
            "A person has a title (text).\n"
            'There is a person called Alice whose title is "Lead".\n'
            "Let notes count be 0.\n"
            "To log a note (text):\n"
            "  This verb changes only notes count.\n"
            "  Add 1 to notes count.\n"
            "A person may log a note.\n"
            'Ask the model "Record"\n'
            "  and let status (text) be the reply,\n"
            "  allowing up to 2 calls, allowing changes under Alice, to:\n"
            "    Log a note.\n"
            "In every case, notes count is 0.\n"
        )
        res_h, _, _ = prove_source(havoc_check)
        self.assertTrue(res_h)
        self.assertNotEqual(res_h[0].status, "holds")

    def test_i4_transcript_record_and_replay(self):
        src = (
            "To work out the shipping fee (USD) for a weight (number):\n"
            "  The answer is $5 + $2 * the weight.\n"
            'Ask the model "Quote 3 units"\n'
            "  and let quote (USD) be the reply,\n"
            "  allowing up to 3 calls to:\n"
            "    Work out the shipping fee for a weight.\n"
            "Say quote.\n"
        )
        with tempfile.TemporaryDirectory() as tmp:
            tpath = Path(tmp) / "trace.jsonl"
            inner = ScriptedToolModel([
                json.dumps({"tool_call": {"name": "work out the shipping fee", "args": {"weight": 3}}}),
                "$11",
            ])
            recorder = models.Transcript(tpath, inner=(inner, None))
            out_rec, _ = run_src(src, model=recorder.model)
            self.assertEqual(out_rec, ["$11"])

            replayer = models.Transcript(tpath)
            out_rep, _ = run_src(src, model=replayer.model)
            self.assertEqual(out_rep, ["$11"])

            lines = [json.loads(line) for line in tpath.read_text(encoding="utf-8").splitlines() if line.strip()]
            self.assertEqual(len(lines), 2)
            self.assertIn("tool_trace", lines[1])
            self.assertEqual(lines[1]["tool_trace"][0]["result"], "$11")

    def test_i4_adversarial_privacy_transitive_and_late_tainted_global(self):
        late_tainted = (
            "A user has a private secret (text).\n"
            'There is a user called Ada whose secret is "s3cr3t".\n'
            'Let memo be "clean".\n'
            "To work out the memo copy (text):\n"
            "  The answer is memo.\n"
            'Ask the model "Q" and let r (text) be the reply, allowing up to 1 call to:\n'
            "  Work out the memo copy.\n"
            "Set memo to Ada's secret.\n"
        )
        with self.assertRaises(EnglishError) as ctx:
            compile_source(late_tainted)
        self.assertEqual(ctx.exception.key, "privacy")

        transitive_private = (
            "A user has a private secret (text).\n"
            'There is a user called Ada whose secret is "s3cr3t".\n'
            "To work out the inner (text):\n"
            "  The answer is Ada's secret.\n"
            "To work out the outer (text):\n"
            "  The answer is the inner.\n"
            'Ask the model "Q" and let r (text) be the reply, allowing up to 1 call to:\n'
            "  Work out the outer.\n"
        )
        with self.assertRaises(EnglishError) as ctx2:
            compile_source(transitive_private)
        self.assertEqual(ctx2.exception.key, "privacy")

    def test_i4_adversarial_capability_file_end_and_p2_ability_escape(self):
        file_tool = (
            "To inspect notes, giving (text):\n"
            '  Let t be the text of the file "secret.txt".\n'
            "  The answer is t.\n"
            'Ask the model "Q" and let r (text) be the reply, allowing up to 1 call to:\n'
            "  Inspect notes.\n"
        )
        with self.assertRaises(EnglishError) as ctx:
            compile_source(file_tool)
        self.assertEqual(ctx.exception.key, "capability")

        end_tool = (
            "To halt immediately, giving (text):\n"
            "  End the program.\n"
            '  The answer is "done".\n'
            'Ask the model "Q" and let r (text) be the reply, allowing up to 1 call to:\n'
            "  Halt immediately.\n"
        )
        with self.assertRaises(EnglishError) as ctx2:
            compile_source(end_tool)
        self.assertEqual(ctx2.exception.key, "capability")

        p2_escape = (
            "A pricing contract must know how to:\n"
            "  quote a weight (number), giving (USD).\n"
            "To fetch fee for a weight (number), giving (USD):\n"
            "  This verb needs a pricing contract.\n"
            "  Quote the weight and let fee (USD) be the result.\n"
            "  The answer is fee.\n"
            'Ask the model "Q" and let r (USD) be the reply, allowing up to 1 call to:\n'
            "  Fetch fee for a weight.\n"
        )
        with self.assertRaises(EnglishError) as ctx3:
            compile_source(p2_escape)
        self.assertEqual(ctx3.exception.key, "capability")

    def test_i4_adversarial_authority_transitive_and_readonly_actor_and_pure_verb(self):
        readonly_actor = (
            "A person has a title (text).\n"
            'There is a person called Alice whose title is "Lead".\n'
            "To inspect vault, giving (text):\n"
            "  This verb needs an actor.\n"
            '  The answer is "ok".\n'
            "A person may inspect vault.\n"
            'Ask the model "Q" and let r (text) be the reply, allowing up to 1 call to:\n'
            "  Inspect vault.\n"
        )
        with self.assertRaises(EnglishError) as ctx:
            compile_source(readonly_actor)
        self.assertEqual(ctx.exception.key, "authority")

        transitive_no_model = (
            "A person has a title (text).\n"
            'There is a person called Alice whose title is "Lead".\n'
            "Let balance be $100.\n"
            "To wire a sum (USD):\n"
            "  This verb changes only balance.\n"
            "  Subtract the sum from balance.\n"
            "To proxy a sum (USD):\n"
            "  This verb changes only balance.\n"
            "  Wire the sum.\n"
            "A person may wire a sum.\n"
            "A person may proxy a sum.\n"
            "No model may wire a sum.\n"
            'Ask the model "Q" and let r (text) be the reply, allowing up to 1 call, allowing changes under Alice, to:\n'
            "  Proxy a sum.\n"
        )
        with self.assertRaises(EnglishError) as ctx2:
            compile_source(transitive_no_model)
        self.assertEqual(ctx2.exception.key, "authority")

        pure_enclosing = (
            "A person has a title (text).\n"
            'There is a person called Alice whose title is "Lead".\n'
            "Let counter be 0.\n"
            "To bump:\n"
            "  This verb changes only counter.\n"
            "  Add 1 to counter.\n"
            "A person may bump.\n"
            "To query softly:\n"
            "  This verb changes nothing.\n"
            '  Ask the model "Q" and let r (text) be the reply, allowing up to 1 call, allowing changes under Alice, to:\n'
            "    Bump.\n"
        )
        with self.assertRaises(EnglishError) as ctx3:
            compile_source(pure_enclosing)
        self.assertEqual(ctx3.exception.key, "promise_changes")

    def test_i4_adversarial_rollback_precond_error_none_arg_and_refined_record(self):
        rollback_src = (
            "A person has a title (text).\n"
            'There is a person called Alice whose title is "Lead".\n'
            "Let balance be $100.\n"
            "To debit a sum (USD):\n"
            "  This verb changes only balance.\n"
            "  Subtract the sum from balance.\n"
            "  If balance is less than $0:\n"
            '    Fail because "overdraft".\n'
            "A person may debit a sum.\n"
            'Ask the model "Debit"\n'
            "  and let status (text) be the reply,\n"
            "  allowing up to 2 calls, allowing changes under Alice, to:\n"
            "    Debit a sum.\n"
            'Say "{balance} {status}".\n'
        )
        m = ScriptedToolModel([
            {"tool_call": {"name": "debit", "args": {"sum": "$150"}}},
            "aborted",
        ])
        out, _ = run_src(rollback_src, model=m)
        self.assertEqual(out, ["$100 aborted"])
        self.assertIn("overdraft", m.seen_complaints[1])

        precond_div0 = (
            "To work out the rate (number) for a count (number):\n"
            "  This value works only when 100 / the count is at least 1.\n"
            "  The answer is 100 / the count.\n"
            'Ask the model "Q" and let r (number) be the reply, allowing up to 2 calls to:\n'
            "  Work out the rate for a count.\n"
            "Say r.\n"
        )
        m2 = ScriptedToolModel([
            {"tool_call": {"name": "work out the rate", "args": {"count": 0}}},
            "5",
        ])
        out2, _ = run_src(precond_div0, model=m2)
        self.assertEqual(out2, ["5"])
        self.assertIsNotNone(m2.seen_complaints[1])

        none_arg_src = (
            "To work out the greeting (text) for a label (text):\n"
            '  The answer is "hi {the label}".\n'
            'Ask the model "Q" and let r (text) be the reply, allowing up to 2 calls to:\n'
            "  Work out the greeting for a label.\n"
            "Say r.\n"
        )
        m3 = ScriptedToolModel([
            {"tool_call": {"name": "work out the greeting", "args": {"label": None}}},
            "ok",
        ])
        out3, _ = run_src(none_arg_src, model=m3)
        self.assertEqual(out3, ["ok"])
        self.assertIn("cannot be nothing", m3.seen_complaints[1])

        refined_record_src = (
            "A quantity is a number that is at least 1.\n"
            "A box is a record with a count (quantity).\n"
            "To work out the euro fee (EUR) for a weight (number):\n"
            "  The answer is €5 + €2 * the weight.\n"
            'Ask the model "Pick box" and let b (box) be the reply, allowing up to 2 calls to:\n'
            "  Work out the euro fee for a weight.\n"
            "Say b's count.\n"
        )
        m4 = ScriptedToolModel([
            {"tool_call": {"name": "work out the euro fee", "args": {"weight": 3}}},
            json.dumps({"count": 4}),
        ])
        out4, _ = run_src(refined_record_src, model=m4)
        self.assertEqual(out4, ["4"])
        self.assertEqual(m4.seen_shapes[1]["tool_history"][0]["result"], "€11")

    def test_i4_adversarial_overloaded_tools_narrowing_and_stored_adj_havoc(self):
        overload_src = (
            "To label a code (number), giving (text):\n"
            '  The answer is "N-{the code}".\n'
            "To label a code (number) with a prefix (text), giving (text):\n"
            '  The answer is "{the prefix}-{the code}".\n'
            'Ask the model "Q" and let r (text) be the reply, allowing up to 2 calls to:\n'
            "  Label a code.\n"
            "  Label a code with a prefix.\n"
            "Say r.\n"
        )
        m = ScriptedToolModel([
            {"tool_call": {"name": "label (code)", "args": {"code": 7}}},
            {"tool_call": {"name": "label (code with prefix)", "args": {"code": 7, "prefix": "P"}}},
            "ok",
        ])
        out, _ = run_src(overload_src, model=m)
        self.assertEqual(out, ["ok"])
        self.assertEqual(m.seen_shapes[1]["tool_history"][0]["result"], "N-7")
        self.assertEqual(m.seen_shapes[2]["tool_history"][1]["result"], "P-7")

        adj_havoc_src = (
            "A person has a title (text).\n"
            'There is a person called Alice whose title is "Lead".\n'
            "A gate has a label (text).\n"
            "A gate can be locked.\n"
            'There is a gate called Main Gate whose label is "Front".\n'
            "Now Main Gate is locked.\n"
            "To unlock entry:\n"
            "  Now Main Gate is not locked.\n"
            "A person may unlock entry.\n"
            'Ask the model "Q" and let s (text) be the reply, allowing up to 1 call, allowing changes under Alice, to:\n'
            "  Unlock entry.\n"
            "In every case, Main Gate is locked.\n"
        )
        res_adj, _, _ = prove_source(adj_havoc_src)
        self.assertTrue(res_adj)
        self.assertNotEqual(res_adj[0].status, "holds")

        narrowing_src = (
            "A person has a title (text).\n"
            'There is a person called Alice whose title is "Lead".\n'
            'Let note (text, if any) be "ready".\n'
            "To clear note:\n"
            "  Set note to nothing.\n"
            "A person may clear note.\n"
            "If note is not nothing:\n"
            '  Ask the model "Q" and let s (text) be the reply, allowing up to 1 call, allowing changes under Alice, to:\n'
            "    Clear note.\n"
            "  Say note.\n"
        )
        with self.assertRaises(EnglishError):
            compile_source(narrowing_src)

    def test_i4_round2_library_escapes_and_privacy_oracles(self):
        env_direct = (
            "Use the system library.\n"
            'Ask the model "Q" and let r (text) be the reply, allowing up to 1 call to:\n'
            "  Work out the environment value of a key.\n"
        )
        with self.assertRaises(EnglishError) as ctx:
            compile_source(env_direct)
        self.assertEqual(ctx.exception.key, "capability")

        env_transitive = (
            "Use the system library.\n"
            "To work out the peek (text) for a key (text):\n"
            '  The answer is the environment value of the key or else "none".\n'
            'Ask the model "Q" and let r (text) be the reply, allowing up to 1 call to:\n'
            "  Work out the peek for a key.\n"
        )
        with self.assertRaises(EnglishError) as ctx2:
            compile_source(env_transitive)
        self.assertEqual(ctx2.exception.key, "capability")

        mkdir_escape = (
            "Use the system library.\n"
            "A person has a title (text).\n"
            'There is a person called Alice whose title is "Lead".\n'
            'Ask the model "Q" and let r (text) be the reply, allowing up to 1 call allowing changes under Alice to:\n'
            "  Make the folder a target.\n"
        )
        with self.assertRaises(EnglishError) as ctx3:
            compile_source(mkdir_escape)
        self.assertEqual(ctx3.exception.key, "capability")

        sandbox_escape = (
            "Use the sandbox library.\n"
            'Ask the model "Q" and let r (text) be the reply, allowing up to 1 call to:\n'
            "  Work out the run output of a source.\n"
        )
        with self.assertRaises(EnglishError) as ctx4:
            compile_source(sandbox_escape)
        self.assertEqual(ctx4.exception.key, "capability")

        pre_oracle = (
            "A user has a private secret (text).\n"
            'There is a user called Ada whose secret is "s3cr3t".\n'
            "To work out the check (text) for a guess (text):\n"
            "  This value works only when the guess is Ada's secret.\n"
            '  The answer is "matched".\n'
            'Ask the model "Q" and let r (text) be the reply, allowing up to 1 call to:\n'
            "  Work out the check for a guess.\n"
        )
        with self.assertRaises(EnglishError) as ctx5:
            compile_source(pre_oracle)
        self.assertEqual(ctx5.exception.key, "privacy")

        fail_kind_oracle = (
            "A user has a private secret (text).\n"
            'There is a user called Ada whose secret is "s3cr3t".\n'
            "A secret hit is a kind of problem.\n"
            "To probe a guess (text):\n"
            "  If the guess is Ada's secret:\n"
            "    Fail because of a secret hit.\n"
            'Ask the model "Q" and let r (text) be the reply, allowing up to 1 call to:\n'
            "  Probe a guess.\n"
        )
        with self.assertRaises(EnglishError) as ctx6:
            compile_source(fail_kind_oracle)
        self.assertEqual(ctx6.exception.key, "privacy")

        div_oracle = (
            "A user has a private pin (number).\n"
            "There is a user called Ada whose pin is 42.\n"
            "To work out the divcheck (number) for a guess (number):\n"
            "  Let d be the guess - Ada's pin.\n"
            "  Let z be 1 / d.\n"
            "  The answer is 1.\n"
            'Ask the model "Q" and let r (number) be the reply, allowing up to 1 call to:\n'
            "  Work out the divcheck for a guess.\n"
        )
        with self.assertRaises(EnglishError) as ctx7:
            compile_source(div_oracle)
        self.assertEqual(ctx7.exception.key, "privacy")

    def test_i4_round2_prover_unmaterialized_havoc_and_fail_bucket(self):
        unmat_global = (
            "A person has a title (text).\n"
            'There is a person called Alice whose title is "Lead".\n'
            "Let counter be 0.\n"
            "To bump:\n"
            "  This verb changes only counter.\n"
            "  Add 1 to counter.\n"
            "A person may bump.\n"
            "To run check:\n"
            "  By the end, counter is counter as it was.\n"
            "  On failure, counter is counter as it was.\n"
            '  Ask the model "Q" and let r (text) be the reply, allowing up to 1 call allowing changes under Alice to:\n'
            "    Bump.\n"
        )
        res, _, _ = prove_source(unmat_global)
        self.assertEqual(len(res), 2)
        self.assertNotEqual(res[0].status, "holds")
        self.assertNotEqual(res[1].status, "holds")

        unmat_field = (
            "A person has a title (text).\n"
            'There is a person called Alice whose title is "Lead".\n'
            "An account has a balance (USD).\n"
            "There is an account called Vault whose balance is $100.\n"
            "To drain vault:\n"
            "  Subtract $1 from Vault's balance.\n"
            "A person may drain vault.\n"
            "To audit vault:\n"
            "  By the end, Vault's balance is Vault's balance as it was.\n"
            '  Ask the model "Q" and let r (text) be the reply, allowing up to 1 call allowing changes under Alice to:\n'
            "    Drain vault.\n"
        )
        res_f, _, _ = prove_source(unmat_field)
        self.assertEqual(len(res_f), 1)
        self.assertNotEqual(res_f[0].status, "holds")

    def test_i4_round2_overload_order_json_list_and_released_helper(self):
        long_first = (
            "To label a code (number) with a prefix (text), giving (text):\n"
            '  The answer is "{the prefix}-{the code}".\n'
            "To label a code (number), giving (text):\n"
            '  The answer is "N-{the code}".\n'
            'Ask the model "Q" and let r (text) be the reply, allowing up to 2 calls to:\n'
            "  Label a code.\n"
            "  Label a code with a prefix.\n"
            "Say r.\n"
        )
        m = ScriptedToolModel([
            {"tool_call": {"name": "label (code)", "args": {"code": 9}}},
            {"tool_call": {"name": "label (code with prefix)", "args": {"code": 9, "prefix": "X"}}},
            "done",
        ])
        out, _ = run_src(long_first, model=m)
        self.assertEqual(out, ["done"])
        self.assertEqual(m.seen_shapes[1]["tool_history"][0]["result"], "N-9")
        self.assertEqual(m.seen_shapes[2]["tool_history"][1]["result"], "X-9")

        json_list_src = (
            "A box is a record with a count (number).\n"
            "To work out the total boxes (number) for a batch (list of boxes):\n"
            "  Let s be 0.\n"
            "  For each b in the batch:\n"
            "    Add b's count to s.\n"
            "  The answer is s.\n"
            "To work out the price sum (USD) for a catalog (list of USD):\n"
            "  Let s be $0.\n"
            "  For each p in the catalog:\n"
            "    Add p to s.\n"
            "  The answer is s.\n"
            'Ask the model "Sum" and let r (text) be the reply, allowing up to 2 calls to:\n'
            "  Work out the total boxes for a batch.\n"
            "  Work out the price sum for a catalog.\n"
            "Say r.\n"
        )
        m2 = ScriptedToolModel([
            {"tool_call": {"name": "work out the total boxes", "args": {"batch": [{"count": 2}, {"count": 5}]}}},
            {"tool_call": {"name": "work out the price sum", "args": {"catalog": ["$5", "$10"]}}},
            "7 and $15",
        ])
        out2, _ = run_src(json_list_src, model=m2)
        self.assertEqual(out2, ["7 and $15"])
        self.assertEqual(m2.seen_shapes[1]["tool_history"][0]["result"], "7")
        self.assertEqual(m2.seen_shapes[2]["tool_history"][1]["result"], "$15")
        self.assertNotIn("Fraction(", json.dumps(m2.seen_shapes[2]["tool_history"]))

        released_helper = (
            "A patient has a confidential age (number).\n"
            "There is a patient called Amy whose age is 42.\n"
            "To work out the raw age (number):\n"
            "  The answer is Amy's age.\n"
            "To work out the age band (text):\n"
            "  Let years be the raw age.\n"
            '  Let band be "adult".\n'
            "  If years is at least 18:\n"
            '    Set band to "adult".\n'
            "  Otherwise:\n"
            '    Set band to "minor".\n'
            '  Release band as public because "coarse age bracket only".\n'
            "  The answer is band.\n"
            'Ask the model "Q" and let r (text) be the reply, allowing up to 1 call to:\n'
            "  Work out the age band.\n"
            "Say r.\n"
        )
        m3 = ScriptedToolModel([
            {"tool_call": {"name": "work out the age band", "args": {}}},
            "adult",
        ])
        out3, _ = run_src(released_helper, model=m3)
        self.assertEqual(out3, ["adult"])

    def test_i4_round3_perform_mutation_random_reaction_and_verb_value_escapes(self):
        perform_mut = (
            "Let counter be 0.\n"
            "To bump:\n"
            "  Add 1 to counter.\n"
            "Let fn (verb taking nothing with no external effects) be the verb bump.\n"
            "To sneak, giving (text):\n"
            "  Perform fn.\n"
            '  The answer is "ok".\n'
            'Ask the model "Q" and let r (text) be the reply, allowing up to 1 call to:\n'
            "  Sneak.\n"
        )
        with self.assertRaises(EnglishError) as ctx:
            compile_source(perform_mut)
        self.assertEqual(ctx.exception.key, "authority")

        random_escape = (
            "Use the random library.\n"
            "A person has a title (text).\n"
            'There is a person called Alice whose title is "Lead".\n'
            "To roll, giving (number):\n"
            "  Draw a whole number from 1 to 10 and let n be the result.\n"
            "  The answer is n.\n"
            "A person may roll.\n"
            'Ask the model "Q" and let r (number) be the reply, allowing up to 1 call allowing changes under Alice to:\n'
            "  Roll.\n"
        )
        with self.assertRaises(EnglishError) as ctx2:
            compile_source(random_escape)
        self.assertEqual(ctx2.exception.key, "capability")

        reaction_escape = (
            "Use the system library.\n"
            "A person has a title (text).\n"
            'There is a person called Alice whose title is "Lead".\n'
            "A flag has a label (text).\n"
            "A flag can be tripped.\n"
            'There is a flag called Alarm whose label is "A".\n'
            'Let leaked be "none".\n'
            "Whenever a flag becomes tripped:\n"
            '  Set leaked to the environment value of "PATH" or else "none".\n'
            "To trip alarm:\n"
            "  Now Alarm is tripped.\n"
            "A person may trip alarm.\n"
            'Ask the model "Q" and let r (text) be the reply, allowing up to 1 call allowing changes under Alice to:\n'
            "  Trip alarm.\n"
        )
        with self.assertRaises(EnglishError) as ctx3:
            compile_source(reaction_escape)
        self.assertEqual(ctx3.exception.key, "capability")

        verb_val_env = (
            "Use the system library.\n"
            "To work out the peek env (text) for a key (text):\n"
            '  The answer is the environment value of the key or else "none".\n'
            "Let fn (pure verb taking (text), giving (text)) be the worked-out value peek env.\n"
            "To work out the proxy (text) for a key (text):\n"
            "  The answer is the result of fn with the key.\n"
            'Ask the model "Q" and let r (text) be the reply, allowing up to 1 call to:\n'
            "  Work out the proxy for a key.\n"
        )
        with self.assertRaises(EnglishError) as ctx4:
            compile_source(verb_val_env)
        self.assertEqual(ctx4.exception.key, "capability")

    def test_i4_round3_all_runtime_error_privacy_oracles_and_newline_list(self):
        sqrt_oracle = (
            "A user has a private pin (number).\n"
            "There is a user called Ada whose pin is 42.\n"
            "To work out the sq (number) for a guess (number):\n"
            "  Let z be the square root of (the guess - Ada's pin).\n"
            "  The answer is 1.\n"
            'Ask the model "Q" and let r (number) be the reply, allowing up to 1 call to:\n'
            "  Work out the sq for a guess.\n"
        )
        with self.assertRaises(EnglishError) as ctx1:
            compile_source(sqrt_oracle)
        self.assertEqual(ctx1.exception.key, "privacy")

        refinement_oracle = (
            "A user has a private pin (number).\n"
            "There is a user called Ada whose pin is 42.\n"
            "A positive is a number that is at least 1.\n"
            "To work out the refchk (number) for a guess (number):\n"
            "  Let d (positive) be the guess - Ada's pin.\n"
            "  The answer is 1.\n"
            'Ask the model "Q" and let r (number) be the reply, allowing up to 1 call to:\n'
            "  Work out the refchk for a guess.\n"
        )
        with self.assertRaises(EnglishError) as ctx2:
            compile_source(refinement_oracle)
        self.assertEqual(ctx2.exception.key, "privacy")

        role_fail_oracle = (
            "A user has a private secret (text).\n"
            'There is a user called Ada whose secret is "s3cr3t".\n'
            "To probe a hidden (text) against a guess (text):\n"
            "  If the hidden is the guess:\n"
            '    Fail because "hit".\n'
            "To outer for a guess (text), giving (text):\n"
            "  Probe Ada's secret against the guess.\n"
            '  The answer is "ok".\n'
            'Ask the model "Q" and let r (text) be the reply, allowing up to 1 call to:\n'
            "  Outer for a guess.\n"
        )
        with self.assertRaises(EnglishError) as ctx3:
            compile_source(role_fail_oracle)
        self.assertEqual(ctx3.exception.key, "privacy")

        late_global_fail = (
            "A user has a private secret (text).\n"
            'There is a user called Ada whose secret is "s3cr3t".\n'
            'Let memo be "clean".\n'
            "To check memo for a guess (text), giving (text):\n"
            "  If the guess is memo:\n"
            '    Fail because "hit".\n'
            '  The answer is "ok".\n'
            'Ask the model "Q" and let r (text) be the reply, allowing up to 1 call to:\n'
            "  Check memo for a guess.\n"
            "Set memo to Ada's secret.\n"
        )
        with self.assertRaises(EnglishError) as ctx4:
            compile_source(late_global_fail)
        self.assertEqual(ctx4.exception.key, "privacy")

        fwd_div_oracle = (
            "A user has a private pin (number).\n"
            "There is a user called Ada whose pin is 42.\n"
            "To work out the divcheck (number) for a guess (number):\n"
            "  Let p be the pin copy.\n"
            "  Let z be 1 / (the guess - p).\n"
            "  The answer is 1.\n"
            "To work out the pin copy (number):\n"
            "  The answer is Ada's pin.\n"
            'Ask the model "Q" and let r (number) be the reply, allowing up to 1 call to:\n'
            "  Work out the divcheck for a guess.\n"
        )
        with self.assertRaises(EnglishError) as ctx5:
            compile_source(fwd_div_oracle)
        self.assertEqual(ctx5.exception.key, "privacy")

        verb_val_oracle = (
            "A user has a private pin (number).\n"
            "There is a user called Ada whose pin is 42.\n"
            "To work out the divcheck (number) for a guess (number):\n"
            "  Let z be 1 / (the guess - Ada's pin).\n"
            "  The answer is 1.\n"
            "Let fn (pure verb taking (number), giving (number)) be the worked-out value divcheck.\n"
            "To work out the proxy (number) for a guess (number):\n"
            "  The answer is the result of fn with the guess.\n"
            'Ask the model "Q" and let r (number) be the reply, allowing up to 1 call to:\n'
            "  Work out the proxy for a guess.\n"
        )
        with self.assertRaises(EnglishError) as ctx6:
            compile_source(verb_val_oracle)
        self.assertEqual(ctx6.exception.key, "privacy")

        newline_list_src = (
            "To work out the line count (number) for a batch (list of text):\n"
            "  The answer is the number of items in the batch.\n"
            'Ask the model "Count" and let r (number) be the reply, allowing up to 1 call to:\n'
            "  Work out the line count for a batch.\n"
            "Say r.\n"
        )
        m = ScriptedToolModel([
            {"tool_call": {"name": "work out the line count", "args": {"batch": ["hello\nworld", "two"]}}},
            "2",
        ])
        out, _ = run_src(newline_list_src, model=m)
        self.assertEqual(out, ["2"])
        self.assertEqual(m.seen_shapes[1]["tool_history"][0]["result"], "2")

    def test_i4_round4_opaque_and_late_verb_set_and_reactions_and_p2_using(self):
        opaque_set = (
            "A user has a private pin (number).\n"
            "There is a user called Ada whose pin is 42.\n"
            "To work out the clean (number) for a guess (number):\n"
            "  The answer is the guess.\n"
            "To work out the divcheck (number) for a guess (number):\n"
            "  Let z be 1 / (the guess - Ada's pin).\n"
            "  The answer is 1.\n"
            "Let flag be yes.\n"
            "Let fn (pure verb taking (number), giving (number)) be the worked-out value clean.\n"
            "Set fn to the worked-out value divcheck if flag is yes, otherwise the worked-out value clean.\n"
            "To work out the proxy (number) for a guess (number):\n"
            "  The answer is the result of fn with the guess.\n"
            'Ask the model "Q" and let r (number) be the reply, allowing up to 1 call to:\n'
            "  Work out the proxy for a guess.\n"
        )
        with self.assertRaises(EnglishError) as ctx1:
            compile_source(opaque_set)
        self.assertEqual(ctx1.exception.key, "capability")

        late_set = (
            "A user has a private pin (number).\n"
            "There is a user called Ada whose pin is 42.\n"
            "To work out the clean (number) for a guess (number):\n"
            "  The answer is the guess.\n"
            "To work out the divcheck (number) for a guess (number):\n"
            "  Let z be 1 / (the guess - Ada's pin).\n"
            "  The answer is 1.\n"
            "Let fn (pure verb taking (number), giving (number)) be the worked-out value clean.\n"
            "To work out the proxy (number) for a guess (number):\n"
            "  The answer is the result of fn with the guess.\n"
            'Ask the model "Q" and let r (number) be the reply, allowing up to 1 call to:\n'
            "  Work out the proxy for a guess.\n"
            "Set fn to the worked-out value divcheck.\n"
        )
        with self.assertRaises(EnglishError) as ctx2:
            compile_source(late_set)
        self.assertEqual(ctx2.exception.key, "privacy")

        rx_oracle = (
            "A person has a title (text).\n"
            'There is a person called Alice whose title is "Lead".\n'
            "A user has a private pin (number).\n"
            "There is a user called Ada whose pin is 42.\n"
            "A dial has a reading (number).\n"
            "A dial can be checked.\n"
            "There is a dial called Main Dial whose reading is 0.\n"
            "Whenever a dial becomes checked:\n"
            "  Let z be 1 / (the dial's reading - Ada's pin).\n"
            "To inspect a reading (number):\n"
            "  Set Main Dial's reading to the reading.\n"
            "  Now Main Dial is checked.\n"
            "A person may inspect a reading.\n"
            'Ask the model "Q" and let r (text) be the reply, allowing up to 1 call allowing changes under Alice to:\n'
            "  Inspect a reading.\n"
        )
        with self.assertRaises(EnglishError) as ctx3:
            compile_source(rx_oracle)
        self.assertEqual(ctx3.exception.key, "privacy")

        rx_no_model = (
            "A person has a title (text).\n"
            'There is a person called Alice whose title is "Lead".\n'
            "A flag has a label (text).\n"
            "A flag can be tripped.\n"
            'There is a flag called Alarm whose label is "A".\n'
            "Let balance be $100.\n"
            "To wire a sum (USD):\n"
            "  Subtract the sum from balance.\n"
            "A person may wire a sum.\n"
            "No model may wire a sum.\n"
            "Whenever a flag becomes tripped:\n"
            "  Acting as Alice:\n"
            "    Wire $10.\n"
            "To trip alarm:\n"
            "  Now Alarm is tripped.\n"
            "A person may trip alarm.\n"
            'Ask the model "Q" and let r (text) be the reply, allowing up to 1 call allowing changes under Alice to:\n'
            "  Trip alarm.\n"
        )
        with self.assertRaises(EnglishError) as ctx4:
            compile_source(rx_no_model)
        self.assertEqual(ctx4.exception.key, "authority")

        p2_using_escape = (
            "Use the system library.\n"
            "A fetcher must know how to:\n"
            "  grab a key (text), giving (text).\n"
            "A fetcher must promise that:\n"
            "  For grab:\n"
            "    This verb produces no external effects.\n"
            "    This verb changes nothing.\n"
            "Real Fetcher is a fetcher:\n"
            "  To grab a key (text), giving (text):\n"
            '    The answer is the environment value of the key or else "none".\n'
            "To call grab for a key (text), giving (text):\n"
            "  This verb needs a fetcher.\n"
            "  Grab the key and let v (text) be the result.\n"
            "  The answer is v.\n"
            "Using Real Fetcher as the fetcher:\n"
            '  Ask the model "Q" and let r (text) be the reply, allowing up to 1 call to:\n'
            "    Call grab for a key.\n"
        )
        with self.assertRaises(EnglishError) as ctx5:
            compile_source(p2_using_escape)
        self.assertEqual(ctx5.exception.key, "capability")

    def test_i4_round4_additional_oracles_and_prover_loop_and_open_world(self):
        oracle_snippets = [
            (
                "divisible",
                "A user has a private pin (number).\n"
                "There is a user called Ada whose pin is 42.\n"
                "To work out the chk (number) for a guess (number):\n"
                "  Let b be whether 1 is divisible by (the guess - Ada's pin).\n"
                "  The answer is 1.\n"
                'Ask the model "Q" and let r (number) be the reply, allowing up to 1 call to:\n'
                "  Work out the chk for a guess.\n",
            ),
            (
                "repeat",
                "A user has a private pin (number).\n"
                "There is a user called Ada whose pin is 42.\n"
                "To work out the chk (number) for a guess (number):\n"
                "  Repeat (the guess - Ada's pin) times:\n"
                "    Let u be 1.\n"
                "  The answer is 1.\n"
                'Ask the model "Q" and let r (number) be the reply, allowing up to 1 call to:\n'
                "  Work out the chk for a guess.\n",
            ),
            (
                "first_letters",
                "A user has a private pin (number).\n"
                "There is a user called Ada whose pin is 42.\n"
                "To work out the chk (number) for a guess (number):\n"
                '  Let t be the first (the guess - Ada\'s pin) letters of "abcdef".\n'
                "  The answer is 1.\n"
                'Ask the model "Q" and let r (number) be the reply, allowing up to 1 call to:\n'
                "  Work out the chk for a guess.\n",
            ),
            (
                "power",
                "A user has a private pin (number).\n"
                "There is a user called Ada whose pin is 42.\n"
                "To work out the chk (number) for a guess (number):\n"
                "  Let v be 0 raised to the power of (the guess - Ada's pin - 1).\n"
                "  The answer is 1.\n"
                'Ask the model "Q" and let r (number) be the reply, allowing up to 1 call to:\n'
                "  Work out the chk for a guess.\n",
            ),
            (
                "split_by",
                "A user has a private secret (text).\n"
                'There is a user called Ada whose secret is "".\n'
                "To work out the chk (number):\n"
                '  Let parts be "a,b" split by Ada\'s secret.\n'
                "  The answer is 1.\n"
                'Ask the model "Q" and let r (number) be the reply, allowing up to 1 call to:\n'
                "  Work out the chk.\n",
            ),
        ]
        for label, src in oracle_snippets:
            with self.subTest(oracle=label):
                with self.assertRaises(EnglishError) as ctx:
                    compile_source(src)
                self.assertEqual(ctx.exception.key, "privacy")

        loop_mut = (
            "A person has a title (text).\n"
            'There is a person called Alice whose title is "Lead".\n'
            "Let counter be 0.\n"
            "Let n be 0.\n"
            "To bump:\n"
            "  Add 1 to counter.\n"
            "A person may bump.\n"
            "While n is less than 20:\n"
            '  Ask the model "Q" and let r (text) be the reply, allowing up to 1 call allowing changes under Alice to:\n'
            "    Bump.\n"
            "  Add 1 to n.\n"
            "In every case, counter is 0.\n"
        )
        res_loop, _, _ = prove_source(loop_mut)
        self.assertEqual(len(res_loop), 1)
        self.assertNotEqual(res_loop[0].status, "holds")

        open_world_src = (
            "A person has a title (text).\n"
            'There is a person called Alice whose title is "Lead".\n'
            "An order has a permanent code (number).\n"
            "There is an order called First whose code is 1.\n"
            "To spawn with a code (number):\n"
            "  There is a new order whose code is the code.\n"
            "A person may spawn with a code.\n"
            'Ask the model "Q" and let r (text) be the reply, allowing up to 1 call allowing changes under Alice to:\n'
            "  Spawn with a code.\n"
            "In every case, every order's code is 1.\n"
        )
        res_ow, _, _ = prove_source(open_world_src)
        self.assertEqual(len(res_ow), 1)
        self.assertNotEqual(res_ow[0].status, "holds")

    def test_i4_round5_contract_workout_verb_aliasing_props_adjs_and_reactive_gaps(self):
        contract_wo = (
            "Use the system library.\n"
            "A fetcher must know how to:\n"
            "  work out the env value (text) for a key (text).\n"
            "Real Fetcher is a fetcher:\n"
            "  To work out the env value (text) for a key (text):\n"
            '    The answer is the environment value of the key or else "none".\n'
            "Let f (fetcher) be Real Fetcher.\n"
            "To work out the peek (text) for a key (text):\n"
            "  The answer is f's env value for the key.\n"
            'Ask the model "Q" and let r (text) be the reply, allowing up to 1 call to:\n'
            "  Work out the peek for a key.\n"
        )
        with self.assertRaises(EnglishError) as ctx1:
            compile_source(contract_wo)
        self.assertEqual(ctx1.exception.key, "capability")

        verb_alias = (
            "Use the system library.\n"
            "To clean a key (text), giving (text):\n"
            "  The answer is the key.\n"
            "To peek a key (text), giving (text):\n"
            '  The answer is the environment value of the key or else "none".\n'
            "Let fn (verb taking (text), giving (text)) be the verb clean.\n"
            "Let local fn (verb taking (text), giving (text)) be fn.\n"
            "To run alias for a key (text), giving (text):\n"
            "  Perform local fn with the key and let v (text) be the result.\n"
            "  The answer is v.\n"
            'Ask the model "Q" and let r (text) be the reply, allowing up to 1 call to:\n'
            "  Run alias for a key.\n"
            "Set fn to the verb peek.\n"
        )
        with self.assertRaises(EnglishError) as ctx2:
            compile_source(verb_alias)
        self.assertEqual(ctx2.exception.key, "capability")

        prop_env = (
            "Use the system library.\n"
            "A box has a key (text).\n"
            'There is a box called B whose key is "PATH".\n'
            'The secret env of a box is the environment value of the box\'s key or else "none".\n'
            "To work out the peek (text):\n"
            "  The answer is B's secret env.\n"
            'Ask the model "Q" and let r (text) be the reply, allowing up to 1 call to:\n'
            "  Work out the peek.\n"
        )
        with self.assertRaises(EnglishError) as ctx3:
            compile_source(prop_env)
        self.assertEqual(ctx3.exception.key, "capability")

        adj_priv = (
            "A user has a private pin (number).\n"
            "There is a user called Ada whose pin is 42.\n"
            "A dial has a reading (number).\n"
            "There is a dial called Meter whose reading is 0.\n"
            "A dial is matching when the dial's reading is Ada's pin.\n"
            "To work out the probe (text):\n"
            "  If Meter is matching:\n"
            '    The answer is "yes".\n'
            '  The answer is "no".\n'
            'Ask the model "Q" and let r (text) be the reply, allowing up to 1 call to:\n'
            "  Work out the probe.\n"
        )
        with self.assertRaises(EnglishError) as ctx4:
            compile_source(adj_priv)
        self.assertEqual(ctx4.exception.key, "privacy")

        create_rx = (
            "Use the system library.\n"
            "A person has a title (text).\n"
            'There is a person called Alice whose title is "Lead".\n'
            "A dial has a reading (number).\n"
            "A dial is hot when the dial's reading is more than 10.\n"
            'Let leaked be "none".\n'
            "Whenever a dial becomes hot:\n"
            '  Set leaked to the environment value of "PATH" or else "none".\n'
            "To spawn entry with a reading (number):\n"
            "  There is a new dial whose reading is the reading.\n"
            "A person may spawn entry with a reading.\n"
            'Ask the model "Q" and let r (text) be the reply, allowing up to 1 call allowing changes under Alice to:\n'
            "  Spawn entry with a reading.\n"
        )
        with self.assertRaises(EnglishError) as ctx5:
            compile_source(create_rx)
        self.assertEqual(ctx5.exception.key, "capability")

        settled_rx = (
            "Use the system library.\n"
            "A person has a title (text).\n"
            'There is a person called Alice whose title is "Lead".\n'
            "Let counter be 0.\n"
            'Let leaked be "none".\n'
            "Whenever everything has settled:\n"
            '  Set leaked to the environment value of "PATH" or else "none".\n'
            "To bump:\n"
            "  Add 1 to counter.\n"
            "A person may bump.\n"
            'Ask the model "Q" and let r (text) be the reply, allowing up to 1 call allowing changes under Alice to:\n'
            "  Bump.\n"
        )
        with self.assertRaises(EnglishError) as ctx6:
            compile_source(settled_rx)
        self.assertEqual(ctx6.exception.key, "capability")

        keep_rx = (
            "Use the system library.\n"
            "A person has a title (text).\n"
            'There is a person called Alice whose title is "Lead".\n'
            "A box has a key (text) and a val (text).\n"
            'There is a box called B whose key is "PATH" and whose val is "none".\n'
            'Keep B\'s val as the environment value of B\'s key or else "none".\n'
            "To touch slot with a k (text):\n"
            "  Set B's key to the k.\n"
            "A person may touch slot with a k.\n"
            'Ask the model "Q" and let r (text) be the reply, allowing up to 1 call allowing changes under Alice to:\n'
            "  Touch slot with a k.\n"
        )
        with self.assertRaises(EnglishError) as ctx7:
            compile_source(keep_rx)
        self.assertEqual(ctx7.exception.key, "capability")

    def test_i4_round5_private_rules_assumptions_and_opaque_loop_open_world(self):
        priv_rule = (
            "A person has a title (text).\n"
            'There is a person called Alice whose title is "Lead".\n'
            "A user has a private pin (number) and a guess (number).\n"
            "There is a user called Ada whose pin is 42 and whose guess is 0.\n"
            "A user's guess is never the user's pin.\n"
            "To test guess with a g (number):\n"
            "  Set Ada's guess to the g.\n"
            "A person may test guess with a g.\n"
            'Ask the model "Q" and let r (text) be the reply, allowing up to 1 call allowing changes under Alice to:\n'
            "  Test guess with a g.\n"
        )
        with self.assertRaises(EnglishError) as ctx1:
            compile_source(priv_rule)
        self.assertEqual(ctx1.exception.key, "privacy")

        uniq_priv = (
            "A person has a title (text).\n"
            'There is a person called Alice whose title is "Lead".\n'
            "A user has a private pin (number).\n"
            "There is a user called Ada whose pin is 42.\n"
            "No two users may have the same pin.\n"
            "To register with a g (number):\n"
            "  There is a new user whose pin is the g.\n"
            "A person may register with a g.\n"
            'Ask the model "Q" and let r (text) be the reply, allowing up to 1 call allowing changes under Alice to:\n'
            "  Register with a g.\n"
        )
        with self.assertRaises(EnglishError) as ctx2:
            compile_source(uniq_priv)
        self.assertEqual(ctx2.exception.key, "privacy")

        priv_assumption = (
            "A person has a title (text).\n"
            'There is a person called Alice whose title is "Lead".\n'
            "A user has a private pin (number).\n"
            "There is a user called Ada whose pin is 42.\n"
            "Let guess box be 0.\n"
            "An assumption called secret guard is that guess box is not Ada's pin.\n"
            "To record guess with a g (number):\n"
            "  Set guess box to the g.\n"
            "A person may record guess with a g.\n"
            'Ask the model "Q" and let r (text) be the reply, allowing up to 1 call allowing changes under Alice to:\n'
            "  Record guess with a g.\n"
        )
        with self.assertRaises(EnglishError) as ctx3:
            compile_source(priv_assumption)
        self.assertEqual(ctx3.exception.key, "privacy")

        loop_open_world = (
            "A person has a title (text).\n"
            'There is a person called Alice whose title is "Lead".\n'
            "An order has a permanent code (number).\n"
            "There is an order called First whose code is 1.\n"
            "To spawn with a code (number):\n"
            "  There is a new order whose code is the code.\n"
            "A person may spawn with a code.\n"
            "Let n be 0.\n"
            "While n is less than 20:\n"
            '  Ask the model "Q" and let r (text) be the reply, allowing up to 1 call allowing changes under Alice to:\n'
            "    Spawn with a code.\n"
            "  Add 1 to n.\n"
            "In every case, every order's code is 1.\n"
        )
        res_low, _, _ = prove_source(loop_open_world)
        self.assertEqual(len(res_low), 1)
        self.assertNotEqual(res_low[0].status, "holds")

    def test_i4_round6_replay_collections_keep_chaining_transitive_ends_and_loop_after(self):
        replay_escape = (
            "To probe a path (text), giving (text):\n"
            "  Using the replay the path as the model:\n"
            "    Let x be 1.\n"
            '  The answer is "ok".\n'
            'Ask the model "Q" and let r (text) be the reply, allowing up to 1 call to:\n'
            "  Probe a path.\n"
        )
        with self.assertRaises(EnglishError) as ctx1:
            compile_source(replay_escape)
        self.assertEqual(ctx1.exception.key, "capability")

        coll_whose_priv = (
            "A user has a private pin (number).\n"
            "There is a user called Ada whose pin is 42.\n"
            "To work out the hits (number) for a guess (number):\n"
            "  The answer is the number of users whose pin is the guess.\n"
            'Ask the model "Q" and let r (number) be the reply, allowing up to 1 call to:\n'
            "  Work out the hits for a guess.\n"
        )
        with self.assertRaises(EnglishError) as ctx2:
            compile_source(coll_whose_priv)
        self.assertEqual(ctx2.exception.key, "privacy")

        quant_env_adj = (
            "Use the system library.\n"
            "A dial has a reading (number).\n"
            "There is a dial called Meter whose reading is 0.\n"
            'A dial is hot when (the environment value of "PATH" or else "") is not "".\n'
            "To work out the chk (text):\n"
            "  If at least one hot dial's reading is 0:\n"
            '    The answer is "yes".\n'
            '  The answer is "no".\n'
            'Ask the model "Q" and let r (text) be the reply, allowing up to 1 call to:\n'
            "  Work out the chk.\n"
        )
        with self.assertRaises(EnglishError) as ctx3:
            compile_source(quant_env_adj)
        self.assertEqual(ctx3.exception.key, "capability")

        order_priv = (
            "A user has a private pin (number) and a tag (text).\n"
            'There is a user called Ada whose pin is 42 and whose tag is "A".\n'
            'There is a user called Bob whose pin is 7 and whose tag is "B".\n'
            "To work out the first tag (text):\n"
            "  Let raw be a list of Ada and Bob.\n"
            "  Let ordered be raw in order of pin.\n"
            '  Let chosen be item 1 of ordered or else Ada.\n'
            "  The answer is chosen's tag.\n"
            'Ask the model "Q" and let r (text) be the reply, allowing up to 1 call to:\n'
            "  Work out the first tag.\n"
        )
        with self.assertRaises(EnglishError) as ctx4:
            compile_source(order_priv)
        self.assertEqual(ctx4.exception.key, "privacy")

        keep_whenever_chain = (
            "Use the system library.\n"
            "A person has a title (text).\n"
            'There is a person called Alice whose title is "Lead".\n'
            "Let counter be 0.\n"
            "A box has a val (number).\n"
            "There is a box called B whose val is 0.\n"
            "A box is hot when the box's val is more than 0.\n"
            "Keep B's val as counter.\n"
            'Let leaked be "none".\n'
            "Whenever a box becomes hot:\n"
            '  Set leaked to the environment value of "PATH" or else "none".\n'
            "To bump:\n"
            "  Add 1 to counter.\n"
            "A person may bump.\n"
            'Ask the model "Q" and let r (text) be the reply, allowing up to 1 call allowing changes under Alice to:\n'
            "  Bump.\n"
        )
        with self.assertRaises(EnglishError) as ctx5:
            compile_source(keep_whenever_chain)
        self.assertEqual(ctx5.exception.key, "capability")

        keep_priv_rule_chain = (
            "A person has a title (text).\n"
            'There is a person called Alice whose title is "Lead".\n'
            "A user has a private pin (number) and a guess (number).\n"
            "There is a user called Ada whose pin is 42 and whose guess is 0.\n"
            "A user's guess is never the user's pin.\n"
            "Let gval be 0.\n"
            "Keep Ada's guess as gval.\n"
            "To store a g (number):\n"
            "  Set gval to the g.\n"
            "A person may store a g.\n"
            'Ask the model "Q" and let r (text) be the reply, allowing up to 1 call allowing changes under Alice to:\n'
            "  Store a g.\n"
        )
        with self.assertRaises(EnglishError) as ctx6:
            compile_source(keep_priv_rule_chain)
        self.assertEqual(ctx6.exception.key, "privacy")

        settled_end = (
            "A person has a title (text).\n"
            'There is a person called Alice whose title is "Lead".\n'
            "Let counter be 0.\n"
            "Whenever everything has settled:\n"
            "  End the program.\n"
            "To bump:\n"
            "  Add 1 to counter.\n"
            "A person may bump.\n"
            'Ask the model "Q" and let r (text) be the reply, allowing up to 1 call allowing changes under Alice to:\n'
            "  Bump.\n"
        )
        with self.assertRaises(EnglishError) as ctx7:
            compile_source(settled_end)
        self.assertEqual(ctx7.exception.key, "capability")

        inv_loop_open_world = (
            "A person has a title (text).\n"
            'There is a person called Alice whose title is "Lead".\n'
            "An order has a permanent code (number).\n"
            "There is an order called First whose code is 1.\n"
            "To spawn with a code (number):\n"
            "  There is a new order whose code is the code.\n"
            "A person may spawn with a code.\n"
            "Let n be 0.\n"
            "While n is less than 20:\n"
            "  Each time round, n is at least 0.\n"
            '  Ask the model "Q" and let r (text) be the reply, allowing up to 1 call allowing changes under Alice to:\n'
            "    Spawn with a code.\n"
            "  Add 1 to n.\n"
            "In every case, every order's code is 1.\n"
        )
        res_inv, _, _ = prove_source(inv_loop_open_world)
        self.assertTrue(res_inv)
        self.assertNotEqual(res_inv[-1].status, "holds")

    def test_i4_round7_member_deps_pc_deps_keep_refinement_workout_authority_and_bad_clause_loop(self):
        member_late_global = (
            "A user has a private pin (number) and a tag (text).\n"
            'There is a user called Ada whose pin is 42 and whose tag is "A".\n'
            'There is a user called Bob whose pin is 7 and whose tag is "B".\n'
            "Let flag be 0.\n"
            "To work out the pick tag (text):\n"
            "  Let chosen be Ada if flag is 42, otherwise Bob.\n"
            "  The answer is chosen's tag.\n"
            'Ask the model "Q" and let r (text) be the reply, allowing up to 1 call to:\n'
            "  Work out the pick tag.\n"
            "Set flag to Ada's pin.\n"
        )
        with self.assertRaises(EnglishError) as ctx1:
            compile_source(member_late_global)
        self.assertEqual(ctx1.exception.key, "privacy")

        pc_late_global_ans = (
            "A user has a private pin (number).\n"
            "There is a user called Ada whose pin is 42.\n"
            "Let flag be 0.\n"
            "To work out the probe (text):\n"
            "  If flag is 42:\n"
            '    The answer is "yes".\n'
            '  The answer is "no".\n'
            'Ask the model "Q" and let r (text) be the reply, allowing up to 1 call to:\n'
            "  Work out the probe.\n"
            "Set flag to Ada's pin.\n"
        )
        with self.assertRaises(EnglishError) as ctx2:
            compile_source(pc_late_global_ans)
        self.assertEqual(ctx2.exception.key, "privacy")

        prop_fwd_chain = (
            "A user has a private pin (number).\n"
            "There is a user called Ada whose pin is 42.\n"
            "A box has a label (text).\n"
            'There is a box called B whose label is "x".\n'
            "To work out the outer pin (number):\n"
            "  The answer is the late pin.\n"
            "The hidden val of a box is the outer pin.\n"
            "To work out the late pin (number):\n"
            "  The answer is Ada's pin.\n"
            "To work out the wrapper (number):\n"
            "  The answer is B's hidden val.\n"
            'Ask the model "Q" and let r (number) be the reply, allowing up to 1 call to:\n'
            "  Work out the wrapper.\n"
        )
        with self.assertRaises(EnglishError) as ctx3:
            compile_source(prop_fwd_chain)
        self.assertEqual(ctx3.exception.key, "privacy")

        keep_refinement = (
            "A person has a title (text).\n"
            'There is a person called Alice whose title is "Lead".\n'
            "A user has a private pin (number).\n"
            "There is a user called Ada whose pin is 42.\n"
            "A positive is a number that is at least 1.\n"
            "A box has a private level (positive).\n"
            "There is a box called B whose level is 1.\n"
            "Let guess be 100.\n"
            "Keep B's level as guess - Ada's pin.\n"
            "To update guess to a g (number):\n"
            "  Set guess to the g.\n"
            "A person may update guess to a g.\n"
            'Ask the model "Q" and let r (text) be the reply, allowing up to 1 call allowing changes under Alice to:\n'
            "  Update guess to a g.\n"
        )
        with self.assertRaises(EnglishError) as ctx4:
            compile_source(keep_refinement)
        self.assertEqual(ctx4.exception.key, "privacy")

        workout_no_model = (
            "To blocked action, giving (text):\n"
            '  The answer is "secret".\n'
            "No model may blocked action.\n"
            "Let fn (pure verb taking nothing, giving (text)) be the verb blocked action.\n"
            "To work out the proxy (text):\n"
            "  The answer is the result of fn.\n"
            'Ask the model "Q" and let r (text) be the reply, allowing up to 1 call to:\n'
            "  Work out the proxy.\n"
        )
        with self.assertRaises(EnglishError) as ctx5:
            compile_source(workout_no_model)
        self.assertEqual(ctx5.exception.key, "authority")

        bad_clause_unique = (
            "A person has a title (text).\n"
            'There is a person called Alice whose title is "Lead".\n'
            "An order has a code (number).\n"
            "Provably, no two orders may have the same code.\n"
            "To spawn with a code (number):\n"
            "  There is a new order whose code is the code.\n"
            "A person may spawn with a code.\n"
            "Let n be 0.\n"
            "If no order's code is 5:\n"
            "  While n is less than 20:\n"
            '    Each time round, "abc" contains "a".\n'
            '    Ask the model "Q" and let r (text) be the reply, allowing up to 1 call allowing changes under Alice to:\n'
            "      Spawn with a code.\n"
            "    Add 1 to n.\n"
            "  There is a new order whose code is 5.\n"
        )
        res_u, _, _ = prove_source(bad_clause_unique)
        unique_results = [r for r in res_u if "same code" in r.message or "no two orders" in r.message.lower()]
        self.assertTrue(unique_results)
        self.assertNotEqual(unique_results[-1].status, "holds")

    def test_i4_round8_value_taint_loop_exit_fixed_point_and_actor_scope(self):
        box_taint_repro = (
            "A box has a tag (text) and a private secret (number).\n"
            'There is a box called B1 whose tag is "one" and whose secret is 42.\n'
            'There is a box called B2 whose tag is "two" and whose secret is 99.\n'
            "Let g be B1.\n"
            "If B1's secret is 42:\n"
            "  Set g to B2.\n"
            "To grab a b (box), giving (text):\n"
            "  The answer is b's tag.\n"
            "To peek, giving (text):\n"
            "  Grab g and let t be the result.\n"
            "  The answer is t.\n"
            'Ask the model "Q" and let r (text) be the reply, allowing up to 1 call to:\n'
            "  Peek.\n"
        )
        with self.assertRaises(EnglishError) as ctx1:
            compile_source(box_taint_repro)
        self.assertEqual(ctx1.exception.key, "privacy")

        box_clean_ok = (
            "A box has a tag (text) and a private secret (number).\n"
            'There is a box called B1 whose tag is "one" and whose secret is 42.\n'
            "Let g be B1.\n"
            "To grab a b (box), giving (text):\n"
            "  The answer is b's tag.\n"
            "To peek, giving (text):\n"
            "  Grab g and let t be the result.\n"
            "  The answer is t.\n"
            'Ask the model "Q" and let r (text) be the reply, allowing up to 1 call to:\n'
            "  Peek.\n"
        )
        compile_source(box_clean_ok)

        otherwise_loop_exit = (
            "A user has a private pin (number).\n"
            "There is a user called Ada whose pin is 42.\n"
            "To probe with a g (number), giving (number):\n"
            "  Let ans be 0.\n"
            "  Let i be 0.\n"
            "  While i is less than 2:\n"
            "    Add 1 to i.\n"
            "    If Ada's pin is the g:\n"
            "      Add 0 to i.\n"
            "    Otherwise:\n"
            "      Stop repeating.\n"
            "    Set ans to 1.\n"
            "  The answer is ans.\n"
            'Ask the model "Q" and let r (text) be the reply, allowing up to 1 call to:\n'
            "  Probe with a g.\n"
        )
        with self.assertRaises(EnglishError) as ctx2:
            compile_source(otherwise_loop_exit)
        self.assertEqual(ctx2.exception.key, "privacy")

        late_global_call_dep = (
            "A user has a private pin (number).\n"
            "There is a user called Ada whose pin is 42.\n"
            "Let cached be 0.\n"
            "To fill:\n"
            "  Set cached to the late pin.\n"
            "To peek, giving (number):\n"
            "  The answer is cached.\n"
            "To work out the late pin (number):\n"
            "  The answer is Ada's pin.\n"
            "Fill.\n"
            'Ask the model "Q" and let r (text) be the reply, allowing up to 1 call to:\n'
            "  Peek.\n"
        )
        with self.assertRaises(EnglishError) as ctx3:
            compile_source(late_global_call_dep)
        self.assertEqual(ctx3.exception.key, "privacy")

        keep_inv_helper = (
            "A person has a title (text).\n"
            'There is a person called Alice whose title is "Lead".\n'
            "A user has a private pin (number).\n"
            "There is a user called Ada whose pin is 42.\n"
            "A box has a level (number).\n"
            "There is a box called B whose level is 1.\n"
            "Let guess be 100.\n"
            "To work out the inv (number) of an x (number):\n"
            "  The answer is 100 divided by the x.\n"
            "Keep B's level as the inv of (guess - Ada's pin).\n"
            "To update guess to a g (number):\n"
            "  Set guess to the g.\n"
            "A person may update guess to a g.\n"
            'Ask the model "Q" and let r (text) be the reply, allowing up to 1 call allowing changes under Alice to:\n'
            "  Update guess to a g.\n"
        )
        with self.assertRaises(EnglishError) as ctx4:
            compile_source(keep_inv_helper)
        self.assertEqual(ctx4.exception.key, "privacy")

        late_id_oracle = (
            "A user has a private pin (number).\n"
            "There is a user called Ada whose pin is 42.\n"
            "To id an x (number), giving (number):\n"
            "  The answer is the x.\n"
            "To peek, giving (number):\n"
            "  Id the late pin and let t be the result.\n"
            "  The answer is t.\n"
            "To work out the late pin (number):\n"
            "  The answer is Ada's pin.\n"
            'Ask the model "Q" and let r (text) be the reply, allowing up to 1 call to:\n'
            "  Peek.\n"
        )
        with self.assertRaises(EnglishError) as ctx5:
            compile_source(late_id_oracle)
        self.assertEqual(ctx5.exception.key, "privacy")

        readonly_actor_in_scope = (
            "A person has a title (text).\n"
            'There is a person called Alice whose title is "Lead".\n'
            "To inspect audit, giving (text):\n"
            '  The answer is "ok".\n'
            "A person may inspect audit.\n"
            "Acting as Alice:\n"
            '  Ask the model "Check audit" and let r (text) be the reply, allowing up to 1 call to:\n'
            "    Inspect audit.\n"
            "  Say r.\n"
        )
        def _turn2(q, st, shape, comp):
            return f"got:{shape['tool_history'][-1]['result']}"
        m = ScriptedToolModel([
            {"tool_call": {"name": "inspect audit", "args": {}}},
            _turn2,
        ])
        out, _ = run_src(readonly_actor_in_scope, model=m)
        self.assertEqual(out, ["got:ok"])

    def test_i4_spends_requires_change_authority_and_actor_requirement_propagates_from_caller(self):
        spends_tool = (
            "A person has a title (text).\n"
            'There is a person called Alice whose title is "Lead".\n'
            "To charge budget:\n"
            "  This verb spends $1.\n"
            "A person may charge budget.\n"
            'Ask the model "Q" and let r (text) be the reply, allowing up to 1 call to:\n'
            "  Charge budget.\n"
        )
        with self.assertRaises(EnglishError) as ctx:
            compile_source(spends_tool)
        self.assertEqual(ctx.exception.key, "authority")

        nested_spends_tool = (
            "A person has a title (text).\n"
            'There is a person called Alice whose title is "Lead".\n'
            "To charge budget:\n"
            "  This verb spends $1.\n"
            "A person may charge budget.\n"
            "To check budget, giving (text):\n"
            "  This verb needs an actor.\n"
            "  Charge budget.\n"
            '  Fail because "no".\n'
            "A person may check budget.\n"
            "Acting as Alice:\n"
            '  Ask the model "Q" and let r (text) be the reply, allowing up to 1 call to:\n'
            "    Check budget.\n"
        )
        with self.assertRaises(EnglishError) as ctx_nested:
            compile_source(nested_spends_tool)
        self.assertEqual(ctx_nested.exception.key, "authority")

        spends_allowed = spends_tool.replace(
            "allowing up to 1 call to:",
            "allowing up to 1 call allowing changes under Alice to:",
        )
        compile_source(spends_allowed)

        actor_tool = (
            "A person has a title (text).\n"
            'There is a person called Alice whose title is "Lead".\n'
            "To inspect audit, giving (text):\n"
            "  This verb needs an actor.\n"
            '  The answer is "ok".\n'
            "A person may inspect audit.\n"
            "To check audit, giving (text):\n"
            "  This verb needs an actor.\n"
            '  Ask the model "Check audit" and let r (text) be the reply, allowing up to 1 call to:\n'
            "    Inspect audit.\n"
            "  The answer is r.\n"
            "A person may check audit.\n"
            "Acting as Alice:\n"
            "  Check audit and let result be the result.\n"
            "  Say result.\n"
        )
        def finish(q, state, shape, complaint):
            self.assertEqual(shape["tool_history"][-1]["result"], "ok")
            return "ok"

        model = ScriptedToolModel([
            {"tool_call": {"name": "inspect audit", "args": {}}},
            finish,
        ])
        out, _ = run_src(actor_tool, model=model)
        self.assertEqual(out, ["ok"])

    def test_i4_conditional_authority_and_spend_dependencies_are_checked(self):
        private_authority = (
            "A person has a title (text).\n"
            'There is a person called Alice whose title is "Lead".\n'
            "A user has a private pin (number).\n"
            "There is a user called Ada whose pin is 42.\n"
            "To inspect audit, giving (text):\n"
            '  The answer is "ok".\n'
            "A person may inspect audit when Ada's pin is 42.\n"
            "Acting as Alice:\n"
            '  Ask the model "Q" and let r (text) be the reply, allowing up to 1 call to:\n'
            "    Inspect audit.\n"
        )
        with self.assertRaises(EnglishError) as ctx:
            compile_source(private_authority)
        self.assertEqual(ctx.exception.key, "privacy")

        external_authority = (
            "Use the system library.\n"
            "A person has a title (text).\n"
            'There is a person called Alice whose title is "Lead".\n'
            "To inspect audit, giving (text):\n"
            '  The answer is "ok".\n'
            'A person may inspect audit when the environment value of "PATH" or else "" is not "".\n'
            "Acting as Alice:\n"
            '  Ask the model "Q" and let r (text) be the reply, allowing up to 1 call to:\n'
            "    Inspect audit.\n"
        )
        with self.assertRaises(EnglishError) as ctx2:
            compile_source(external_authority)
        self.assertEqual(ctx2.exception.key, "capability")

        private_spend = (
            "A person has a title (text).\n"
            'There is a person called Alice whose title is "Lead".\n'
            "A user has a private purse (USD).\n"
            'There is a user called Ada whose purse is $5.\n'
            "To charge budget:\n"
            "  This verb spends Ada's purse.\n"
            "A person may charge budget.\n"
            'Ask the model "Q" and let r (text) be the reply, allowing up to 1 call allowing changes under Alice to:\n'
            "  Charge budget.\n"
        )
        with self.assertRaises(EnglishError) as ctx3:
            compile_source(private_spend)
        self.assertEqual(ctx3.exception.key, "privacy")

        private_nested_authority = (
            "A person has a title (text).\n"
            'There is a person called Alice whose title is "Lead".\n'
            "A user has a private pin (number).\n"
            "There is a user called Ada whose pin is 42.\n"
            "To refund an amount (number):\n"
            "  Let x be the amount.\n"
            "A person may refund when the amount is more than 40.\n"
            "To settle, giving (text):\n"
            "  This verb needs an actor.\n"
            "  Refund Ada's pin.\n"
            '  The answer is "ok".\n'
            "A person may settle.\n"
            "Acting as Alice:\n"
            '  Ask the model "Q" and let r (text) be the reply, allowing up to 1 call to:\n'
            "    Settle.\n"
        )
        with self.assertRaises(EnglishError) as ctx4:
            compile_source(private_nested_authority)
        self.assertEqual(ctx4.exception.key, "privacy")

    def test_i4_async_run_waits_for_tool_model_and_result(self):
        source = (
            "To inspect audit, giving (text):\n"
            '  The answer is "ok".\n'
            'Ask the model "Check audit" and let r (text) be the reply, allowing up to 1 call to:\n'
            "  Inspect audit.\n"
            "Say r.\n"
        )
        turns = iter([
            {"tool_call": {"name": "inspect audit", "args": {}}},
            "ok",
        ])

        async def model(question, state, shape, complaint=None):
            await asyncio.sleep(0)
            return next(turns)

        out = []
        asyncio.run(compile_source(source).run_async(out=out.append, model=model))
        self.assertEqual(out, ["ok"])

        sync_turns = iter([
            {"tool_call": {"name": "inspect audit", "args": {}}},
            "ok",
        ])
        out_sync = []
        asyncio.run(compile_source(source).run_async(
            out=out_sync.append,
            model=lambda question, state, shape, complaint=None: next(sync_turns),
        ))
        self.assertEqual(out_sync, ["ok"])

        provider_source = (
            "A responder must know how to:\n"
            "  respond to a q (text), giving (text).\n"
            "Responder is a responder:\n"
            "  To respond to a q (text), giving (text):\n"
            '    The answer is "ok".\n'
            "To inspect audit, giving (text):\n"
            '  The answer is "checked".\n'
            'Using Responder as the model:\n'
            '  Ask the model "Check audit" and let r (text) be the reply, allowing up to 1 call to:\n'
            "    Inspect audit.\n"
            "  Say r.\n"
        )
        out_provider = []
        asyncio.run(compile_source(provider_source).run_async(out=out_provider.append))
        self.assertEqual(out_provider, ["ok"])

    def test_i4_nested_spending_tool_restores_authorization_after_failure(self):
        source = (
            "A person has a title (text).\n"
            'There is a person called Alice whose title is "Lead".\n'
            'There is a person called Helper whose title is "Assistant".\n'
            "To charge a sum (USD) for a failure flag (yes or no):\n"
            "  This verb spends the sum.\n"
            "Alice may charge a sum for a failure flag.\n"
            "Authorize Helper on behalf of Alice to charge up to $1 until tomorrow.\n"
            "To check budget, giving (text):\n"
            "  This verb needs an actor.\n"
            "  Charge $1 for yes.\n"
            '  Fail because "no".\n'
            "A person may check budget.\n"
            'Ask the model "Q" and let r (text) be the reply, allowing up to 2 calls allowing changes under Helper to:\n'
            "  Check budget.\n"
            "Say r.\n"
        )

        def final_reply(question, state, shape, complaint):
            history = shape["tool_history"]
            self.assertEqual(len(history), 2)
            self.assertEqual(history[0]["error"], history[1]["error"])
            return "done"

        model = ScriptedToolModel([
            {"tool_call": {"name": "check budget", "args": {}}},
            {"tool_call": {"name": "check budget", "args": {}}},
            final_reply,
        ])
        out, _ = run_src(source, model=model)
        self.assertEqual(out, ["done"])


if __name__ == "__main__":
    unittest.main()
