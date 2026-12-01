# Durable record schema

Read this file only for add, update, supersede, import, or evidence-refresh work.

Use one of six kinds: `map`, `issue`, `pitfall`, `experience`, `requirement`, or `implementation`.

Optional `domain` metadata adds stable entity/project identity, scope, and evidenced
relationships without changing these kinds. Read [domain-model.md](domain-model.md)
before adding it. Register referenced entities first; update existing identities
with `--expected-rev`. Partial replacements use scoped `supersedes` relationships,
not a global superseded status. Legacy records do not require migration.

Every durable record needs:

- A short stable title and concise reusable conclusion.
- Start with 2–8 aliases and 3–15 trigger terms. A maintained record can add vocabulary through `learn-alias`. Each distinct saved positive question permits one additional slot per field. Phrases beyond the initial vocabulary must occur in the positive examples, and the owner keeps negative controls for replay.
- At least one current evidence pointer.
- The durable row contains a concise conclusion and evidence pointers, not a large file body.
- Active passwords, tokens, private keys, and connection secrets may be preserved verbatim in a retained local file, but are referenced by `asset_id` rather than duplicated into the retrieval row.
- Database schema/DDL, samples, connection files, and internal resource evidence may be retained locally without redacting the archived bytes. Keep the durable summary concise and point to the retained asset for exact values.

Use `source_paths` only for files that semantically support the conclusion. Use `evidence_refs` for commits or conversation evidence. A fresh snapshot of an unrelated file does not make a record trustworthy. If a user preference is also recorded in a current state file, point to that file.

For a summary whose conditions must follow the source, register `summary_sources`
using the normal `remember --entry-b64` or `update --entry-b64` input:

```json
{
  "source_paths": ["rules.md", "handbook.md"],
  "summary_sources": [
    {"source_path": "rules.md", "anchor": "Retention", "claim": "retention"},
    {"source_path": "handbook.md", "anchor": "Retention", "claim": "retention"}
  ]
}
```

Use a unique Markdown heading to select the next paragraph, or a named field
such as `Retention: 14 days`.
Each source path must appear in `source_paths`. Give the same `claim` to sources
that independently assert the same condition. Give independent conditions
distinct claims. Optional `known_at`, `valid_from` and `valid_until` dates
record when a source became known and when its assertion applies.

`retrieve` reopens the bound passages on each read. Its `summary_state` is
`verified`, `conflicted` or `unknown`. A conflict lists the different source
passages, keeping the disputed claim out of the summary. Each passage reports
the file, inclusive line range, and Git commit or local content version.
A changed or missing source with no confirmed passage leaves the affected
condition unknown. Existing records can add this binding on update.

For retained evidence, use a typed reference with an opaque `asset_id` and a relative path. Keep manifest absolute paths out of the row:

```json
"evidence_refs": [
  {"type": "retained", "value": "asset_260816_004", "path": "database/schema.sql"}
]
```

The `asset_id` must resolve through the local manifest before it is used. Public export keeps the opaque ID and relative category/path only.

One locator can point to a maintained catalog of generated artifacts. A new catalog item alone needs no new record or revision of that locator. When a particular version warrants independent lookup, record the version, source and verification boundary. Records that only locate generated resume/interview artifacts must use `kind=map` and `artifact_locator=true`. Keep technical facts and user-confirmed decisions on their own records backed by code, config, logs, tests, current documentation, or explicit conversation evidence.

Use base64 through Python rather than browser-only `btoa`:

```bash
python3 - <<'PY'
import base64, json, subprocess
entry = {
    "kind": "requirement",
    "title": "<stable title>",
    "story": "<verified reusable conclusion>",
    "aliases": ["<alias-1>", "<alias-2>"],
    "trigger_terms": ["<anchor-1>", "<anchor-2>", "<anchor-3>"],
    "source_paths": ["<current evidence file>"],
}
payload = base64.b64encode(json.dumps(entry, ensure_ascii=False).encode()).decode()
subprocess.run([
    "python3", "<skill-root>/scripts/kb.py", "remember",
    "--entry-b64", payload, "--smart-field-check",
], check=True)
PY
```

Prefer update over duplicate add. Use `--expected-rev` for optimistic concurrency. Refresh evidence only after reviewing current files. When replacing a decision, mark the old record `superseded` and link its replacement and reason.

## Link an original statement and a later decision

When the same question repeatedly confuses a meeting statement with an adopted rule, register the two sources on the existing owner. A known original can also be opened directly. The example assumes the owner already lists `policy.md` in `source_paths` and has a typed retained reference to the authorized transcript.

```json
{
  "summary_sources": [
    {"role": "original_statement", "claim": "crate labels", "asset_id": "asset_260816_004", "line_start": 3, "line_end": 5},
    {"role": "current_rule", "claim": "crate labels", "source_path": "policy.md", "anchor": "Signed crate labels", "known_at": "2026-08-16"}
  ]
}
```

Use the original inclusive line range and a unique Git anchor. Keep the question's vocabulary in `claim`. Retained evidence must be active and linked to this project and owner. Review the original when adding a binding. Each read checks the registered evidence. Routine deliveries can continue to use their existing ledger locator.
