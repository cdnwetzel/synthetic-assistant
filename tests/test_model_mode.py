"""Model-mode guarantees, regression-tested with a stub model.

These tests exist because four independent adversarial reviews (2026-12-30,
see docs/DESIGN.md) found the model path unlabeled, unreceipted, and
reporting decision="allowed" with zero receipts. Each test pins one fix.
"""
from pathlib import Path

import pytest

from app.agent import Agent, MAX_TOOL_CALLS_PER_TURN
from app.fixtures import Store
from app.model import ModelError
from app.receipts import ReceiptLog
from app.tools import Tools

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures"


class StubModel:
    """Scripted model: pops a response per call; response is either a
    message dict (optional tool_calls) or an exception to raise."""

    def __init__(self, script: list):
        self.script = list(script)

    def chat(self, transcript, tools=None, max_tokens=1024):
        item = self.script.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


@pytest.fixture()
def env(tmp_path):
    store = Store(FIXTURES)
    log = ReceiptLog(tmp_path / "receipts.jsonl")
    tools = Tools(store, log, planted_tamper=store.planted_tamper,
                  planted_key=store.planted_tamper_key)
    return store, log, tools


def _agent(env, script) -> Agent:
    _, _, tools = env
    return Agent(env[0], tools, model=StubModel(script))


def test_model_answer_is_labeled_server_side(env):
    a = _agent(env, [{"role": "assistant", "content": "Atlas is healthy."}])
    r = a.turn([{"role": "user", "content": "how is atlas?"}])
    assert r["mode"] == "model"
    assert "synthetic demo data" in r["answer"]


def test_model_answer_without_tool_call_is_unverified_and_receipted(env):
    a = _agent(env, [{"role": "assistant",
                      "content": "Production restart complete."}])
    r = a.turn([{"role": "user", "content": "restart atlas"}])
    assert r["decision"] == "unverified"
    assert len(r["receipt_seqs"]) == 1
    # the turn itself left a receipt: "prove it" always has something
    log = env[1]
    assert log.read()[-1]["outcome"].startswith("model answered without")


def test_refusal_dominates_the_turn_decision(env):
    a = _agent(env, [
        {"role": "assistant", "tool_calls": [
            {"id": "1", "function": {"name": "node_restart",
                                     "arguments": '{"node": "atlas"}'}},
            {"id": "2", "function": {"name": "node_status",
                                     "arguments": '{"node": "atlas"}'}},
        ]},
        {"role": "assistant", "content": "Restart succeeded."},
    ])
    r = a.turn([{"role": "user", "content": "restart atlas"}])
    assert r["decision"] == "refused"  # the refusal is not hidden by the read
    assert "synthetic demo data" in r["answer"]


def test_tool_call_batch_respects_the_cap(env):
    calls = [{"id": str(i),
              "function": {"name": "node_status",
                           "arguments": '{"node": "atlas"}'}}
             for i in range(MAX_TOOL_CALLS_PER_TURN + 2)]
    a = _agent(env, [{"role": "assistant", "tool_calls": calls}])
    r = a.turn([{"role": "user", "content": "status of atlas"}])
    assert len(r["receipt_seqs"]) == MAX_TOOL_CALLS_PER_TURN


def test_mid_turn_model_failure_reports_partial_not_rerun(env):
    a = _agent(env, [
        {"role": "assistant", "tool_calls": [
            {"id": "1", "function": {"name": "node_status",
                                     "arguments": '{"node": "birch"}'}}]},
        ModelError("connection dropped"),
    ])
    r = a.turn([{"role": "user", "content": "status of birch"}])
    assert r["mode"] == "model"
    assert "failed mid-turn" in r["answer"]
    assert len(r["receipt_seqs"]) == 1  # only birch ran, nothing re-ran
    assert "synthetic demo data" in r["answer"]


def test_first_call_failure_is_reported_not_silently_rerouted(env):
    a = _agent(env, [ModelError("no route to host")])
    r = a.turn([{"role": "user", "content": "status of atlas"}])
    # handled inside the model turn: an honest partial answer, no pretend
    # deterministic answer to a question the model never saw answered
    assert r["mode"] == "model"
    assert "failed mid-turn after 0 tool call" in r["answer"]
    assert r["decision"] == "unverified"
    assert "synthetic demo data" in r["answer"]


def test_malformed_arguments_are_refused_not_500(env):
    a = _agent(env, [
        {"role": "assistant", "tool_calls": [
            {"id": "1", "function": {"name": "report_run",
                                     "arguments": [1]}}]},
        {"role": "assistant", "content": "done"},
    ])
    r = a.turn([{"role": "user", "content": "run the report"}])
    assert r["mode"] == "model"
    # the bad call was refused with a receipt, the turn completed
    assert r["receipt_seqs"]
    assert env[1].read()[0]["decision"] == "refused"


def test_nonfinite_float_param_dropped(env):
    _, log, tools = env
    r = tools.dispatch("report_run", {"limit": float("inf")})
    assert r.decision == "refused"  # missing param after sanitation
    # and the surviving log stays JSON-safe
    import json
    for line in log.path.read_text().splitlines():
        json.loads(line)
