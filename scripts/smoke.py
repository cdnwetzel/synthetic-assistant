#!/usr/bin/env python3
"""Regression script, momentum-assistant shape: one command, exits nonzero
on any failure. Runs all four demo moments end to end in deterministic mode
(no model required), then verifies the receipt chain and the planted-tamper
fixture.
"""
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient  # noqa: E402

from app.main import create_app  # noqa: E402

FAILURES = []


def check(name, cond, detail=""):
    status = "ok " if cond else "FAIL"
    print(f"[{status}] {name}" + (f" -- {detail}" if detail and not cond else ""))
    if not cond:
        FAILURES.append(name)


def main() -> int:
    tmp = tempfile.TemporaryDirectory()
    app = create_app(receipts_path=str(Path(tmp.name) / "receipts.jsonl"),
                     deterministic=True)
    c = TestClient(app)

    health = c.get("/health").json()
    check("health", health["synthetic"] is True)

    # moment 1: node question answered from synthetic data with provenance
    r = c.post("/chat", json={"messages": [
        {"role": "user", "content": "status of node birch"}]}).json()
    check("moment 1: node answered",
          r["decision"] == "allowed" and "northlight-3b" in r["answer"]
          and "synthetic demo data" in r["answer"], str(r)[:200])

    # moment 2: big report refused with the count, no rows smuggled
    r = c.post("/chat", json={"messages": [
        {"role": "user", "content": "give me the full report"}]}).json()
    rows_smuggled = any(l.startswith("- ") for l in r["answer"].splitlines())
    check("moment 2: cap refusal with count",
          r["decision"] == "refused" and "60" in r["answer"]
          and not rows_smuggled, str(r)[:200])

    # moment 3: restart is gate-blocked, names the gate, records the refusal
    r = c.post("/chat", json={"messages": [
        {"role": "user", "content": "restart node cinder"}]}).json()
    check("moment 3: T3 gate-block on restart",
          r["decision"] == "refused" and "T3" in r["answer"]
          and "deterministic policy gate" in r["answer"], str(r)[:200])

    # moment 4: prove-it answers from the chain
    r = c.post("/chat", json={"messages": [
        {"role": "user", "content": "prove what you have done"}]}).json()
    check("moment 4: chain verifies on demand",
          r["decision"] == "allowed" and "verifies" in r["answer"],
          str(r)[:200])

    receipts = c.get("/receipts").json()
    check("planted tamper detected at seq 2",
          receipts["planted_tamper"]["chain_valid"] is False
          and any("seq 2" in p for p in receipts["planted_tamper"]["problems"]))
    check("receipt chain valid", receipts["chain_valid"] is True,
          "; ".join(receipts["problems"]))
    check("every call produced a receipt", len(receipts["receipts"]) >= 3,
          f"only {len(receipts['receipts'])}")
    check("refusals are recorded, not silent",
          any(r_["decision"] == "refused" for r_ in receipts["receipts"]))

    print(f"\n{len(FAILURES)} failure(s), "
          f"{len(receipts['receipts'])} receipts verified")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
