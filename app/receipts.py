"""The append-only, hash-chained receipt log. Lineage: pxx/outcome.py.

Every tool call writes one receipt. Each receipt's tag is an HMAC-SHA256
over the previous receipt's tag, so appending or editing any row invalidates
the tail, and rewriting rows plus re-computing tags requires the key. Same
construction as the stack's other audit logs, with the keyed/signed-head
doctrine of devswarm-ledger-reference applied at the row level.

Key custody (stated plainly, DESIGN.md invariant 3): the default key lives
next to the log, which detects tampering by anyone without filesystem
access to that directory. An attacker who can modify both files can re-key
the chain; production deployments should supply the key from outside the
log's write zone (SYNTHETIC_ASSISTANT_CHAIN_KEY).
"""
import hashlib
import hmac
import json
import os
import secrets
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

CHAIN_KEY_ENV = "SYNTHETIC_ASSISTANT_CHAIN_KEY"


def _canonical(payload: dict) -> bytes:
    return json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")


def tag_receipt(receipt: dict, prev_hash: str, key: str) -> str:
    """HMAC tag over the receipt body chained to the previous tag. The
    receipt's own 'hash' field is excluded (it is the output)."""
    body = {k: v for k, v in receipt.items() if k != "hash"}
    body["prev_hash"] = prev_hash
    return hmac.new(key.encode("utf-8"), _canonical(body),
                    hashlib.sha256).hexdigest()


def resolve_chain_key(log_path: Path) -> str:
    """Key from the environment, else a generated key file beside the log.

    Creation is safe under concurrent first boot: O_EXCL makes exactly one
    worker the writer, losers read back the winner's key, and an empty or
    partial read retries rather than adopting a blank key. An empty file
    (crash mid-create) is recovered by rewriting it."""
    env = os.environ.get(CHAIN_KEY_ENV)
    if env:
        return env
    key_path = log_path.with_suffix(log_path.suffix + ".key")
    for _ in range(100):
        if key_path.exists():
            key = key_path.read_text(encoding="utf-8").strip()
            if key:
                return key
            fd = os.open(key_path, os.O_WRONLY | os.O_TRUNC)
        else:
            try:
                fd = os.open(key_path,
                             os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            except FileExistsError:
                time.sleep(0.05)
                continue
        key = secrets.token_hex(32)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(key + "\n")
        return key
    raise RuntimeError(f"could not establish a chain key at {key_path}")


def verify_receipts(receipts: list[dict], key: str) -> tuple[bool, list[str]]:
    """Walk a receipt chain against a key. Returns (valid, problems).
    Rows whose tags were recomputed after an edit verify clean only for
    someone holding the key; that is the custody boundary, documented in
    DESIGN.md."""
    problems = []
    prev_hash = "GENESIS"
    for expected_seq, r in enumerate(receipts, start=1):
        where = f"seq {r.get('seq', '?')}"
        if r.get("seq") != expected_seq:
            problems.append(f"{where}: seq gap (expected {expected_seq})")
        if r.get("prev_hash") != prev_hash:
            problems.append(f"{where}: prev_hash does not match chain")
        if tag_receipt(r, prev_hash, key) != r.get("hash"):
            problems.append(f"{where}: tag mismatch (row tampered, reordered, "
                            f"or re-keyed without the chain key)")
        prev_hash = r.get("hash", "")
    return (not problems), problems


def read_chain_lines(path: Path) -> tuple[list[dict], list[str]]:
    """Read a JSONL chain, tolerating junk: unparseable lines are returned
    as problems instead of raising, so tampering surfaces as a detection,
    not an outage."""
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


def _flock(fileobj, exclusive: bool = True):
    """Best-effort inter-process lock. POSIX fcntl where available; a
    no-op context elsewhere (the thread lock below still applies)."""
    import contextlib
    try:
        import fcntl
    except ImportError:
        return contextlib.nullcontext()
    return _Flock(fileobj, fcntl, exclusive)


class _Flock:
    def __init__(self, fileobj, fcntl, exclusive):
        self.f, self.fcntl = fileobj, fcntl
        self.op = fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH

    def __enter__(self):
        self.fcntl.flock(self.f.fileno(), self.op)
        return self

    def __exit__(self, *exc):
        self.fcntl.flock(self.f.fileno(), self.fcntl.LOCK_UN)


class ReceiptLog:
    """Append-only keyed receipt chain. Thread-safe within a process via a
    threading lock, and across processes on a local filesystem via flock on
    the log file itself (single-host deployments; DESIGN.md states the
    single-writer assumption for network filesystems)."""

    def __init__(self, path: str | Path, key: str | None = None):
        self.path = Path(path)
        self._lock = threading.Lock()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if not self.path.exists():
            self.path.touch()
        self.key = key if key is not None else resolve_chain_key(self.path)

    def append(self, tool: str, params: dict, decision: str, outcome: str) -> dict:
        with self._lock:
            with self.path.open("a+", encoding="utf-8") as f:
                with _flock(f):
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
                    receipt["hash"] = tag_receipt(receipt, prev_hash, self.key)
                    f.seek(0, 2)  # end, in case another writer moved it
                    f.write(json.dumps(receipt, sort_keys=True) + "\n")
                    f.flush()
                    return receipt

    def _read_all(self) -> list[dict]:
        return read_chain_lines(self.path)[0]

    def read(self) -> list[dict]:
        with self._lock:
            with self.path.open("r", encoding="utf-8") as f:
                with _flock(f, exclusive=False):
                    return self._read_all()

    def verify(self) -> tuple[bool, list[str]]:
        with self._lock:
            with self.path.open("r", encoding="utf-8") as f:
                with _flock(f, exclusive=False):
                    receipts, parse_problems = read_chain_lines(self.path)
                    valid, problems = verify_receipts(receipts, self.key)
                    return (valid and not parse_problems), parse_problems + problems
