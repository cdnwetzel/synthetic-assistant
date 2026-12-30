"""Fixture loading with validation against the invented-name allowlist.

G2 (tests/test_guardrails.py) proves at CI time that fixtures only use
allowlisted invented names; this module proves it again at runtime, so a
hand-edited fixture cannot smuggle an unallowlisted name past the app even
before CI sees it.
"""
import json
import re
from pathlib import Path

NAME_LIKE = re.compile(r"[a-z][a-z0-9-]{2,31}")
PROVENANCE = "synthetic demo data"

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures"


class FixtureError(Exception):
    pass


class Store:
    def __init__(self, fixtures_dir: Path = FIXTURES):
        self.dir = Path(fixtures_dir)
        self.allowlist = self._load("allowlist.json")
        self.nodes = self._load("nodes.json")["nodes"]
        self.roles = self._load("model_ledger.json")["roles"]
        self.report = self._load("report_rows.json")
        self.planted_tamper = self._load("planted_tamper.json")["rows"]
        self._check_names()

    def _load(self, name: str) -> dict:
        return json.loads((self.dir / name).read_text(encoding="utf-8"))

    def _check_names(self) -> None:
        allowed = set(self.allowlist["node_names"]) | set(
            self.allowlist["model_names"]
        ) | set(self.allowlist.get("role_names", [])) | set(
            self.allowlist.get("tool_names", [])
        ) | set(self.allowlist.get("decision_words", []))
        exempt = {PROVENANCE, "invented node", "healthy", "degraded", "offline"}
        seen = []
        for fname in self.allowlist["fixture_files"]:
            data = self._load(fname)
            stack = [data]
            while stack:
                item = stack.pop()
                if isinstance(item, dict):
                    stack.extend(item.values())
                elif isinstance(item, list):
                    stack.extend(item)
                elif isinstance(item, str):
                    seen.append(item)
        # strings inside exempt/allowed sets; anything else name-like fails
        offenders = [
            s
            for s in seen
            if s not in allowed
            and s not in exempt
            and NAME_LIKE.fullmatch(s)
            and not s.startswith("invented rationale")
            and "synthetic" not in s
        ]
        if offenders:
            raise FixtureError(f"names outside allowlist: {sorted(set(offenders))}")

    def node(self, name: str) -> dict | None:
        return next((n for n in self.nodes if n["name"] == name), None)

    def role(self, name: str) -> dict | None:
        return next((r for r in self.roles if r["role"] == name), None)
