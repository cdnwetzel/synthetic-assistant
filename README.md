# synthetic-assistant

**The shape of a governed assistant, with invented insides** — like
[`devswarm-ledger-reference`](https://github.com/cdnwetzel/devswarm-ledger-reference)
is the shape of an approval ledger.

A small, runnable chat assistant whose only tools are named operations against
checked-in synthetic fixtures. Every answer carries provenance, every tool call
emits a hash-chained receipt, and one tool is deliberately gate-blocked so the
gates are visible working, not just claimed.

> **Status (2026-12-29):** personal/demo (tier 1). Phase 0 — guardrails and
> fixtures only. The assistant itself lands in Phase 1; see `docs/DESIGN.md`.

## Why synthetic

This repository demonstrates the *governance pattern* — named operations,
fail-closed defaults, receipts, truthful labeling — with data as invented as
the ledger reference's four synthetic rows. Nothing here connects to anything
real, and CI guardrails keep it that way:

- **G1:** no IPv4 literals anywhere except `127.0.0.1` and RFC-5737
  documentation ranges (`tests/test_guardrails.py`).
- **G2:** every fixture name must come from the checked-in invented allowlist
  (`fixtures/allowlist.json`). Invented insides are structural, not a promise.

## Layout

| Path | What it is |
| --- | --- |
| `fixtures/` | Synthetic nodes, model ledger, and the name allowlist |
| `tests/` | Guardrail tests (run by CI on every push) |
| `docs/DESIGN.md` | Invariants, the five tools, the four demo moments, phases |

## License

MIT. In the spirit of the project: every claim this README makes is enforced
by a test in this repository.
