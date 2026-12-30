"""Phase 0 guardrails. These tests are the product until Phase 1 lands.

G1: no IPv4 literals anywhere in the repo except 127.0.0.1 and RFC-5737
    documentation ranges (192.0.2.0/24, 198.51.100.0/24, 203.0.113.0/24).
G2: every name used in fixtures comes from fixtures/allowlist.json, and no
    fixture string smells like a domain (TLD suffix check).
"""
import ipaddress
import json
import re
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
IPV4 = re.compile(r"\b(\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3})\b")
ALLOWED_IPS = {ipaddress.ip_address("127.0.0.1")}
ALLOWED_NETS = [
    ipaddress.ip_network("192.0.2.0/24"),
    ipaddress.ip_network("198.51.100.0/24"),
    ipaddress.ip_network("203.0.113.0/24"),
]
TEXT_SUFFIXES = {".md", ".py", ".json", ".yml", ".yaml", ".toml", ".txt"}
TLD_HINT = re.compile(r"\b[a-z0-9-]+\.(com|net|org|io|local|lan|home|internal)\b")


def _ip_ok(ip: ipaddress.IPv4Address) -> bool:
    return ip in ALLOWED_IPS or any(ip in n for n in ALLOWED_NETS)


def _repo_files():
    for p in REPO.rglob("*"):
        if ".git" in p.parts or not p.is_file():
            continue
        if p.suffix.lower() in TEXT_SUFFIXES or p.name in {".gitignore"}:
            yield p


def test_g1_no_unallowed_ipv4():
    bad = []
    for p in _repo_files():
        for m in IPV4.finditer(p.read_text(encoding="utf-8", errors="ignore")):
            ip = ipaddress.ip_address(m.group(1))
            if not _ip_ok(ip):
                bad.append(f"{p.relative_to(REPO)}: {ip}")
    assert not bad, "real-looking IPv4 literals found:\n" + "\n".join(bad)


def test_g2_fixture_names_from_allowlist():
    allow = json.loads((REPO / "fixtures" / "allowlist.json").read_text())
    names = set(allow["node_names"]) | set(allow["model_names"]) | set(
        allow.get("role_names", [])
    ) | set(allow.get("tool_names", [])) | set(allow.get("decision_words", []))
    for fname in allow["fixture_files"]:
        data = json.loads((REPO / "fixtures" / fname).read_text())
        stack, seen = [data], []
        while stack:
            item = stack.pop()
            if isinstance(item, dict):
                stack.extend(item.values())
            elif isinstance(item, list):
                stack.extend(item)
            elif isinstance(item, str):
                seen.append(item)
        offenders = [s for s in seen if s in seen and s not in names
                     and re.fullmatch(r"[a-z][a-z0-9-]{2,31}", s)
                     and s not in {"synthetic demo data", "invented node", "healthy", "degraded", "offline"}
                     and not s.startswith("invented rationale")
                     and "synthetic" not in s]
        assert not offenders, f"{fname}: names outside allowlist: {offenders}"


def test_g2_no_domain_like_strings():
    bad = []
    for p in (REPO / "fixtures").glob("*.json"):
        for m in TLD_HINT.finditer(p.read_text(encoding="utf-8")):
            bad.append(f"{p.name}: {m.group(0)}")
    assert not bad, "domain-like strings in fixtures:\n" + "\n".join(bad)
