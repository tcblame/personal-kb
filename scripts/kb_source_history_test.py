"""Normal CLI regression coverage using temporary KB data and a throwaway Git repo."""
from __future__ import annotations

import base64
import io
import json
import os
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
import subprocess
import sys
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
        candidates = self.retrieve("WK-742 人工复核等待多久？")["items"]
        self.assertEqual({i["entry_id"] for i in candidates}, {"queue-entry", "duplicate"})
        for hit in candidates:
            self.assertEqual(hit["applicability_state"], "locate_only")
            self.assertFalse(hit.get("summary") or hit.get("evidence_passages"))

    def test_shared_number_ranks_distinct_sources_but_never_answers(self):
        self.write("loan.md", "# WK-921 物品续借\n\n只有到期前可以续借。\n")
        self.write("queue.md", "# WK-921 预约排队\n\n排队只能等待一天。\n")
        self.write("book.md", "# WK-922 图书登记\n\n仅登记一次。\n")
        head = self.commit()
        self.legacy("loan", "WK-921 物品续借", ["loan.md"], aliases=["WK-921"], kind="requirement")
        self.legacy("queue", "WK-921 预约排队", ["queue.md"], aliases=["WK-921"])
        self.legacy("book", "WK-922 图书登记", ["book.md"], aliases=["WK-922"])
        self.legacy("elsewhere", "WK-921 预约排队", ["queue.md"], aliases=["WK-921"], branch="outside")
        for output in ("--brief", "--compact", "--json"):
            hits = self.retrieve("WK-921 预约排队", output=output)["items"]
            self.assertEqual([i["entry_id"] for i in hits], ["queue", "loan"])
            for hit in hits:
                self.assertEqual(hit["ambiguous_identifier"], "WK-921")
                self.assertEqual(hit["applicability_state"], "locate_only")
                self.assertEqual(hit["summary_state"], "unknown")
                self.assertTrue(hit["source_paths"][0].endswith(hit["entry_id"] + ".md"))
                self.assertFalse(hit.get("summary") or hit.get("evidence_passages"))
                for stale in ("只能等待一天", "到期前", "Private future body sentinel"):
                    self.assertNotIn(stale, str(hit))
        self.assertEqual(self.retrieve("WK-921 预约排队", "--limit", "1")["items"][0]["entry_id"], "queue")
        self.assertEqual(self.retrieve("WK-921 物品续借", "--limit", "1")["items"][0]["entry_id"], "loan")
        mixed = self.retrieve("WK-921 WK-922 预约排队 图书登记", "--limit", "2")["items"]
        self.assertEqual({i["entry_id"] for i in mixed}, {"queue", "book"})
        filtered, = self.retrieve("WK-921 物品续借", "--kind", "requirement")["items"]
        self.assertEqual(filtered["entry_id"], "loan")
        self.assertEqual(filtered["applicability_state"], "locate_only")
        for question in ("WK-921 最初谁说的", "WK-921 现行规则", "WK-921-8 预约排队"):
            self.assertEqual(self.retrieve(question)["items"], [])
        self.assertEqual(self.retrieve("WK-921", "--as-of", "2025-04-02")["items"], [])
        self.assertEqual(self.retrieve("WK-921", branch="unrelated")["items"], [])
        self.write("queue.md", "uncommitted edit")
        item, = self.retrieve("WK-921 预约排队")["items"]
        self.assertEqual((item["entry_id"], item["applicability_state"]), ("loan", "locate_only"))
        self.git("mv", "loan.md", "moved.md")
        self.git("commit", "-m", "Move only the registered source")
        old, = self.retrieve("WK-921 物品续借")["items"]
        self.assertEqual(old["source_at_commit"], {"path": "loan.md", "commit": head})
        self.assertFalse(old.get("source_paths"))

    def test_ticket_evidence_stays_under_its_own_heading_across_prefixes(self):
        self.write("register.md", "# OPS-17\n\nReceived.\n\n# PAY-28\n\nCallback timeout is 90 seconds.\n")
        self.commit()
        self.legacy("ops", "OPS-17 case", ["register.md"], aliases=["OPS-17"])
        self.legacy("pay", "PAY-28 case", ["register.md"], aliases=["PAY-28"])
        hits = {i["entry_id"]: i for i in self.retrieve("OPS-17 PAY-28 callback timeout")["items"]}
        self.assertEqual(set(hits), {"ops", "pay"})
        self.assertEqual(hits["ops"]["applicability_state"], "locate_only")
        self.assertFalse(hits["ops"].get("evidence_passages"))
        self.assertIn("90 seconds", hits["pay"]["summary"])
        self.assertFalse(self.retrieve("OPS-17 PAY-28 callback timeout", branch="release")["items"])

    def test_legacy_incident_with_unique_number_keeps_its_locator(self):
        self.write("payment.md", "# INC-42\n\nPayment callback timeout is 12 seconds.\n")
        self.commit()
        self.legacy("payment", "INC-42 Payment callback timeout", ["payment.md"],
                    kind="issue", aliases=["payment callback"])
        item, = self.retrieve("INC-42")["items"]
        self.assertEqual((item["entry_id"], item["applicability_state"]), ("payment", "locate_only"))
        self.assertIn("12 seconds", self.retrieve("INC-42 payment callback timeout")["items"][0]["summary"])

    def test_device_with_both_incidents_and_requirements_is_not_a_shared_ticket(self):
        self.write("overflow.md", "# X77 缓存溢出\n\n检查缓存水位。\n")
        self.write("power.md", "# X77 电源恢复\n\n在断电后重新启动。\n")
        self.write("tunnel.md", "# 远程接入\n\n检查反向隧道。\n")
        self.commit()
        self.legacy("overflow", "X77 缓存溢出", ["overflow.md"], kind="issue")
        self.legacy("power", "X77 电源恢复", ["power.md"], kind="requirement")
        self.legacy("tunnel", "远程接入", ["tunnel.md"], trigger_terms=["X77", "反向隧道"])
        self.assertEqual(self.retrieve("X77 午餐订单")["items"], [])

    def test_shared_device_number_does_not_bind_all_queries_to_one_incident(self):
        self.write("cache.md", "# X77\n\n事件缓存溢出后需要核对缓存水位。\n")
        self.write("relay.md", "# 网络\n\n反向隧道中断时检查自动回连。\n")
        self.commit()
        self.legacy("overflow", "X77 事件缓存溢出", ["cache.md"], aliases=["事件缓存溢出"],
                    kind="issue", trigger_terms=["X77", "事件缓存溢出"])
        self.legacy("relay", "反向隧道中断", ["relay.md"], aliases=["反向隧道中断"],
                    kind="issue", trigger_terms=["X77", "反向隧道"])
        for question, wanted in [("X77 反向隧道中断", "relay"), ("X77 事件缓存溢出", "overflow")]:
            hit, = self.retrieve(question)["items"]
            self.assertEqual(hit["entry_id"], wanted)
            self.assertEqual(hit["summary_state"], "verified")
        self.assertFalse(self.retrieve("X77 午餐订单")["items"])
        self.assertFalse(self.retrieve("X77 事件缓存溢出", "--kind", "requirement")["items"])

    def test_child_identifier_needs_its_own_non_archived_passage(self):
        self.write("issues.md", "# TK20-02\n\n班级进度支持分组。\n\n# TK20-03\n\n班级进度支持下载。\n")
        self.commit()
        self.legacy("parent", "TK20 教学", ["issues.md"], aliases=["TK20"])
        for question in ("TK20-02 班级进度", "TK20-02"):
            hit, = self.retrieve(question)["items"]
            self.assertEqual(hit["entry_id"], "parent")
            self.assertIn("分组", hit["summary"])
            self.assertNotIn("下载", hit["summary"])
        self.assertFalse(self.retrieve("TK20-09 班级进度")["items"])

    def test_exact_child_in_parent_table_only_points_to_its_own_source(self):
        self.write("table.md", "# TK20 学校\n\n| TK20-02 | 单独登记 |\n| TK20-03 TK20-04 | 交叉引用 |\n"
                               "\n## 历史记录\n\n| TK20-05 | 曾经登记 |\n")
        self.write("other.md", "# TK20 学校\n\n| TK20-06 | 另一条记录 |\n")
        head = self.commit()
        self.legacy("parent", "TK20 教学", ["other.md", "table.md"], aliases=["TK20"])
        for output in ("--compact", "--brief", "--json"):
            hit, = self.retrieve("TK20-02 退款流程", output=output)["items"]
            self.assertEqual(hit["applicability_state"], "locate_only")
            self.assertEqual(hit["child_identifier"], "TK20-02")
            self.assertEqual(hit["source_at_commit"], {"path": "table.md", "commit": head})
            self.assertFalse(hit.get("summary") or hit.get("evidence_passages") or hit.get("source_paths"))
        for question in ("TK20-03", "TK20-05", "TK20-02 现行规则", "TK20-99"):
            self.assertFalse(self.retrieve(question)["items"])
        self.assertFalse(self.retrieve("TK20-02", "--as-of", "2025-04-02")["items"])
        self.write("table.md", "# TK20\n\n| TK20-02 | 未提交 |\n")
        self.assertFalse(self.retrieve("TK20-02 退款流程")["items"])

    def test_title_only_shared_tickets_survive_a_citation_in_another_record(self):
        self.write("a.md", "# TK21\n\n模型审核。\n")
        self.write("b.md", "# TK21\n\n设计审核。\n")
        self.commit()
        self.legacy("a", "TK21 模型", ["a.md"], kind="requirement")
        self.legacy("b", "TK21 设计", ["b.md"], kind="requirement")
        self.legacy("c", "关联项", ["b.md"], trigger_terms=["TK21 设计"])
        self.assertEqual({i["entry_id"] for i in self.retrieve("TK21")["items"]}, {"a", "b"})

    def test_access_check_uses_original_task_even_after_an_empty_focused_lookup(self):
        task = "通过反向 SSH 调试昨天的录音，收不到声音"
        for output in ("--compact", "--brief", "--json"):
            result = self.retrieve(task, "--focus", "录音设备", output=output)
            self.assertFalse(result["items"])
            self.assertIn("--action", result["access_check"])
        self.assertNotIn("access_check", self.retrieve(task, "--action", "反向 SSH"))
        self.assertNotIn("access_check", self.retrieve("讲解反向 SSH 的用途"))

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

    def test_split_ticket_evidence_answers_current_and_historical_queries(self):
        status = "隔离验收完成，生产发布待办"
        rule = "负责人明确借用者在下一位预约确认前可续借，超时但无人确认也可办理。"
        compound = "WK-481 物品续借的需求与实现状态"
        self.write("register.md", "# 办理台账\n\n| 编号 | 当前状态 |\n| --- | --- |\n"
                                  f"| WK-481 | {status} |\n| WK-482 | 退款已发布 |\n")
        self.write("neighbour.md", "# WK-482 物品续借确认\n\n负责人明确物品续借必须先缴费。\n")
        self.write("unowned.md", "# 物品续借确认\n\n负责人明确物品续借仅限工作日。\n")
        self.write("ambiguous.md", "# 办理条件\n\n- **物品续借（WK-481）。**\n"
                                    "- **物品续借（WK-482）。**\n\n"
                                    "## 物品续借确认\n\n负责人明确物品续借须交押金。\n")
        self.write("archived.md", "# WK-481 物品续借\n\n## 历史记录\n\n负责人明确物品续借仅支持线下。\n")
        self.write("draft.md", "# WK-481 物品续借\n\n负责人明确物品续借须提供证件，尚待确认。\n")
        initial = self.commit("2025-04-01T12:00:00+08:00")
        self.write("approval.md", f"# WK-481 物品续借确认\n\n{rule}\n")
        accepted = self.commit("2025-04-02T12:00:00+08:00")
        self.legacy("renewal", "WK-481 物品续借",
                    ["register.md", "approval.md", "neighbour.md", "unowned.md", "ambiguous.md", "archived.md", "draft.md"],
                    aliases=["WK-481"])
        for output in ("--compact", "--brief", "--json", ""):
            for flags in ((), ("--as-of", "2025-04-02")):
                with self.subTest(output=output, flags=flags):
                    result = self.retrieve(compound, *flags, output=output)
                    content = str(result)
                    for expected in (status, rule.rstrip("。"), "register.md", "approval.md", accepted):
                        self.assertIn(expected, content)
                    for rejected in ("退款", "缴费", "工作日", "押金", "线下", "证件"):
                        self.assertNotIn(rejected, content)
                    if output:
                        hit, = result["items"]
                        self.assertEqual(hit["summary_state"], "verified")
                        self.assertEqual([p["path"] for p in hit["evidence_passages"]], ["register.md", "approval.md"])
                    status_result = str(self.retrieve("WK-481 物品续借状态", *flags, output=output))
                    self.assertIn(status, status_result)
                    self.assertNotIn("approval.md", status_result)
        concise, = self.retrieve("WK-481 status")["items"]
        self.assertEqual(concise["summary"], status)
        too_early, = self.retrieve(compound, "--as-of", "2025-04-01")["items"]
        self.assertEqual(too_early["summary"], status)
        self.assertIn("业务规则缺少", too_early["warning"])
        self.assertEqual([p["commit"] for p in too_early["evidence_passages"]], [initial])
        self.assertEqual(self.retrieve(compound, branch="preview")["items"], [])

    def test_split_ticket_rules_surface_conflicting_confirmations(self):
        self.write("register.md", "| 编号 | 当前状态 |\n| --- | --- |\n| WK-481 | 隔离验收完成 |\n")
        self.write("first.md", "# WK-481 物品续借确认\n\n负责人明确物品续借可在线上办理。\n")
        self.write("second.md", "# WK-481 现场办理确认\n\n负责人明确物品续借仅可在现场办理。\n")
        self.commit()
        self.legacy("renewal", "WK-481 物品续借", ["register.md", "first.md", "second.md"], aliases=["WK-481"])
        for flags in ((), ("--as-of", "2025-04-01")):
            with self.subTest(flags=flags):
                hit, = self.retrieve("WK-481 物品续借的需求与实现状态", *flags)["items"]
                self.assertEqual(hit["summary_state"], "conflicted")
                self.assertNotIn("办理", hit["summary"])
                self.assertEqual({p["path"] for p in hit["evidence_passages"]}, {"register.md", "first.md", "second.md"})

    def test_ticket_state_uses_actual_column_and_does_not_adopt_plans(self):
        self.write("register.md", "# 续借台账\n\n"
                                  "| 编号 | 目标状态 | 当前状态 |\n| --- | --- | --- |\n"
                                  "| S-811 | 生产已发布 | 隔离验收完成，尚未发布 |\n\n"
                                  "| 编号 | 计划状态 |\n| --- | --- |\n"
                                  "| S-812 | 续借页面已发布 |\n")
        self.commit()
        for identifier in ("S-811", "S-812"):
            self.legacy(identifier, f"{identifier} 续借页面", ["register.md"], aliases=[identifier])
        for flags in ((), ("--as-of", "2025-04-01")):
            with self.subTest(flags=flags, source="actual"):
                actual, = self.retrieve("S-811 续借页面发布状态", *flags)["items"]
                self.assertEqual(actual.get("summary"), "隔离验收完成，尚未发布")
                self.assertEqual(actual.get("summary_state"), "verified")
            with self.subTest(flags=flags, source="planned"):
                only_plan, = self.retrieve("S-812 续借页面发布状态", *flags)["items"]
                self.assertFalse(only_plan.get("summary") or only_plan.get("evidence_passages"))
                self.assertEqual(only_plan["applicability_state"], "locate_only")

    def test_ticket_rule_requires_same_approval_and_own_section(self):
        self.write("register.md", "| 编号 | 当前状态 |\n| --- | --- |\n| S-811 | 隔离验收完成 |\n")
        examples = {
            "提案转述": ("# S-811 物品续借", "用户确认先把方案记入台账，开发人员建议借用人可以在他人接单后续借。"),
            "其他编号": ("# S-811 关联材料\n\n## P-332 设备外借审批条件", "用户明确同意设备外借必须先缴费。"),
            "待确认章节": ("# S-811 业务讨论\n\n## 待确认的提案", "负责人明确物品续借仅支持线下。"),
            "直接批准": ("# S-811 物品续借", "用户明确同意借用人可以在他人接单后续借。"),
            "子段补充": ("# S-811 物品续借确认\n\n## 适用边界",
                       "用户在本会话明确“按此实施”，确认借用本人在下一位接单前可续借（包含到点但未接单）。"),
        }
        for index, (label, (heading, rule)) in enumerate(examples.items(), start=1):
            self.write("approval.md", f"{heading}\n\n{rule}\n")
            self.commit(f"2025-04-0{index}T12:00:00+08:00")
        self.legacy("renewal", "S-811 物品续借", ["register.md", "approval.md"], aliases=["S-811"])
        for index, (label, (_, rule)) in enumerate(examples.items(), start=1):
            with self.subTest(label=label):
                hit, = self.retrieve("S-811 物品续借的需求与实现状态", "--as-of", f"2025-04-0{index}")["items"]
                if index < 4:
                    self.assertEqual(hit.get("summary"), "隔离验收完成")
                    self.assertEqual([p["path"] for p in hit["evidence_passages"]], ["register.md"])
                    self.assertIn("业务规则缺少", hit["warning"])
                else:
                    self.assertIn(rule.rstrip("。"), hit["summary"])
                    self.assertEqual([p["path"] for p in hit["evidence_passages"]], ["register.md", "approval.md"])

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
                                  "The production routing service was deployed after the load test.\n\n"
                                  "## Current register\n\n| Ticket | Current status |\n| --- | --- |\n"
                                  "| WK-765 | Published after the production load test |\n")
        self.commit()
        self.legacy("routing-approval", "WK-765 routing tool", ["features.md"], aliases=["WK-765"])
        hit, = self.retrieve("WK-765 routing prototype approval")["items"]
        self.assertEqual(len(hit["evidence_passages"]), 1)
        self.assertIn("reviewer approved the routing mockup", hit["summary"])
        self.assertNotIn("refresh indicator", str(hit))
        self.assertNotIn("was deployed after", str(hit))
        before_release, = self.retrieve("WK-765 routing prototype approval before service release")["items"]
        self.assertEqual(before_release["evidence_passages"], hit["evidence_passages"])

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

    def test_local_semantic_worker_is_reused_until_close_and_fails_closed(self):
        worker = self.repo / "dummy.py"
        worker.write_text("import sys, json, os, time\n"
                          "assert os.environ['HF_HUB_OFFLINE']=='1'\n"
                          "for line in sys.stdin:\n"
                          "    x=json.loads(line)\n"
                          "    if x['query']=='hang': time.sleep(10)\n"
                          "    print(json.dumps([x['query']==p and 0.8 or 0.1 for p in x['passages']])"
                          " if x['query']!='invalid' else '[true]',flush=True)\n")
        with patch("kb_local_semantic.__file__", str(worker)):
            for case in ("invalid", "hang"):
                model = LocalSemantic(Path(sys.executable), self.repo, 4, 1, "")
                self.addCleanup(model.close)
                self.assertFalse(model.scores("a", ["a"] * 5))
                self.assertIsNone(model._process)
                self.assertEqual(model.scores("a", ["a", "b"]), [0.8, 0.1])
                proc = model._process
                self.assertEqual(model.scores("b", ["a", "b"]), [0.1, 0.8])
                self.assertIs(model._process, proc)
                self.assertEqual(model.scores(case, ["a"]), [])
                self.assertIsNotNone(proc.poll())
                self.assertFalse(model.scores("a", ["a"]))
                self.assertIsNone(model._process)
                model.close()

    def test_one_supported_passage_skips_the_local_model(self):
        self.write("items.md", "# WK-300 物品\n\n物品保管三日。\n")
        self.commit()
        row = self.legacy("goods", "WK-300 物品", ["items.md"], aliases=["WK-300"])
        import kb_source_passages
        model = LocalSemantic(Path(sys.executable), self.repo, 4, 1, "")
        with patch.object(LocalSemantic, "scores", side_effect=AssertionError("unneeded model")):
            answer, = kb_source_passages.find_passages(row, "WK-300 物品保管", {}, code="wk-300", semantic=model)
            self.assertIn("保管三日", answer["text"])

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
