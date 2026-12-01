"""Normal CLI regression coverage using temporary KB data and a throwaway Git repo."""
from __future__ import annotations

import base64
import io
import json
import os
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import kb_test_guard
_TEST_GUARD = kb_test_guard.activate(__file__) if __name__ == "__main__" else None

import kb
import kb_evidence
import kb_lib
from kb_local_semantic import LocalSemantic
from kb_timeline import event_id


class RetrievalReliabilityTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="kb-reliability-")
        self.addCleanup(temporary.cleanup)
        base = Path(temporary.name)
        self.store = base / "storage"
        self.repo = base / "example-booking"
        self.repo.mkdir()
        config = base / "config.json"
        config.write_text(json.dumps({
            "storage": {"root": str(self.store), "records": "records", "runtime": "runtime", "cache": "cache",
                        "retained_files": "retained-files", "manifests": "manifests"},
            "search": {"expand_queries": False}, "cleanup": {"auto_merge_mode": "off"},
        }), encoding="utf-8")
        environment = patch.dict(os.environ, {"PERSONAL_KB_ROOT": str(self.store), "PERSONAL_KB_CONFIG": str(config)})
        environment.start()
        self.addCleanup(environment.stop)
        cwd = Path.cwd()
        os.chdir(self.repo)
        self.addCleanup(os.chdir, cwd)
        self.git("init", "-b", "main", "--quiet")
        self.git("config", "user.name", "Fixture")
        self.git("config", "user.email", "fixture@example.invalid")

    def git(self, *args, date="2025-04-01T13:00:00+08:00"):
        return subprocess.check_output(
            ["git", *args], cwd=self.repo, text=True, stderr=subprocess.PIPE,
            env={**os.environ, "GIT_AUTHOR_DATE": date, "GIT_COMMITTER_DATE": date},
        ).strip()

    def write(self, path, text):
        (self.repo / path).write_text(text, encoding="utf-8")

    def commit(self, date="2025-04-01T13:00:00+08:00"):
        self.git("add", "--all")
        self.git("commit", "-m", "Fixture document revision", "--quiet", date=date)
        return self.git("rev-parse", "HEAD")

    @staticmethod
    def payload(value):
        return base64.b64encode(json.dumps(value, ensure_ascii=False).encode()).decode()

    def call(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = kb.main(list(args))
        return code, out.getvalue(), err.getvalue()

    def retrieve(self, query, *flags, output="--json", repo="example-booking", branch="main"):
        formats = [output] if output else []
        code, out, err = self.call("retrieve", query, "--repo", repo, "--branch", branch,
                                   *formats, *flags)
        self.assertEqual(code, 0, err or out)
        return json.loads(out) if output else out

    def legacy(self, entry_id, title, paths, *, aliases=(), repo="example-booking", branch="main", **metadata):
        row = {"id": entry_id, "title": title, "story": "Private future body sentinel", "kind": "implementation",
               "repo": repo, "branch": branch, "status": "current", "ts": "2025-04-01T00:00:00+00:00",
               "workspace_dir": str(self.repo), "source_paths": paths, "aliases": list(aliases), **metadata}
        row["evidence_snapshots"] = kb_evidence.capture_evidence_snapshots(row, self.repo)
        row["record_rev"] = kb_evidence.canonical_entry_revision(row)
        kb_lib.append_jsonl(self.store / "records" / repo / branch / "kb.jsonl", row)
        return row

    def test_unique_owner_returns_relevant_source_and_preserves_wrong_scope(self):
        self.write("queue.md", "\n# WK-742 审核队列\n\n## 等待时限\n\n人工复核的等待时限为十二分钟。\n"
                              "\n## WK-743 退出\n\n退出时删除凭证。\n")
        head = self.commit()
        self.legacy("queue-entry", "WK-742 queue", ["queue.md"], aliases=["WK-742"])
        self.legacy("elsewhere", "WK-742 remote queue", ["queue.md"], aliases=["WK-742"], repo="other-project")
        for output in ("--compact", "--brief", "--json"):
            hit, = self.retrieve("WK-742 人工复核等待多久？", output=output)["items"]
            self.assertEqual(hit["entry_id"], "queue-entry")
            self.assertEqual(hit["applicability_state"], "current")
            original, = hit["evidence_passages"]
            self.assertEqual((original["path"], original["line_start"], original["line_end"], original["commit"]),
                             ("queue.md", 6, 6, head))
            self.assertEqual(original["text"], "人工复核的等待时限为十二分钟。")
        for query in ("WK-742 退出时是否删除凭证？", "WK-742 退款发票", "WK-742"):
            hit, = self.retrieve(query)["items"]
            self.assertEqual(hit["applicability_state"], "locate_only")
            self.assertFalse(hit["summary"] or hit.get("evidence_passages"))
        self.assertEqual(self.retrieve("WK-742 人工复核等待多久？", branch="review")["items"], [])
        self.assertEqual(self.retrieve("WK-742 人工复核等待多久？", repo="unknown")["items"], [])
        self.legacy("duplicate", "WK-742 duplicated", ["queue.md"], aliases=["WK-742"])
        self.assertEqual(self.retrieve("WK-742 人工复核等待多久？")["items"], [])

    def test_legacy_cutoff_opens_the_old_git_blob_in_every_output(self):
        self.write("changes.md", "\n## Ticket register\n\n| Ticket | Queue state |\n| --- | --- |\n"
                                 "| WK-986 | Queue test passed, release pending |\n\n"
                                 "## Prior planning\n\nWK-986 queue release is only an unapproved proposal.\n")
        old = self.commit()
        self.write("changes.md", "\n| Ticket | Queue state |\n| --- | --- |\n| WK-986 | Queue release published |\n")
        self.write("future-release.md", "# Future-file sentinel\n")
        new = self.commit("2025-04-03T18:00:00+08:00")
        self.legacy("git-history", "WK-986 Future-title sentinel", ["changes.md", "future-release.md"],
                    evidence_refs=[{"type": "git_commit", "value": new, "label": "Future-citation sentinel"}],
                    key_files=["Future-key-file sentinel"])
        for output in ("--compact", "--brief", "--json", ""):
            result = self.retrieve("WK-986 queue status", "--as-of", "2025-04-02", output=output)
            content = str(result)
            self.assertIn(old, content)
            self.assertIn("Queue test passed, release pending", content)
            for term in ("sentinel", "future-release.md", "published", "unapproved", "project_routing", new):
                self.assertNotIn(term, content)
        known = self.retrieve("WK-986 queue", "--known-at", "2025-04-02", "--effective-at", "2025-04-04")
        self.assertIn("release pending", known["items"][0]["summary"])
        self.assertNotEqual(known["historical_scope"]["known_at"], known["historical_scope"]["effective_at"])
        missing, = self.retrieve("WK-986 queue", "--as-of", "2025-03-30")["items"]
        self.assertEqual(missing["summary_state"], "unknown")
        self.assertFalse(missing["summary"] or missing.get("source_paths"))

    def test_historical_compound_question_returns_current_status_and_the_confirmed_rule(self):
        heading = "## 物品续借与登记确认（2025-04-01）\n\n"
        rule = "负责人明确借用者在下一位预约确认前可续借，超时但无人确认也可办理。"
        document = (
            "# 办理记录\n\n{confirmed}\n\n"
            "## WK-482 相邻工单\n\n已确认物品续借必须先缴费。\n\n"
            "## 处理顺序\n\n"
            "1. **物品续借（WK-481）。** 已确认可续借，源码候选待验。\n"
            "2. **物品借出（WK-482）。** 允许现场领取，流程待确认。\n\n"
            "## 当前台账\n\n| 编号 | 当前状态 | 证据 |\n| --- | --- | --- |\n"
            "| WK-481 | {status} | 已核对接口。 |\n"
        )
        self.write("register.md", document.format(confirmed="", status="仅有方案，发布尚待"))
        self.commit("2025-04-01T10:00:00+08:00")
        self.write("register.md", document.format(confirmed=heading + rule, status="隔离验收完成，发布尚待"))
        accepted = self.commit("2025-04-02T12:00:00+08:00")
        self.write("register.md", document.format(confirmed=heading + rule, status="生产已发布"))
        published = self.commit("2025-04-03T12:00:00+08:00")
        self.legacy("renewal", "WK-481 物品续借", ["register.md"], aliases=["WK-481"])

        for date, status, commit in (("2025-04-02", "隔离验收完成，发布尚待", accepted),
                                     ("2025-04-03", "生产已发布", published)):
            hit, = self.retrieve("WK-481 物品续借的需求与实现状态", "--as-of", date)["items"]
            self.assertIn(status, hit["summary"])
            self.assertIn(rule.rstrip("。"), hit["summary"])
            self.assertNotIn("缴费", str(hit))
            self.assertNotIn("源码候选待验", str(hit))
            self.assertEqual([p["commit"] for p in hit["evidence_passages"]], [commit, commit])
        earlier, = self.retrieve("WK-481 物品续借的需求与实现状态", "--as-of", "2025-04-01")["items"]
        self.assertEqual(earlier["summary"], "仅有方案，发布尚待")
        self.assertIn("业务规则缺少", earlier["warning"])
        status_only, = self.retrieve("WK-481 物品续借状态", "--as-of", "2025-04-02")["items"]
        self.assertEqual(status_only["summary"], "隔离验收完成，发布尚待")
        self.assertEqual(len(status_only["evidence_passages"]), 1)

    def test_bound_summary_rechecks_on_read_and_update_and_preserves_conflict_sources(self):
        self.write("rule.md", "# Pause control\n\nPause storage: Process memory only.\n\n## Notes\nFirst edition\n")
        self.write("handbook.md", "# Concordance\n\nPause storage: Process memory only.\n")
        self.commit()
        payload = {
            "title": "Pause storage retention", "story": "Expired narrative sentinel",
            "kind": "implementation", "aliases": ["pause storage", "pause persistence"],
            "trigger_terms": ["pause storage", "pause persistence", "retention behavior"],
            "source_paths": ["rule.md", "handbook.md"],
            "summary_sources": [{"source_path": path, "anchor": "Pause storage", "claim": "persistence"}
                                for path in ("rule.md", "handbook.md")],
        }
        code, out, err = self.call("remember", "--repo", "example-booking", "--branch", "main",
                                   "--entry-b64", self.payload(payload), "--no-auto-compact")
        self.assertEqual(code, 0, err or out)
        original, = self.retrieve("pause storage")["items"]
        self.assertEqual(original["summary"], "Process memory only.")
        self.assertEqual(original["summary_state"], "verified")
        self.assertEqual(len(original["evidence_passages"]), 2)
        self.write("rule.md", "# Pause control\n\nPause storage: Process memory only.\n\n## Notes\nUnrelated edit\n")
        edited = self.commit("2025-04-05T13:00:00+08:00")
        unchanged, = self.retrieve("pause storage")["items"]
        self.assertEqual(unchanged["summary"], original["summary"])
        self.assertIn(edited, [item["commit"] for item in unchanged["evidence_passages"]])
        self.write("rule.md", "Pause storage: Durable queue.\n")
        changed = self.commit("2025-04-06T13:00:00+08:00")
        conflicted, = self.retrieve("pause storage", output="--compact")["items"]
        self.assertEqual(conflicted["summary_state"], "conflicted")
        self.assertFalse(conflicted.get("summary"))
        self.assertEqual({p["text"] for p in conflicted["evidence_passages"]},
                         {"Pause storage: Process memory only.", "Pause storage: Durable queue."})
        self.assertIn(changed, [p["commit"] for p in conflicted["evidence_passages"]])
        self.assertNotIn("Expired narrative sentinel", str(conflicted))
        self.write("handbook.md", "Pause storage: Durable queue.\n")
        self.commit("2025-04-07T13:00:00+08:00")
        current, = self.retrieve("pause storage")["items"]
        self.assertEqual(current["summary"], "Durable queue.")
        code, out, err = self.call("update", current["entry_id"], "--repo", "example-booking",
                                   "--branch", "main", "--field", "story=Revised narrative sentinel")
        self.assertEqual(code, 0, err or out)
        verified, = self.retrieve("pause storage")["items"]
        self.assertEqual(verified["summary"], "Durable queue.")
        self.assertNotIn("Revised narrative sentinel", str(verified))

    def test_observation_visibility_uses_knowledge_and_effective_time(self):
        self.write("observations.md", "# Observation fixture\n")
        self.commit()
        self.legacy("desk-project", "Desk project", ["observations.md"], kind="map",
                    aliases=["desk system"], domain={"entity_id": "desk", "entity_type": "project",
                                                      "project_id": "desk", "state": "confirmed"})
        self.legacy("desk-observation", "Desk schedule", ["observations.md"], kind="requirement",
                    aliases=["desk schedule"], domain={"entity_id": "desk-schedule", "entity_type": "requirement",
                                                       "project_id": "desk", "state": "confirmed", "observations": [
            {"date": "2025-04-02", "known_at": "2025-04-04", "field": "hours", "value": "Morning only",
             "basis": "effective", "state": "confirmed",
             "evidence_refs": [{"type": "conversation", "value": "Fixture confirmation"}]},
        ]})
        for known, effective, visible in (("2025-04-03", "2025-04-05", False),
                                          ("2025-04-05", "2025-04-01", False),
                                          ("2025-04-05", "2025-04-03", True)):
            with self.subTest(known=known, effective=effective):
                result = self.retrieve("desk schedule", "--known-at", known, "--effective-at", effective)
                self.assertEqual("Morning only" in str(result), visible)

    def test_timeline_and_retrieve_share_cutoff_for_late_backfill_and_withdrawal(self):
        source = "history.md"
        self.write(source, "# Policy archive\n")
        self.commit()
        self.legacy("orchard-project", "Orchard project", [source], kind="map", aliases=["orchard project"],
                    domain={"entity_id": "orchard", "entity_type": "project", "project_id": "orchard",
                            "state": "confirmed"})
        first = {"field": "hours", "date": "2025-04-02", "value": "Morning schedule", "basis": "effective",
                 "state": "confirmed", "evidence_refs": [{"type": "conversation", "value": "Morning authority"}]}
        late = {**first, "field": "later_field", "value": "Retroactive restriction", "known_at": "2025-04-06"}
        withdrawn = {**first, "known_at": "2025-04-05", "withdraws": event_id(first),
                     "evidence_refs": [{"type": "conversation", "value": "Later withdrawal"}]}
        self.legacy("orchard-policy", "Orchard policy current metadata", [source], kind="requirement",
                    aliases=["orchard policy"], domain={"entity_id": "orchard-policy", "entity_type": "requirement",
                                                       "project_id": "orchard", "state": "confirmed",
                                                       "observations": [first, late, withdrawn]})
        for known, expected in (("2025-04-04", "Morning schedule"), ("2025-04-06", "Retroactive restriction")):
            flags = ["--known-at", known, "--effective-at", "2025-04-03"]
            code, stdout, stderr = self.call("timeline", "orchard-policy", "--project-id", "orchard", *flags)
            self.assertEqual(code, 0, stderr)
            timeline = json.loads(stdout)
            self.assertEqual(timeline["total"], 1)
            self.assertEqual(timeline["fields"][0]["observations"][0]["value"], expected)
            self.assertNotIn("record_rev", timeline)
            self.assertNotIn("current metadata", stdout)
            result = self.retrieve("orchard policy", *flags)
            self.assertEqual(result["historical_scope"], timeline["historical_scope"])
            self.assertIn(expected, str(result))

    def test_approval_evidence_matches_preview_stage_instead_of_service_release(self):
        self.write("features.md", "# WK-765 Routing tool\n\n## Phone routing features\n\n"
                                  "WK-765 mobile routing completed. A new refresh indicator was deployed.\n\n"
                                  "## Routing preview sign-off\n\n"
                                  "The reviewer approved the routing mockup with local sample records. "
                                  "Production testing remains pending.\n\n"
                                  "## Service Release\n\n"
                                  "The production routing service was deployed after the load test.\n")
        self.commit()
        self.legacy("routing-approval", "WK-765 routing tool", ["features.md"], aliases=["WK-765"])
        hit, = self.retrieve("WK-765 routing prototype approval")["items"]
        self.assertEqual(len(hit["evidence_passages"]), 1)
        self.assertIn("reviewer approved the routing mockup", hit["summary"])
        self.assertNotIn("refresh indicator", str(hit))
        self.assertNotIn("was deployed after", str(hit))

    def test_legacy_code_proof_reopens_a_git_file_below_its_registered_workspace(self):
        source = "scheduler.py"
        header = "def schedule_transfer():\n    # Archive windows use working memory and a restart clears them.\n"
        self.write(source, header + "    archive_window = {}\n\ndef unrelated():\n    return 1\n")
        self.commit()
        self.legacy("archive-windows", "Archive windows on restart", [str(self.repo / source)],
                    aliases=["archive windows", "restart"], workspace_dir=str(self.repo.parent))
        self.write(source, header + "    archive_window = {}\n\ndef unrelated():\n    return 2\n")
        changed = self.commit("2025-04-02T13:00:00+08:00")
        hit, = self.retrieve("archive windows restart")["items"]
        self.assertEqual(hit["summary_state"], "verified")
        self.assertIn("a restart clears them", hit["summary"])
        self.assertEqual(hit["evidence_passages"][0]["commit"], changed)
        self.assertNotIn("sentinel", str(hit))

        self.write(source, "def schedule_transfer():\n    # Archive windows survive restart in the storage journal.\n"
                           "    archive_window = restore()\n")
        self.commit("2025-04-03T13:00:00+08:00")
        rebound, = self.retrieve("archive windows restart")["items"]
        self.assertIn("survive restart in the storage journal", rebound["summary"])
        self.assertNotIn("restart clears", str(rebound))

    def test_local_semantic_ranks_only_supported_passages_and_does_not_supply_wrong_topic(self):
        self.write("shipping.md", "# WK-637 Shipping\n\n## Manifest reconciliation\n\n"
                                  "Shipping manifest reconciliation accepts newly issued manual labels.\n\n"
                                  "## Manifest eligibility\n\nThe shipping manifest only accepts signed labels.\n")
        self.commit()
        self.legacy("shipping-manifest", "WK-637 shipping manifest", ["shipping.md"], aliases=["WK-637"])
        model = self.repo.parent / "model-fixture"
        model.mkdir()
        (model / "config.json").write_text("{}", encoding="utf-8")
        configured = kb_lib.load_config()
        configured.setdefault("search", {}).setdefault("precision", {})["local_semantic"] = {"model": str(model)}

        def score(_self, query, passages):
            self.assertTrue(all("WK-637" in passage for passage in passages))
            return [0.95 if "signed labels" in passage else 0.2 for passage in passages]

        with patch("kb_rag_context.load_config", return_value=configured), patch.object(LocalSemantic, "scores", score):
            hit, = self.retrieve("WK-637 shipping manifest labels")["items"]
            self.assertIn("signed labels", hit["summary"])
            self.assertEqual(hit["evidence_passages"][0]["semantic_similarity"], 0.95)
            unrelated, = self.retrieve("WK-637 shipping manifest hardware warranty")["items"]
            self.assertEqual(unrelated["applicability_state"], "locate_only")
            self.assertFalse(unrelated["summary"] or unrelated.get("evidence_passages"))

    def test_semantics_can_find_a_fact_without_shared_words_and_require_observed_units(self):
        self.write("facilities.md", "# WK-261 办理档案\n\n## 离馆约定\n\n"
                                    "访客交还出入凭证，服务岗核实后允许离开。\n\n"
                                    "## 收费标准\n\n场馆收取二十元服务费，测试样例共两人。\n\n"
                                    "## 设施运作\n\n侧门仅在上午开放。\n")
        self.commit()
        self.legacy("facility", "WK-261 场馆运营", ["facilities.md"], aliases=["WK-261"])
        question = "WK-261 出门须先办哪些交接手续？"
        unconfigured, = self.retrieve(question)["items"]
        self.assertEqual(unconfigured["applicability_state"], "locate_only")
        model = self.repo.parent / "model-fixture"
        model.mkdir()
        (model / "config.json").write_text("{}", encoding="utf-8")
        configured = kb_lib.load_config()
        configured.setdefault("search", {}).setdefault("precision", {})["local_semantic"] = {"model": str(model)}

        def score(_self, query, passages):
            return [0.8 if "交还出入凭证" in passage else 0.45 for passage in passages]

        with patch("kb_rag_context.load_config", return_value=configured), patch.object(LocalSemantic, "scores", score):
            recalled, = self.retrieve(question)["items"]
            self.assertIn("交还出入凭证", recalled["summary"])
            self.assertEqual(recalled["evidence_passages"][0]["semantic_similarity"], 0.8)
            for query in ("有多少真实访客购买场馆服务？", "场馆服务的实际占比是多少？", "场馆服务费的支付方式是什么？"):
                with self.subTest(query=query):
                    located, = self.retrieve(f"WK-261 {query}")["items"]
                    self.assertEqual(located["applicability_state"], "locate_only")
                    self.assertFalse(located["summary"] or located.get("evidence_passages"))

    def test_semantic_billing_paraphrase_needs_a_clear_lead_and_a_quantified_rule(self):
        self.write("workshop.md", "# WK-378 维修点代管\n\n## 留置约定\n\n逾期每自然周 12 元。\n\n"
                                  "## 库区交接\n\n物件由值班主管签收。\n\n"
                                  "## 安全检查\n\n紧急出口每日检查三次。\n")
        self.commit()
        self.legacy("workshop-rules", "WK-378 维修点代管", ["workshop.md"], aliases=["WK-378"])
        question = "WK-378 借物晚取会额外付费吗？"
        unconfigured, = self.retrieve(question)["items"]
        self.assertEqual(unconfigured["applicability_state"], "locate_only")
        model = self.repo.parent / "model-fixture"
        model.mkdir()
        (model / "config.json").write_text("{}", encoding="utf-8")
        configured = kb_lib.load_config()
        configured.setdefault("search", {}).setdefault("precision", {})["local_semantic"] = {"model": str(model)}

        def scores_for(other, best="12 元"):
            def score(_self, _query, passages):
                return [0.653 if best in passage else other for passage in passages]
            return score

        with patch("kb_rag_context.load_config", return_value=configured):
            with patch.object(LocalSemantic, "scores", scores_for(0.549)):
                hit, = self.retrieve(question)["items"]
                self.assertEqual(hit["evidence_passages"][0]["text"], "逾期每自然周 12 元。")
                unrelated, = self.retrieve("WK-378 我应该怎样办理维修资格？")["items"]
                self.assertEqual(unrelated["applicability_state"], "locate_only")
            with patch.object(LocalSemantic, "scores", scores_for(0.61)):
                ambiguous, = self.retrieve(question)["items"]
                self.assertEqual(ambiguous["applicability_state"], "locate_only")
            with patch.object(LocalSemantic, "scores", scores_for(0.549, best="值班主管")):
                unsupported, = self.retrieve(question)["items"]
                self.assertEqual(unsupported["applicability_state"], "locate_only")
            # A monetary action and amount can specify a charge without a tariff unit.
            rule = "超出保管期限将扣除三元押金。"
            original = (self.repo / "workshop.md").read_text(encoding="utf-8")
            self.write("workshop.md", original.replace("逾期每自然周 12 元。", rule))
            self.commit()
            with patch.object(LocalSemantic, "scores", scores_for(0.549, best="三元押金")):
                priced, = self.retrieve(question)["items"]
                self.assertEqual(priced["evidence_passages"][0]["text"], rule)

    def test_credential_text_is_neither_cited_nor_sent_to_semantic_worker(self):
        sentinel = "FictionalAuthValue842"
        credential_heading = "password" + "=" + sentinel
        self.write("settings.md", "# WK-819 Export settings\n\n## Export schedule\n\n"
                                  "File export starts at noon.\n\n"
                                  f"## {credential_heading}\n\nExport authentication is confirmed here.\n")
        self.commit()
        self.legacy("export-settings", "WK-819 export settings", ["settings.md"], aliases=["WK-819"])
        model = self.repo.parent / "model-fixture"
        model.mkdir()
        (model / "config.json").write_text("{}", encoding="utf-8")
        configured = kb_lib.load_config()
        configured.setdefault("search", {}).setdefault("precision", {})["local_semantic"] = {"model": str(model)}

        def score(_self, query, passages):
            self.assertNotIn(sentinel, query)
            self.assertNotIn(sentinel, " ".join(passages))
            return [0.9 for _ in passages]

        with patch("kb_rag_context.load_config", return_value=configured), patch.object(LocalSemantic, "scores", score):
            located, = self.retrieve("WK-819 export authentication")["items"]
            self.assertEqual(located["applicability_state"], "locate_only")
            self.assertNotIn(sentinel, str(located))


if __name__ == "__main__":
    unittest.main(verbosity=2)
