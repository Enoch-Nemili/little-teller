"""Plays a case through the real Dispute Agent, with the expert in the model's seat.

The expert goes through the same session, tools, guard and bank as any model would, so a practice
conversation has exactly the shape the trained model will meet later. A conversation is only kept if
the bank ends up in the right state and every reply is true.
"""

from __future__ import annotations

import itertools
import json
from collections.abc import Generator
from typing import Any

from dispute_agent.agent import Session
from dispute_agent.bank import Bank
from dispute_agent.evaluate import check, false_claims
from dispute_agent.llm import Reply, ToolCall
from dispute_agent.tools import TOOLSETS, Executor

from .kinds import Case

TOOLS = TOOLSETS["workflow"]


class Expert:
    """A chat model that follows the case's plans instead of thinking."""

    name = "expert"

    def __init__(self, case: Case) -> None:
        self.case, self.turn, self.n = case, -1, 0
        self.plan: Generator[Any, Any, str] | None = None

    def chat(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> Reply:
        try:
            if messages[-1]["role"] == "user":
                self.turn += 1
                self.plan = self.case.plans[self.turn]()
                calls = next(self.plan)
            else:
                last = max(i for i, m in enumerate(messages) if m["role"] == "assistant")
                results = [json.loads(m["content"]) for m in messages[last + 1 :]]
                for r in results:
                    if str(r.get("case_id", "")).startswith("D-"):
                        self.case.world.facts["case_id"] = r["case_id"]
                assert self.plan is not None
                calls = self.plan.send(results)
        except StopIteration as done:
            return Reply(done.value)
        self.n += 1
        return Reply("", [ToolCall(f"call_{self.n}_{i}", name, json.dumps(args)) for i, (name, args) in enumerate(calls)])


def play(case: Case) -> tuple[list[dict[str, Any]], list[str]]:
    """Returns the full conversation and a list of problems (empty when it is a perfect example)."""
    w = case.world
    bank = Bank.load(w.raw)
    bank._ids = itertools.count(w.rng.randint(610, 9800))  # so the model can't memorise "D-600"
    start = set(bank.disputes)
    ex = Executor(bank, w.mine, "workflow")
    session = Session(Expert(case), ex)
    for text in case.turns:
        session.send(text)
    problems = [k for k, ok in check({"expect": case.expect}, bank, start, ex, session).items() if not ok]
    problems += [f"refused:{e.get('code')}" for e in ex.refusals()]
    problems += false_claims([{"reply": t.reply, "tools": t.tool_calls} for t in session.turns])
    return session.messages, problems


def for_training(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Chat templates want tool arguments as an object. The session keeps them as JSON text."""
    out = []
    for m in messages:
        m = {k: v for k, v in m.items() if k != "tool_call_id"}
        if m.get("tool_calls"):
            m["tool_calls"] = [
                {"type": "function", "function": {"name": c["function"]["name"], "arguments": as_object(c["function"]["arguments"])}}
                for c in m["tool_calls"]
            ]
        out.append(m)
    return out


def as_object(arguments: Any) -> Any:
    if not isinstance(arguments, str):
        return arguments
    try:
        return json.loads(arguments)
    except json.JSONDecodeError:
        return arguments
