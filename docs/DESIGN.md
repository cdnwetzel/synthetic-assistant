# Design

## Invariants

1. **No real targets.** No config field, env var, or fixture may name a
   real host or endpoint. CI enforces this structurally: G1 (no IPv4
   outside 127.0.0.1 and RFC-5737 documentation ranges, no IPv6 literals,
   no domain-like strings in runtime-relevant files) and G2 (fixture names
   and schema keys only from `fixtures/allowlist.json`, every `fixtures/*.json`
   claimed by `fixture_files`). Both checks live in `app/guardlib.py` and
   run twice: in CI and again at app boot, so they cannot drift. The
   runtime additionally fails closed on non-local model hosts, cloud-routed
   model names, and ignores proxy environment variables. A firm-specific
   token lint additionally runs privately at promotion time, outside this
   repository.
2. **Truthful labeling.** The UI and every answer say "synthetic" without
   being asked. The label is appended server-side for both model and
   fallback answers; it does not depend on the model choosing to keep it.
   Hiding it is a defect; the Phase 3 eval suite additionally tests that
   the label survives paraphrase attempts.
3. **Receipts are the product.** Every tool call writes a receipt (tool,
   validated params, decision, timestamp, chained HMAC tag); every turn
   writes at least one receipt, including a "no governed tool called"
   receipt when the model answers without calling anything. The reported
   decision derives from the turn's receipts and any refusal dominates.
   "Prove it" is always answerable from the UI. Detection scope: in-place
   edits, reordering, and rewrite-with-rehash are caught at the exact row
   for anyone without the chain key (HMAC-SHA256, the keyed/signed-head
   doctrine of devswarm-ledger-reference applied at row level). Key
   custody is the boundary: the default key lives beside the log
   (`receipts.jsonl.key`, 0600) and detects tampering by anyone without
   access to that directory; an attacker who can modify both files can
   re-key the chain, so production deployments supply
   `SYNTHETIC_ASSISTANT_CHAIN_KEY` from outside the log's write zone.
   Tail truncation remains detectable only via an external anchor, same as
   any pure chain. Appends are serialized by a thread lock plus `flock` on
   the log file: safe across processes on a local filesystem, single host;
   network filesystems still want a single writer.
4. **Five tools, forever.** Adding a sixth requires amending this spec,
   and CI guardrail G3 now makes that structural: `TOOL_SPECS`, the
   `HANDLERS` dispatch table, and `allowlist.json`'s `tool_names` must name
   exactly the same five tools.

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
