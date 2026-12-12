#!/usr/bin/env python3
"""Public isolated regressions for structured closeout and quality reporting."""
from __future__ import annotations

import base64
import contextlib
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import kb_test_guard

_TEST_GUARD = kb_test_guard.activate(__file__) if __name__ == "__main__" else None

import kb
from kb_audit_runtime_value import build_report


class CloseoutContractTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.directory = Path(self.tmp.name)
        self.root = self.directory / "data"
        config = self.directory / "config.json"
        config.write_text(json.dumps({"storage": {"root": str(self.root), "records": "records",
                                                  "runtime": "runtime", "cache": "cache"}}))
        self.env = {"PERSONAL_KB_ROOT": str(self.root), "PERSONAL_KB_CONFIG": str(config)}

    def call(self, payload, *extra):
        path = self.directory / "closeout.json"
        path.write_text(json.dumps(payload))
        return self.kb_call("closeout", "--json-file", str(path), *extra)

    def kb_call(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with patch.dict(os.environ, self.env), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = kb.main(list(argv))
        return code, out.getvalue(), err.getvalue()

    def rows(self):
        path = self.root / "runtime/closeout.jsonl"
        return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []

    def test_verified_gap_is_preserved_and_invalid_gap_is_rejected(self):
        gap = {"stage": "late_use", "evidence": "example session, turns 3 and 4"}
        self.assertEqual(self.call({"memory_gap": gap, "skipped_reason": "late action lookup"})[0], 0)
        self.assertEqual(self.rows()[0]["memory_gap"], gap)
        self.assertNotEqual(self.call({"memory_gap": {"stage": "late_use"}, "skipped_reason": "test"})[0], 0)
        self.assertEqual(len(self.rows()), 1)

    def test_json_memory_review_is_preserved(self):
        payload = {"rag_calls": 0, "skipped_reason": "maintenance only",
                   "memory_review": {"disposition": "blocked_by_instruction", "reason": "explicit task restriction",
                                     "target": "personal_kb", "instruction_source": "user"}}
        self.assertEqual(self.call(payload), (0, "", ""))
        self.assertEqual(self.rows()[0]["memory_review"], payload["memory_review"])

    def test_outcome_pointer_is_optional_and_requires_declared_adoption(self):
        from kb_lib import append_jsonl
        append_jsonl(self.root / "records/fixture/main/kb.jsonl", {
            "id": "found", "title": "fixture authority", "kind": "map", "repo": "fixture", "branch": "main",
        })
        receipt = {"retrieval_id": "r-outcome", "items": [{"entry_id": "found", "applicability_state": "locate_only"}]}
        payload = {"retrieval_snapshot": receipt, "adoption_effects": {"locate": ["found"]},
                   "adoption_evidence": {"found": "review checklist, item 2"}}
        self.assertEqual(self.call(payload, "--repo", "fixture", "--branch", "main"), (0, "", ""))
        self.assertEqual(self.rows()[0]["adoption_evidence"], payload["adoption_evidence"])
        for invalid in ({"other": "checklist"}, {"found": " "}, {"found": "a\nb"}, {"found": "x" * 321}, []):
            with self.subTest(invalid=invalid):
                self.assertNotEqual(self.call({**payload, "adoption_evidence": invalid})[0], 0)
        self.assertNotEqual(self.call({**payload, "adoption_effects": {}, "skipped_reason": "telemetry only"})[0], 0)
        self.assertEqual(len(self.rows()), 1)

    def test_unknown_memory_disposition_fails_before_append(self):
        code, _, _ = self.call({"skipped_reason": "maintenance", "memory_review": {"disposition": "made_up", "reason": "x"}})
        self.assertNotEqual(code, 0)
        self.assertEqual(self.rows(), [])

    def test_written_review_requires_written_id(self):
        code, _, _ = self.call({"skipped_reason": "maintenance", "memory_review": {"disposition": "written", "reason": "x"}})
        self.assertNotEqual(code, 0)
        self.assertEqual(self.rows(), [])

    def test_permission_metadata_cannot_imply_a_write(self):
        payload = {"skipped_reason": "permission unknown", "memory_review": {
            "disposition": "blocked_by_instruction", "reason": "authority unavailable",
            "target": "unknown", "instruction_source": "unknown"}}
        self.assertEqual(self.call(payload)[0], 0)
        self.assertEqual(self.rows()[0]["written_entry_ids"], [])
        self.assertFalse((self.root / "records").exists())

    def test_empty_observed_telemetry_is_distinct_from_missing(self):
        payload = {"closeout_id": "observed", "rag_calls": 1, "linked_retrieval_ids": ["retrieval-1"],
                   "retrieval_items": [], "skipped_reason": "zero hits"}
        self.assertEqual(self.call(payload)[0], 0)
        self.assertEqual(self.rows()[0]["retrieval_items"], [])
        self.assertEqual(self.call({"closeout_id": "missing", "skipped_reason": "maintenance"})[0], 0)
        report = build_report(path=self.root / "runtime/closeout.jsonl", last_days=1, include_test=True)
        self.assertEqual(report["top3_quality_rows"], 1)
        self.assertEqual(report["top3_slot_count"], 0)
        self.assertIsNone(report["stale_top3_rate"])

    def test_json_unresolved_attempt_is_preserved(self):
        payload = {"rag_calls": 1, "unresolved_retrieval_attempts": [{"attempt_id": "attempt-1", "state": "unknown"}],
                   "skipped_reason": "tool result lost"}
        self.assertEqual(self.call(payload), (0, "", ""))
        self.assertEqual(self.rows()[0]["unresolved_retrieval_attempts"], payload["unresolved_retrieval_attempts"])

    def test_snapshot_copies_objective_fields_without_adoption(self):
        payload = {"retrieval_snapshot": {"retrieval_id": "retrieval-1", "items": [
            {"entry_id": "entry-1", "kind": "issue", "freshness_state": "fresh", "trust_tier": "verified",
             "summary": "private body must be discarded", "path": "private location"}]},
                   "skipped_reason": "no useful hint"}
        self.assertEqual(self.call(payload), (0, "", ""))
        row = self.rows()[0]
        self.assertEqual(row["linked_retrieval_ids"], ["retrieval-1"])
        self.assertEqual(row["rag_calls"], 1)
        self.assertEqual(row["hit_count"], 1)
        self.assertEqual(row["hit_entry_ids"], ["entry-1"])
        self.assertEqual(row["used_entry_ids"], [])
        self.assertEqual(set(row["retrieval_items"][0]), {"entry_id", "kind", "freshness_state", "trust_tier"})

    def test_empty_snapshot_cannot_authorize_adoption(self):
        code, _, _ = self.call({"retrieval_snapshot": {"retrieval_id": "r1", "items": []},
                                "adoption_effects": {"locate": ["invented"]}})
        self.assertNotEqual(code, 0)
        self.assertEqual(self.rows(), [])

    def test_snapshot_reuses_actual_identity_query_and_zero_telemetry(self):
        payload = {"retrieval_snapshot": {"retrieval_id": "r-context", "query": "actual task",
                   "session_id": "snapshot-session", "topic_id": "actual-topic", "hit_count": 0, "items": []},
                   "skipped_reason": "no hits", "memory_review": {"disposition": "not_reusable", "reason": "no new decision"}}
        with patch.dict(os.environ, {"CODEX_THREAD_ID": "", "CODEX_SESSION_ID": ""}):
            self.assertEqual(self.call(payload, "--require-complete-context"), (0, "", ""))
        row = self.rows()[0]
        self.assertEqual((row["session_id"], row["topic_id"], row["queries"]),
                         ("snapshot-session", "actual-topic", ["actual task"]))
        self.assertEqual(row["retrieval_items"], [])

    def test_parent_identity_takes_precedence_over_scout_snapshot(self):
        with patch.dict(os.environ, {"CODEX_THREAD_ID": "parent-thread"}):
            self.assertEqual(self.call({"retrieval_snapshot": {"retrieval_id": "r-child", "session_id": "child-thread", "items": []},
                                        "skipped_reason": "no useful hint"})[0], 0)
        self.assertEqual(self.rows()[0]["session_id"], "parent-thread")

    def test_multiple_actual_results_derive_every_link_and_union_candidates(self):
        results = [{"retrieval_id": "r-first", "query": "first", "topic_id": "topic-a", "items": [{"entry_id": "same"}]},
                   {"retrieval_id": "r-second", "query": "second", "topic_id": "topic-b", "items": [{"entry_id": "same"}, {"entry_id": "other"}]}]
        self.assertEqual(self.call({"retrieval_snapshots": results, "topic_id": "parent-task", "skipped_reason": "reviewed independently"})[0], 0)
        row = self.rows()[0]
        self.assertEqual(row["linked_retrieval_ids"], ["r-first", "r-second"])
        self.assertEqual((row["rag_calls"], row["hit_count"], row["hit_entry_ids"]), (2, 3, ["same", "other"]))
        self.assertEqual(row["queries"], ["first", "second"])
        self.assertEqual(row["used_entry_ids"], [])

    def test_multiple_results_conflicts_fail_before_any_write(self):
        results = [{"retrieval_id": "r-a", "items": []}, {"retrieval_id": "r-b", "items": []}]
        for fields in ({"linked_retrieval_ids": ["r-a"]}, {"rag_calls": 1}, {"hit_count": 1},
                       {"retrieval_snapshot": results[0]}, {"retrieval_snapshots": [results[0], results[0]]}):
            with self.subTest(fields=fields):
                self.assertNotEqual(self.call({"retrieval_snapshots": results, "skipped_reason": "x", **fields})[0], 0)
                self.assertEqual(self.rows(), [])

    def test_complete_context_rejects_missing_assessment_and_telemetry(self):
        for payload in ({"session_id": "s", "topic_id": "t", "skipped_reason": "x"},
                        {"session_id": "s", "topic_id": "t", "skipped_reason": "x", "rag_calls": 1,
                         "linked_retrieval_ids": ["r"], "memory_review": {"disposition": "not_reusable", "reason": "x"}}):
            self.assertNotEqual(self.call(payload, "--require-complete-context")[0], 0)
            self.assertEqual(self.rows(), [])

    def test_snapshot_id_conflict_fails_before_append(self):
        code, _, _ = self.call({"retrieval_snapshot": {"retrieval_id": "r1", "items": []},
                                "linked_retrieval_ids": ["other"], "skipped_reason": "x"})
        self.assertNotEqual(code, 0)
        self.assertEqual(self.rows(), [])

    def test_conflicting_snapshot_metadata_never_appends(self):
        for fields in ({"hit_count": 2}, {"hit_entry_ids": ["unreturned"]},
                       {"retrieval_items": []}, {"rejected_hit_ids": ["unreturned"]}):
            with self.subTest(fields=fields):
                code, _, _ = self.call({"retrieval_snapshot": {"retrieval_id": "r1", "items": [{"entry_id": "real"}]},
                                        "skipped_reason": "x", **fields})
                self.assertNotEqual(code, 0)
                self.assertEqual(self.rows(), [])

    def test_invalid_snapshot_and_attempt_ids_fail_before_append(self):
        for snapshot in ({"retrieval_id": "bad id", "items": []},
                         {"retrieval_id": "r1", "items": [None]},
                         {"retrieval_id": "r1", "items": [{"entry_id": "same"}, {"entry_id": "same"}]}):
            with self.subTest(snapshot=snapshot):
                self.assertNotEqual(self.call({"retrieval_snapshot": snapshot, "skipped_reason": "x"})[0], 0)
                self.assertEqual(self.rows(), [])
        for attempts in ([{"attempt_id": "a1", "state": "invented"}],
                         [{"attempt_id": "a1", "state": "unknown"}] * 2):
            self.assertNotEqual(self.call({"unresolved_retrieval_attempts": attempts, "skipped_reason": "x"})[0], 0)
            self.assertEqual(self.rows(), [])

    def test_cli_memory_review_remains_supported(self):
        self.assertEqual(self.call({"skipped_reason": "maintenance"}, "--memory-review", "already_recorded",
                                   "--memory-review-reason", "existing authority")[0], 0)
        self.assertEqual(self.rows()[0]["memory_review"], {"disposition": "already_recorded", "reason": "existing authority"})

    def test_unknown_permission_target_fails_before_append(self):
        self.assertNotEqual(self.call({"skipped_reason": "x", "memory_review": {
            "disposition": "blocked_by_instruction", "reason": "x", "target": "allow_everything"}})[0], 0)
        self.assertEqual(self.rows(), [])

    def test_nonobject_json_payload_is_a_handled_error(self):
        code, _, err = self.call([])
        self.assertNotEqual(code, 0)
        self.assertNotIn("Traceback", err)
        self.assertEqual(self.rows(), [])

    def test_duplicate_audit_rows_are_visible_without_rewriting_history(self):
        self.assertEqual(self.call({"closeout_id": "same", "skipped_reason": "maintenance"})[0], 0)
        path = self.root / "runtime/closeout.jsonl"
        with path.open("a") as handle:
            handle.write(json.dumps(self.rows()[0]) + "\n")
        before = path.read_bytes()
        report = build_report(path=path, last_days=1, include_test=True)
        self.assertEqual(report["closeout_total"], 2)
        self.assertEqual(report["unique_closeout_ids"], 1)
        self.assertEqual(report["duplicate_closeout_rows"], 1)
        self.assertEqual(path.read_bytes(), before)

    def recall_fixture(self, *, retained=False, bound=False, language="en"):
        source = self.directory / "survey-policy.txt"
        if language == "zh":
            title = "表单断点续填规则"
            story = "作答中断后保留进度，重新进入表单可继续填写。"
            aliases = ["表单续填", "作答进度"]
            triggers = ["填写中断", "续填规则", "作答记录"]
        else:
            title = "Questionnaire draft persistence"
            story = "The draft remains until the respondent resumes."
            aliases = ["form draft", "survey progress"]
            triggers = ["questionnaire draft", "form persistence", "stored answer"]
        source.write_text(f"{title}: {story}\n", encoding="utf-8")
        entry = {"kind": "issue", "title": title, "story": story, "aliases": aliases,
                 "trigger_terms": triggers, "source_paths": [str(source)]}
        if bound:
            entry["summary_sources"] = [{"source_path": str(source), "anchor": title, "claim": "persistence"}]
        if retained:
            result = self.kb_call("retain", "--path", str(source), "--project-key", "fixture",
                                  "--case-id", "survey-policy", "--category", "logs")
            self.assertEqual(result[0], 0, result[2])
            asset = json.loads(result[1])
            entry.pop("source_paths")
            entry["evidence_refs"] = [{"type": "retained", "value": asset["asset_id"], "path": source.name}]
        encoded = base64.b64encode(json.dumps(entry).encode("utf-8")).decode("ascii")
        result = self.kb_call("remember", "--entry-b64", encoded, "--repo", "fixture", "--branch", "main")
        self.assertEqual(result[0], 0, result[2])
        return json.loads(result[1])

    def retrieve(self, query, *extra):
        result = self.kb_call("retrieve", query, "--repo", "fixture", "--branch", "main", "--json", *extra)
        self.assertEqual(result[0], 0, result[2])
        return json.loads(result[1])

    def correction_fixture(self, entry, snapshot):
        return {
            "closeout_id": "verified-wording", "retrieval_snapshot": snapshot,
            "memory_review": {"disposition": "written", "reason": "recorded verified questionnaire policy"},
            "written_entry_ids": [entry["id"]],
            "recall_correction": {
                "authorized": True, "entry_id": entry["id"], "retrieval_id": snapshot["retrieval_id"],
                "expected_rev": entry["record_rev"], "alias": "cloudnap",
                "alternate_query": "What is the questionnaire draft persistence policy?",
                "negative_query": "How can the audio queue recover?",
                "evidence": "survey-policy.txt, user clarification in example turn 3",
            },
        }

    def test_snapshot_maintenance_mismatch_requests_review_without_learning(self):
        entry = self.recall_fixture()
        snapshot = self.retrieve("How can the cloudnap recover?")
        payload = self.correction_fixture(entry, snapshot)
        payload.pop("recall_correction")
        path = self.root / "records/fixture/main/kb.jsonl"
        before = path.read_bytes()
        with patch("kb_learn_alias.learn_alias") as learner:
            self.assertEqual(self.call(payload, "--repo", "fixture", "--branch", "main"), (0, "", ""))
            learner.assert_not_called()
        row = self.rows()[0]
        self.assertEqual(row["recall_review"], {"status": "pending_review", "retrieval_ids": [snapshot["retrieval_id"]],
                                                "unreturned_entry_ids": [entry["id"]], "rejected_maintained_entry_ids": []})
        self.assertNotIn("recall_learning", row)
        self.assertNotIn("memory_gap", row)
        self.assertEqual(path.read_bytes(), before)

    def test_verified_wording_is_learned_and_recalled_afterward_once(self):
        entry = self.recall_fixture(retained=True)
        query = "How can the cloudnap recover?"
        saved = self.directory / "original-retrieval.json"
        snapshot = self.retrieve(query, "--receipt-output", str(saved))
        self.assertEqual(snapshot, json.loads(saved.read_text()))
        self.assertNotIn(entry["id"], [hit["entry_id"] for hit in snapshot["items"]])
        payload = self.correction_fixture(entry, snapshot)
        manifest = self.root / "manifests/retained-files.jsonl"
        original_manifest = manifest.read_bytes()
        self.assertEqual(self.call(payload, "--repo", "fixture", "--branch", "main"), (0, "", ""))
        receipt = self.rows()[0]["recall_learning"]
        self.assertEqual(receipt["status"], "applied", receipt)
        self.assertEqual(receipt["entry_id"], entry["id"])
        self.assertNotEqual(receipt["record_rev"], entry["record_rev"])
        self.assertNotIn("cloudnap", json.dumps(receipt))
        self.assertEqual(self.retrieve(query)["items"][0]["entry_id"], entry["id"])
        self.assertNotIn(entry["id"], [hit["entry_id"] for hit in self.retrieve("How can the audio queue recover?")["items"]])
        path = self.root / "records/fixture/main/kb.jsonl"
        learned = path.read_bytes()
        self.assertEqual(json.loads(learned)["aliases"], ["form draft", "survey progress", "cloudnap"])
        self.assertEqual(self.call(payload, "--repo", "fixture", "--branch", "main"), (0, "", ""))
        self.assertEqual(self.rows()[-1]["recall_learning"]["status"], "already_processed")
        self.assertEqual(path.read_bytes(), learned)
        self.assertEqual(manifest.read_bytes(), original_manifest)

    def test_verified_chinese_wording_learns_the_alias_and_preserves_the_negative_control(self):
        entry = self.recall_fixture(language="zh")
        query = "云端问卷暂存如何恢复？"
        alternate = "表单断点续填规则是什么？"
        negative = "云端音频队列如何恢复？"
        snapshot = self.retrieve(query)
        before_negative = [hit["entry_id"] for hit in self.retrieve(negative)["items"]]
        self.assertNotIn(entry["id"], [hit["entry_id"] for hit in snapshot["items"]])
        self.assertNotIn(entry["id"], before_negative)
        payload = self.correction_fixture(entry, snapshot)
        payload["recall_correction"].update(
            alias="云端问卷暂存", alternate_query=alternate, negative_query=negative,
            evidence="survey-policy.txt；用户确认‘云端问卷暂存’指的是表单断点续填。",
        )
        self.assertEqual(self.call(payload, "--repo", "fixture", "--branch", "main"), (0, "", ""))
        receipt = self.rows()[0]["recall_learning"]
        self.assertEqual(receipt["status"], "applied", receipt)
        for positive in (query, alternate):
            item = self.retrieve(positive)["items"][0]
            self.assertEqual((item["entry_id"], item["freshness_state"]), (entry["id"], "fresh"))
        self.assertEqual([hit["entry_id"] for hit in self.retrieve(negative)["items"]], before_negative)
        persisted = json.loads((self.root / "records/fixture/main/kb.jsonl").read_bytes())
        self.assertIn("云端问卷暂存", persisted["aliases"])
        self.assertEqual(persisted["recall_checks"], {"positive": [query, alternate], "negative": [negative]})

    def test_untrusted_or_mismatched_corrections_never_reach_candidate_validation(self):
        entry = self.recall_fixture()
        snapshot = self.retrieve("How can the cloudnap recover?")
        payload = self.correction_fixture(entry, snapshot)
        correction = payload["recall_correction"]
        path = self.root / "records/fixture/main/kb.jsonl"
        before = path.read_bytes()
        cases = [
            ({"retrieval_snapshot": {**snapshot, "branch": "other"}}, {}, "retrieval_scope_unverified"),
            ({"memory_review": {**payload["memory_review"], "target": "builtin_memory"}}, {}, "authorization_scope_mismatch"),
            ({}, {"retrieval_id": "different-result"}, "retrieval_scope_unverified"),
            ({}, {"authorized": "true"}, "authorization_required"),
            ({}, {"alias": "How can the cloudnap recover"}, "invalid_probes"),
            ({}, {"alias": "B02"}, "invalid_wording"),
            ({}, {"negative_query": "=".join(("api_key", "abcdefgh1234"))}, "sensitive_content"),
            ({}, {"negative_query": "zzz zzz"}, "invalid_probes"),
        ]
        with patch("kb_learn_alias.learn_alias") as learner:
            for overrides, changes, reason in cases:
                with self.subTest(reason=reason):
                    self.assertEqual(self.call({**payload, **overrides, "recall_correction": {**correction, **changes}},
                                               "--repo", "fixture", "--branch", "main"), (0, "", ""))
                    receipt = self.rows()[-1]["recall_learning"]
                    self.assertEqual((receipt["status"], receipt["reason"]), ("rejected", reason))
            learner.assert_not_called()
        self.assertEqual(path.read_bytes(), before)

    def test_stale_revision_and_regression_leave_the_verified_record_unchanged(self):
        from kb_learn_alias import learn_alias

        entry = self.recall_fixture()
        snapshot = self.retrieve("How can the cloudnap recover?")
        payload = self.correction_fixture(entry, snapshot)
        correction = payload["recall_correction"]
        path = self.root / "records/fixture/main/kb.jsonl"
        before = path.read_bytes()
        stale = {**payload, "recall_correction": {**correction, "expected_rev": "0" * 64}}
        self.assertEqual(self.call(stale, "--repo", "fixture", "--branch", "main"), (0, "", ""))
        self.assertEqual(self.rows()[-1]["recall_learning"]["reason"], "owner_revision_changed")
        negative = "How can the cloudnap audio queue recover?"
        self.assertNotIn(entry["id"], [hit["entry_id"] for hit in self.retrieve(negative)["items"]])
        regression = {**payload, "recall_correction": {**correction, "negative_query": negative}}
        trial = {}

        def observe_trial(*args, **kwargs):
            trial.update(learn_alias(*args, **kwargs))
            return trial

        with patch("kb_learn_alias.learn_alias", side_effect=observe_trial):
            self.assertEqual(self.call(regression, "--repo", "fixture", "--branch", "main"), (0, "", ""))
        self.assertEqual(self.rows()[-1]["recall_learning"]["status"], "regression")
        after = {probe["query"]: probe for probe in trial["after"]}
        self.assertTrue(after[snapshot["query"]]["passed"])
        self.assertTrue(after[correction["alternate_query"]]["passed"])
        self.assertFalse(after[negative]["passed"])
        self.assertIn(entry["id"], after[negative]["ids"])
        self.assertEqual(path.read_bytes(), before)

    def test_source_change_after_trial_prevents_publication(self):
        from kb_learn_alias import invoke

        entry = self.recall_fixture(bound=True)
        snapshot = self.retrieve("How can the cloudnap recover?")
        payload = self.correction_fixture(entry, snapshot)
        path = self.root / "records/fixture/main/kb.jsonl"
        original = path.read_bytes()
        publication_errors = []

        def change_source_before_publication(root, argv):
            if root != self.root or argv[0] != "update":
                return invoke(root, argv)
            self.assertEqual(path.read_bytes(), original)
            (self.directory / "survey-policy.txt").write_text(
                "Questionnaire draft persistence: Drafts are now deleted when the respondent leaves.\n",
                encoding="utf-8",
            )
            with self.assertRaisesRegex(ValueError, "evidence snapshot is not fresh") as rejection:
                invoke(root, argv)
            publication_errors.append(rejection.exception)
            raise rejection.exception

        with patch("kb_learn_alias.invoke", side_effect=change_source_before_publication):
            self.assertEqual(self.call(payload, "--repo", "fixture", "--branch", "main"), (0, "", ""))
        self.assertEqual(len(publication_errors), 1)
        self.assertEqual(self.rows()[-1]["recall_learning"]["status"], "verification_failed")
        self.assertEqual(path.read_bytes(), original)

    def test_focused_retrieval_intent_is_preserved_for_verified_correction(self):
        entry = self.recall_fixture()
        query = "How can the cloudnap recover?"
        for intent in ("focus", "action"):
            with self.subTest(intent=intent):
                result = self.retrieve("Task wording with an independent subject", f"--{intent}", query)
                payload = self.correction_fixture(entry, result)
                with patch("kb_learn_alias.learn_alias", return_value={"status": "no_gain"}) as learner:
                    self.assertEqual(self.call(payload, "--repo", "fixture", "--branch", "main"), (0, "", ""))
                    self.assertEqual(learner.call_args.kwargs["positive"][0], query)
                    self.assertEqual(learner.call_args.kwargs["intent"], intent)


def main():
    result = unittest.TextTestRunner(verbosity=1).run(unittest.defaultTestLoader.loadTestsFromTestCase(CloseoutContractTests))
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(_TEST_GUARD.run(main))
