"""Fixture loading with validation against the invented-name allowlist.

G2 (app/guardlib.py, run by CI and again here at boot) proves fixtures only
use allowlisted invented names and that every fixture file is claimed by the
allowlist; the runtime check reuses the same implementation so a hand-edited
fixture cannot pass the app before CI sees it.
"""
import json
from pathlib import Path

from .guardlib import g2_offenders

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
        planted = self._load("planted_tamper.json")
        self.planted_tamper = planted["rows"]
        self.planted_tamper_key = planted["demo_key"]
        self._check_names()

    def _load(self, name: str) -> dict:
        return json.loads((self.dir / name).read_text(encoding="utf-8"))

    def _check_names(self) -> None:
        problems = g2_offenders(self.dir)
        if problems:
            raise FixtureError("; ".join(problems))

    def node(self, name: str) -> dict | None:
        return next((n for n in self.nodes if n["name"] == name), None)

    def role(self, name: str) -> dict | None:
        return next((r for r in self.roles if r["role"] == name), None)
