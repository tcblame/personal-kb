"""Validate a user's wording against its verified owner before learning the alias."""
from __future__ import annotations

import argparse
import base64
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from kb_evidence import _retained_file_path, canonical_entry_revision, verify_entry_evidence
from kb_lib import read_jsonl, resolve_context, storage_layout
from kb_record_validation import metadata_errors
from kb_sensitive_scan import sensitive_findings


class RecallLearningError(ValueError):
    def __init__(self, reason: str, message: str):
        super().__init__(message)
        self.reason = reason


def invoke(root: Path, args: list[str]) -> dict:
    env = {**os.environ, "PERSONAL_KB_ROOT": str(root)}
    result = subprocess.run([sys.executable, str(Path(__file__).with_name("kb.py")), *args],
                            env=env, capture_output=True, text=True)
    if result.returncode:
        raise ValueError(result.stderr.strip() or "KB operation failed")
    payload = json.loads(result.stdout) if result.stdout.strip() else {}
    if not isinstance(payload, dict):
        raise ValueError("KB operation did not return an object receipt")
    return payload


def evaluate(root: Path, entry_id: str, checks: dict, scope: list[str], *, require_current: bool, intent: str) -> list[dict]:
    rows = []
    for kind, queries in checks.items():
        for query in queries:
            focus = [f"--{intent}={query}"] if intent else []
            result = invoke(root, ["retrieve", *scope, *focus, "--limit", "5", "--json", "--", query])
            if result.get("error") or result.get("status", "ok") != "ok":
                raise ValueError("Recall probe did not return a completed result")
            if require_current and (result.get("repo"), result.get("branch")) != (scope[1], scope[3]):
                raise ValueError("Recall probe returned a different retrieval scope")
            items = result["items"]
            ids = [item["entry_id"] for item in items]
            passed = ids[:1] == [entry_id] if kind == "positive" else entry_id not in ids
            if passed and require_current and kind == "positive":
                owner = items[0]
                passed = (owner.get("repo") == scope[1] and owner.get("branch") == scope[3]
                          and owner.get("freshness_state") == "fresh"
                          and owner.get("applicability_state") == "current"
                          and not owner.get("superseded_in_scope_by"))
            rows.append({"type": kind, "query": query, "ids": ids, "passed": passed})
    return rows


def link_bytes(source, dest):
    try:
        os.link(source, dest)
    except OSError:
        shutil.copy2(source, dest)


def snapshot(layout, dest: Path):
    # Mutable JSONL, indexes and manifests get private copies. Only retained,
    # immutable evidence bytes may share an inode with the evaluation snapshot.
    mutable = {layout.records, layout.runtime, layout.cache, layout.manifests}
    roots = sorted(mutable | {layout.retained_files}, key=lambda path: len(path.parts))

    def copy_file(source, target):
        path = Path(source)
        if path.is_relative_to(layout.retained_files) and not any(path.is_relative_to(root) for root in mutable):
            link_bytes(source, target)
        else:
            shutil.copy2(source, target)

    def ignore_links(directory, names):
        return [name for name in names if (Path(directory) / name).is_symlink()]

    copied = []
    for path in roots:
        if path.is_dir() and not any(path.is_relative_to(parent) for parent in copied):
            shutil.copytree(path, dest / path.relative_to(layout.root), copy_function=copy_file, ignore=ignore_links)
            copied.append(path)

    manifest = dest / layout.manifests.relative_to(layout.root) / "retained-files.jsonl"
    rows = read_jsonl(manifest)
    rebased = False
    for row in rows:
        source = _retained_file_path(row)
        if source is None:
            continue
        target = dest / source.relative_to(layout.root)
        if target.is_file():
            row["stored_path"] = str(target)
            rebased = True
    if rebased:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=manifest.parent, delete=False) as handle:
            replacement = Path(handle.name)
            try:
                for row in rows:
                    handle.write(json.dumps(row, ensure_ascii=False) + "\n")
                handle.close()
                replacement.replace(manifest)
            finally:
                replacement.unlink(missing_ok=True)


def _scoped_owner(ctx, entry_id: str) -> dict:
    matches = [r for r in read_jsonl(ctx.kb_path) if r.get("id") == entry_id and not r.get("_deleted")]
    if len(matches) != 1 or (matches[0].get("repo"), matches[0].get("branch")) != (ctx.repo_name, ctx.branch):
        raise RecallLearningError("owner_scope_mismatch", "The named owner must exist exactly once in this project and branch")
    return matches[0]


def _has_recall_change(entry: dict, change: dict) -> bool:
    return all(entry.get(key) == value for key, value in change.items())


def learn_alias(entry_id: str, *, aliases: list[str], triggers: list[str], positive: list[str], negative: list[str],
                repo: str, branch: str, apply: bool, expected_rev: str = "", intent: str = "") -> dict:
    """Test a proposed change on private copies, then publish with the tested revision."""
    layout = storage_layout()
    ctx = resolve_context(cwd=Path.cwd(), repo_name_override=repo or None,
                          branch_override=branch or None, operation="search")
    entry = _scoped_owner(ctx, entry_id)
    if (entry.get("_archived") or entry.get("superseded_by") or
            entry.get("status", "current") not in {"current", "active", "implemented", "decision_confirmed", "partial_current"} or
            verify_entry_evidence(entry)["state"] != "fresh"):
        raise RecallLearningError("owner_evidence_unverified", "Verify the current owner and refresh its evidence before learning from it")
    revision = entry.get("record_rev") or canonical_entry_revision(entry)
    inputs = {"positive": positive, "negative": negative}
    checks = {key: list(dict.fromkeys([*entry.get("recall_checks", {}).get(key, []), *(s.strip() for s in values)]))
              for key, values in inputs.items()}
    change = {
        "aliases": list(dict.fromkeys([*entry.get("aliases", []), *(s.strip() for s in aliases)])),
        "trigger_terms": list(dict.fromkeys([*entry.get("trigger_terms", []), *(s.strip() for s in triggers)])),
        "recall_checks": checks,
    }
    if (len(aliases) > 8 or len(triggers) > 15 or
            any(not s or len(s) > 80 for s in change["aliases"] + change["trigger_terms"]) or
            any(not s or len(s) > 240 for group in checks.values() for s in group) or
            any(len(group) > 12 for group in inputs.values()) or set(checks["positive"]) & set(checks["negative"])):
        raise RecallLearningError("invalid_probes", "Use distinct, bounded probes and short owner-specific aliases")
    problems = metadata_errors({**entry, **change})
    if problems:
        raise RecallLearningError("invalid_record_metadata", "; ".join(problems))
    if sensitive_findings(change):
        raise RecallLearningError("sensitive_content", "Remove credential-shaped material from the proposed recall checks")
    base = {"entry_id": entry_id, "record_rev": revision}
    if expected_rev:
        # An identical correction can safely be retried after the update changed
        # the revision, including when its closeout receipt could not be written.
        if _has_recall_change(entry, change):
            return {**base, "status": "already_present"}
        if expected_rev != revision or revision != canonical_entry_revision(entry):
            raise RecallLearningError("owner_revision_changed", "The verified owner revision changed before learning")

    encoded = base64.b64encode(json.dumps(change, ensure_ascii=False).encode()).decode()
    scope = ["--repo", ctx.repo_name, "--branch", ctx.branch]
    update = ["update", entry_id, *scope, "--strict-scope", "--expected-rev", revision, "--entry-b64", encoded]
    require_current = bool(expected_rev)
    with tempfile.TemporaryDirectory(prefix="personal-kb-recall-") as tmp:
        trial = Path(tmp)
        snapshot(layout, trial)
        before = evaluate(trial, entry_id, checks, scope, require_current=require_current, intent=intent)
        invoke(trial, update)
        after = evaluate(trial, entry_id, checks, scope, require_current=require_current, intent=intent)
    for prior, candidate in zip(before, after):
        if prior["type"] == "negative" and prior["passed"] and prior["ids"][:1] != candidate["ids"][:1]:
            candidate["passed"] = False
    gains = [prior for prior, candidate in zip(before, after) if not prior["passed"] and candidate["passed"]]
    improved = any(row["type"] == "positive" and row["query"] == positive[0] for row in gains) if require_current else bool(gains)
    passed = all(row["passed"] for row in after)
    status = "regression" if not passed else "no_gain"
    if passed and improved:
        status = "candidate"
        if apply:
            try:
                persisted = invoke(layout.root, update)
                if persisted.get("status") != "ok" or not persisted.get("record_rev"):
                    raise ValueError("Missing publication receipt")
            except (ValueError, OSError) as exc:
                if require_current:
                    try:
                        current = _scoped_owner(ctx, entry_id)
                    except (ValueError, OSError, RuntimeError):
                        current = None
                    if current is None or _has_recall_change(current, change):
                        raise RecallLearningError("publication_uncertain", "The record or index may have changed during publication") from exc
                raise
            status = "applied"
            base["record_rev"] = persisted["record_rev"]
    return {**base, "status": status, "before": before, "after": after}


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("entry_id")
    parser.add_argument("--alias", action="append", required=True, help="Short, evidenced wording for this owner")
    parser.add_argument("--trigger", action="append", default=[], help="Short object or action that corroborates an alias")
    parser.add_argument("--positive", action="append", required=True, help="Question that should rank the owner first")
    parser.add_argument("--negative", action="append", required=True, help="Nearby question that must exclude the owner")
    parser.add_argument("--repo", default="")
    parser.add_argument("--branch", default="")
    parser.add_argument("--apply", action="store_true", help="Publish a passing candidate with its tested revision")
    args = parser.parse_args(argv)
    try:
        result = learn_alias(args.entry_id, aliases=args.alias, triggers=args.trigger, positive=args.positive,
                             negative=args.negative, repo=args.repo, branch=args.branch, apply=args.apply)
        result.pop("record_rev", None)
        print(json.dumps(result, ensure_ascii=False))
        return 1 if result["status"] == "regression" else 0
    except (ValueError, OSError) as exc:
        parser.exit(2, f"{exc}\n")
