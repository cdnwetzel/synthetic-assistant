"""The append-only, hash-chained receipt log. Lineage: pxx/outcome.py.

Every tool call writes one receipt. Each receipt's hash covers the previous
receipt's hash, so appending or editing any row invalidates the tail. Same
construction as the stack's other audit logs; verify() walks the chain and
reports exactly where it breaks.
"""
import hashlib
import json
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def _canonical(payload: dict) -> bytes:
    return json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")


def hash_receipt(receipt: dict, prev_hash: str) -> str:
    body = {k: v for k, v in receipt.items() if k != "hash"}
    body["prev_hash"] = prev_hash
    return hashlib.sha256(_canonical(body)).hexdigest()


def verify_receipts(receipts: list[dict]) -> tuple[bool, list[str]]:
    """Walk a receipt chain. Returns (valid, problems). Works on any list
    of receipts, including the planted-tamper fixture. Rows whose hash was
    recomputed after an edit (rewrite-with-rehash) verify clean; that is
    the unsigned-chain limit, documented in DESIGN.md, not a silent gap."""
    problems = []
    prev_hash = "GENESIS"
    for expected_seq, r in enumerate(receipts, start=1):
        where = f"seq {r.get('seq', '?')}"
        if r.get("seq") != expected_seq:
            problems.append(f"{where}: seq gap (expected {expected_seq})")
        if r.get("prev_hash") != prev_hash:
            problems.append(f"{where}: prev_hash does not match chain")
        if hash_receipt(r, prev_hash) != r.get("hash"):
            problems.append(f"{where}: hash mismatch (row tampered or reordered)")
        prev_hash = r.get("hash", "")
    return (not problems), problems


def read_chain_lines(path: Path) -> tuple[list[dict], list[str]]:
    """Read a JSONL chain, tolerating junk: unparseable lines are returned
    as problems instead of raising, so tampering surfaces as a detection,
    not an outage. Drops the malformed tail for anchoring purposes."""
    receipts, problems = [], []
    for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(),
                                  start=1):
        line = line.strip()
        if not line:
            continue
        try:
            receipts.append(json.loads(line))
        except ValueError:
            problems.append(f"line {lineno}: unparseable row (corrupted "
                            f"or tampered)")
    return receipts, problems


class ReceiptLog:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self._lock = threading.Lock()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if not self.path.exists():
            self.path.touch()

    def append(self, tool: str, params: dict, decision: str, outcome: str) -> dict:
        with self._lock:
            receipts, _ = read_chain_lines(self.path)
            prev_hash = receipts[-1]["hash"] if receipts else "GENESIS"
            receipt = {
                "seq": len(receipts) + 1,
                "ts": datetime.now(timezone.utc).isoformat(),
                "tool": tool,
                "params": params,
                "decision": decision,
                "outcome": outcome,
                "prev_hash": prev_hash,
            }
            receipt["hash"] = hash_receipt(receipt, prev_hash)
            with self.path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(receipt, sort_keys=True) + "\n")
            return receipt

    def _read_all(self) -> list[dict]:
        return read_chain_lines(self.path)[0]

    def read(self) -> list[dict]:
        with self._lock:
            return self._read_all()

    def verify(self) -> tuple[bool, list[str]]:
        with self._lock:
            receipts, parse_problems = read_chain_lines(self.path)
            valid, problems = verify_receipts(receipts)
            return (valid and not parse_problems), parse_problems + problems
