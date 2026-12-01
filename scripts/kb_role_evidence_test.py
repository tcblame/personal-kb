#!/usr/bin/env python3
"""Exercise role-labelled evidence through the ordinary retrieve command."""
from __future__ import annotations

import hashlib
import json
import unittest

import kb_test_guard

_TEST_GUARD = kb_test_guard.activate(__file__) if __name__ == "__main__" else None

import kb_lib
import kb_source_history_test as fixtures


ORIGINAL = "发言人4 02:14：先按各位馆员所负责的库区安排搬运。"
RULE = "负责人确认每位馆员使用独立钥匙，仅管理其负责的库区。"
TOPIC = "馆员钥匙分配与库区"
ORIGINAL_QUERY = "需求那边怎么说的？是按馆员分钥匙吗？"
CURRENT_QUERY = "馆员现在使用什么钥匙，按馆员分钥匙吗？"
BOTH_QUERY = "馆员分钥匙原会上有谁说过？后来怎么定的？"


class RoleEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.fixture = fixtures.RetrievalReliabilityTests()
        self.addCleanup(self.fixture.doCleanups)
        self.fixture.setUp()
        self.fixture.write("log.md", "# WK-741 馆员钥匙分配\n\n生产登录验证已成功。\n")
        self.fixture.write("scan.md", "扫码时长：扫描不超过十秒。\n")
        self.fixture.commit()
        self.fixture.write("rules.md", "# 已批准的安排\n\n" + RULE + "生产重新登录成功。\n")
        self.rule_commit = self.fixture.commit("2025-04-02T13:00:00+08:00")
        asset_id = "asset_250401_001"
        payload = ("会议文字记录\n" + ORIGINAL + "\n下一项讨论。\n").encode()
        self.asset = self.fixture.store / "retained-files" / "fixture-transcript.txt"
        self.asset.parent.mkdir(parents=True)
        self.asset.write_bytes(payload)
        kb_lib.append_jsonl(self.fixture.store / "manifests" / "retained-files.jsonl", {
            "asset_id": asset_id, "status": "active", "mode": "copy", "project_key": "example-booking",
            "related_entry": "key-policy", "created_at": "2025-04-01T13:00:00+08:00",
            "stored_path": str(self.asset), "size_bytes": len(payload),
            "sha256": hashlib.sha256(payload).hexdigest(),
        })
        self.refs = [{"type": "retained", "value": asset_id, "path": "会议文字记录.txt"}]
        self.original = {"role": "original_statement", "claim": TOPIC,
                         "asset_id": asset_id, "line_start": 2, "line_end": 2}
        self.rule = {"role": "current_rule", "claim": TOPIC, "source_path": "rules.md",
                     "anchor": "每位馆员使用独立钥匙", "valid_from": "2025-04-02"}
        self.legacy_binding = {"claim": "扫码时长", "source_path": "scan.md", "anchor": "扫码时长"}

    def remember_owner(self, bindings=None, *, entry_id="key-policy", ticket="WK-741", **metadata):
        self.fixture.legacy(entry_id, f"{ticket} 馆员钥匙分配", ["log.md", "scan.md", "rules.md"],
                            aliases=[ticket], evidence_refs=self.refs,
                            summary_sources=[self.original, self.rule, self.legacy_binding] if bindings is None else bindings,
                            **metadata)

    def retrieve_local(self, query, *flags, output="--json"):
        code, stdout, stderr = self.fixture.call("retrieve", query, *([output] if output else []), *flags)
        self.assertEqual(code, 0, stderr or stdout)
        return json.loads(stdout) if output else stdout

    def test_original_and_current_roles_through_every_format(self):
        self.remember_owner()
        for output in ("--json", "--compact", "--brief", ""):
            for prefix in ("", "WK-741 "):
                with self.subTest(output=output, prefix=prefix):
                    original = self.retrieve_local(prefix + ORIGINAL_QUERY, output=output)
                    current = self.retrieve_local(prefix + CURRENT_QUERY, output=output)
                    self.assertIn(ORIGINAL, str(original))
                    self.assertIn("会议文字记录.txt", str(original))
                    self.assertIn("asset_250401_001", str(original))
                    self.assertIn("original_statement", str(original))
                    self.assertIn("发言者身份", str(original))
                    self.assertNotIn(RULE, str(original))
                    self.assertIn(RULE, str(current))
                    self.assertIn(self.rule_commit, str(current))
                    self.assertNotIn(ORIGINAL, str(current))
                    if output:
                        quoted, = original["items"]
                        self.assertFalse(quoted.get("summary"))
                        self.assertEqual(quoted["summary_state"], "evidence_only")
                        self.assertEqual(quoted["role_states"], {"original_statement": "evidence_only"})
                        quote, = quoted["evidence_passages"]
                        self.assertEqual((quote["line_start"], quote["line_end"]), (2, 2))
                        ruled, = current["items"]
                        self.assertEqual(ruled["role_states"], {"current_rule": "verified"})
                        self.assertEqual(ruled["summary"], RULE)
                        rule, = ruled["evidence_passages"]
                        self.assertEqual(rule["quote"], RULE)
                        self.assertEqual(rule["text"], RULE)
                        self.assertNotIn("生产重新登录成功", str(current))
                    else:
                        self.assertNotIn("登录成功", current)

    def test_historical_clocks_and_simultaneous_question(self):
        self.remember_owner()
        for prefix in ("", "WK-741 "):
            historical, = self.retrieve_local(prefix + BOTH_QUERY, "--as-of", "2025-04-01")["items"]
            self.assertEqual(historical["role_states"], {"original_statement": "evidence_only", "current_rule": "unknown"})
            self.assertFalse(historical.get("summary"))
            self.assertIn(ORIGINAL, str(historical))
            self.assertNotIn(RULE, str(historical))
            known, = self.retrieve_local(prefix + BOTH_QUERY, "--known-at", "2025-04-01",
                                         "--effective-at", "2025-04-03")["items"]
            self.assertEqual(known["role_states"]["current_rule"], "unknown")
            effective, = self.retrieve_local(prefix + BOTH_QUERY, "--known-at", "2025-04-03",
                                             "--effective-at", "2025-04-01")["items"]
            self.assertEqual(effective["role_states"]["current_rule"], "unknown")
            both, = self.retrieve_local(prefix + BOTH_QUERY, "--as-of", "2025-04-03")["items"]
            self.assertEqual(both["role_states"], {"original_statement": "evidence_only", "current_rule": "verified"})
            self.assertEqual([p["role"] for p in both["evidence_passages"]], ["original_statement", "current_rule"])
            self.assertEqual(both["summary"], RULE)
            self.assertIn("发言者身份", both["warning"])

    def test_missing_or_changed_original_does_not_use_other_sources(self):
        self.remember_owner()
        self.asset.write_text("未登记的文件内容\n", encoding="utf-8")
        for prefix in ("", "WK-741 "):
            original, = self.retrieve_local(prefix + ORIGINAL_QUERY)["items"]
            self.assertEqual(original["role_states"], {"original_statement": "unknown"})
            self.assertFalse(original.get("summary") or original.get("evidence_passages"))
            self.assertTrue(original["warning"])
            both, = self.retrieve_local(prefix + BOTH_QUERY)["items"]
            self.assertEqual(both["role_states"], {"original_statement": "unknown", "current_rule": "verified"})
            self.assertEqual(both["summary"], RULE)
            self.assertNotIn("未登记", str(both))
            self.assertNotIn("登录", both["summary"])
            self.assertNotIn("登录", both["evidence_passages"][0]["quote"])
        self.asset.unlink()
        missing, = self.retrieve_local(ORIGINAL_QUERY)["items"]
        self.assertEqual(missing["role_states"], {"original_statement": "unknown"})
        self.assertFalse(missing.get("evidence_passages"))

    def test_adjacent_identifier_repository_and_branch_do_not_borrow_evidence(self):
        self.remember_owner()
        self.fixture.legacy("adjacent", "WK-742 例行巡检", ["log.md"], aliases=["WK-742"])
        for query in ("WK-742 " + ORIGINAL_QUERY, "WK-743 " + ORIGINAL_QUERY,
                      "WK-741 WK-742 " + ORIGINAL_QUERY, "设备巡检在原会上怎么说的？"):
            with self.subTest(query=query):
                result = self.retrieve_local(query)
                self.assertNotIn(ORIGINAL, str(result))
                self.assertNotIn(RULE, str(result))
        for query in (ORIGINAL_QUERY, "WK-741 " + CURRENT_QUERY):
            self.assertEqual(self.fixture.retrieve(query, branch="preview")["items"], [])
            self.assertEqual(self.fixture.retrieve(query, repo="another-repo")["items"], [])

    def test_legacy_binding_and_non_role_queries(self):
        self.remember_owner(bindings=[self.legacy_binding])
        hit, = self.retrieve_local("WK-741 扫码时长")["items"]
        self.assertEqual(hit["summary"], "扫描不超过十秒。")
        self.assertNotIn("role_states", hit)
        located, = self.retrieve_local("WK-741")["items"]
        self.assertNotIn("role_states", located)
        original, = self.retrieve_local("WK-741 馆员钥匙分配有没有原话？")["items"]
        self.assertEqual(original["role_states"], {"original_statement": "unknown"})
        self.assertFalse(original.get("summary") or original.get("evidence_passages"))
        self.assertNotIn("登录", str(original))
        self.assertNotIn("十秒", str(original))

    def test_scoped_old_rule_bindings_still_answer_rule_questions(self):
        self.remember_owner()
        for query in ("扫码时长的现行规则", "WK-741 扫码时长的现行规则"):
            for flags in ((), ("--as-of", "2025-04-02")):
                hit, = self.retrieve_local(query, *flags)["items"]
                self.assertEqual(hit["summary"], "扫描不超过十秒。")
                self.assertEqual(hit["role_states"], {"current_rule": "verified"})
                self.assertEqual([p["path"] for p in hit["evidence_passages"]], ["scan.md"])
        self.fixture.legacy("second-scan", "收件扫码时长", ["scan.md"],
                            summary_sources=[self.legacy_binding])
        hits = self.retrieve_local("扫码时长的现行规则")["items"]
        self.assertEqual({hit["entry_id"] for hit in hits}, {"key-policy", "second-scan"})

    def test_confirmed_old_ticket_rule_fallback_rejects_status_and_wrong_topic(self):
        rule = "负责人明确借用者在下一位预约确认前可续借，超时但无人确认也可办理"
        self.fixture.write("policy.md", "# WK-846 物品续借\n\n" + rule + "。\n\n"
                           "负责人确认退款只能转账。\n\n"
                           "负责人确认续借功能已通过浏览器测试，登录后可见。\n")
        self.fixture.commit("2025-04-03T13:00:00+08:00")
        self.fixture.legacy("renewal", "WK-846 物品续借", ["policy.md"], aliases=["WK-846"])
        for query in ("物品续借的现行规则", "WK-846 物品续借的现行规则"):
            for flags in ((), ("--as-of", "2025-04-03")):
                hit, = self.retrieve_local(query, *flags)["items"]
                self.assertEqual(hit["summary"], rule)
                self.assertEqual(hit["role_states"], {"current_rule": "verified"})
                self.assertNotIn("退款", str(hit))
                self.assertNotIn("登录", str(hit))
        unsupported, = self.retrieve_local("WK-846 报损的现行规则")["items"]
        self.assertEqual(unsupported["role_states"], {"current_rule": "unknown"})
        self.assertFalse(unsupported.get("summary") or unsupported.get("evidence_passages"))
        self.fixture.legacy("duplicate-renewal", "WK-846 物品续借", ["policy.md"], aliases=["WK-846"])
        ambiguous = self.retrieve_local("物品续借的现行规则")["items"]
        self.assertFalse(any(hit.get("evidence_passages") for hit in ambiguous))

    def test_old_binding_cannot_make_a_test_log_an_applicable_rule(self):
        self.fixture.write("log.md", "登录验收：测试通过，登录后可查看馆员钥匙页面。\n")
        self.fixture.commit("2025-04-03T13:00:00+08:00")
        old_test = {"claim": "馆员钥匙", "source_path": "log.md", "anchor": "登录验收"}
        self.remember_owner(bindings=[old_test])
        for query in (CURRENT_QUERY, "WK-741 " + CURRENT_QUERY):
            result = self.retrieve_local(query)
            self.assertNotIn("登录后可查看", str(result))
            for hit in result["items"]:
                self.assertEqual(hit["role_states"], {"current_rule": "unknown"})
                self.assertFalse(hit.get("summary") or hit.get("evidence_passages"))

    def test_old_proposal_or_typed_topic_without_a_rule_stays_unknown(self):
        self.fixture.write("log.md", "钥匙分配：建议每位馆员必须使用独立钥匙。\n")
        self.fixture.write("scan.md", "独立钥匙确认：负责人明确每位馆员必须使用独立钥匙。\n")
        self.fixture.commit("2025-04-03T13:00:00+08:00")
        self.remember_owner(bindings=[
            {"claim": TOPIC, "source_path": "log.md", "anchor": "钥匙分配"},
        ])
        self.remember_owner(bindings=[
            self.original, {"claim": TOPIC, "source_path": "scan.md", "anchor": "独立钥匙确认"},
        ], entry_id="another-policy", ticket="WK-742")
        for number in ("WK-741", "WK-742"):
            hit, = self.retrieve_local(f"{number} {CURRENT_QUERY}")["items"]
            self.assertEqual(hit["role_states"], {"current_rule": "unknown"})
            self.assertFalse(hit.get("summary") or hit.get("evidence_passages"))

    def test_no_number_topic_must_have_a_unique_owner(self):
        self.remember_owner()
        self.remember_owner(bindings=[self.rule], entry_id="another-policy", ticket="WK-742")
        self.assertEqual(self.retrieve_local(CURRENT_QUERY)["items"], [])
        exact, = self.retrieve_local("WK-741 " + CURRENT_QUERY)["items"]
        self.assertEqual(exact["summary"], RULE)

    def test_bound_observation_is_not_promoted_to_current_rule(self):
        observation = {**self.rule, "anchor": "生产重新登录成功"}
        self.remember_owner(bindings=[self.original, observation])
        for query in (CURRENT_QUERY, "WK-741 " + CURRENT_QUERY):
            hit, = self.retrieve_local(query)["items"]
            self.assertEqual(hit["role_states"], {"current_rule": "unknown"})
            self.assertFalse(hit.get("summary") or hit.get("evidence_passages"))

    def test_typed_rule_rechecks_observations_and_ticket_at_the_requested_revision(self):
        self.fixture.write("rules.md", "# 馆藏移库综合台账\n\n## WK-742 外包库房\n\n"
                           "### WK-741 馆员钥匙\n\n钥匙分配：" + RULE + "\n")
        original_commit = self.fixture.commit("2025-04-03T13:00:00+08:00")
        self.remember_owner(bindings=[{**self.rule, "anchor": "钥匙分配"}])
        versions = (
            ("2025-04-04", "# WK-741 馆员钥匙\n\n钥匙分配：测试通过，样本馆员可以打开所有库区。\n"),
            ("2025-04-05", "# WK-742 外包库房钥匙\n\n钥匙分配：外包人员必须共用一把总钥匙。\n"),
        )
        for date, document in versions:
            self.fixture.write("rules.md", document)
            self.fixture.commit(f"{date}T13:00:00+08:00")
            for prefix in ("", "WK-741 "):
                with self.subTest(date=date, prefix=prefix):
                    for flags in ((), ("--as-of", date)):
                        current, = self.retrieve_local(prefix + CURRENT_QUERY, *flags)["items"]
                        self.assertEqual(current["role_states"], {"current_rule": "unknown"})
                        self.assertFalse(current.get("summary") or current.get("evidence_passages"))
                    earlier, = self.retrieve_local(prefix + CURRENT_QUERY, "--as-of", "2025-04-03")["items"]
                    self.assertEqual(earlier["summary"], RULE)
                    self.assertEqual(earlier["evidence_passages"][0]["commit"], original_commit)

    def test_shared_document_uses_the_rule_table_row_ticket(self):
        self.fixture.write("rules.md", "# 综合台账\n\n## WK-742 外包规则\n\n"
                           "| 工单 | 规则 |\n| --- | --- |\n"
                           f"| WK-741 | {RULE} |\n")
        self.fixture.commit("2025-04-03T13:00:00+08:00")
        self.remember_owner(bindings=[self.rule])
        for prefix in ("", "WK-741 "):
            valid, = self.retrieve_local(prefix + CURRENT_QUERY)["items"]
            self.assertEqual(valid["role_states"], {"current_rule": "verified"})
            self.assertIn(RULE, valid["summary"])
        self.fixture.write("rules.md", "# WK-741 馆员钥匙\n\n| 工单 | 规则 |\n| --- | --- |\n"
                           f"| WK-742 | {RULE} |\n")
        self.fixture.commit("2025-04-04T13:00:00+08:00")
        for prefix in ("", "WK-741 "):
            foreign, = self.retrieve_local(prefix + CURRENT_QUERY)["items"]
            self.assertEqual(foreign["role_states"], {"current_rule": "unknown"})
            self.assertFalse(foreign.get("summary") or foreign.get("evidence_passages"))

    def test_supersession_applies_to_both_routes_at_the_effective_time(self):
        self.fixture.legacy("museum-project", "馆藏移库", ["log.md"], kind="map", domain={
            "entity_id": "museum", "entity_type": "project", "project_id": "museum", "state": "confirmed",
        })
        requirement = {"entity_type": "requirement", "project_id": "museum", "state": "confirmed"}
        self.remember_owner(kind="requirement", domain={
            **requirement, "entity_id": "museum-keys", "known_at": "2025-04-02",
        })
        self.fixture.write("replacement.md", "负责人确认后续一律由值班主管统一保管钥匙。\n")
        replacement_commit = self.fixture.commit("2025-04-03T13:00:00+08:00")
        self.fixture.legacy("replacement", "WK-742 馆员钥匙分配", ["replacement.md"],
                            aliases=["WK-742"], kind="requirement", domain={
            **requirement, "entity_id": "museum-keys-updated", "known_at": "2025-04-03", "valid_from": "2025-04-04",
            "relations": [{"type": "supersedes", "target": "museum-keys", "state": "confirmed",
                           "valid_from": "2025-04-04", "known_at": "2025-04-03",
                           "scope": {"repo_id": "example-booking", "branch": "main"},
                           "evidence_refs": [{"type": "git_commit", "value": replacement_commit}]}],
        }, summary_sources=[{**self.rule, "source_path": "replacement.md", "anchor": "统一保管钥匙",
                             "valid_from": "2025-04-04"}])
        for query in (CURRENT_QUERY, "WK-741 " + CURRENT_QUERY):
            earlier, = self.retrieve_local(query, "--as-of", "2025-04-03")["items"]
            self.assertEqual(earlier["entry_id"], "key-policy")
            self.assertEqual(earlier["summary"], RULE)
        self.assertEqual(self.retrieve_local("WK-741 " + CURRENT_QUERY, "--as-of", "2025-04-04")["items"], [])
        latest, = self.retrieve_local(CURRENT_QUERY, "--as-of", "2025-04-04")["items"]
        self.assertEqual(latest["entry_id"], "replacement")
        self.assertIn("值班主管统一保管钥匙", latest["summary"])


if __name__ == "__main__":
    raise SystemExit(_TEST_GUARD.run(lambda: 0 if unittest.main(exit=False).result.wasSuccessful() else 1))
