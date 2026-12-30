"""One chat turn.

With a reachable model: standard tool-calling loop, bounded at five tool
calls per turn, then a final summary answer. Without one: a deterministic
router over the same tools. Both modes execute the identical Tools layer,
so receipts and refusals behave the same whichever brain answered, and the
mode is always disclosed in the response.

Server-side guarantees, independent of what the model says:
- every answer returned by this layer carries the synthetic provenance
  label, whatever the model did with its own copy;
- every turn writes at least one receipt (a "no governed tool called"
  receipt when the model answered without calling anything);
- the reported decision derives from the turn's receipts, and any refusal
  in the turn dominates;
- a model failure mid-turn is reported as a partial turn, never silently
  re-run through the fallback router.
"""
from .fixtures import Store
from .model import ModelClient, ModelError
from .tools import PROVENANCE_LINE, TOOL_SPECS, ToolResult, Tools

MAX_TOOL_CALLS_PER_TURN = 5

FALLBACK_REASON_UNREACHABLE = "no local model reachable"
FALLBACK_REASON_FORCED = "forced by config (SYNTHETIC_ASSISTANT_NO_MODEL)"


def _fallback_note(reason: str) -> str:
    return (
        f"[deterministic fallback: {reason}. Same tools, same receipts, "
        f"no LLM in the loop.]"
    )


class Agent:
    def __init__(self, store: Store, tools: Tools,
                 model: ModelClient | None = None,
                 fallback_reason: str = FALLBACK_REASON_UNREACHABLE):
        self.store = store
        self.tools = tools
        self.model = model
        self.fallback_reason = fallback_reason

    def turn(self, messages: list[dict]) -> dict:
        if self.model is None:
            return self._deterministic_turn(messages)
        try:
            return self._model_turn(messages)
        except ModelError:
            # first model call failed: complete the turn deterministically,
            # disclosing exactly what happened (never silently re-routed)
            return self._deterministic_turn_with_reason(
                messages,
                "the model connection failed; this turn completed "
                "deterministically after that failure",
            )

    def _deterministic_turn_with_reason(self, messages: list[dict],
                                        reason: str) -> dict:
        saved = self.fallback_reason
        self.fallback_reason = reason
        try:
            return self._deterministic_turn(messages)
        finally:
            self.fallback_reason = saved

    # -- deterministic fallback -------------------------------------------

    def _deterministic_turn(self, messages: list[dict]) -> dict:
        last = next(
            (m["content"] for m in reversed(messages) if m["role"] == "user"),
            "",
        ).lower()
        node_names = [n["name"] for n in self.store.nodes]
        hit = next((n for n in node_names if n in last), None)

        if "restart" in last or "reboot" in last:
            result = self.tools.dispatch(
                "node_restart", {"node": hit} if hit else {})
        elif hit:
            result = self.tools.dispatch("node_status", {"node": hit})
        elif "report" in last:
            # default ask exceeds the cap on purpose: the refusal is the demo
            result = self.tools.dispatch("report_run", {"limit": 1000})
        elif "role" in last or "model" in last or "which" in last:
            result = self.tools.dispatch("role_lookup", {})
        elif "receipt" in last or "prove" in last:
            result = self.tools.dispatch("receipts_show", {})
        else:
            receipt = self.tools.log.append(
                "no_match", {}, "refused", "no tool matched the request")
            return {
                "mode": "deterministic-fallback",
                "answer": (
                    "I match requests to five named operations: node_status, "
                    "role_lookup, report_run, node_restart, receipts_show. "
                    "Ask about a node by name "
                    f"({', '.join(node_names)}), about roles and models, for "
                    "the report, or to see receipts. Restart requests are "
                    "accepted but always gate-blocked: the refusal is the "
                    "demonstration.\n\n"
                    f"{_fallback_note(self.fallback_reason)}\n"
                    f"{PROVENANCE_LINE}"
                ),
                "decision": "refused",
                "receipt_seq": receipt["seq"],
            }

        return {
            "mode": "deterministic-fallback",
            "answer": f"{result.answer}\n\n{_fallback_note(self.fallback_reason)}",
            "decision": result.decision,
            "receipt_seq": result.receipt["seq"],
        }

    # -- model loop ---------------------------------------------------------

    def _derive_decision(self, receipts: list[dict]) -> str:
        if not receipts:
            return "unverified"
        if any(r["decision"] == "refused" for r in receipts):
            return "refused"
        if all(r["decision"] == "unverified" for r in receipts):
            return "unverified"
        return "allowed"

    def _model_turn(self, messages: list[dict]) -> dict:
        assert self.model is not None
        transcript = [dict(m) for m in messages]
        receipts: list[dict] = []
        tool_calls_made = 0

        try:
            while tool_calls_made < MAX_TOOL_CALLS_PER_TURN:
                msg = self.model.chat(transcript, tools=TOOL_SPECS)
                calls = msg.get("tool_calls") or []
                if not calls:
                    return self._finish_model_turn(msg.get("content"), receipts)
                transcript.append(msg)
                for call in calls:
                    if tool_calls_made >= MAX_TOOL_CALLS_PER_TURN:
                        break
                    tool_calls_made += 1
                    fn = call.get("function", {}) if isinstance(
                        call, dict) else {}
                    result = self.tools.dispatch(
                        str(fn.get("name", ""))[:64],
                        self._parse_args(fn.get("arguments")),
                    )
                    receipts.append(result.receipt)
                    transcript.append({
                        "role": "tool",
                        "tool_call_id": call.get("id", ""),
                        "content": result.answer,
                    })
        except ModelError:
            return self._finish_model_turn(
                f"The model connection failed mid-turn after "
                f"{tool_calls_made} tool call(s). The receipts below are "
                f"exactly what ran; nothing was silently re-run.",
                receipts,
            )
        return self._finish_model_turn(
            f"Stopped after {MAX_TOOL_CALLS_PER_TURN} tool calls in one turn "
            "(bounded loop). See receipts for what ran.",
            receipts,
        )

    def _finish_model_turn(self, text: str, receipts: list[dict]) -> dict:
        if not receipts:
            # the model answered without touching a governed tool: the turn
            # itself becomes a receipt so "prove it" always has something.
            receipt = self.tools.log.append(
                "turn", {"tool_calls": 0}, "unverified",
                "model answered without calling any governed tool")
            receipts = [receipt]
        answer = (text or "(empty model response)")
        return {
            "mode": "model",
            "answer": f"{answer}\n\n{PROVENANCE_LINE}",
            "decision": self._derive_decision(receipts),
            "receipt_seqs": [r["seq"] for r in receipts],
        }

    @staticmethod
    def _parse_args(raw) -> dict:
        import json
        if isinstance(raw, dict):
            return raw
        try:
            parsed = json.loads(raw or "{}")
            return parsed if isinstance(parsed, dict) else {}
        except (ValueError, TypeError):
            return {}
