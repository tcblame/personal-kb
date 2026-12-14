# Selecting and verifying task evidence

Read the sections that match the open question. For the wrapper's return format and ranking see [retrieval.md](retrieval.md).

## Decisions, statements and execution

For “who agreed, and to what?”, open the proposal and the user's reply together. Distinguish a suggestion, a request to record it and approval to implement it. For “did the other task actually run?”, check that task's execution receipt or log. Follow a supplied chat link, resume ID, transcript or file directly when it identifies the evidence. If its scope or contents leave a material historical question open, retrieve the missing source by project, object and approximate date. A return to current status calls for current evidence again.

For a question about what someone said, quote the original passage and preserve its speaker label. A transcript can document a suggestion or reported speech. Attribute a name, approval or policy only when the source establishes it. If the question also asks what applies today, cite the current rule separately.

For a user-confirmed requirement or decision, check the current instruction and authority. If they still agree, apply the settled decision without restarting the comparison. If they conflict, use current evidence and assess the correction under [knowledge-review.md](knowledge-review.md). Report a historical decision when it changes the result, reveals a conflict or supplies requested provenance. Routine hits, misses and telemetry stay in the tool result.

## Focused questions and actions

Form an initial judgment, then look up the historical decision that could change it. Omit unrelated subtopics and execution instructions. Use `retrieve TASK --focus QUESTION --compact` for one independently answerable part of a compound request. Before the first decision or delivery with meaningful client or device history, use `retrieve TASK --action "operation + client or device" --compact`. These are independent intents. Use each only where relevant and reuse the results. For example, a diagram may depend on the receiving client's rendering behavior before its first delivery. Direct source checks are enough for cheap one-off lookups when they answer the question.

Keep the named object in the focused question. If the question shortens it to “it”, pass the original task and the relevant name or supplied chat URI with `--scope-anchor`. For machine-specific state, include the machine's identity and verify on it before applying a configuration claim.

When the receipt includes `access_check`, resolve the named device's connection history before suggesting manual recovery. Reuse an already verified configuration and recovery receipt. If missing, use `--action` for that device and connection method even after an empty application lookup. Verify current reachability independently.

Before delivering an inline chat preview, identify the receiving client and the environment that reads the file. Use current authoritative evidence or a separate `--action` lookup when prior client experience can change delivery. If both the client's KB repo and branch are established, pass `--repo` and `--branch` for that action. If an unscoped lookup suggests both the artifact project and the identified client, open the client lead and verify its applicability. Ask only if the relevant client or environment remains unresolved. Check the actual client input before claiming the preview can display. A plain file link can use a direct path and readability check.

## Project scope and date

Run from the task's working directory and pass the actual active or mentioned file with `--current-file PATH` when available. Include the user's functional description and own wording. With `project_routing.state=use`, use the selected project for this lookup and verify the pointers. With `clarify`, check the available evidence. If scope still matters and remains unresolved, show the best one to three choices, explain the matched function or location briefly and ask before taking project-specific action. A choice applies to this conversation. Record a permanent name or relationship only when the user states it or a source establishes it. A broad term alone can warrant an ordinary answer. When different words describe the same workflow, compare the visible file and candidate sources before deciding to ask.

Use `--repo` and `--branch` when the task establishes scope or current evidence identifies a separate client's scope. An ambiguous workspace can discover candidates from the canonical corpus without an index. `--global` searches all scopes. Cross-scope results keep their historical conclusions and pointers with an applicability warning. Verify the target project before use.

For project history, resolve a stable object and use `timeline` with the requested date or previous name. Use `retrieve --as-of YYYY-MM-DD` or the object's timeline for an earlier decision. See [domain-model.md](domain-model.md) for dated observations and separate record ownership.

## Evidence from historical results

For output formats, explicit unavailability and receipt failures see [retrieval.md](retrieval.md). For process recovery and unresolved attempts see [runtime-calls.md](runtime-calls.md).

A `locate_only` hit points to a source when evidence has changed or a conversation link is the sole match. Open the cited file or conversation and check fact, date and branch. Its receipt supports the `locate` effect. If a record materially directs the work to a file or repository, classify it as `locate` even when the current source supplies the final fact. For a `target_branch` hit, verify that branch's rule before adopting it. Read `evidence_passages` for the original lines and versions. An unresolved condition or `unknown` or `conflicted` result stays open until verified.

A matching snapshot hash verifies local bytes. Current remote state, runtime health and applicability require their own evidence. `fresh` and `runtime_recent` remain scoped, while `needs_recheck` and legacy hits require current verification. Reject blocked and unrelated hits. A historical address, tool registration or deployment claim cannot establish a current runtime fact. Search deep records only for recall debugging, migration, explicit corpus audit or necessary full-record inspection.
