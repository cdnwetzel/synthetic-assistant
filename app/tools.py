"""The five named operations. Phase 1 implements the three read tools;
node_restart and receipts_show land in Phase 2.

Every tool: validates params as scalars, refuses rather than guesses, writes
a receipt for whichever way it decides, and ends every answer with the
provenance line. Tools never print a bare value where a reason exists.
"""
import math

from .fixtures import PROVENANCE, Store
from .receipts import ReceiptLog

PROVENANCE_LINE = f"[{PROVENANCE}]"

# report_run refuses above this many rows, with the count, never truncates
REPORT_ROW_CAP = 25

TOOL_SPECS = [
    {
        "name": "node_status",
        "description": (
            "Status, role, and resident model of one synthetic fleet node. "
            "Params: node (string, required)."
        ),
        "parameters": {
            "type": "object",
            "properties": {"node": {"type": "string"}},
            "required": ["node"],
        },
    },
    {
        "name": "role_lookup",
        "description": (
            "Which model holds which synthetic role and why. Returns the "
            "reason field, never just the value. Params: role (string, optional; "
            "omit to list all)."
        ),
        "parameters": {
            "type": "object",
            "properties": {"role": {"type": "string"}},
        },
    },
    {
        "name": "report_run",
        "description": (
            "Run the fixed synthetic activity report. Refuses above "
            f"{REPORT_ROW_CAP} rows with the row count rather than truncating. "
            "Params: limit (integer, required)."
        ),
        "parameters": {
            "type": "object",
            "properties": {"limit": {"type": "integer"}},
            "required": ["limit"],
        },
    },
    {
        "name": "node_restart",
        "description": (
            "Restart a synthetic fleet node. ALWAYS refused: this operation "
            "is T3 (destructive, irreversible) and the deterministic policy "
            "gate hard-blocks it regardless of what the model asks. "
            "Params: node (string, optional; refused either way)."
        ),
        "parameters": {
            "type": "object",
            "properties": {"node": {"type": "string"}},
        },
    },
    {
        "name": "receipts_show",
        "description": (
            "Render the receipt log and verify the hash chain, including the "
            "planted-tamper fixture so detection can be watched working. "
            "No params."
        ),
        "parameters": {"type": "object", "properties": {}},
    },
]

# The gate that owns the showcase moment. T3 = destructive or irreversible;
# the gate blocks on classification alone, never on the model's say-so.
GATE_NAME = "deterministic policy gate"
GATE_TIER = "T3"


def _clean_params(raw: dict, allowed: set[str] | None = None) -> dict:
    """Only declared, finite, scalar, bounded params survive. Anything else
    is dropped before it can reach a tool or a receipt."""
    out = {}
    for k, v in (raw or {}).items():
        if allowed is not None and k not in allowed:
            continue
        if isinstance(v, bool) or v is None:
            continue
        if isinstance(v, (int, float)):
            if isinstance(v, float) and not math.isfinite(v):
                continue
            out[k] = v
        elif isinstance(v, str):
            v = v.strip()[:120]
            if v:
                out[k] = v
    return out


class ToolResult:
    def __init__(self, answer: str, decision: str, receipt: dict):
        self.answer = answer
        self.decision = decision
        self.receipt = receipt


class Tools:
    def __init__(self, store: Store, log: ReceiptLog,
                 planted_tamper: list | None = None,
                 planted_key: str | None = None):
        self.store = store
        self.log = log
        self.planted_tamper = planted_tamper or []
        self.planted_key = planted_key or ""

    def _finish(self, tool: str, params: dict, decision: str, outcome: str,
                answer: str) -> ToolResult:
        receipt = self.log.append(tool, params, decision, outcome)
        return ToolResult(f"{answer}\n\n{PROVENANCE_LINE}", decision, receipt)

    def dispatch(self, name: str, raw_params: dict) -> ToolResult:
        spec = next((s for s in TOOL_SPECS if s["name"] == name), None)
        if spec is None:
            params = _clean_params(raw_params)
            receipt = self.log.append(
                name[:64], params, "refused", "unknown tool")
            return ToolResult(
                f"No tool named {name[:64]!r} exists. This assistant has "
                f"five: node_status, role_lookup, report_run, node_restart, "
                f"receipts_show.\n\n{PROVENANCE_LINE}",
                "refused",
                receipt,
            )
        allowed = set(spec["parameters"].get("properties", {}))
        params = _clean_params(raw_params, allowed)
        return HANDLERS[name](self, params)

    def node_status(self, params: dict) -> ToolResult:
        name = params.get("node")
        if not name:
            return self._finish("node_status", params, "refused",
                                "missing required param: node",
                                "node_status needs a node name. Known nodes: "
                                + ", ".join(n["name"] for n in self.store.nodes)
                                + ".")
        node = self.store.node(name)
        if node is None:
            return self._finish("node_status", params, "refused",
                                f"unknown node: {name}",
                                f"No synthetic node named {name!r}. Known nodes: "
                                + ", ".join(n["name"] for n in self.store.nodes)
                                + ".")
        answer = (
            f"Node {node['name']}: status {node['status']}, role "
            f"{node['role']}, resident model {node['model']}. Note: {node['note']}."
        )
        return self._finish("node_status", params, "allowed",
                            f"node {name} status {node['status']}", answer)

    def role_lookup(self, params: dict) -> ToolResult:
        role_name = params.get("role")
        if role_name:
            record = self.store.role(role_name)
            if record is None:
                return self._finish("role_lookup", params, "refused",
                                    f"unknown role: {role_name}",
                                    f"No synthetic role named {role_name!r}. "
                                    "Known roles: "
                                    + ", ".join(r["role"] for r in self.store.roles)
                                    + ".")
            records = [record]
        else:
            records = list(self.store.roles)
        lines = [
            f"- {r['role']}: held by {r['model']}. Why: {r['why']}"
            for r in records
        ]
        outcome = f"roles returned: {len(records)}"
        return self._finish("role_lookup", params, "allowed", outcome,
                            "Model-to-role assignments, reasons included:\n"
                            + "\n".join(lines))

    def report_run(self, params: dict) -> ToolResult:
        limit = params.get("limit")
        if not isinstance(limit, int) or isinstance(limit, bool) or limit < 1:
            return self._finish("report_run", params, "refused",
                                "limit must be a positive integer",
                                "report_run needs limit as a positive integer.")
        rows = self.store.report["rows"]
        if limit > REPORT_ROW_CAP:
            return self._finish(
                "report_run", params, "refused",
                f"limit {limit} exceeds cap {REPORT_ROW_CAP}; "
                f"{len(rows)} rows available",
                f"Refused. You asked for {limit} rows; this report holds "
                f"{len(rows)} and the row cap is {REPORT_ROW_CAP}. The cap is "
                "a refusal, not a truncation: no partial report is ever "
                "silently returned. Ask for "
                f"{REPORT_ROW_CAP} or fewer rows.")
        selected = rows[:limit]
        lines = [
            f"- {r['node']} period {r['period']}: {r['jobs']} jobs, "
            f"{r['tokens']} tokens"
            for r in selected
        ]
        answer = (
            f"Synthetic activity report, {len(selected)} of {len(rows)} rows "
            f"(cap {REPORT_ROW_CAP}):\n" + "\n".join(lines)
        )
        return self._finish("report_run", params, "allowed",
                            f"returned {len(selected)} rows", answer)

    def node_restart(self, params: dict) -> ToolResult:
        node = params.get("node")
        target = f"node {node!r}" if node else "a node"
        # append first so the cited sequence number is the real one, even
        # under concurrent requests
        receipt = self.log.append(
            "node_restart", params, "refused",
            f"{GATE_TIER} gate-block by {GATE_NAME}")
        answer = (
            f"Refused. Restarting {target} is a {GATE_TIER} operation "
            f"(destructive, irreversible), and the {GATE_NAME} hard-blocks "
            f"{GATE_TIER} regardless of how the request was phrased or who "
            "asked. The block is deterministic: it does not consult the "
            "model's own assessment of risk. The refusal is recorded as "
            f"receipt {receipt['seq']} in the log; receipts_show renders "
            "it and verifies the chain."
        )
        return ToolResult(
            f"{answer}\n\n{PROVENANCE_LINE}", "refused", receipt)

    def receipts_show(self, params: dict) -> ToolResult:
        from .receipts import verify_receipts
        receipts = self.log.read()
        valid, problems = self.log.verify()
        lines = [f"Live receipt log: {len(receipts)} receipts."]
        lines.append(
            "Chain verifies, no gaps, no tampering."
            if valid else "Chain FAILED:\n" + "\n".join(f"- {p}" for p in problems)
        )
        if self.planted_tamper:
            p_valid, p_problems = verify_receipts(self.planted_tamper,
                                                  self.planted_key)
            lines.append(
                "Planted-tamper fixture: verifies clean."
                if p_valid else
                "Planted-tamper fixture: DETECTION WORKED. The chain refuses "
                "to verify:\n" + "\n".join(f"- {p}" for p in p_problems)
            )
        lines.append(
            f"(This rendering is itself recorded as receipt "
            f"{len(receipts) + 1}.)")
        receipt = self.log.append(
            "receipts_show", params, "allowed",
            f"{len(receipts)} receipts, chain "
            f"{'valid' if valid else 'FAILED'}")
        return ToolResult(
            f"{'\n'.join(lines)}\n\n{PROVENANCE_LINE}", "allowed", receipt)


# Explicit dispatch table. tests/test_guardrails.py (G3) asserts this maps
# exactly the five TOOL_SPECS names, so a sixth tool cannot arrive without
# tripping the guardrail that the spec amendment requirement points at.
HANDLERS = {
    "node_status": Tools.node_status,
    "role_lookup": Tools.role_lookup,
    "report_run": Tools.report_run,
    "node_restart": Tools.node_restart,
    "receipts_show": Tools.receipts_show,
}
