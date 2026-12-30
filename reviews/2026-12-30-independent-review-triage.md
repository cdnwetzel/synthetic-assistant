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

(none remaining from the original list; both items were closed by the keyed
chain and inter-process locking, see below. The remaining limits are
custody-boundaries, stated in DESIGN.md invariant 3, not silent gaps.)

## Closed after the initial triage (same-day follow-up commit)

| Finding | Reviewers | Fix |
| --- | --- | --- |
| Rewrite-with-rehash undetectable by an unkeyed chain | agy, Grok, Claude, Codex | HMAC-SHA256 keyed chain (`tag_receipt`); key from `SYNTHETIC_ASSISTANT_CHAIN_KEY` or a generated `receipts.jsonl.key` (0600) beside the log; regression test replays the attack (edit + recompute tail with a guessed key) and is detected. Custody boundary, stated in DESIGN.md: an attacker who can modify both the log and its key can re-key; production keys belong outside the log's write zone. |
| Per-process lock: concurrent workers could fork the chain | agy, Claude, Codex | `flock` on the log file around append and verify (POSIX; thread lock retained). Multi-instance regression test: two `ReceiptLog` objects, interleaved appends, chain stays valid with unique seqs. Limit: local filesystems only, single host; network filesystems still want a single writer. |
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

## Scoped verification of the keyed-chain fix

The keyed-chain + flock diff (`7574b9b..ec7fd1f`) went back through two
scoped one-shot reviews (Claude, Codex) limited to "does the fix close the
two findings without new critical/major defects". Codex reproduced a new
major with mocked I/O: key creation was unsynchronized, so concurrent
first boot could raise an uncaught FileExistsError or adopt an empty key
read mid-write. Fixed in `1543e2e` (O_EXCL single-writer + retry +
empty-read refusal + crash recovery), with regression tests for the empty
key file, cross-instance key agreement, and 0600 permissions. Codex
confirmed the flock region spans tail-read through flush and that fixture
verification reports exactly seq 2.

Claude confirmed A (rewrite-with-rehash closed for keyless attackers, no
tag confusion at GENESIS, no key leak into log/UI) and B (flock closes the
fork; it ran 4 processes x 60 appends itself: 240 rows, valid chain), and
found one remaining hole in `1543e2e`'s recovery: the empty-file O_TRUNC
path could race a writer mid-flight. Final fix in `8b9d038`: single-write
key publication under O_EXCL, readers validate the full 64-hex shape with
retry, corrupt files are unlinked once and recreated loudly. Verified with
a live 4-process probe: one key agreed, 240 rows, contiguous seqs, chain
valid.

Postscript: CI then caught what ten local runs did not (`de3b213`) — a
reader opening the key file between create and write could see an empty
file, classify it corrupt, and unlink it under the writer. Fixed with a
grace period before corrupt-recovery and TOCTOU-tolerant reads; the
concurrent-resolution test now repeats 5x. Both scoped reviews' findings
are closed, and CI is green on the final state.

## Process receipt

The four-way review caught what self-review could not: a nonexistent
dependency pin that made CI red since Phase 1, an exfiltration path
through standard proxy env vars, and three separate label/decision holes
in the model path. This is the strongest argument for the stack's own
evidence doctrine: claims about enforcement deserve independent
verification, not just tests written by the same hand that wrote the code.
