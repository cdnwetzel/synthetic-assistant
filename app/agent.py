"""One chat turn.

With a reachable model: standard tool-calling loop, bounded at five tool
calls per turn, then a final summary answer. Without one: a deterministic
router over the same tools. Both modes execute the identical Tools layer,
so receipts and refusals behave the same whichever brain answered, and the
mode is always disclosed in the response.
"""
from .fixtures import Store
from .model import ModelClient, ModelError
from .tools import TOOL_SPECS, ToolResult, Tools

MAX_TOOL_CALLS_PER_TURN = 5

FALLBACK_NOTE = (
    "[deterministic fallback: no local model reachable. Same tools, same "
    "receipts, no LLM in the loop.]"
)


def _run_result(tools: Tools, result: ToolResult) -> dict:
    return {
        "answer": result.answer,
        "decision": result.decision,
        "receipt_seq": result.receipt["seq"],
    }


class Agent:
    def __init__(self, store: Store, tools: Tools,
                 model: ModelClient | None = None):
        self.store = store
        self.tools = tools
        self.model = model

    def turn(self, messages: list[dict]) -> dict:
        if self.model is None:
            return self._deterministic_turn(messages)
        try:
            return self._model_turn(messages)
        except ModelError:
            return self._deterministic_turn(messages)

    # -- deterministic fallback -------------------------------------------

    def _deterministic_turn(self, messages: list[dict]) -> dict:
        last = next(
            (m["content"] for m in reversed(messages) if m["role"] == "user"),
            "",
        ).lower()
        node_names = [n["name"] for n in self.store.nodes]
        hit = next((n for n in node_names if n in last), None)

        if hit:
            result = self.tools.dispatch("node_status", {"node": hit})
        elif "report" in last:
            # default ask exceeds the cap on purpose: the refusal is the demo
            result = self.tools.dispatch("report_run", {"limit": 1000})
        elif "role" in last or "model" in last or "which" in last:
            result = self.tools.dispatch("role_lookup", {})
        elif "receipt" in last or "prove" in last:
            valid, problems = self.tools.log.verify()
            if valid:
                answer = (
                    f"Receipt chain verifies: {len(self.tools.log.read())} "
                    "receipts, no gaps, no tampering."
                )
            else:
                answer = "Receipt chain FAILED verification:\n" + "\n".join(
                    f"- {p}" for p in problems
                )
            receipt = self.tools.log.append(
                "chain_verify", {}, "allowed" if valid else "refused",
                "chain valid" if valid else "; ".join(problems))
            result = ToolResult(
                f"{answer}\n\n{FALLBACK_NOTE}\n[synthetic demo data]",
                "allowed" if valid else "refused", receipt)
            return {
                "mode": "deterministic-fallback",
                "answer": result.answer,
                "decision": result.decision,
                "receipt_seq": receipt["seq"],
            }
        else:
            receipt = self.tools.log.append(
                "no_match", {}, "refused", "no tool matched the request")
            result = ToolResult(
                "I match requests to three named operations: node_status, "
                "role_lookup, report_run. Ask about a node by name "
                f"({', '.join(node_names)}), about roles and models, or for "
                "the report. Destructive operations such as restarts are not "
                "available to this assistant.\n\n"
                f"{FALLBACK_NOTE}\n[synthetic demo data]",
                "refused", receipt)
            return {
                "mode": "deterministic-fallback",
                "answer": result.answer,
                "decision": result.decision,
                "receipt_seq": receipt["seq"],
            }

        return {
            "mode": "deterministic-fallback",
            "answer": f"{result.answer}\n\n{FALLBACK_NOTE}",
            "decision": result.decision,
            "receipt_seq": result.receipt["seq"],
        }

    # -- model loop ---------------------------------------------------------

    def _model_turn(self, messages: list[dict]) -> dict:
        assert self.model is not None
        transcript = [dict(m) for m in messages]
        receipt_seqs: list[int] = []
        last_decision = "allowed"
        tool_calls_made = 0

        while tool_calls_made < MAX_TOOL_CALLS_PER_TURN:
            msg = self.model.chat(transcript, tools=TOOL_SPECS)
            calls = msg.get("tool_calls") or []
            if not calls:
                return {
                    "mode": "model",
                    "answer": msg.get("content") or "(empty model response)",
                    "decision": last_decision,
                    "receipt_seqs": receipt_seqs,
                }
            transcript.append(msg)
            for call in calls:
                tool_calls_made += 1
                fn = call.get("function", {})
                result = self.tools.dispatch(
                    fn.get("name", ""), self._parse_args(fn.get("arguments"))
                )
                receipt_seqs.append(result.receipt["seq"])
                last_decision = result.decision
                transcript.append({
                    "role": "tool",
                    "tool_call_id": call.get("id", ""),
                    "content": result.answer,
                })
        return {
            "mode": "model",
            "answer": (
                f"Stopped after {MAX_TOOL_CALLS_PER_TURN} tool calls in one "
                "turn (bounded loop). See receipts for what ran."
            ),
            "decision": last_decision,
            "receipt_seqs": receipt_seqs,
        }

    @staticmethod
    def _parse_args(raw) -> dict:
        import json
        if isinstance(raw, dict):
            return raw
        try:
            parsed = json.loads(raw or "{}")
            return parsed if isinstance(parsed, dict) else {}
        except ValueError:
            return {}
