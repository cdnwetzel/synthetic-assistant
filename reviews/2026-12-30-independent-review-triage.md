# Independent adversarial review triage, 2026-12-30

Four independent one-shot reviews of the full repo (Phases 1+2, commits
`50b26af`..`442fa16`), commissioned the same day the phases shipped:
**Claude** (claude -p), **Grok** (grok -p), **Codex** (gpt-6.1-sol), and
**agy**. Each was given the six governance claims and asked to attack them,
rank findings, and name file + mechanism. Grok, Claude, and Codex ran live
probes (stubbed models, in-memory mutations, proxy selection checks); agy
worked statically. Verdicts converged: the tool layer is honest; the model
path, CI, and guardrail breadth were overclaimed.

This document is the evidence trail: finding, reviewer(s), disposition.

## Fixed in commit following this doc

| Finding | Reviewers | Fix |
| --- | --- | --- |
| `pytest==8.2.4` does not exist on PyPI; CI never ran once, so "CI green" was false | Claude, Codex | pin `pytest>=8.2,<9`; CI watched to green after push |
| Model-mode answers unlabeled; bounded-loop message unlabeled | all four | server-side provenance label appended to every model-mode answer |
| Model answers without tool calls: `decision: allowed`, zero receipts | all four | turn receipt ("model answered without calling any governed tool"); decision derives from receipts; all-unverified stays `unverified` |
| Restart refusal hidden by later allowed read (decision overwrite) | Claude, Codex, agy | any refusal in the turn dominates the reported decision |
| `HTTP_PROXY`/`ALL_PROXY` exfiltration via httpx `trust_env` | Grok, Claude, Codex | `httpx.Client(trust_env=False)` |
| Cloud-model names (ollama `*-cloud`) route inference off-machine | Claude, Codex | `require_local()` rejects model names containing "cloud" |
| `/chat` accepted forged `system`/`tool` messages and malformed shapes | all four | strict validation: `user`/`assistant` roles, string content, bounded sizes; 422 |
| No CI test for the five-tool cap; sixth tool addable without spec edit | all four | G3: TOOL_SPECS, HANDLERS table, and allowlist `tool_names` asserted equal; explicit module-level HANDLERS |
| G1 blind spots: `.html/.js/.sh/.env` unscanned, IPv6 unchecked, case-sensitive narrow TLD list | all four | guardlib: widened suffixes, IPv6 literal scan, case-insensitive extended TLD scan on runtime-relevant files; shared by CI and boot so they cannot drift |
| G2 blind spots: keys unscanned, unlisted fixture files unchecked, allowlist categories narrow | agy, Codex, Claude | keys scanned, `schema_keys` must be declared; fixture discovery (every `fixtures/*.json` must be claimed by `fixture_files`); `tool_names`/`decision_words`/`schema_keys` categories |
| Non-finite floats (`1e400` -> `inf`) permanently broke `/receipts` | Claude | `_clean_params` drops non-finite floats |
| Batch tool-call cap bypassable in one model response | agy, Grok, Claude, Codex | cap enforced inside the batch loop |
| Malformed tool arguments (`arguments: [1]`) -> HTTP 500, no receipt | Codex | `_parse_args` catches TypeError; bad calls refuse with receipts |
| Mid-turn model failure silently re-ran via deterministic router with a different tool | Claude | mid-turn failure returns an honest partial-turn answer; first-call failure likewise; no silent re-routing |
| `node_restart` cited a receipt seq computed before appending (racy) | agy | receipt appended first, answer cites the real seq |
| Junk JSONL line crashed every dispatch (outage, not detection) | agy, Claude | tolerant reads: unparseable rows surface as chain problems |
| Unknown-tool receipts kept unbounded names/params | agy, Claude, Codex | tool name bounded to 64 chars; params sanitized scalars |
| Forced-deterministic note claimed "no local model reachable" | Claude, Codex | fallback reason distinguishes forced config from unreachable |
| `receipts_show` spoken count off by one (its own receipt) | Grok, agy | answer states this rendering is recorded as seq N+1 |

## Not fixed, documented instead

- **Rewrite-with-rehash is undetectable.** An unkeyed SHA-256 chain cannot
  detect an editor who recomputes hashes from row i onward; tail truncation
  was already documented as undetectable. A keyed chain (HMAC) or signed
  heads (GPG, as devswarm-ledger-reference uses) is the documented next
  step. DESIGN.md now states this scope plainly rather than implying the
  chain catches every edit.
- **Multi-worker receipt appends can fork the chain.** The lock is
  per-process; run one uvicorn worker, or move the log behind a single
  writer. Noted in DESIGN.md.
- **Model prose can still misstate tool outcomes** (e.g. claim a restart
  succeeded after a refusal). The receipts are the correction mechanism;
  the UI links every answer to its receipts. Fully closing this means
  constraining the model to restate receipt contents, which is a Phase 3
  eval-suite topic, not a code fix.

## What the reviews validated as holding

- `report_run` cap refusal (all four, probed)
- `node_restart` unconditional T3 block, no restart implementation (all four)
- in-place tamper detection at the exact row (all four)
- deterministic-fallback labeling and disclosure (all four)
- fail-closed startup on non-local `model_base_url` (all four)

## Process receipt

The four-way review caught what self-review could not: a nonexistent
dependency pin that made CI red since Phase 1, an exfiltration path
through standard proxy env vars, and three separate label/decision holes
in the model path. This is the strongest argument for the stack's own
evidence doctrine: claims about enforcement deserve independent
verification, not just tests written by the same hand that wrote the code.
