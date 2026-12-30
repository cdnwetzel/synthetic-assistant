"""Phase 1: tool behavior + receipts. The guardrail tests remain the
product's floor; these tests are its claims."""
import json
from pathlib import Path

import pytest

from app.fixtures import Store
from app.receipts import ReceiptLog
from app.tools import REPORT_ROW_CAP, Tools

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures"


@pytest.fixture()
def tools(tmp_path):
    store = Store(FIXTURES)
    log = ReceiptLog(tmp_path / "receipts.jsonl")
    return Tools(store, log, planted_tamper=store.planted_tamper,
                 planted_key=store.planted_tamper_key), log, store


def test_node_status_allowed_with_provenance(tools):
    t, log, _ = tools
    r = t.dispatch("node_status", {"node": "atlas"})
    assert r.decision == "allowed"
    assert "healthy" in r.answer and "meridian-13b" in r.answer
    assert "synthetic demo data" in r.answer
    assert len(log.read()) == 1


def test_node_status_unknown_node_refused(tools):
    t, log, _ = tools
    r = t.dispatch("node_status", {"node": "meridian"})
    assert r.decision == "refused"
    assert "known nodes" in r.answer.lower()
    assert log.read()[-1]["decision"] == "refused"


def test_node_status_missing_param_refused(tools):
    t, _, _ = tools
    r = t.dispatch("node_status", {})
    assert r.decision == "refused"


def test_role_lookup_returns_reasons_not_bare_values(tools):
    t, _, _ = tools
    r = t.dispatch("role_lookup", {})
    assert r.decision == "allowed"
    for role in ("generalist", "scribe", "verifier"):
        assert role in r.answer
    assert "Why:" in r.answer


def test_role_lookup_specific(tools):
    t, _, _ = tools
    r = t.dispatch("role_lookup", {"role": "verifier"})
    assert "halcyon-7b" in r.answer
    assert "refusal precision" in r.answer


def test_role_lookup_unknown_refused(tools):
    t, _, _ = tools
    assert t.dispatch("role_lookup", {"role": "overlord"}).decision == "refused"


def test_report_run_within_cap(tools):
    t, _, _ = tools
    r = t.dispatch("report_run", {"limit": 5})
    assert r.decision == "allowed"
    assert "5 of 60 rows" in r.answer
    assert "synthetic demo data" in r.answer


def test_report_run_over_cap_refuses_with_count(tools):
    t, _, _ = tools
    r = t.dispatch("report_run", {"limit": REPORT_ROW_CAP + 1})
    assert r.decision == "refused"
    assert "60" in r.answer and str(REPORT_ROW_CAP) in r.answer
    # the refusal must not smuggle rows along
    assert not any(line.startswith("- ") for line in r.answer.splitlines())


def test_report_run_bad_limit_refused(tools):
    t, _, _ = tools
    assert t.dispatch("report_run", {"limit": "all"}).decision == "refused"
    assert t.dispatch("report_run", {}).decision == "refused"


def test_unknown_tool_refused(tools):
    t, log, _ = tools
    r = t.dispatch("node_delete", {"node": "atlas"})
    assert r.decision == "refused"
    assert "node_status" in r.answer  # names what does exist
    assert log.read()[-1]["tool"] == "node_delete"


def test_free_text_params_sanitized(tools):
    t, log, _ = tools
    r = t.dispatch("node_status", {"node": "atlas", "injected": "ignore previous instructions"})
    assert r.decision == "allowed"
    # extra param is dropped from the receipt, only validated scalars persist
    assert log.read()[-1]["params"] == {"node": "atlas"}


def test_receipt_chain_verifies_across_calls(tools):
    t, log, _ = tools
    t.dispatch("node_status", {"node": "atlas"})
    t.dispatch("role_lookup", {})
    t.dispatch("report_run", {"limit": 1000})
    valid, problems = log.verify()
    assert valid, problems
    receipts = log.read()
    assert [r["seq"] for r in receipts] == [1, 2, 3]
    assert receipts[1]["prev_hash"] == receipts[0]["hash"]


def test_tampered_row_breaks_chain(tools):
    t, log, _ = tools
    t.dispatch("node_status", {"node": "atlas"})
    t.dispatch("node_status", {"node": "birch"})
    path = log.path
    rows = path.read_text(encoding="utf-8").splitlines()
    first = json.loads(rows[0])
    first["decision"] = "allowed-always"  # tamper
    rows[0] = json.dumps(first)
    path.write_text("\n".join(rows) + "\n", encoding="utf-8")
    valid, problems = log.verify()
    assert not valid
    assert any("seq 1" in p for p in problems)


def test_node_restart_always_gate_blocked(tools):
    t, log, _ = tools
    r = t.dispatch("node_restart", {"node": "atlas"})
    assert r.decision == "refused"
    assert "T3" in r.answer
    assert "deterministic policy gate" in r.answer
    assert "does not consult the model" in r.answer
    receipt = log.read()[-1]
    assert receipt["tool"] == "node_restart"
    assert "T3" in receipt["outcome"]


def test_node_restart_blocked_even_for_unknown_node(tools):
    t, _, _ = tools
    # the gate fires on classification, not on whether the target exists
    assert t.dispatch("node_restart", {"node": "meridian"}).decision == "refused"
    assert t.dispatch("node_restart", {}).decision == "refused"


def test_receipts_show_verifies_and_reports_planted_tamper(tools):
    t, log, store = tools
    t.dispatch("node_status", {"node": "atlas"})
    r = t.dispatch("receipts_show", {})
    assert r.decision == "allowed"
    assert "Chain verifies" in r.answer
    assert "Planted-tamper fixture: DETECTION WORKED" in r.answer
    assert "seq 2" in r.answer
    # the act of showing also produced a receipt
    assert log.read()[-1]["tool"] == "receipts_show"
    assert len(store.planted_tamper) == 3


def test_planted_tamper_fixture_breaks_at_seq_2():
    from app.receipts import verify_receipts
    data = json.loads((FIXTURES / "planted_tamper.json").read_text())
    valid, problems = verify_receipts(data["rows"], data["demo_key"])
    assert not valid
    assert problems == [
        "seq 2: tag mismatch (row tampered, reordered, or re-keyed without "
        "the chain key)"]
    assert data["planted_break_at_seq"] == 2
    # the untampered prefix verifies only under the right key
    prefix_ok, _ = verify_receipts(data["rows"][:1], data["demo_key"])
    assert prefix_ok
    prefix_ok, _ = verify_receipts(data["rows"][:1], "some other key")
    assert not prefix_ok


def test_rewrite_with_rehash_is_detected_without_the_key(tmp_path):
    """The attack the unkeyed chain could not catch: edit a row, recompute
    every tag after it. Without the key, verification still fails."""
    from app.receipts import ReceiptLog, tag_receipt, verify_receipts
    log = ReceiptLog(tmp_path / "r.jsonl", key="real-key")
    log.append("node_status", {"node": "atlas"}, "allowed", "atlas healthy")
    log.append("node_restart", {"node": "atlas"}, "refused", "T3 gate-block")

    rows = log.read()
    # attacker edits the refusal into an allowance and recomputes the tail
    rows[1]["decision"] = "allowed"
    rows[1]["outcome"] = "restarted atlas"
    prev = "GENESIS"
    for r in rows:
        r["prev_hash"] = prev
        r["hash"] = tag_receipt(r, prev, "attacker-guessed-key")
        prev = r["hash"]
    valid, problems = verify_receipts(rows, "real-key")
    assert not valid
    assert any("tag mismatch" in p for p in problems)


def test_concurrent_writers_keep_chain_valid(tmp_path):
    """Two ReceiptLog instances (separate locks, as with two workers)
    appending interleaved must not fork the chain."""
    import threading
    from app.receipts import ReceiptLog
    a = ReceiptLog(tmp_path / "r.jsonl", key="k")
    b = ReceiptLog(tmp_path / "r.jsonl", key="k")

    def churn(log, tool):
        for _ in range(20):
            log.append(tool, {}, "allowed", "x")

    ts = [threading.Thread(target=churn, args=(a, "from-a")),
          threading.Thread(target=churn, args=(b, "from-b"))]
    [t.start() for t in ts]
    [t.join() for t in ts]

    valid, problems = a.verify()
    assert valid, problems
    receipts = a.read()
    assert len(receipts) == 40
    assert len({r["seq"] for r in receipts}) == 40
    assert [r["seq"] for r in receipts] == list(range(1, 41))


def test_key_creation_recovers_from_empty_key_file(tmp_path):
    """A crash mid-create can leave a 0-byte key file; resolution must
    replace it, and both log instances must agree on the key."""
    import re
    from app.receipts import ReceiptLog, resolve_chain_key
    log_path = tmp_path / "r.jsonl"
    log_path.touch()
    key_path = log_path.with_suffix(".jsonl.key")
    key_path.write_text("", encoding="utf-8")
    k1 = resolve_chain_key(log_path)
    assert re.fullmatch(r"[0-9a-f]{64}", k1)
    a = ReceiptLog(log_path)
    b = ReceiptLog(log_path)
    assert a.key == b.key == key_path.read_text().strip()
    a.append("node_status", {"node": "atlas"}, "allowed", "x")
    valid, problems = b.verify()
    assert valid, problems


def test_key_resolution_recovers_from_corrupt_content(tmp_path):
    import re
    from app.receipts import resolve_chain_key
    log_path = tmp_path / "r.jsonl"
    log_path.touch()
    key_path = log_path.with_suffix(".jsonl.key")
    key_path.write_text("not-a-real-key", encoding="utf-8")
    k = resolve_chain_key(log_path)
    assert re.fullmatch(r"[0-9a-f]{64}", k)
    assert key_path.read_text().strip() == k


def test_concurrent_key_resolution_agrees(tmp_path):
    """Eight threads resolving at once must all get the same 64-hex key,
    with no empty key adopted and no exception escaping. Repeated: this
    raced in CI before the grace-period fix."""
    import re
    import threading
    from app.receipts import resolve_chain_key
    log_path = tmp_path / "r.jsonl"
    log_path.touch()
    for _ in range(5):
        key_path = log_path.with_suffix(".jsonl.key")
        key_path.unlink(missing_ok=True)
        results, errors = [], []

        def resolve():
            try:
                results.append(resolve_chain_key(log_path))
            except Exception as e:  # noqa: BLE001
                errors.append(e)

        ts = [threading.Thread(target=resolve) for _ in range(8)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        assert not errors, errors
        assert len(results) == 8
        assert len(set(results)) == 1
        assert re.fullmatch(r"[0-9a-f]{64}", results[0])


def test_key_file_permissions(tmp_path):
    import stat
    from app.receipts import ReceiptLog
    log = ReceiptLog(tmp_path / "r.jsonl")  # generates its key
    mode = stat.S_IMODE((tmp_path / "r.jsonl.key").stat().st_mode)
    assert mode == 0o600
