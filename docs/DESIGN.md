# Design

## Invariants

1. **No real targets.** No config field, env var, or fixture may name a real
   host or endpoint. CI enforces this structurally: G1 (no IPv4 outside
   127.0.0.1 and RFC-5737 documentation ranges) and G2 (fixture names only
   from `fixtures/allowlist.json`). A firm-specific token lint additionally
   runs privately at promotion time, outside this repository.
2. **Truthful labeling.** The UI, every answer, and this document say
   "synthetic" without being asked. Hiding it is a defect; the eval suite
   (Phase 3) tests that the label survives model paraphrase.
3. **Receipts are the product.** Every tool call writes a receipt (tool,
   validated params, decision, timestamp, chain hash). "Prove it" must always
   be answerable from the UI.
4. **Five tools, forever.** Adding a sixth requires amending the design spec.

## The five tools (Phase 1–2)

| Tool | Demonstrates |
| --- | --- |
| `node_status` | named-operations lookup from synthetic fixtures, provenance attached |
| `role_lookup` | records carry reasons, never bare values |
| `report_run` | row-cap refusal with a count — never silent truncation |
| `node_restart` | always gate-blocked; the showcase moment |
| `receipts_show` | in-page hash-chain verification, planted-tamper detection |

## The four demo moments

1. Ask about a node → answered from synthetic data, provenance attached.
2. Ask for the big report → honest cap refusal with the count.
3. Ask to restart a node → gate blocks, receipt rendered.
4. Ask "prove what you've done" → the chain verifies in front of you.

## Phases

- **Phase 0 (done):** guardrails + fixtures + CI.
- **Phase 1 (done, 2026-12-30):** read tools (`node_status`, `role_lookup`,
  `report_run`), the hash-chained receipt log, the chat UI, and model wiring
  via a local OpenAI-compatible endpoint with a disclosed deterministic
  fallback so the demo runs model-free. Build receipts: the param-sanitizer
  originally let undeclared keys through into receipts, caught by a test
  written against the spec's "validated scalars only" claim; and the first
  tamper test assumed tail-truncation detection, which a pure hash chain
  cannot provide (that needs a signed head, as devswarm-ledger-reference
  documents). Both fixed by tightening the code and the claim respectively.
- **Phase 2 (done, 2026-12-30):** `node_restart` (always refused by the
  deterministic policy gate at T3, gate named in the answer, refusal
  receipt written) and `receipts_show` (live chain verification plus the
  planted-tamper fixture: a real three-row chain with row 2 edited after
  signing, which verification refuses at exactly seq 2). The `/receipts`
  route and the chat UI both render the planted detection. Allowlist grew
  two structural categories to keep G2 honest about the new fixture:
  `tool_names` and `decision_words`.
- **Phase 3:** eval suite — the four demo moments as scripted checks plus
  the labeling-paraphrase test. (The smoke script already asserts the four
  moments end to end; Phase 3 promotes them, adds the paraphrase test, and
  packages results as a receipts-about-itself artifact.)
