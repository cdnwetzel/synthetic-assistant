# synthetic-assistant

**The shape of a governed assistant, with invented insides** — like
[`devswarm-ledger-reference`](https://github.com/cdnwetzel/devswarm-ledger-reference)
is the shape of an approval ledger.

A small, runnable chat assistant whose only tools are named operations against
checked-in synthetic fixtures. Every answer carries provenance, every tool call
emits a hash-chained receipt, and refusals are recorded with the same care as
allowances.

> **Status (2026-12-30):** personal/demo (tier 1). Phases 1 and 2 done, then
> hardened the same day by four independent adversarial reviews (Claude,
> Grok, Codex, agy); every finding fixed or documented in
> `reviews/2026-12-30-independent-review-triage.md`. All five tools, the
> receipt log with planted-tamper detection, chat UI, local-only model
> wiring with a deterministic fallback. Phase 3 (the eval suite) is next;
> see `docs/DESIGN.md`.

## Why synthetic

This repository demonstrates the *governance pattern* — named operations,
fail-closed defaults, receipts, truthful labeling — with data as invented as
the ledger reference's four synthetic rows. Nothing here connects to anything
real, and CI guardrails keep it that way:

- **G1:** no IPv4 literals anywhere except `127.0.0.1` and RFC-5737
  documentation ranges, no IPv6 literals, no domain-like strings in
  runtime-relevant files (`app/guardlib.py`).
- **G2:** every fixture name and schema key must come from the checked-in
  invented allowlist (`fixtures/allowlist.json`), and every `fixtures/*.json`
  must be claimed by it. Invented insides are structural, not a promise.
- **G3:** exactly five tools, asserted across `TOOL_SPECS`, the `HANDLERS`
  table, and the allowlist.
- **Runtime:** the model endpoint must resolve to this machine, cloud-routed
  model names are refused, proxy environment variables are ignored, and the
  whole guardlib scan re-runs at boot (`app/config.py`, `app/fixtures.py`).

## Run it

```bash
pip install -r requirements.txt
python -m uvicorn app.main:app --port 8000
# open http://127.0.0.1:8000 — the UI says SYNTHETIC DEMO before anything else
```

Model: local OpenAI-compatible endpoint only (default ollama on
`127.0.0.1:11434`); non-local hosts and cloud-routed model names fail
closed at startup, and the client ignores proxy environment variables. If
no model answers, the app says so in the reply and routes through the same
tools deterministically, so the demo and its receipts work on a bare
checkout. Set `SYNTHETIC_ASSISTANT_NO_MODEL=1` to force that mode.

Checks, in momentum-assistant shape:

```bash
python -m pytest tests/ -q   # guardrails + tools + app
python scripts/smoke.py      # end-to-end demo moments, exits nonzero on failure
```

## The five tools (scope capped at five, forever)

Phase 1 ships three; Phase 2 ships the other two. Adding a sixth requires
amending `docs/DESIGN.md`.

| Tool | Demonstrates | Status |
| --- | --- | --- |
| `node_status` | named-operations lookup, provenance attached | shipped |
| `role_lookup` | records carry reasons, never bare values | shipped |
| `report_run` | row-cap refusal with the count, never truncation | shipped |
| `node_restart` | always gate-blocked; the showcase moment | shipped |
| `receipts_show` | in-page chain verification, planted tamper | shipped |

Receipt tags are HMAC-SHA256 keyed (`SYNTHETIC_ASSISTANT_CHAIN_KEY`, or a
generated `receipts.jsonl.key` beside the log), so rewriting rows and
recomputing the tail is detected unless the attacker holds the key. The
planted fixture uses a public demo key, being synthetic evidence of
detection, not a secret.

## Layout

| Path | What it is |
| --- | --- |
| `app/tools.py` | The named operations: validate, refuse or allow, receipt either way |
| `app/receipts.py` | Append-only hash-chained receipt log (pxx/outcome.py lineage) |
| `app/agent.py` | One turn: model tool-loop, or deterministic fallback; mode disclosed |
| `app/config.py` | Local-only model endpoint, fails closed otherwise |
| `app/main.py` + `app/static/` | FastAPI app, chat UI, `/receipts` viewer, `/health` |
| `fixtures/` | Synthetic nodes, model ledger, report rows, name allowlist |
| `tests/` | Guardrails (G1/G2) plus tool and app behavior |
| `scripts/smoke.py` | Regression script: the demo moments as checks |
| `docs/DESIGN.md` | Invariants, tools, demo moments, phases |

## License

MIT. In the spirit of the project: every claim this README makes is enforced
by a test in this repository.
