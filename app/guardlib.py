"""Guardrail scanning, shared by CI (tests/test_guardrails.py) and the
runtime fixture check (app/fixtures.py). One implementation, two callers:
a widened guardrail cannot drift between "green in CI" and "accepted at
boot".

G1: no real-looking network targets anywhere in the repo.
G2: fixture names come only from the checked-in invented allowlist, and
    every JSON in fixtures/ is claimed by the allowlist's fixture_files.
"""
import ipaddress
import json
import re
from pathlib import Path

TEXT_SUFFIXES = {
    ".md", ".py", ".json", ".yml", ".yaml", ".toml", ".txt",
    ".html", ".htm", ".js", ".css", ".sh", ".env", ".cfg", ".ini",
}
IPV4 = re.compile(r"\b(\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3})\b")
# conservative IPv6: a compressed (::) or full hex-colon token. Time strings
# like 00:01:00 have single colons and never match.
IPV6 = re.compile(r"\b[0-9a-fA-F]{0,4}::[0-9a-fA-F:]{2,}\b")
ALLOWED_IPS = {ipaddress.ip_address("127.0.0.1")}
ALLOWED_NETS = [
    ipaddress.ip_network("192.0.2.0/24"),
    ipaddress.ip_network("198.51.100.0/24"),
    ipaddress.ip_network("203.0.113.0/24"),
]
DOMAIN_HINT = re.compile(
    r"\b[a-z0-9-]+\.(com|net|org|io|ai|dev|cloud|co|gov|edu|local|lan|"
    r"home|internal|corp)\b", re.IGNORECASE)
NAME_LIKE = re.compile(r"[a-z][a-z0-9-]{2,31}")

EXEMPT_STRINGS = {
    "synthetic demo data", "invented node", "healthy", "degraded", "offline",
    "allowed", "refused",
}


def repo_files(repo: Path):
    for p in repo.rglob("*"):
        if ".git" in p.parts or not p.is_file():
            continue
        if p.suffix.lower() in TEXT_SUFFIXES or p.name in {".gitignore"}:
            yield p


def g1_offenders(repo: Path) -> list[str]:
    bad = []
    for p in repo_files(repo):
        text = p.read_text(encoding="utf-8", errors="ignore")
        for m in IPV4.finditer(text):
            ip = ipaddress.ip_address(m.group(1))
            if ip not in ALLOWED_IPS and not any(ip in n for n in ALLOWED_NETS):
                bad.append(f"{p.relative_to(repo)}: IPv4 {ip}")
        for m in IPV6.finditer(text):
            bad.append(f"{p.relative_to(repo)}: IPv6 {m.group(0)}")
        # Domain scan targets runtime-relevant files only: prose (README,
        # docs) legitimately links to real sites, and tests legitimately
        # carry adversarial example strings.
        parts = p.relative_to(repo).parts
        if ("app" in parts or "fixtures" in parts) and p.suffix != ".md":
            for m in DOMAIN_HINT.finditer(text):
                bad.append(f"{p.relative_to(repo)}: domain-like {m.group(0)}")
    return bad


def allowlist_names(allowlist: dict) -> set[str]:
    keys = ("node_names", "model_names", "role_names", "tool_names",
            "decision_words", "schema_keys")
    names = set()
    for k in keys:
        names |= set(allowlist.get(k, []))
    return names


def _strings(obj) -> list[str]:
    out = []
    stack = [obj]
    while stack:
        item = stack.pop()
        if isinstance(item, dict):
            stack.extend(item.keys())  # keys are strings too
            stack.extend(item.values())
        elif isinstance(item, list):
            stack.extend(item)
        elif isinstance(item, str):
            out.append(item)
    return out


def g2_offenders(fixtures_dir: Path) -> list[str]:
    """Name allowlist check + fixture discovery, over keys and values."""
    allow = json.loads((fixtures_dir / "allowlist.json").read_text())
    allowed = allowlist_names(allow)
    claimed = set(allow.get("fixture_files", []))
    problems = []

    on_disk = {p.name for p in fixtures_dir.glob("*.json")}
    unclaimed = on_disk - claimed - {"allowlist.json"}
    if unclaimed:
        problems.append(
            "fixtures not claimed by allowlist fixture_files (their names "
            f"are unchecked): {sorted(unclaimed)}")

    for fname in sorted(claimed & on_disk):
        data = json.loads((fixtures_dir / fname).read_text())
        offenders = sorted({
            s for s in _strings(data)
            if s not in allowed and s not in EXEMPT_STRINGS
            and NAME_LIKE.fullmatch(s)
            and not s.startswith("invented rationale")
            and "synthetic" not in s
        })
        if offenders:
            problems.append(f"{fname}: names outside allowlist: {offenders}")
    return problems
