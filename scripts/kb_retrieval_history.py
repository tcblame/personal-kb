"""Construct dated results without exposing text from the current KB revision."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, tzinfo
from pathlib import Path

import kb_evidence
from kb_sensitive_scan import sensitive_findings
from kb_source_passages import LOCAL_ZONE, find_passages, resolve_summary
from kb_timeline import bounds, event_id, view


@dataclass(frozen=True)
class History:
    known_at: datetime
    effective_at: datetime
    zone: tzinfo = LOCAL_ZONE

    @classmethod
    def parse(cls, period: str, known: str, effective: str, *, zone=LOCAL_ZONE):
        if not (period or known or effective):
            return None
        now = datetime.now(zone)
        return cls(bounds(known or period, zone)[1] if known or period else now,
                   bounds(effective or period, zone)[1] if effective or period else now, zone)

    def receipt(self) -> dict:
        return {"known_at": self.known_at.isoformat(), "effective_at": self.effective_at.isoformat()}

    def visible_events(self, entry: dict) -> tuple[list[dict], dict]:
        events = entry.get("domain", {}).get("observations", [])
        eligible = []
        known_refs = {}
        for event in events:
            # For legacy observations the stated evidence date is the only
            # documentary checkpoint. A separately recorded known_at can be later.
            latest = bounds(event.get("known_at") or event["date"], self.zone)[1]
            if latest <= self.known_at and not sensitive_findings([event["field"], event["value"]]):
                refs = [ref for ref in event["evidence_refs"]
                        if not sensitive_findings(ref) and self.reference_known(entry, ref)]
                if refs:
                    # Retain the original event identity for dated withdrawals.
                    eligible.append(event)
                    known_refs[event_id(event)] = [
                        {key: ref[key] for key in ("type", "value", "path") if key in ref} for ref in refs
                    ]
        return eligible, known_refs

    def observations(self, entry: dict, field_name: str | None = None) -> list[dict]:
        eligible, known_refs = self.visible_events(entry)
        if field_name:
            eligible = [event for event in eligible if event["field"] == field_name]
        fields = view(eligible, self.effective_at, self.zone)
        return [{**field, "observations": [
            {**event, "evidence_refs": known_refs[event_id(event)]}
            for event in field["observations"]
        ]} for field in fields]

    def reference_known(self, entry: dict, reference: dict) -> bool:
        if reference["type"] == "conversation":
            # The dated event supplies the documentary checkpoint.
            return True
        if reference["type"] == "retained":
            row = kb_evidence._retained_manifest_row(reference["value"]) or {}
            return self.before_cutoff(row.get("created_at"))
        if reference["type"] != "git_commit" or not kb_evidence.GIT_COMMIT_RE.fullmatch(reference["value"]):
            return False
        workspace = Path(entry.get("workspace_dir") or ".").expanduser()
        repo = kb_evidence._git_root(workspace)
        branch = entry.get("branch")
        if not repo or not branch or reference.get("repository") or reference.get("url"):
            return False
        commit = reference["value"]
        if kb_evidence._run_git(repo, "merge-base", "--is-ancestor", commit, f"refs/heads/{branch}")[0]:
            return False
        error, when, _ = kb_evidence._run_git(repo, "show", "-s", "--format=%cI", commit)
        return not error and self.before_cutoff(when)

    def before_cutoff(self, period: str | None) -> bool:
        if not period:
            return False
        try:
            return bounds(period, self.zone)[1] <= self.known_at
        except (ValueError, TypeError):
            return False

    def declared(self, entry: dict, declaration: dict) -> bool:
        period = declaration.get("known_at") or entry.get("updated_ts") or entry.get("ts")
        refs = declaration.get("evidence_refs")
        return self.before_cutoff(period) and (not refs or any(self.reference_known(entry, ref) for ref in refs))

    def item(self, raw: dict, candidate: dict, *, query: str, synonyms: dict, snippet_limit: int,
             target_repo: str = "", target_branch: str = "", semantic=None) -> dict:
        # Whitelist identifiers and generated numeric/routing fields. Never
        # copy the mutable current title, summary, match anchors, paths, or refs.
        item = {key: candidate[key] for key in (
            "entry_id", "kind", "repo", "branch", "confidence", "retrieval_score",
            "query_groups", "_score", "target_branch",
        ) if key in candidate}
        domain = raw.get("domain") or {}
        identity = domain.get("entity_id") or raw.get("id")
        if domain:
            item["domain"] = {key: domain[key] for key in ("entity_id", "entity_type", "project_id")}
        item.update({
            "title": identity,
            "as_of": self.effective_at.isoformat(),
            "summary": "",
            "summary_state": "unknown",
            "freshness_state": "needs_recheck",
            "why_matched": "Dated evidence for this record",
            "applicability_state": "historical_unknown",
            "warning": "无法依据截止时可知的来源确认当时状态。",
        })
        if ((target_repo and raw.get("repo") != target_repo and not candidate.get("same_project"))
                or (target_branch and raw.get("branch") != target_branch)):
            item.update(applicability_state="historical_or_out_of_scope",
                        warning=f"请核验查询分支 {target_branch} 在截止时间是否适用。")
            return item
        if candidate.get("applicability_state") == "historical_or_out_of_scope":
            item["applicability_state"] = "historical_or_out_of_scope"
            return item
        if candidate.get("applicability_state") == "locate_only":
            item["applicability_state"] = "locate_only"
            return item
        bound = resolve_summary(raw, synonyms, known=self.known_at, effective=self.effective_at)
        fields = self.observations(raw)
        if bound is not None:
            apply_summary(item, bound, limit=snippet_limit, historical=True)
        elif fields:
            lines, refs = [], []
            uncertain = False
            for field in fields:
                uncertain |= field["status"] == "uncertain"
                for event in field["observations"]:
                    lines.append(f"{event['date']} {field['field']} ({field['status']}) {event['value']}")
                    for ref in event["evidence_refs"]:
                        # The observation dates the link. Labels can be added
                        # independently and are not needed to open the evidence.
                        pointer = {key: ref[key] for key in ("type", "value", "path") if key in ref}
                        if pointer not in refs:
                            refs.append(pointer)
            item.update(evidence_refs=refs)
            apply_summary(item, {"summary": " | ".join(lines),
                                 "summary_state": "conflicted" if uncertain else "verified",
                                 "evidence_passages": []}, limit=snippet_limit, historical=True)
        elif raw.get("source") != "summary" and candidate.get("query_groups") != ["project-graph"]:
            passages = find_passages(raw, query, synonyms, cutoff=min(self.known_at, self.effective_at), semantic=semantic)
            if passages:
                apply_summary(item, {
                    "summary": " | ".join(passage["text"] for passage in passages),
                    "summary_state": "verified", "evidence_passages": passages,
                }, limit=snippet_limit, historical=True)
        return item


def apply_summary(item: dict, summary: dict, *, limit: int, historical: bool = False) -> None:
    text = " ".join(summary["summary"].split())
    item["summary"] = text if len(text) <= limit else text[:max(0, limit - 3)].rstrip() + "..."
    state = summary["summary_state"]
    item["summary_state"] = state
    passages = summary.get("evidence_passages", [])
    if passages:
        item["evidence_passages"] = passages
        item["source_paths"] = list(dict.fromkeys(p["path"] for p in passages))
    if state == "verified":
        item.update(freshness_state="fresh", trust_tier="verified", warning="",
                    freshness_scope="historical_source" if historical else "source_passage",
                    applicability_state="historical_as_of" if historical else "current")
    elif state == "conflicted":
        item.update(freshness_state="needs_recheck", trust_tier="recheck", applicability_state="needs_review",
                    warning="同时适用的来源存在差异，请核对各原文后再采用。")
    else:
        item.update(freshness_state="needs_recheck", trust_tier="recheck",
                    applicability_state="historical_unknown" if historical else "needs_review",
                    warning="缺少足以核实条件的原文。")
