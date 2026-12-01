"""Read original text at repository coordinates established by an owning record."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
import hashlib
import math
import re
from pathlib import Path
from statistics import median

import kb_evidence
from kb_local_semantic import LocalSemantic
from kb_project_routing import COMMON, GLUE, WORDS, _terms
from kb_sensitive_scan import PRIVATE_KEY_RE, sensitive_findings
from kb_timeline import bounds
from zoneinfo import ZoneInfo


# A child identifier is a different owner. Chinese prose can touch a code;
# ASCII word continuations and dotted identifiers remain part of the token.
TICKET = re.compile(r"(?<![a-z0-9_-])(?<![a-z0-9]\.)[a-z]+-?[0-9]+(?:[-.][a-z0-9]+)*(?![a-z0-9_-]|\.[a-z0-9])",
                    re.ASCII | re.IGNORECASE)
HEADING = re.compile(r"^\s{0,3}(#{1,6})\s+(.+?)\s*#*\s*$")
LIST_ITEM = re.compile(r"^\s*(?:[-+*]|\d+[.)])\s+")
ASCII_WORD = re.compile(r"[a-z][a-z0-9_]+", re.I | re.ASCII)
DATE_IN_PROSE = re.compile(
    r"(?<!\d)(\d{4})\s*[-年]\s*(\d{1,2})\s*[-月]\s*(\d{1,2})(?:日)?(?!\d)"
    r"(?:[T ]+(\d{1,2}):(\d{2})(?::(\d{2}))?(Z|[+-]\d{2}:\d{2})?)?"
)
QUERY_GLUE = re.compile(r"\b(?:what|where|when|for|the|was|were|which|does|did|how|please|status|as of)\b|"
                        r"截至|截止|当时|那一天|那天|请查|请问|找一下|是什么时候|是什么|何时|多久|多长|能否|有没有|呢",
                        re.I)
TICKET_STATE = re.compile(r"\b(?:status|state|progress|release[ds]?|deploy(?:ed|ment)?)\b|"
                          r"状态|进度|做到|阶段|发布|上线|部署|验收", re.I)
STATUS_COLUMN = re.compile(r"\b(?:state|status|progress)\b|状态|进度", re.I)
ACTUAL_COLUMN = re.compile(r"\b(?:actual|current|observed|present)\b|当前|目前|现行|实际", re.I)
PLANNED_COLUMN = re.compile(r"\b(?:desired|expected|future|goal|planned|projected|target)\b|"
                            r"目标|计划|规划|预期|预计|拟定", re.I)
TICKET_RULE = re.compile(r"\b(?:requirements?|rules?|conditions?|policy)\b|规则|需求|条件|边界|能否|允许", re.I)
CONFIRMED_RULE = re.compile(r"\b(?:approved|confirmed|agreed)\b|已确认|经.{0,12}确认|"
                            r"(?:用户|负责人|管理方).{0,55}(?:明确|确认|同意|批准)", re.I)
RULE_CONDITION = re.compile(r"\b(?:may|must|only|cannot|before|after|unless|required)\b|"
                            r"可(?:以)?|仅|须|必须|不得|禁止|允许|只在", re.I)
UNSET_RULE = re.compile(r"待.{0,6}确认|未(?:经|获|能)?确认|拟议|待评审|待讨论|"
                        r"\b(?:unconfirmed|proposed|pending approval|not (?:yet )?(?:approved|confirmed|agreed))\b", re.I)
PROPOSAL_SHIFT = re.compile(r"[,，]\s*(?:[\w]{0,16}?(?:建议|提议|拟议)|"
                            r"[a-z\s-]{0,36}?\b(?:suggest(?:s|ed)?|propos(?:es|ed)|recommend(?:s|ed)?)\b)", re.I)
LABELLED_TICKET = re.compile(r"^\s*(?:[-+*]|\d+[.)])\s+\**([^*()（）:：。]{2,80})[（(]([^()（）]+)[）)]")
EVIDENCE_INTENTS = (
    (re.compile(r"\b(?:initial|original|first|earliest)\b|原始|最初|最早|开始时|初版|首轮|起初|一开始", re.I),
     re.compile(r"\b(?:initial|original|first|earliest)\b|原始|最初|最早|初版|首轮|起初|一开始|原需求", re.I)),
    (re.compile(r"\b(?:approv(?:al|e[ds]?)|confirm(?:ed|ation)?|agree[d]?)\b|确认|同意|认可|拍板|定下来|定稿", re.I),
     re.compile(r"\b(?:approv(?:al|e[ds]?)|confirm(?:ed|ation)?|agree[d]?)\b|确认|同意|认可|拍板|定下来|定稿|批准|用户回复", re.I)),
    (re.compile(r"\b(?:prototype|mockup|preview|demo)\b|原型|样板|看样|预览|样例|示意稿|效果图", re.I),
     re.compile(r"\b(?:prototype|mockup|preview|demo)\b|原型|样板|看样|预览|样例|示意稿|效果图|合成", re.I)),
)
CODE_BOUNDARY = re.compile(r"^\s*(?:async\s+def|def|class)\s+([A-Za-z_][A-Za-z_0-9]*)")
ARCHIVE_HEADING = re.compile(r"\b(?:history|archiv(?:e|ed)|change ?log|previous revisions)\b|版本记录|变更日志|历史记录|归档",
                             re.I)
NUMBER = r"(?:[0-9]+(?:[.,][0-9]+)*|[零〇一二两三四五六七八九十百千万亿]+)"
MEASURES = (
    ("people", re.compile(r"人数|人次|用户数|客户数|(?:多少|几).{0,14}(?:人|名|位|客户|用户|访客|学生|受访者)|"
                          r"\bhow many (?:people|users?|customers?|visitors?|participants?|students?)\b", re.I),
     re.compile(NUMBER + r"\s*(?:位|名|人(?:次|员)?|客户|用户|访客|学生|受访者|people|users?|customers?|visitors?|participants?|students?)",
                re.I)),
    ("events", re.compile(r"次数|访问量|使用量|(?:多少|几).{0,8}(?:次|笔|单|台|回)|"
                          r"\bhow many (?:times|visits|orders|requests|transactions)\b", re.I),
     re.compile(NUMBER + r"\s*(?:次|笔|单|台|回|times|visits|orders|requests|transactions)", re.I)),
    ("share", re.compile(r"占比|所占比例|百分比|\b(?:what|how much) percentage\b|\bwhat share\b", re.I),
     re.compile(NUMBER + r"\s*[%％]|百分之\s*" + NUMBER, re.I)),
    ("payment", re.compile(r"支付方式|付款方式|怎么付(?:款|费|钱)|如何付(?:款|费|钱)|用什么(?:付|支付)|"
                           r"\bpayment methods?\b|\bhow (?:do|can|did) (?:they|i|we|users|customers) pay\b", re.I),
     re.compile(r"现金|银行卡|信用卡|借记卡|刷卡|扫码|转账|电子钱包|对公付款|\b(?:cash|card|bank transfer|digital wallet)\b", re.I)),
)
PLANNED_MEASURE = re.compile(r"人均|每(?:人|位|名|次)|上限|至少|最多|预计|计划|准备|"
                             r"\b(?:per person|at most|at least|projected|plan(?:ned)?)\b", re.I)
SIMULATED_MEASURE = re.compile(r"演示|样例|示例|测试数据|模拟|合成|\b(?:demo|sample|simulat\w*|synthetic)\b", re.I)
ACTUAL_QUERY = re.compile(r"有多少|实际|真实|实测|生产|发生过|多少.*过|\b(?:actually|true|production|real)\b", re.I)
FACT_CLAUSE = re.compile(r"[。！？;；\n|]+|(?<=[.!?])\s+")
FACT_SIGNAL = re.compile(r"[:：=]|\b(?:is|are|was|were|must|can|shall|only|requires?)\b|"
                         r"需|必须|仅|只能|不得|禁止|允许|提供|支持|执行|采用|保留|清除|归档|进入|写入|留存|实行|使用|交还|中止", re.I)
BILLING_SUBJECT = re.compile(r"收费|计费|付费|费用|单价|费率|加收|另付|额外支付|(?:多|另)?(?:花|付|交|掏|补)钱|多少钱|"
                             r"\b(?:surcharges?|fees?|charges?|rates?|billing|costs?|pricing|how much to pay)\b", re.I)
CURRENCY_AMOUNT = re.compile(
    rf"{NUMBER}\s*(?:人民币元|元|块(?:钱)?|美元|欧元|港元|日元|英镑|USD\b|EUR\b|CNY\b|GBP\b)"
    rf"|[¥￥$€£]\s*{NUMBER}", re.I,
)
BILLING_UNIT = re.compile(r"(?:每(?:个|一|自然|工作)?|[/／]\s*)(?:日|天|周|月|年|小时|分钟|件|人|笔|次|单|份|GB\b|MB\b)"
                          r"|\bper\s+(?:day|week|month|year|hour|minute|item|person|order|visit|GB|MB)\b", re.I)
BILLING_ACTION = re.compile(r"收取|缴纳|扣收|扣除|退还|减免|\b(?:collect(?:s|ed)?|deduct(?:s|ed)?|refund(?:s|ed)?|payable)\b", re.I)
MAX_SOURCE_BYTES = 2 * 1024 * 1024
LOCAL_ZONE = ZoneInfo("Asia/Shanghai")


def ticket_codes(text: str) -> set[str]:
    return {match.group().casefold() for match in TICKET.finditer(text)}


def same_family(left: str, right: str) -> bool:
    return re.split(r"[0-9]", left, maxsplit=1)[0].rstrip("-") == re.split(r"[0-9]", right, maxsplit=1)[0].rstrip("-")


def owner_has_code(entry: dict, code: str) -> bool:
    domain = entry.get("domain") or {}
    if not isinstance(domain, dict):
        return False
    entity = str(domain.get("entity_id", "")).rsplit(":", 1)[-1]
    if code in {entity.casefold(), *(str(alias).casefold() for alias in entry.get("aliases", []))}:
        return True
    # A legacy title needs an explicit identifier at its start. A later mention
    # may merely cite a neighbouring work item.
    match = TICKET.match(str(entry.get("title") or "").lstrip(" [#【"))
    return not domain and bool(match and match.group().casefold() == code)


@dataclass(frozen=True)
class Source:
    path: str
    text: str
    version: str
    commit: str = ""
    known_at: str = ""

    def passage(self, first: int, last: int, lines: list[str]) -> dict:
        return {
            "path": self.path, "line_start": first + 1, "line_end": last,
            "text": "\n".join(lines[first:last]), "version": self.version,
            **({"commit": self.commit, "known_at": self.known_at} if self.commit else {}),
        }


@dataclass
class Candidate:
    source: Source
    lines: list[str]
    first: int
    last: int
    headings: list[tuple[int, str, int]]
    body_hits: set[str]
    heading_hits: set[str]
    affinity: int
    direct: bool
    status: str
    lexical: float = 0
    semantic: float | None = None

    @property
    def context(self) -> str:
        return " ".join(heading[1] for heading in self.headings)

    def original(self) -> dict:
        value = self.source.passage(self.first, self.last, self.lines)
        if self.headings:
            value["heading"] = self.headings[-1][1]
        if self.status:
            value["status_value"] = self.status
        if self.semantic is not None:
            value["semantic_similarity"] = round(self.semantic, 4)
        return value

    def rank(self) -> float:
        return self.lexical + self.affinity * 9 + int(self.direct) * 2


def _source_path(entry: dict, value: str) -> Path | None:
    raw_workspace = str(entry.get("workspace_dir") or "").strip()
    raw_path = Path(value).expanduser()
    if not raw_path.is_absolute() and not raw_workspace:
        return None
    workspace = Path(raw_workspace).expanduser() if raw_workspace else raw_path.parent
    return kb_evidence._resolve_path(value, workspace)


def _git_blob(repo: Path, commit: str, relative: str) -> Source | None:
    object_name = f"{commit}:{relative}"
    code, size, _ = kb_evidence._run_git(repo, "cat-file", "-s", object_name)
    if code or not size.isdecimal() or int(size) > MAX_SOURCE_BYTES:
        return None
    code, blob, _ = kb_evidence._run_git(repo, "rev-parse", "--verify", object_name)
    if code or not kb_evidence.FULL_OID_RE.fullmatch(blob):
        return None
    code, content, _ = kb_evidence._run_git(repo, "cat-file", "blob", blob, preserve_output=True)
    code_date, date, _ = kb_evidence._run_git(repo, "show", "-s", "--format=%cI", commit)
    if code or code_date or "\x00" in content or "\ufffd" in content:
        return None
    return Source(relative, content, blob, commit, date)


def read_source(entry: dict, value: str, cutoff: datetime | None = None, *, strict_scope: bool = False) -> Source | None:
    """Use clean Git bytes or a measured local file. Historical bytes require Git."""
    path = _source_path(entry, value)
    if path is None:
        return None
    snapshots = entry.get("evidence_snapshots") or []
    recorded = next((s for s in snapshots if isinstance(s, dict) and s.get("source_path") == value), {})
    try:
        workspace = Path(str(entry.get("workspace_dir") or path.parent)).expanduser()
        owner_repo = kb_evidence._git_root(workspace)
        repo = kb_evidence._git_root(path if path.exists() else path.parent) or owner_repo
        if strict_scope and repo != owner_repo:
            # Older records may have been remembered from a workspace above the
            # actual repository. Their Git snapshot still binds the exact file.
            if owner_repo or not repo or recorded.get("type") != "git_file" or not recorded.get("repo_id"):
                return None
        if strict_scope and not path.is_relative_to(repo or workspace.resolve()):
            return None
        if repo and path.is_relative_to(repo):
            relative = path.relative_to(repo).as_posix()
            branch = str(entry.get("branch") or "")
            if not branch or recorded.get("path", relative) != relative:
                return None
            repo_id = recorded.get("repo_id", "")
            if repo_id.startswith("sha256:") and kb_evidence._repo_id(repo) != repo_id:
                return None
            if recorded.get("branch", branch) != branch:
                return None
            captured = str(recorded.get("commit") or "")
            checked_branch, head = kb_evidence._current_checkout(repo)
            if cutoff is None:
                if checked_branch != branch or not head or kb_evidence._worktree_state(repo, relative) != "clean":
                    return None
                if captured and (not kb_evidence.FULL_OID_RE.fullmatch(captured) or
                                 kb_evidence._run_git(repo, "merge-base", "--is-ancestor", captured, head)[0]):
                    return None
                return _git_blob(repo, head, relative)
            result, head, _ = kb_evidence._run_git(repo, "rev-parse", "--verify", f"refs/heads/{branch}^{{commit}}")
            if result or not kb_evidence.FULL_OID_RE.fullmatch(head):
                return None
            if captured and (not kb_evidence.FULL_OID_RE.fullmatch(captured) or
                             kb_evidence._run_git(repo, "merge-base", "--is-ancestor", captured, head)[0]):
                return None
            result, history, _ = kb_evidence._run_git(
                repo, "log", "--first-parent", "--full-history", "--format=%H%x09%cI", head, "--", relative,
            )
            if result:
                return None
            for line in history.splitlines():
                commit, date = line.split("\t", 1)
                if bounds(date)[1] <= cutoff:
                    return _git_blob(repo, commit, relative)
            return None
        if cutoff is not None or recorded.get("type") == "git_file" or not path.is_file():
            return None
        with path.open("rb") as handle:
            raw = handle.read(MAX_SOURCE_BYTES + 1)
        if len(raw) > MAX_SOURCE_BYTES or b"\0" in raw:
            return None
        return Source(str(path), raw.decode("utf-8-sig"), "sha256:" + hashlib.sha256(raw).hexdigest())
    except (OSError, UnicodeError, ValueError):
        return None


def _blocks(lines: list[str]):
    """Yield headings, standalone rows, and contiguous paragraphs without joining tickets."""
    headings: list[tuple[int, str, int]] = []
    previous = 0
    for index, line in enumerate([*lines, ""]):
        heading = HEADING.match(line)
        row = line.lstrip().startswith("|")
        if heading or row or not line.strip() or LIST_ITEM.match(line):
            if previous < index:
                yield previous, index, headings[:]
            previous = index + 1 if heading or row or not line.strip() else index
        if heading:
            depth, name = len(heading[1]), heading[2]
            headings = [part for part in headings if part[0] < depth]
            headings.append((depth, name, index))
        if row:
            yield index, index + 1, headings[:]


def _code_blocks(lines: list[str]):
    context = []
    index = 0
    while index < len(lines):
        line = lines[index]
        definition = CODE_BOUNDARY.match(line)
        if definition:
            context = [(0, definition[1], index)]
        if not line.lstrip().startswith("#") or line.lstrip().startswith(("#!", "# coding")):
            index += 1
            continue
        first = index
        while index + 1 < len(lines) and index - first < 5 and lines[index + 1].lstrip().startswith("#"):
            index += 1
        index += 1
        if index < len(lines) and lines[index].strip() and not CODE_BOUNDARY.match(lines[index]):
            index += 1
        yield first, index, context


def _query_terms(query: str, synonyms: dict[str, list[str]]) -> set[str]:
    cleaned = DATE_IN_PROSE.sub(" ", QUERY_GLUE.sub(" ", query.casefold()))
    base = _terms(cleaned)
    # Expand only terms demonstrably present in the question.
    for name, alternatives in synonyms.items():
        variants = {name.casefold(), *(str(word).casefold() for word in alternatives)}
        if variants & base:
            base.update(term for term in variants if len(term) > 1)
    return base


def _matched_terms(text: str, terms: set[str]) -> set[str]:
    text = text.casefold()
    words = set(ASCII_WORD.findall(text))
    return {term for term in terms if (term in words if term.isascii() else term in text)}


def _evidence_score(body_hits: set[str], heading_hits: set[str], frequency: dict, count: int) -> float:
    hits = sorted(body_hits, key=lambda term: (-len(term), term))
    selected = []
    for hit in hits:
        if not any(hit in earlier or (len(hit) == 2 and any(ch in earlier for ch in hit)) for earlier in selected):
            selected.append(hit)
    # A single Chinese bigram cannot justify a paragraph. An exact ASCII
    # subject or a longer phrase can, as can two independent shorter terms.
    score = sum(min(len(term), 6) for term in selected)
    if score < 3 and not (score == 2 and selected[0] in heading_hits):
        return 0
    weighted = sum(min(len(term), 6) * (1 + math.log1p(count / (1 + frequency[term])))
                   for term in selected)
    head = max((min(len(term), 7) for term in heading_hits), default=0)
    return weighted + head * 1.5


def _ticket_status(lines: list[str], first: int, code: str) -> str | None:
    """Return None outside a status table and an empty value when its status is unverified."""
    if not code or not lines[first].lstrip().startswith("|"):
        return None
    columns = [part.strip() for part in lines[first].strip().strip("|").split("|")]
    if not columns or columns[0].strip("`*").casefold() != code:
        return None
    header = first - 1
    while header >= 0 and lines[header].lstrip().startswith("|"):
        header -= 1
    header += 1
    if header + 2 > first or not re.fullmatch(r"[\s|:\-]+", lines[header + 1]):
        return None
    labels = [part.strip() for part in lines[header].strip().strip("|").split("|")]
    status_columns = [index for index, label in enumerate(labels) if STATUS_COLUMN.search(label)]
    if not status_columns:
        return None
    eligible = [index for index in status_columns if not PLANNED_COLUMN.search(labels[index])]
    preferred = [index for index in eligible if ACTUAL_COLUMN.search(labels[index])] or eligible
    return columns[preferred[0]] if len(preferred) == 1 and preferred[0] < len(columns) else ""


def asks_ticket_rule(query: str) -> bool:
    return bool(TICKET_STATE.search(query) and TICKET_RULE.search(query))


def _confirmed_ticket_rules(sources: list[tuple[Source, list[str]]], states: list[Candidate],
                            terms: set[str], code: str, cutoff: datetime | None) -> list[dict]:
    candidates = []
    topic_terms = {term for term in terms if len(term) >= 4 and not TICKET_RULE.search(term)}
    status_topics = {}
    for state in states:
        body = "\n".join(state.lines[state.first:state.last])
        status_topics.setdefault(state.source.path, set()).update(_matched_terms(body, topic_terms))
    for source, lines in sources:
        # Link an unnumbered section only via a specific topic independently
        # bound to this number in the same immutable version.
        ownership = {term: {code} for term in status_topics.get(source.path, ())}
        for line in lines:
            labelled = LABELLED_TICKET.match(line)
            heading = HEADING.match(line)
            if labelled:
                topic, codes = labelled[1], ticket_codes(labelled[2])
            elif heading:
                topic, codes = heading[2], ticket_codes(heading[2])
            else:
                continue
            if codes and (cutoff is None or _dated_passage(line, cutoff)):
                for term in _matched_terms(topic, topic_terms):
                    ownership.setdefault(term, set()).update(codes)
        owned_terms = {term for term, owners in ownership.items() if owners == {code}}
        for first, last, headings in _blocks(lines):
            heading = headings[-1][1] if headings else ""
            head = " ".join(part[1] for part in headings)
            body = "\n".join(lines[first:last])
            context = f"{head}\n{body}"
            codes = ticket_codes(context)
            if any(value != code and same_family(value, code) for value in codes):
                continue
            if (not body or body.lstrip().startswith("|") or len(body) > 1800 or LABELLED_TICKET.match(body)
                    or ARCHIVE_HEADING.search(head) or UNSET_RULE.search(head) or sensitive_findings([head, body])
                    or (cutoff is not None and not _dated_passage(context, cutoff))):
                continue
            section_owner = next(
                (match.group().casefold() for _, name, _ in reversed(headings)
                 if (match := TICKET.match(name.lstrip("[【`*")))), "",
            )
            if section_owner and section_owner != code:
                continue
            headed = code in ticket_codes(head)
            linked = _matched_terms(heading, owned_terms)
            if not headed and code not in codes and not linked:
                continue
            for clause in FACT_CLAUSE.split(body):
                clause = PROPOSAL_SHIFT.split(clause, maxsplit=1)[0].strip()
                direct = headed or code in ticket_codes(clause)
                if ((direct or linked) and CONFIRMED_RULE.search(clause)
                        and RULE_CONDITION.search(clause) and not UNSET_RULE.search(clause)):
                    rank = (1, 0) if direct else (0, max(map(len, linked)))
                    candidates.append((rank, source, first, last, lines, heading, clause))
    if not candidates:
        return []
    best_rank = max(candidate[0] for candidate in candidates)
    evidence = {}
    for rank, source, first, last, lines, heading, clause in candidates:
        if rank == best_rank and clause not in evidence:
            evidence[clause] = {**source.passage(first, last, lines), "heading": heading, "rule_value": clause}
            if len(evidence) == 2:
                break
    return list(evidence.values())


def _dated_passage(text: str, cutoff: datetime) -> bool:
    for year, month, day, hour, minute, second, zone in DATE_IN_PROSE.findall(text):
        try:
            date = f"{int(year):04d}-{int(month):02d}-{int(day):02d}"
            if hour:
                timestamp = f"{date}T{int(hour):02d}:{minute}:{second or '00'}"
                if zone:
                    time = bounds(timestamp + zone, LOCAL_ZONE)[0]
                else:
                    time = datetime.fromisoformat(timestamp).replace(tzinfo=LOCAL_ZONE)
            else:
                time = bounds(date, LOCAL_ZONE)[0]
            if time > cutoff:
                return False
        except ValueError:
            continue
    return True


def _focus(query: str, synonyms: dict) -> set[str]:
    cleaned = GLUE.sub(" ", QUERY_GLUE.sub(" ", DATE_IN_PROSE.sub(" ", query.casefold())))
    words = [word for word in WORDS.findall(cleaned)
             if len(word) >= 2 and word not in COMMON and not TICKET.fullmatch(word)]
    return _query_terms(words[-1], synonyms) if len(words) > 1 else set()


def _requested_measures(query: str) -> list[tuple[str, re.Pattern]]:
    return [(kind, response) for kind, asked, response in MEASURES if asked.search(query)]


def _answers_measures(text: str, query: str, requested: list[tuple[str, re.Pattern]]) -> bool:
    if not requested:
        return True
    clauses = FACT_CLAUSE.split(text)
    actual = bool(ACTUAL_QUERY.search(query))
    for kind, response in requested:
        if kind == "payment":
            if not any(response.search(clause) for clause in clauses):
                return False
            continue
        if not any(response.search(clause)
                   and (not actual or not (PLANNED_MEASURE.search(clause) or SIMULATED_MEASURE.search(clause)))
                   for clause in clauses):
            return False
    return True


def _billing_rule(text: str) -> bool:
    signals = (BILLING_SUBJECT, BILLING_UNIT, BILLING_ACTION)
    return any(CURRENCY_AMOUNT.search(clause) and any(signal.search(clause) for signal in signals)
               for clause in FACT_CLAUSE.split(text))


def _semantic_rank(candidates: list[Candidate], query: str, semantic: LocalSemantic) -> None:
    # First score candidates from distinct headings. Fill the remaining slots
    # in lexical order so a long subsection cannot crowd out a paraphrase.
    if sensitive_findings(query):
        return
    first, remaining, seen = [], [], set()
    for item in candidates:
        key = (item.source.path, item.context)
        (remaining if key in seen else first).append(item)
        seen.add(key)
    # Always encode the lexical leaders, then preserve section diversity.
    leaders = candidates[:max(1, semantic.max_passages // 3)]
    leader_ids = {id(item) for item in leaders}
    batch = (leaders + [item for item in first + remaining if id(item) not in leader_ids])[:semantic.max_passages]
    strings = [f"{item.context}\n{' '.join(item.lines[item.first:item.last])}" for item in batch]
    for item, score in zip(batch, semantic.scores(query, strings)):
        item.semantic = score


def _semantic_winner(candidates: list[Candidate], *, billing: bool = False) -> Candidate | None:
    scored = sorted((item for item in candidates if item.semantic is not None),
                    key=lambda item: item.semantic, reverse=True)
    if not scored:
        return None
    best = scored[0]
    if len(scored) == 1:
        return best if best.semantic >= 0.76 else None
    margin = best.semantic - scored[1].semantic
    if (best.semantic >= 0.66 and margin >= 0.07) or (best.semantic >= 0.60 and margin >= 0.12):
        return best
    if (billing and best.semantic >= 0.62 and margin >= 0.09
            and _billing_rule("\n".join(best.lines[best.first:best.last]))):
        return best
    return None


def find_passages(entry: dict, query: str, synonyms: dict, *, code: str = "", cutoff: datetime | None = None,
                  require_snapshot: bool = False, semantic: LocalSemantic | None = None) -> list[dict]:
    residual = TICKET.sub(lambda match: " " if same_family(match.group().casefold(), code) else match.group(), query)
    terms = _query_terms(residual, synonyms)
    terms -= {value for value in ticket_codes(query) if same_family(value, code)}
    active_intents = [feature for asked, feature in EVIDENCE_INTENTS if asked.search(query)]
    compound_state = bool(code and asks_ticket_rule(residual))
    ask_state = bool(code and (cutoff is not None or not active_intents) and TICKET_STATE.search(residual))
    ask_state = ask_state or compound_state or bool(code and cutoff is not None and not terms)
    if not terms and not ask_state:
        return []
    registered = {snap.get("source_path") for snap in (entry.get("evidence_snapshots") or [])
                  if isinstance(snap, dict) and snap.get("type") in {"git_file", "file"}}
    sources = []
    for value in entry.get("source_paths", []):
        if not isinstance(value, str) or (require_snapshot and value not in registered):
            continue
        source = read_source(entry, value, cutoff, strict_scope=True)
        if source and not (PRIVATE_KEY_RE.search(source.text) or sensitive_findings(source.path)):
            sources.append((source, source.text.splitlines()))
    matches = []
    frequency: dict[str, int] = {}
    focus = _focus(residual, synonyms)
    requested = _requested_measures(residual)
    billing = bool(code and not requested and BILLING_SUBJECT.search(residual))
    for source, lines in sources:
        # A document declaring one identifier can contain unnumbered paragraphs.
        first_codes = {value for line in lines[:12] for value in ticket_codes(line) if same_family(value, code)}
        document_owner = code in first_codes and not (first_codes - {code})
        blocks = _code_blocks(lines) if Path(source.path).suffix.lower() in {".py", ".pyi"} else _blocks(lines)
        for first, last, headings in blocks:
            body = "\n".join(lines[first:last])
            head = " ".join(part[1] for part in headings)
            body_codes = {value for value in ticket_codes(body) if same_family(value, code)}
            headed_codes = {value for value in ticket_codes(head) if same_family(value, code)}
            if (body_codes - {code}) or (headed_codes - {code}):
                continue
            direct = code in body_codes or code in headed_codes
            if code and not direct and not document_owner:
                continue
            if len(body) > 1800 or not re.search(r"[\w\u3400-\u9fff]", body):
                continue
            if sensitive_findings([head, body]):
                continue
            if not _answers_measures(body, residual, requested):
                continue
            if cutoff and not _dated_passage(f"{body}\n{head}", cutoff):
                continue
            status = _ticket_status(lines, first, code) if ask_state else None
            if status is not None and (not status or ARCHIVE_HEADING.search(head)):
                continue
            status = status or ""
            body_hits, heading_hits = _matched_terms(body, terms), _matched_terms(head, terms)
            for term in body_hits | heading_hits:
                frequency[term] = frequency.get(term, 0) + 1
            if not body_hits and not status and semantic is None:
                continue
            affinity = sum(1 for feature in active_intents if feature.search(head) or feature.search(body))
            matches.append(Candidate(source, lines, first, last, headings, body_hits,
                                     heading_hits, affinity, direct, status))
    states = [item for item in matches if item.status]
    for item in matches:
        item.lexical = _evidence_score(item.body_hits, item.heading_hits, frequency, len(matches))
    matches.sort(key=lambda item: (-item.rank(), item.source.path, item.first))
    if semantic is not None and not states and not sensitive_findings(query):
        _semantic_rank(matches, residual, semantic)
    semantic_winner = _semantic_winner(matches, billing=billing)
    scores = [item.semantic for item in matches if item.semantic is not None]
    centre = median(scores) if scores else 0

    def combined(item: Candidate) -> float:
        # Centering keeps the base of the cosine scale from overwhelming an
        # unscored lexical candidate. Semantic deltas only settle close matches.
        contribution = (item.semantic - centre) if item.semantic is not None else 0
        return item.rank() + max(-2, min(2, contribution * 10))

    supported = []
    for item in states or matches:
        topical = not focus or bool(focus & (item.body_hits | item.heading_hits)) or item.affinity >= 2
        if item.status or topical and item.lexical:
            supported.append(item)
    # Only a well separated semantic winner with an answer-shaped excerpt can
    # supply a paraphrase that lexical matching did not independently establish.
    if not supported and semantic_winner:
        text = "\n".join(semantic_winner.lines[semantic_winner.first:semantic_winner.last])
        lexical_context = semantic_winner.body_hits | semantic_winner.heading_hits
        shared_words = {token for token in lexical_context if token.isascii() and len(token) >= 3}
        missing_focus = bool(focus and not focus.intersection(lexical_context)
                             and len(shared_words) >= 2 and semantic_winner.affinity < 2)
        answer_shaped = _billing_rule(text) if billing else bool(requested or FACT_SIGNAL.search(text))
        if not missing_focus and answer_shaped:
            supported.append(semantic_winner)
    ranked = sorted(supported, key=lambda item: (-combined(item), item.source.path, item.first))
    output = []
    for item in ranked:
        if output and not item.status:
            top = ranked[0]
            if (combined(item) < combined(top) * 0.8 or item.affinity < top.affinity
                    or (item.source.path, item.headings) != (top.source.path, top.headings)):
                continue
        passage = item.original()
        if passage["text"] not in {item["text"] for item in output}:
            output.append(passage)
        if len(output) >= 4:
            break
    if compound_state and states and len({item.status for item in states}) == 1:
        output.extend(_confirmed_ticket_rules(sources, states, terms, code, cutoff))
    return output


def _bound_passage(source: Source, anchor: str) -> tuple[dict, str] | None:
    lines = source.text.splitlines()
    matches = []
    for index, line in enumerate(lines):
        heading = HEADING.match(line)
        text = heading[2] if heading else line.strip()
        label, sep, value = re.split(r"([:：=])", text, maxsplit=1) if re.search(r"[:：=]", text) else (text, "", "")
        if text.casefold() == anchor.casefold() or (sep and label.strip().casefold() == anchor.casefold()):
            matches.append((index, heading, value.strip()))
    if len(matches) != 1:
        return None
    first, heading, value = matches[0]
    last = first + 1
    if heading:
        while last < len(lines) and not lines[last].strip():
            last += 1
        while last < len(lines) and lines[last].strip() and not HEADING.match(lines[last]):
            last += 1
        value = "\n".join(lines[first + 1:last]).strip()
    elif not value:
        while last < len(lines) and lines[last].strip() and not HEADING.match(lines[last]):
            last += 1
        value = "\n".join(lines[first + 1:last]).strip()
    while last > first + 1 and not lines[last - 1].strip():
        last -= 1
    if (not value or len(value) > 1600 or PRIVATE_KEY_RE.search(source.text)
            or sensitive_findings([source.path, "\n".join(lines[first:last])])):
        return None
    return source.passage(first, last, lines), value


def binding_errors(entry: dict, *, verify_sources: bool = False) -> list[str]:
    if "summary_sources" not in entry:
        return []
    bindings = entry["summary_sources"]
    if not isinstance(bindings, list):
        return ["summary_sources must be a list"]
    registered = [value for value in (entry.get("source_paths") or []) if isinstance(value, str)]
    seen = set()
    errors = []
    for row in bindings:
        if not isinstance(row, dict) or set(row) - {"source_path", "anchor", "claim", "known_at", "valid_from", "valid_until"}:
            errors.append("summary_sources entries require source_path, anchor and claim with optional dates")
            continue
        fields = tuple(row.get(key) for key in ("source_path", "anchor", "claim"))
        if any(not isinstance(value, str) or not value.strip() or len(value) > 500 for value in fields):
            errors.append("summary_sources requires non-empty source_path, anchor and claim")
            continue
        source_path, anchor, claim = fields
        if sensitive_findings(list(fields)):
            errors.append("summary_sources must not contain credentials")
            continue
        if fields in seen or source_path not in registered:
            errors.append("summary_sources must be unique and refer to a registered source_path")
            continue
        seen.add(fields)
        try:
            dates = {k: bounds(row[k], LOCAL_ZONE) for k in ("known_at", "valid_from", "valid_until") if k in row}
            if "valid_from" in dates and "valid_until" in dates and dates["valid_from"][0] >= dates["valid_until"][0]:
                raise ValueError
        except (TypeError, ValueError):
            errors.append(f"invalid summary source dates for {claim}")
        if verify_sources:
            source = read_source(entry, source_path)
            if not source or not _bound_passage(source, anchor):
                errors.append(f"summary source anchor is not uniquely readable: {source_path} / {anchor}")
    return errors


def _equivalence(value: str, synonyms: dict) -> str:
    text = value.casefold()
    for canonical, words in synonyms.items():
        for word in sorted({canonical, *words}, key=lambda token: (-len(token), token)):
            if word.isascii():
                text = re.sub(r"(?<!\w)" + re.escape(word.casefold()) + r"(?!\w)", canonical.casefold(), text)
            else:
                text = text.replace(word.casefold(), canonical.casefold())
    # Cosmetic formatting is not a changed condition. Preserve word boundaries
    # and operators inside a statement so differing conditions stay distinct.
    return " ".join(text.strip().strip(".。！？").split())


def resolve_summary(entry: dict, synonyms: dict, *, known: datetime | None = None,
                    effective: datetime | None = None, ticket_query: str = "") -> dict | None:
    if not entry.get("summary_sources"):
        return None
    if binding_errors(entry):
        return {"summary": "", "summary_state": "unknown", "evidence_passages": []}
    now = datetime.now(LOCAL_ZONE)
    valid_at = effective or now
    versions = {}
    claims = {}
    topical_claims = set()
    terms = _query_terms(TICKET.sub(" ", ticket_query), synonyms) if ticket_query else set()
    for binding in entry["summary_sources"]:
        if (("valid_from" in binding and bounds(binding["valid_from"], LOCAL_ZONE)[0] > valid_at)
                or ("valid_until" in binding and bounds(binding["valid_until"], LOCAL_ZONE)[0] <= valid_at)):
            continue
        if "known_at" in binding and bounds(binding["known_at"], LOCAL_ZONE)[1] > (known or now):
            continue
        path, claim = binding["source_path"], binding["claim"]
        assertions = claims.setdefault(claim, [])
        cutoff = known
        if known and effective:
            cutoff = min(known, effective)
        key = (path, cutoff)
        if key not in versions:
            versions[key] = read_source(entry, path, cutoff)
        source = versions[key]
        matched = _bound_passage(source, binding["anchor"]) if source else None
        if matched and cutoff and not _dated_passage(matched[0]["text"], cutoff):
            matched = None
        if terms:
            compared = " ".join((binding["anchor"], claim, matched[1] if matched else ""))
            hits = _matched_terms(compared, terms)
            requested = _requested_measures(ticket_query)
            if ((any(len(term) >= 3 for term in hits) or len(hits) >= 2)
                    and (not matched or _answers_measures(matched[1], ticket_query, requested))):
                topical_claims.add(claim)
        if matched:
            passage, value = matched
            assertions.append(({**passage, "claim": claim}, value))
        else:
            assertions.append(None)
    if ticket_query:
        if not topical_claims:
            return None
        claims = {claim: assertions for claim, assertions in claims.items() if claim in topical_claims}
    evidence, verified = [], []
    unresolved = False
    conflicts = False
    for values in claims.values():
        available = [assertion for assertion in values if assertion]
        if not available or len(available) != len(values):
            unresolved = True
        alternatives = {_equivalence(value, synonyms) for _, value in available}
        if len(alternatives) > 1:
            conflicts = True
            state = "conflicted"
        elif len(available) == len(values):
            state = "verified"
            verified.append(available[0][1])
        else:
            state = "unknown"
        evidence.extend({**passage, "claim_state": state} for passage, _ in available)
    state = "conflicted" if conflicts else "unknown" if unresolved or not claims else "verified"
    return {"summary": " | ".join(verified), "summary_state": state, "evidence_passages": evidence}
