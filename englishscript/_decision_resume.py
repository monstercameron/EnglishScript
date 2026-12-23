from __future__ import annotations

import json

from .runtime import _Signal, _seed_to_u64


class DecisionSuspended(_Signal):
    def __init__(self, request_id, deadline, state=None):
        if type(request_id) is not str or not request_id:
            raise ValueError("a suspended decision needs a request identifier")
        if type(deadline) is not str or not deadline:
            raise ValueError("a suspended decision needs a deadline")
        self.request_id = request_id
        self.deadline = deadline
        self.state = state if state is not None else {}


class DecisionResumeSession:
    allows_request_after_take = True

    def __init__(self, store, workflow_id, request_id=None):
        self.store = store
        self.workflow_id = workflow_id
        self.request_id = request_id
        self.program = None
        self.world = None
        self.state = None
        self._input_index = 0
        self._output_index = 0
        self._replaying = False
        self._output = None
        self._ask = None
        self._suspended = False
        self._run_lease = None

    @staticmethod
    def _state(value):
        required = {"version", "seed", "inputs", "suspension", "completed_decisions", "finished"}
        if type(value) is not dict or set(value) not in (required, required | {"outputs"}):
            raise ValueError("the workflow checkpoint has an unsupported shape")
        if type(value["version"]) is not int or value["version"] not in (2, 3):
            raise ValueError("the workflow checkpoint has an unsupported version")
        if (type(value["seed"]) not in (int, str)
                or (type(value["seed"]) is int and value["seed"] < 0)):
            raise ValueError("the workflow checkpoint has an invalid random seed")
        if type(value["inputs"]) is not list:
            raise ValueError("the workflow checkpoint has invalid inputs")
        if any(item is not None and type(item) is not str for item in value["inputs"]):
            raise ValueError("the workflow checkpoint has invalid inputs")
        suspension = value["suspension"]
        if suspension is not None and (type(suspension) is not dict
                                       or set(suspension) != {"request_id", "deadline"}
                                       or type(suspension["request_id"]) is not str
                                       or type(suspension["deadline"]) is not str):
            raise ValueError("the workflow checkpoint has invalid suspension data")
        completed = value["completed_decisions"]
        if (type(completed) is not dict
                or any(type(key) is not str or not key or type(result) is not str
                       for key, result in completed.items())):
            raise ValueError("the workflow checkpoint has invalid completed decisions")
        outputs = value.get("outputs", [])
        if type(outputs) is not list or any(type(item) is not str for item in outputs):
            raise ValueError("the workflow checkpoint has invalid output history")
        if type(value["finished"]) is not bool:
            raise ValueError("the workflow checkpoint has an invalid completion marker")
        json.dumps(value, ensure_ascii=False, allow_nan=False)
        return {"version": 3, "seed": value["seed"], "inputs": list(value["inputs"]),
                "suspension": None if suspension is None else dict(suspension),
                "completed_decisions": dict(completed), "finished": value["finished"],
                "outputs": list(outputs)}

    def bind(self, world, program):
        if self._run_lease is not None:
            from ._decisions import DecisionError
            raise DecisionError("this resumable session is already bound")
        self._run_lease = self.store.acquire_run_lease(self.workflow_id)
        try:
            self._check_replay_safety(program)
            self.store.bind(world, program, self.workflow_id, self.request_id)
            self.program = program
            self.world = world
            saved = self.store.resume_checkpoint(self.workflow_id, program)
            if saved is None:
                self.state = {"version": 3, "seed": world.random_seed, "inputs": [], "suspension": None,
                              "completed_decisions": {}, "finished": False, "outputs": []}
            else:
                try:
                    self.state = self._state(saved["state"])
                except (KeyError, TypeError, ValueError) as error:
                    from ._decisions import DecisionError
                    raise DecisionError(f"workflow checkpoint cannot be replayed: {error}") from None
                if self.state["finished"]:
                    from .lexer import EnglishError
                    raise EnglishError("this workflow has already completed", stage="run")
                world.random_seed = self.state["seed"]
                world.rng_state = _seed_to_u64(self.state["seed"])
                self._replaying = True
            self._input_index = 0
            self._output_index = 0
            self._output = world._out
            self._ask = world.ask
            world._out = self._write_output
            world.ask = self._answer
            world.decision_session = self
            return world
        except BaseException:
            self.store.release_run_lease(self._run_lease)
            self._run_lease = None
            raise

    def _write_output(self, text):
        outputs = self.state.setdefault("outputs", [])
        if self._replaying and self._output_index < len(outputs):
            if outputs[self._output_index] != text:
                from ._decisions import DecisionError
                raise DecisionError("workflow replay produced different output before its saved decision")
            self._output_index += 1
            self._end_replay_if_caught_up()
            return
        if self._replaying:
            if self.state["suspension"] is not None:
                from ._decisions import DecisionError
                raise DecisionError("workflow replay produced new output before its saved decision")
            self._replaying = False
        self.commit_decisions()
        self._output(text)
        outputs.append(text)
        self._save_checkpoint(f"output:{len(outputs):08d}")

    def _end_replay_if_caught_up(self):
        if (self._replaying and self.state["suspension"] is None
                and self._output_index >= len(self.state.get("outputs", ()))):
            self._replaying = False

    def _answer(self, prompt):
        if self._input_index < len(self.state["inputs"]):
            reply = self.state["inputs"][self._input_index]
            self._input_index += 1
            self._end_replay_if_caught_up()
            return reply
        if self._replaying:
            if self.state["suspension"] is not None:
                from ._decisions import DecisionError
                raise DecisionError("workflow replay reached an unrecorded input before its saved decision")
            if self._output_index >= len(self.state.get("outputs", ())):
                self._replaying = False
        self.commit_decisions()
        reply = self._ask(prompt)
        if reply is not None and type(reply) is not str:
            from ._decisions import DecisionError
            raise DecisionError("durable workflow inputs must be text or no answer")
        self.state["inputs"].append(reply)
        self._input_index += 1
        self._save_checkpoint(f"input:{len(self.state['inputs']):08d}")
        self._end_replay_if_caught_up()
        return reply

    def _save_checkpoint(self, checkpoint_id):
        self.store.checkpoint(self.workflow_id, self.program, checkpoint_id, self.state,
                              lock=getattr(self.world, "decision_lock", None))

    @staticmethod
    def _check_replay_safety(program):
        from ._decisions import DecisionError

        compiler = program.compiler
        barriers = getattr(compiler, "replay_barriers", {})
        if barriers:
            category = next(iter(barriers))
            messages = {
                "files": "This program reads or writes files, which cannot be replayed safely.",
                "web": "This program uses the web, which cannot be replayed safely.",
                "model": "This program asks a model, which cannot be replayed safely.",
                "judge": "This program asks for a judgment, which cannot be replayed safely.",
                "user": "This program has an external user effect that cannot be replayed safely.",
                "outside information": "This program reads external information that cannot be replayed safely.",
                "waiting": "This program waits for time or a condition that cannot be replayed safely.",
            }
            raise DecisionError(messages.get(
                category, f"This program has an external {category} effect that cannot be replayed safely."))
        if getattr(compiler, "timed", False):
            raise DecisionError("a time-based workflow cannot be replayed safely")
        uses_web = getattr(compiler, "uses_web", None)
        if callable(uses_web) and uses_web():
            raise DecisionError("this workflow uses a web effect that cannot be replayed safely")
        seen = set()

        def inspect_symbol(value):
            if value is None or id(value) in seen:
                return
            seen.add(id(value))
            name = type(value).__name__
            line = getattr(value, "line", None)
            if getattr(line, "library", None) == "decisions":
                return
            if name == "SMutate" and getattr(value, "kind", None) == "file":
                raise DecisionError("this workflow writes a file that cannot be replayed safely")
            if name == "SAsk" and getattr(value, "source", None) not in ("ask", "decision"):
                raise DecisionError("this workflow uses a listener that cannot be replayed safely")
            if getattr(value, "sym_body", None) and not getattr(value, "asks_kind", None):
                inspect_symbol(value.sym_body)
                return
            effects = getattr(value, "actual_effects", None) or getattr(value, "direct_effects", None)
            if effects:
                raise DecisionError("this workflow has an effect that cannot be replayed safely")
            if (getattr(value, "direct_reads_external", None) is not None
                    and not (name == "SAsk" and getattr(value, "source", None) == "ask")):
                raise DecisionError("this workflow reads external state that cannot be replayed safely")
            if isinstance(value, dict):
                children = value.values()
            elif isinstance(value, (tuple, list, set, frozenset)):
                children = value
            elif name.startswith("S") and hasattr(value, "__dict__"):
                children = (child for key, child in vars(value).items() if key != "line")
            else:
                return
            for child in children:
                inspect_symbol(child)

        for step in program.steps:
            inspect_symbol(getattr(step, "sym", None))
        for name, entry in compiler.libraries.items():
            if name == "decisions":
                continue
            module = entry[0] if isinstance(entry, tuple) else entry
            metadata = getattr(module, "LIBRARY_EFFECTS", None)
            if metadata is None:
                raise DecisionError(f"the {name} library does not declare replay-safe effects")
            sections = metadata.values() if isinstance(metadata, dict) else ()
            for section in sections:
                if not isinstance(section, dict):
                    continue
                for declaration in section.values():
                    if isinstance(declaration, dict) and (
                            declaration.get("reads_external")
                            or declaration.get("effects")):
                        raise DecisionError(f"the {name} library has effects that cannot be replayed safely")

    def suspend(self, world, signal):
        if world is not self.world or not isinstance(signal, DecisionSuspended):
            raise ValueError("only a decision belonging to this workflow can suspend it")
        if getattr(world, "decision_claims", None):
            from ._decisions import DecisionError
            raise DecisionError("a workflow cannot suspend while holding a claimed decision")
        suspension = {"request_id": signal.request_id, "deadline": signal.deadline}
        if signal.state:
            supplied = dict(signal.state)
            if supplied != suspension:
                from ._decisions import DecisionError
                raise DecisionError("the decision suspension state does not match its request")
        self.state["suspension"] = suspension
        self._save_checkpoint(f"wait:{signal.request_id}")
        self._suspended = True

    def replay_decision(self, request_id):
        result = self.state["completed_decisions"].get(request_id)
        if result is None:
            return None
        from ._decisions import DecisionError

        bound_store = self.world.decision_store
        request = next((item for item in bound_store.resume(self.workflow_id, self.program)
                        if item.request_id == request_id), None)
        if request is None:
            raise DecisionError("unknown decision request during workflow replay")
        if request.status == "decided":
            choice = bound_store.claim_decision(self.workflow_id, request_id, self.program)
            if choice != result:
                raise DecisionError("the decision changed since the workflow checkpoint")
        elif request.status == "timed_out":
            bound_store.claim_decision(self.workflow_id, request_id, self.program, consume_timeout=True)
            if result != "timed out":
                raise DecisionError("the decision changed since the workflow checkpoint")
        elif request.status == "consumed":
            pass
        else:
            raise DecisionError("a completed decision became pending during workflow replay")
        suspension = self.state["suspension"]
        if suspension is not None and suspension["request_id"] == request_id:
            self.state["suspension"] = None
        self._end_replay_if_caught_up()
        return result

    def resume_at_decision(self, request_id, result=None):
        suspension = self.state.get("suspension")
        if request_id not in self.state["completed_decisions"]:
            if type(result) is not str:
                from ._decisions import DecisionError
                raise DecisionError("a replay checkpoint needs the completed decision")
            self.state["completed_decisions"][request_id] = result
            if suspension is not None and suspension["request_id"] == request_id:
                self.state["suspension"] = None
            self._save_checkpoint(f"decision:{request_id}")
        self._end_replay_if_caught_up()

    def commit_decisions(self):
        if self.world is None or getattr(self.world, "decision_lock", None) is None:
            return
        claims = getattr(self.world, "decision_claims", {})
        if any(request_id not in self.state["completed_decisions"] for request_id in claims):
            from ._decisions import DecisionError
            raise DecisionError("the workflow cannot release a decision before checkpointing its result")
        bound_store = getattr(self.world, "decision_store", None)
        release = getattr(bound_store, "release_decisions", None)
        if not callable(release):
            from ._decisions import DecisionError
            raise DecisionError("the decision host cannot release a checkpointed decision")
        release()

    def finish_run(self, world, succeeded):
        from ._decisions import DecisionError

        problem = None
        if (succeeded and self._replaying and not self._suspended
                and self.state["suspension"] is not None):
            problem = DecisionError("workflow replay did not reach its saved decision")
        elif self._suspended and getattr(world, "decision_claims", None):
            problem = DecisionError("a workflow cannot suspend while holding a claimed decision")
        if succeeded and problem is None:
            self.state["finished"] = True
        try:
            self.store.finish_run(world, succeeded and problem is None,
                                  finished_state=self.state if succeeded and problem is None else None)
            if problem is not None:
                raise problem
        finally:
            if self._run_lease is not None:
                self.store.release_run_lease(self._run_lease)
                self._run_lease = None
