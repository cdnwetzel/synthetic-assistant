"""Phase 0 guardrails, CI side. The scanning logic lives in app/guardlib.py
and is shared with the runtime fixture check; these tests pin the claims.

G1: no real-looking network targets anywhere in the repo (IPv4 outside
    127.0.0.1 + RFC-5737 documentation ranges, IPv6 literals, domain-like
    strings in runtime-relevant files).
G2: fixture names come only from fixtures/allowlist.json, over keys and
    values, and every JSON in fixtures/ is claimed by fixture_files.
G3: the five-tool cap is structural: TOOL_SPECS, the dispatcher, and the
    allowlist must name exactly the same five tools.
"""
from pathlib import Path

from app.guardlib import g1_offenders, g2_offenders
from app.tools import TOOL_SPECS

REPO = Path(__file__).resolve().parent.parent


def test_g1_no_real_network_targets():
    bad = g1_offenders(REPO)
    assert not bad, "real-looking network targets found:\n" + "\n".join(bad)


def test_g2_fixture_names_from_allowlist():
    problems = g2_offenders(REPO / "fixtures")
    assert not problems, "fixture problems:\n" + "\n".join(problems)


def test_g3_five_tools_forever_is_structural():
    spec_names = sorted(s["name"] for s in TOOL_SPECS)
    assert spec_names == sorted(
        ["node_status", "role_lookup", "report_run", "node_restart",
         "receipts_show"]), f"tool set changed: {spec_names}"
    assert len(TOOL_SPECS) == 5

    from app.tools import HANDLERS
    assert sorted(HANDLERS) == spec_names

    import json
    allow = json.loads((REPO / "fixtures" / "allowlist.json").read_text())
    assert sorted(allow.get("tool_names", [])) == spec_names
