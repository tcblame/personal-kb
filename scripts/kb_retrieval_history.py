"""Construct dated results without exposing text from the current KB revision."""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, tzinfo
from pathlib import Path

import kb_evidence
from kb_sensitive_scan import sensitive_findings
from kb_source_passages import LOCAL_ZONE, find_passages, resolve_summary
from kb_timeline import bounds, event_id, view


_QUERY_HISTORY = re.compile(r"当时|截至|那一天|那天|\b(?:as of|at the time|on that day)\b", re.IGNORECASE)
_PRESENT_CN = r"(?:现在|如今|目前|当前|今天|当下)"
_PRESENT_EN = r"(?:now|today|(?:the\s+)?current\s+(?:state|status))\b"
_CURRENT_COMPARISON = re.compile(
    rf"(?:和|与|跟|对比|相比|比较|比)\s*{_PRESENT_CN}"
    rf"|{_PRESENT_CN}(?:的?(?:状态|情况))?\s*(?:和|与|跟|比)\s*(?:当时|那时|过去)"
    rf"|\b(?:and|versus|vs\.?|compare(?:d)?\s+(?:to|with))\s+{_PRESENT_EN}"
    rf"|\b{_PRESENT_EN}\s+(?:and|versus|vs\.?)\s+then\b",
    re.IGNORECASE,
)
_QUERY_TIME_TRANSLATION = str.maketrans("０１２３４５６７８９：＋－／．", "0123456789:+-/.")
_QUERY_DATE = re.compile(
    r"(?<!\d)(?P<year>[0-9]{4})\s*(?:年\s*(?P<month_cn>[0-9]{1,2})\s*月\s*"
    r"(?P<day_cn>[0-9]{1,2})(?!\d)\s*[日号]?|(?P<sep>[-/])\s*"
    r"(?P<month>[0-9]{1,2})\s*(?P=sep)\s*(?P<day>[0-9]{1,2})(?!\d))"
)
_SHORT_QUERY_DATE = re.compile(r"(?<!\d)[0-9]{1,2}\s*月\s*[0-9]{1,2}\s*[日号]")
_RELATIVE_QUERY_DATE = re.compile(r"昨天|前天|今天|\b(?:yesterday|today)\b", re.IGNORECASE)
_QUERY_CLOCK = re.compile(
    r"^\s*(?:[Tt]\s*)?(?P<part>上午|下午|早上|晚上)?\s*(?P<hour>[0-9]{1,2})"
    r"(?::(?P<minute>[0-9]{2})(?::(?P<second>[0-9]{2})(?P<fraction>\.[0-9]{1,6})?)?"
    r"|[点时](?:(?P<half>半)|(?P<minute_cn>[0-9]{1,2})分)?)"
    r"(?P<offset>[Zz]|[+-][0-9]{2}(?::?[0-9]{2})?)?"
)
_CLOCK_LITERAL = re.compile(
    r"(?<![0-9A-Za-z零一二三四五六七八九十两])(?:[0-9]{1,2}\s*:\s*[0-9]{2}"
    r"|[0-9零一二三四五六七八九十两]+\s*(?:点(?!击|位|开)|时(?!间|候|段))"
    r"|[0-9]{1,2}\s*(?:am|pm)\b)", re.IGNORECASE
)
_UNRESOLVED_CLOCK = re.compile(
    r"^\s*(?:上午|下午|凌晨|清晨|早上|中午|正午|傍晚|晚上|夜里|午夜|半夜|早晨|[0-9]+\s*[:.])"
    r"|^(?:[Tt]\b|\s*[Tt](?=[0-9:+-]))"
)
_CLOCK_APPROXIMATION = re.compile(r"(?:大约|大概|约莫|(?<!预)约|差不多|\b(?:around|approximately))\s*$", re.IGNORECASE)
_CLOCK_TAIL = re.compile(
    r"^(?:[0-9A-Za-z:：]|\.\d|\s*(?:[+~～−/]|[-–—](?=\s*[0-9])|[点时分秒半](?=\d|\s|$)"
    r"|(?:至|到)\s*[0-9零一二三四五六七八九十两]|左右|前后|之间|上下|(?:之[前后]|以前|以后)"
    r"|[（(]?\s*(?:(?i:a\.?m\.?|p\.?m\.?|UTC|GMT|[ECMP][SD]T|CET|CEST|IST|JST|KST|BST|AEST|AEDT|Z)\b"
    r"|(?:Africa|America|Antarctica|Arctic|Asia|Atlantic|Australia|Europe|Indian|Pacific|Etc)/[A-Za-z_]+)"
    r"|北京时间|本地时间|时区))"
)
_QUERY_TIME_HINT = (
    "请用 --as-of 2026-11-30T09:00:00+08:00 指定时刻，或同时给出 --known-at 与 --effective-at。"
    "查询多个时间时请分别检索。"
)


def query_period(query: str, *, zone=LOCAL_ZONE) -> str:
    if not _QUERY_HISTORY.search(query):
        return ""
    query = query.translate(_QUERY_TIME_TRANSLATION)
    dates = list(_QUERY_DATE.finditer(query))
    if not dates:
        if _SHORT_QUERY_DATE.search(query) or _RELATIVE_QUERY_DATE.search(query):
            raise ValueError("题面日期缺少年份或使用了相对日期，请补全具体年月日。" + _QUERY_TIME_HINT)
        return ""
    match = dates[0]
    before, after = query[:match.start()], query[match.end():]
    other_text = before + " " + after
    if len(dates) != 1 or _CURRENT_COMPARISON.search(query) or _SHORT_QUERY_DATE.search(other_text):
        raise ValueError("问题涉及多个时间范围。" + _QUERY_TIME_HINT)

    year = int(match["year"])
    month = int(match["month_cn"] or match["month"])
    day = int(match["day_cn"] or match["day"])
    period = f"{year:04d}-{month:02d}-{day:02d}"
    clock = _QUERY_CLOCK.match(after)
    if clock is None:
        if _UNRESOLVED_CLOCK.match(after) or _CLOCK_LITERAL.search(other_text):
            raise ValueError("问题中的日期带有无法确定的时刻。" + _QUERY_TIME_HINT)
        return period

    rest = after[clock.end():]
    if (_CLOCK_TAIL.match(rest) or _CLOCK_LITERAL.search(before + " " + rest)
            or _CLOCK_APPROXIMATION.search(before)):
        raise ValueError("问题中的时刻、时区或时间范围无法确定。" + _QUERY_TIME_HINT)

    hour = int(clock["hour"])
    if part := clock["part"]:
        if not 1 <= hour <= 12:
            raise ValueError("带上午、下午等时段的小时应在 1 到 12 之间。" + _QUERY_TIME_HINT)
        if part == "晚上" and hour == 12:
            raise ValueError("晚上 12 点的日期归属无法确定。" + _QUERY_TIME_HINT)
        hour = hour % 12 + (12 if part in ("下午", "晚上") else 0)
    minute = "30" if clock["half"] else (clock["minute"] or clock["minute_cn"] or "0")
    second = clock["second"] or "00"
    fraction = clock["fraction"] or ""
    stamp = f"{period}T{hour:02d}:{int(minute):02d}:{second}{fraction}"
    try:
        if offset := clock["offset"]:
            # fromisoformat normalizes an out-of-range offset minute.
            if offset.lower() != "z":
                digits = offset[1:].replace(":", "")
                if int(digits[:2]) > 23 or int(digits[2:] or "0") > 59:
                    raise ValueError("invalid UTC offset")
            stamp += offset.upper()
        else:
            stamp = datetime.fromisoformat(stamp).replace(tzinfo=zone).isoformat()
        return bounds(stamp, zone)[1].isoformat()
    except ValueError as exc:
        raise ValueError("问题中的日期、时刻或时区无效。" + _QUERY_TIME_HINT) from exc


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
    if "role_states" in summary:
        item["role_states"] = summary["role_states"]
    passages = summary.get("evidence_passages", [])
    if passages:
        item["evidence_passages"] = passages
        item["source_paths"] = list(dict.fromkeys(p["path"] for p in passages))
    if state == "verified":
        item.update(freshness_state="fresh", trust_tier="verified", warning="",
                    freshness_scope="historical_source" if historical else "source_passage",
                    applicability_state="historical_as_of" if historical else "current")
    elif state == "evidence_only":
        item.update(freshness_state="fresh", trust_tier="verified",
                    freshness_scope="historical_source" if historical else "source_passage",
                    applicability_state="evidence_only", warning="")
    elif state == "conflicted":
        item.update(freshness_state="needs_recheck", trust_tier="recheck", applicability_state="needs_review",
                    warning="同时适用的来源存在差异，请核对各原文后再采用。")
    else:
        item.update(freshness_state="needs_recheck", trust_tier="recheck",
                    applicability_state="historical_unknown" if historical else "needs_review",
                    warning="缺少足以核实条件的原文。")
    if summary.get("warning"):
        item["warning"] = summary["warning"]
