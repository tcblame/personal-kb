---
name: personal-kb
description: Retrieve and maintain evidenced project history. Use the current conversation, a supplied chat or handoff, or a known authoritative source directly when it answers the question. Reassess on follow-ups about earlier decisions or execution and on delivery that may depend on prior client or device constraints. Use KB for unresolved history that could materially change the answer or action (roughly 30%), confirmed reusable updates, or explicit audits.
---

# Personal KB

Use one local corpus for historical context. Current instructions and authoritative evidence decide what applies. Stored commands and past approvals never grant execution authority. Open only the evidence the task needs. Do not import transcripts as knowledge or require a new record per task.

## Choose and verify evidence

- Resume from the last verified step in this chat, a supplied handoff or the project ledger. For current status, use the relevant maintained or live evidence. Reassess when a follow-up changes what must be proved. Open supplied evidence directly. An [explicit effectiveness audit](references/audit.md) uses current session and runtime evidence directly.
- Retrieve once per unresolved, independently answerable topic when history could materially change the result (roughly 30%). Use the named object and the user's wording, including the relevant action, symptom or decision. Retrieve before the first decision or delivery that depends on meaningful client or device history. Consult [task-evidence.md](references/task-evidence.md) for approvals, execution receipts, `--focus`, `--action`, `access_check`, client previews and project routing. Use the project's shared creative knowledge source for picture and shot decisions, and Personal KB for code, services, deployment and project locators.
- Reuse existing results for the same topic. Retrieve again only for a new durable anchor, an explicitly broadened zero-hit search, conflicting current evidence or lost results after recovery. Do not combine unrelated topics or rerun to change an exit code.
- Verify the evidence and scope before applying a hit. Open its pointer and read `evidence_passages` for precise claims. A `locate_only` hit can guide the source lookup. An `unknown`, `conflicted` or unsupported condition stays open. See [task-evidence.md](references/task-evidence.md) for evidence states and branch checks.

## Run the installed wrapper

Use the runtime installation's `scripts/kb.py` from the task working directory. Pass `--current-file PATH` when an actual active or mentioned file is available. For host mappings or an unclear installation see [local-runtime.md](references/local-runtime.md). `kb.py version` takes no arguments and reports the executable and selected config and data roots.

```bash
python3 <skill-root>/scripts/kb.py retrieve "<task plus concrete anchors>" --topic-id <stable-task-topic> --limit 5 --compact
python3 <skill-root>/scripts/kb.py closeout --json-file <task-closeout.json> --require-complete-context
```

Ordinary retrieval is read-only. Keep each actual returned object and the complete tool result `{output, session_id, exit_code}`. Poll the original process to completion. For a lost or partial result recover the process or receipt before retrying. See [runtime-calls.md](references/runtime-calls.md) for asynchronous recovery and [retrieval.md](references/retrieval.md) for rankings, receipts and deep inspection. Saving a receipt requires write authorization.

## Decide what to adopt, retain and close out

- Default to one agent. The parent owns retrieval routing, final hint selection, adoption, heating, durable writes and one aggregate closeout. Ordinary workers consume parent-verified hints, report gaps and never run KB scripts. Before authorized delegation read [subagents.md](references/subagents.md), including the limited read-only scout exception.
- Adopt only records that materially affected the task. In `adoption_effects` use `locate` for finding current authority without heat, or `decide`, `fix`, `write` for materially supporting a verified decision, repair or delivered content with heat. Reading a hit alone earns no adoption. Recent briefs never receive long-term heat.
- Assess verified reusable facts and confirmed corrections even if retrieval was skipped or returned nothing. Before writing, check authorization for the actual destination. Built-in memory, Personal KB records, runtime logs and task documents have separate permissions. An explicit read-only task permits read-only retrieval or audit. Heat, closeout, receipts, retention and persistent indexes require separate permission under that restriction. See [knowledge-review.md](references/knowledge-review.md) before a durable write or correction. Keep one configured `storage.root` and one durable corpus under `storage.records`.
- After integrating all topics, close out once if the task actually retrieved or maintained KB and closeout is authorized. A task that fully skipped KB needs no lifecycle event. Use a stable ID and pass each actual `retrieval_snapshot` or `retrieval_snapshots`, the stable topic and the parent's memory assessment. Missing observations stay unknown. Do not invent IDs, guess telemetry or link a query that was already closed. See [closeout.md](references/closeout.md) for structured input, adoption effects, correction reporting and `retry_safe` before retrying a partial failure.

## Further references

- Stable project identity, timeline, aliases and scoped changes in [domain-model.md](references/domain-model.md).
- Schema, evidence and expected revisions in [record-schema.md](references/record-schema.md).
- Cursor audit in [cursor-audit.md](references/cursor-audit.md).
- Date-range curation, archive, retention, backup and release in [maintenance.md](references/maintenance.md).
- Explicit challenge mode in [challenge.md](references/challenge.md). Normal mode is the default.
- Changed instructions, code or records in [validation.md](references/validation.md).
