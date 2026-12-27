# Personal KB iteration notes

## 2026-10-18: lightweight domain, relationship, and retrieval slice

Implemented an optional domain model in the existing six-kind records. Two local
Python modules define and validate entity identity, project membership, typed
evidenced relationships, time/scope, and one-hop retrieval. Existing daily commands
remain; `project` adds a bounded project view and `project-index` explicitly builds
a derived cache. The runtime has no new service, LLM call, embedding, or database.

The write path checks references, identity uniqueness, compatible types, and
replacement cycles. Domain entities avoid similarity-based merging; cross-bucket
writers serialize identity checks. Scoped replacement leaves other branches and
environments intact. Candidate/conflicted/stale declarations cannot authorize
replacement. Matching local evidence remains a snapshot check, not field acceptance.
Queries remain read-only, and evidence verification is reused within an invocation.
Write telemetry now follows the configured runtime directory so isolated tests do
not append to an unrelated global log.

Validation: 22 new behavioral tests cover write/read integration, cross-repository
content and evidence locators, partial replacement, ambiguous aliases, duplicate
IDs, invalid references, cycles, expired/future/environment scopes, stale evidence,
cache invalidation, historical views, filters, and read-only behavior. Existing
retrieval, reliability, evidence, storage, lifecycle, audit, quality, and release
regressions passed. The 54-case deterministic routing gate passed; its scores do
not measure real adoption or task benefit. The clean allowlisted release passed
root-layout smoke and sensitive-data checks. Source checkout bytecode is excluded
from the published tree rather than being treated as a shipped artifact.

The existing 19-case counterfactual retrieval suite was also compared against the
installed baseline on the same pre-update corpus. Both versions had the same
26.32% contract pass rate and 0% required-hit case pass rate, with no production
file changes. Its strict retrieval gate remains failed. This iteration does not
claim to repair those existing corpus/gold-specific recall gaps; the new domain
slice is separately validated by its synthetic behavioral cases and incremental
project registration. A CLI exit code of zero for the non-strict evaluator is not
reported as a passing retrieval gate.

A small isolated performance sample used 1,000 unrelated legacy rows and nine
domain rows, with 12 samples per mode, alternating mode order. Timing covered new
CLI process start through complete JSON output, with the OS file cache warm. The
lexical median was 392.919 ms and the indexed-domain median 365.903 ms; observed
ranges overlapped widely (264.419-947.924 ms and 268.576-1008.649 ms). This does
not establish a speedup or a general latency bound. The domain path returned the
intended sibling-repository record; the lexical baseline did not. Output grew from
1,488 to 6,206 JSON characters because more detailed candidates were returned;
callers can cap items and total characters. The derived index was 7,895 bytes.
One uncached sample was 962.232 ms and did not create a cache. This fixture is not
an actual-user effectiveness evaluation or a whole-corpus scalability benchmark.

Deployment retains local configuration and machine-specific code substitutions.
Back up changed installed files, apply the candidate delta, verify portable code
and model fingerprints, then validate through the actual WSL entry point. Real
knowledge is registered incrementally after evidence review; no bulk inference of
project identities or production corpus migration is performed. Public Git contains
code, schema, synthetic tests, and documentation only.

The slice supplies domain semantics, explicit relationships, and retrieval. It does
not yet provide reliable host hooks, automatic capture of all changes, arbitrary
graph traversal, complete project inventory, or proven long-term self-evolution.
See [the runtime contract](../../../references/domain-model.md).

### 2026-10-21: optional process-local latency diagnostics

后续已确认实施的范围、对抗审阅取舍与分阶段验收见
[延迟与误召回治理实施方案](latency-and-retrieval-plan-20261021.md)。

该方案已先记录后实施：Git 状态检查失败按不可核验处理；计时增加脱敏
重复率；检索内仅复用完整 OID 的成功事实；主体与主题共同筛选候选。
隔离验证及三轮交错对照已完成，数字与边界见方案和
[脱敏验证数据](evals/latency-20261021.json)。更大范围批处理和 closeout
重写仍未实施，不改变宽松触发阈值。
canonical WSL 安装现已备份更新，portable 指纹与已测候选一致，安装入口
24 项优化与 8 项计时回归再次通过。具体版本、回滚和未覆盖项见方案末尾。

Added `kb.py <command> ... --timings`. The stable wrapper emits one structured
stderr report with import/command stages, retrieval search/collection/domain
stages, evidence/cache/snapshot counters, fixed Git-subcommand aggregates, and
closeout build/adoption/brief/append stages. Storage append separates lock wait,
safety checks, write/close, and optional index-hook work. Timings are inclusive;
they do not measure Windows/WSL startup or interpreter bootstrap. Default output,
ranking, evidence checks, and durable/runtime record schemas are unchanged.
See [runtime diagnostics](../../../references/runtime-calls.md).

A controlled read-only replay against the same corpus returned the same result,
order, and freshness with and without instrumentation. One candidate sample took
7,352 ms inside the wrapper: five entry checks, eleven snapshots, four entry-cache
hits, and 128 Git calls. Evidence verification accounted for 6,539 ms. This is a
single warm-environment sample, not a latency percentile or a speedup claim.
The observation motivates investigating per-request reuse of common repository
facts; no caching, verification skipping, or routing change was implemented.

Eight focused timing tests cover default output, read-only retrieval equivalence,
parse/value errors, receipt failure, actual isolated closeout append, storage
failure, wrapper rejection, and closed-stderr/context cleanup. Twelve existing
focused suites (including evidence, retrieval, adoption, storage, domain, audit,
sensitive-data, quality, and smoke) passed against a staged runtime. Production
records/runtime/manifests/retained files were checked by SHA-256, size, and mtime.
The canonical WSL runtime was backed up and updated while preserving local
substitutions/configuration, then its timing suite and portable fingerprint were
verified. One installed-entry isolated closeout measured 33 ms inside the wrapper
and 99 ms including Python launch, with an empty temporary runtime; this does not
explain the historical production closeout's full duration.

## 2026-10-22: Monthly audit implementation

Implemented task-topic filtering for unrelated maps/requirements while preserving
explicit locator/material queries; fixed structured closeout's ignored memory
review/unresolved attempts and lost empty telemetry. Added frozen sanitized
monthly inputs/gold, public contract tests, and a production guard for Cursor
review tests. Shortened the Skill entry and moved environment-specific entry
instructions into a reference. See [implementation and evidence boundaries](iteration-20261022.md).

Validated 31 staged runtime test entrypoints, 13 public test entrypoints, the
15-case closeout contract, 30 monthly cases and 54 deterministic routing cases.
The old 19 retrieval cases remain 5/19 before/after, with identical final hit
IDs, so their unmet required-hit checks remain explicit. Updated the actual WSL
runtime and Windows discovery/routing instructions with backup and per-file
hashes; preserved local configuration and protected corpus files. At the final check, two shared runtime logs had append-only events from another project with their original byte-prefix hashes intact; those events were preserved.
No durable knowledge rows, remote publication or Git commits were made.


## 2026-10-23: Retrieval routing and independent task evaluation

Global/foreign RAG now retains historical evidence leads without current-project
promotion. Missing workspace buckets support read-only canonical discovery without
an index. Long queries reject sparse topic overlap; locator wording allows path
anchors but no longer bypasses the topic gate. Final validation passed 13 suites
and 10 route regressions; installed and tested portable fingerprints match.

Two independently curated task cohorts exposed additional false positives and
were preserved as diagnostic evidence. With actual corrections included, the
two-task follow-up completed 2/2 in both arms: no KB 438.1s, KB 615.6s;
raw input+output tokens 1,962,700 versus 2,827,837,
uncached input+output 188,876 versus 188,989.
Both needed one external correction and two observed internal rework cycles.
No net benefit is established. The last locator fix additionally has one fresh independently selected
current-corpus task probe; it does not establish general ROI. The comparison
uses historical 112-row corpora and explicit global context injection; autonomous
Skill trigger rate and general current-corpus ROI remain outside the claim.

The full evaluation report and per-task evidence were archived locally. The [routing regression tests](../../../scripts/kb_route_precision_test.py) exercise the published behavior.
No source commit, push or business deployment was made.


## 2026-10-23: Shared CLI configuration trust side effect

The benchmark used separate workspaces but inherited the active user Codex
state directory. Its execution workflow persisted 30 temporary project trust
entries (29 completed task runs and one excluded pilot) in Windows config.toml.
This was an unintended benchmark side effect, not a Personal KB requirement.
Statements implying no global config changes were too broad. The native writer
was not instrumented, so do not claim its precise internal mechanism.

Backed up the current configuration, removed only provenance-verified temporary
trust blocks, and verified all other project entries and settings were unchanged.
Legacy worker and grader entrypoints now fail before creating a workspace or
launching a model. Re-enable only after disposable execution-state isolation is
implemented and verified; separate -C roots and --ephemeral were insufficient.
Production Personal KB retrieval is unchanged. Cleanup receipt and trust-only
diff are in the routing-blind-eval evidence directory.

## 2026-11-18 global retrieval feedback and relevance

The global agent instructions now request `retrieve --brief`. This read-only view preserves ordered candidates, warnings, conclusions, provenance and strict closeout fields. Full JSON and optional full receipts remain available. Repository path components and basenames no longer qualify as exact code evidence in multi-anchor topic checks. Two short curated Chinese triggers in the same title or alias and literal compound triggers can recover useful records in unsegmented queries.

Fixed-snapshot replay covered 88 real result payloads. Serialized tool output fell from 65,131 to 18,161 o200k_base tokens. In the independently labeled natural-language holdout, the timely-positive subset moved from 2/8 to 3/8. Three of five separate prior wrong-target/mechanism cases stopped returning the rejected record. Verification included 24 test entry points, 30 frozen monthly cases and 54 routing simulator cases. These measurements concern output and retrieval. Future task adoption requires new session evidence.

## 2026-11-18 Dated project knowledge and recall

The global runtime now stores dated, evidenced observations on stable entities in existing records. File retention supplies evidence IDs. The daily wrapper supports timeline, focused decisions and action lookup. Closeout can record a verified memory gap for later replay. Existing rows require no migration.

In an isolated replay the original compound reset query recovered its decision, and a delivery-action query recovered the client rendering experience. A same-day gate deployment replay returned the earlier version at 16:30 and the later version at 17:00. The 18 previously labelled cases kept their previous pass/fail results. The old corpus copy still contains missing and outdated evidence. Subsequent live adoption and total token savings remain unmeasured.

## 2026-11-21 project names, independent tickets and creative practice

Focused lookups can carry a caller-selected object named in the full task. The WSL runtime and both discovery documents use this behavior. The evaluation covered two independent tickets, a dated project alias, a device project locator and a shared visual workflow. The original ticket and OCR evidence were retained locally.

Twelve fixed query cases met their expected first-hit or empty-result condition in the installed runtime. Three additional queries from their actual project directories also returned the expected first result. The visual workflow uses one feedback table with scope for the character, work and shot. The acceptance report, changes and detailed results were archived locally.

## 2026-11-22 workspace and feature evidence for project selection

The daily retrieval command now accepts a current file and exposes a bounded project decision in brief, full, and text output. It consults project names, existing record vocabulary, the task directory, and local project files. An ambiguous or conflicting match can be shown to the user before acting. A single choice stays in conversation unless independent evidence establishes a durable name or relationship. The public project/component schema and the bidirectional synonym table continue to supply their respective evidence.

On November 22 the installed version met the expected project decision on 13 of 13 actual user turns, compared with 3 of 13 before the change. Four lookups also returned historical items. Tests for new projects, active files, confirmed children, general questions and existing historical scopes passed. Run `python3 scripts/kb_domain_test.py` for the portable fixtures covering file evidence, competing projects, linked children and the withdrawal of a project name.

## 2026-11-24 source location and branch applicability

Maintenance candidate for phase A. An exact ticket can return a source locator when the owner or its project has changed evidence. The receipt distinguishes location from adoption and carries the record revision. The branch review uses verified scoped replacements and the target branch for ordinary and dated queries. The domain CLI tests cover changed authorities, scope, closeout effects and sibling-branch history. This phase was evaluated on isolated data.

## 2026-11-24 project names and outcome evidence

A unique current alias can locate an owner with changed evidence. The project router can independently confirm its Git checkout and branch. Source-only cards carry the revision and keep the original verification requirements. The daily instructions bring device- or client-specific retrieval before the first dependent decision, and tie a correction to the earlier owner. Structured closeout accepts an optional outcome pointer on a declared adoption.

## 2026-11-24 session curation and conversation references

An isolated replay exposed a user correction lost in a short excerpt and a conversation reference stored as a native session ID that a chat link could not resolve. Curation now gives answers first claim on the text budget and returns original line numbers. Retrieval preserves the chat URI through focused lookup and handles the session ID directly on the owning record. A link alone can locate the source. A substantive answer needs a separate topic match and current evidence. Session review and domain CLI regressions cover these paths, ambiguous wording, scope and historical cutoffs.

## 2026-11-26 daily retrieval receipts

For everyday use, typically one or two questions, answer accuracy and coverage of the evidence take priority over a small increase in the total tokens spent checking sources. Group adjacent project match terms by source when one checkout has been verified. Preserve their order, the source of every term, warnings and clarification questions. The daily entry uses `--compact`. Callers that consume per-term objects can keep using `--brief`.

## 2026-11-27 · 已知出处的单点问题

用户确认日常查询优先核对当前对话或可直接定位的现行出处。仅当历史可能影响结论或后续操作时启动检索；对历史决定、旧名与证据冲突继续主动取证。新知识的维护独立判断，实际检索或维护后统一收尾。触发条件写入 Skill 发现描述和正式入口，适用于正常模式。

同日在 WSL 与 Windows 的 Codex 安装入口更新了 Skill 和路由评估。已有 54 个模拟用例及 7 个针对当前来源、历史与明确记忆请求的边界用例全部符合预期，公开安装包通过 9 项本地检查。实际 CLI 问答中，网关协议与独立进度都能直接依给定证据作答。审核规则同时涉及触发时序和放行门槛时，中档两次均未明确回答单次是否须审满五轮，最高档两次答清，共享提示词据此将此类复合判断留在高档。WSL 的 Cursor 已有链接指向同一份 Skill，Cursor 的独立路由配置沿用原值。

## 2026-11-30 主 KB 学习记忆工具并优先改进可靠性

用户提出“能不能学习一下那些工具，然后迭代呢？你先记录，成本先不考虑”。本轮已确认的目标是借鉴记忆工具的处理机制，继续迭代主 KB 的业务记忆能力；当前先记录需求，具体实现方案仍需对齐确认。

本轮优先处理精确索引、旧文本误导当前执行、快速迭代中的时效与条件遗漏。成本暂不作为本轮方案取舍或验收门槛，不因尚未证明维护净收益而搁置可靠性改进。此前有关成本和净收益未验证的结论保留为历史事实，不等同于本轮的阻断条件。

可研究的机制包括 Hindsight 的复合召回与有来源的归纳、Zep 和 Graphiti 的事实时间与更替、OpenViking 和 Claude-Mem 的分层读取及原证回读，以及 Mem0 的记忆生命周期操作。机制选取与具体改法尚未确认，不能将产品功能描述或研究建议记作本地已实现能力。

沿用现有分工：主 KB 负责业务历史、需求、决定及适用条件，图片相关知识由 OC 专项 KB 处理。继续保留原证、项目和分支范围、当前授权及确认与实现分离的要求。

本轮状态：需求与优先级已记录；具体方案待确认；新增实现、验证与安装发布尚未开展。

## 2026-12-01 主 KB 可靠性迭代实施范围

用户确认“按这个做，含正式安装”。从日常 `retrieve` 入口实施三项改动。明确编号在指定项目和分支内定位条目，再结合关键词、语义和实体信息读取能回答问题的原文。历史查询分别判断来源何时可知、业务规则何时生效，这两个条件适用于标题、摘要、引文及其他可见输出。业务摘要保留对来源段落的依赖，读取时重核来源版本，遇到仍同时适用的不同结论时展示双方原文。

按同一批题做改前改后回放。覆盖 T024 两条真实漏召回问法、预留改写、相近工单和错范围，T014 发布前后的变化，以及问卷暂停后重启的既有条件。仅在隔离材料中改变业务条件和制造冲突。维护分支验证后提交推送，核对远端版本，随后更新 WSL 与 Windows 日常 Skill 入口并复测。成本指标继续不作为本轮方案或验收门槛。

12 月 1 日完成实现并推送维护分支。检索及来源更新见 `bc624d6`。正式入口首次回放时发现，历史复合问题只给了当日实现状态，遗漏了用户确认的适用条件。`24aaecc` 补齐了同一历史版本内的规则引文。来源不足时，返回已经核实的状态并提示缺少哪一项依据。

在 204 条冻结记录和固定业务源码版本上，按原证、时序和范围逐题核验，改前通过 4/11，修正后通过 11/11。T024 的两个原问和预留改写均在首段给出依据。T014 在 11 月 28 日能同时答出“本人在设备接单前可取消，包括到点但未接单”和“隔离验收完成、尚未部署”。11 月 30 日上午 9 点仍是发布前状态，当日结束时可引用生产发布。两个日期的四种输出均已核对。问卷条件变更在隔离材料中经普通写入和查询入口验证，初始、无关改动、条件变化、来源冲突和恢复一致共 5/5。另以跨领域的计费规则改写和两道负例复查本地语义检索，开启向量模型通过 3/3，关闭时漏掉了计费规则改写。

同日完成正式安装。WSL 从日常入口复测通过 11/11，Windows 经既有 WSL 转调用复查通过 6/6，两个入口返回相同代码指纹并使用同一正式语料。24 组相关回归与公开安装包校验通过。旧跨主题预检在同一语料上逐题结果未变，仍为 5/19，14 道要求命中的题仍未达标。长期实际采用与维护净收益尚待观察。

## 2026-12-01 已确认的日常写入与追问取证规则

用户确认按两个月会话复核后的首轮建议调整正式 Skill。已有项目台账的普通产物沿用原入口。只有台账入口本身有独立定位价值、用户明确指定留存，或固定版本承担独立验收、交付或恢复用途时，按相应用途保存。任务中出现的已确认决定、例外、故障修法另按所属对象维护。

同一任务中改问过去谁确认了什么、另一任务当时是否执行，取证随问题切换。已有聊天、转写或执行回执直接打开，缺少关键出处时再定向检索。普通继续从当前聊天、交接或项目台账的已验节点接续。原有项目与分支范围、版本证据、授权以及显式留存约定继续适用。

同日完成正式安装。WSL 与 Windows 日常入口已核对到同一运行版本，并通过隔离会话的整理测试。19 个仓内回归脚本通过。独立评审预先固定了 20 个合成场景，旧版和候选的盲答均为 20/20，规则文字能明确回答的场景从 16/20 增至 20/20。新增覆盖集中在已有台账的普通交付物。实际减少了多少写入、复核及返工时间，仍需以日常使用记录衡量。

## 2026-12-01 按实际提问核对截止时刻和工单原件

用户同意在两项修复验证通过后同步正式运行程序。历史问题中写明的小时、分钟和时区约束可引用的版本。普通查询沿用题面的时刻，日期精确到天时沿用当天结束。含糊时间要求补充，明确的时间参数按各自的轴覆盖。使用同一冻结语料、业务 Git 版本及问题复测，七个时间场景从 2/7 增至 7/7；原十一道定向检查均通过。

同一工单的状态与确认条件可由不同的已登记原件证明。当前或历史状态取台账中的实际状态，复合问题另核可归属于该工单的确认条件。只有目标状态、提案、相邻对象或晚于截止的材料时，保留相应未知。等优先级的条件有分歧时，展示证据供复核。九个独立构造的跨文件及边界场景从 6/9 增至 9/9。已有权威路径时仍可直接查 Git 原件。正确归属原会议发言以及日常使用的净收益仍需另行验证。

实现提交 `ddc82ab` 已安装。WSL 与 Windows 转调用在同一冻结语料上分别通过 18/18 个日常入口查询；在正式知识记录的只读副本和真实业务 Git 上，两端各自查上午和晚间，共 4/4，引用版本和行号均可复核。原来的 19 道跨主题预检在同一快照上的逐题判定与条目 ID 保持一致，均通过 5 道，其中 14 道要求命中的题均未通过。复核教师账号的原始出处时，查询可以定位工单，尚缺足以证明原会议决定的引文。

## 2026-12-01 给原会议发言和后来规则各自的出处

用户确认，对已经发生过混淆的工单，将已核过的会议转写和现行项目规则关联到同一条目。原话按发言人标签及原行引用，后来的决定按生效范围及 Git 版本引用。对转述、匿名发言或范围不符的材料保留相应未知。普通任务仍从现行台账或已知原件继续。验收分别检查在真实问题下首份检索回执给出的证据，以及已知权威资料入口时 Agent 独立首答的质量。

实现 `f4141ff` 已安装到正式 WSL，Windows 转调同一程序。两端各通过 12/12 个隔离回放，正式库另用两句真实问题核验原件。一个已发生出处混淆的对象，八个正向问法由 0/8 提升至 8/8，仅升级程序仍为 0/8；四个负例各版均通过。给定资料入口的独立跨领域首答，两版均为 8/8。原有跨主题预检两版均为 5/19。没有日常审阅耗时和返工量对照。

## 2026-12-04 聊天内联预览的交付前取证

用户同意用两次客户端读预览失败和一次普通文件交付先试现行规则。接续时由 Agent 从任务和环境自己定位资料。聊天内联预览在选定交付形式前识别实际接收客户端及读取环境，沿用当前权威来源或按客户端查相关经验。普通文件链接直接检查路径和可读性。

现行 Skill 的流程回放可以把查询提到交付前。运行时从业务工作区定位到了客户端条目，显式指定客户端仓库和分支后仍重复提示选择同一仓库。候选只省去已明确范围的独立动作中这一条确认，保留证据检查、子项目歧义和普通查询路由。测试覆盖命中原件、缺分支、普通历史检索及同仓库多个子项目。真实聊天界面渲染仍需用实际客户端回执核验。

两个预览动作按相同参数对照，现行程序均提示再次选择，候选均直接返回原证线索，结果条目、顺序和适用性一致。Windows 调用 WSL 中的候选入口也通过客户端范围复查。独立流程回放覆盖打开已匹配的客户端原证、直接查已确定的客户端范围，以及给普通文件链接。交付前仍需核对当次解析和读取条件，过去的客户端验证只作历史证据。

同日按用户确认正式安装 `f6fa95a`。WSL 更新运行模块、回归和两份指引，Windows 更新同一套指引并继续转调 WSL。两端运行指纹一致，两个预览动作分别从两端通过，共 4/4。已知客户端直接返回同一原证，条目顺序和适用性一致。正式入口的两个定向回归通过，保留了缺分支、普通历史检索和同仓多子项目的确认行为。六个安装文件与发布提交一致，各自的回滚备份已独立复核。验收范围为检索与交付前取证。

## 2026-12-12 设备故障、工单原证和纠正后的检索

用户确认实施近一个月复盘中的四项改进，并要求验证通过后安装到日常环境。范围为 WSL 检索、收尾及别名更新程序和两端 Skill 指引。保留现有知识记录、配置、日志、Windows 转调用入口及原有项目和分支边界。

- 旧事故标题以共享设备号开头时，同一设备的其他故障仍可按现象查找。独立旧工单仍能按标题开头的编号定位。设备号和其他项目的相似经历不能单独证明本次故障。
- 项目匹配后，按题目和条目标题、别名、触发词重新核对本地候选。多个工单分别核对归属和来源，防止共用文档中的段落串引。子项须在父项原文里出现完整编号。缺少原证时只给定位或保留未知。
- 远程排障按原任务给出接入核对提示，应用问题查空也保留提示。已有有效证据可复用，缺少时按设备和通道单独查询，给手动恢复建议前核实配置、自动回连和上次成功回执。
- 维护对象和检索结果不一致时，收尾可提示复核。主 Agent 核验出处、纠正内容和条目版本后，在同一次收尾提交一条纠正。隔离试学要求原问改善、原问与改写都首位命中、近似反例排除目标且保持原有正确首位。既有检查一同重放。正式更新在锁内复核原版本和证据，禁止自动刷新过期证据。普通收尾不运行试学。

以维护仓旧版和待安装版本在同一份隔离材料上复测，定向原问与边界检查由 5/17 到 17/17。另一组事先列出的改写与对照，首轮由 4/16 到 11/16，定位失败原因后补齐了隔离副本缺少的非 Git 原件，重跑相同题目，最终由 4/16 到 15/16。最终 16 题已参与调试，不能视为独立泛化分数。教师查看全班进度的泛问仍需澄清。判定按应有和应排除的记录 ID，未要求每个返回项都能独立回答问题。旧 19 题跨主题预检两版仍为 5/19，逐题通过状态和条目 ID 未变。

仓内 20 个回归脚本及 54 题路由预检通过。发布检查从维护仓运行，含公开包扫描和根目录验证。按日常 WSL 目录另跑 35 个非打包回归。应用查询、接入动作与无关任务的六个场景已核对。另一次独立盲评中两份接入指引各通过 8/8，未采用冗长扩写。实际减少的用户提醒和返工仍需从后续会话观察。

同日已将实现 `fb1e544` 安装到日常环境。WSL 更新 5 个运行模块，WSL 和 Windows 各更新 3 份指引，保留两端私有配置及 Windows 转调用。两端指纹一致。同一业务项目目录下，各通过 17/17，目标条目所引 20 处 Git 原文和 2 处留存原文均能在指定行内核到。合问中有单项仅定位。父目录下 Windows 为 16/17，微信绑定问题要求澄清，WSL 在同目录复现。已安装程序通过 29 项隔离收尾测试。安装后复测前后正式记录、运行日志、清单与留存文件共 323 个受保护文件未变。宽泛 PLC 查询仍可能带入无关结果，补充回放中有查询耗时超过 100 秒。

## 2026-12-14 · Load task evidence and knowledge review on demand

The approved Codex instruction cleanup keeps the existing trigger and wrapper.
The entry point now links to task-evidence.md for scoped history and client
checks, and knowledge-review.md for corrections, permission and retention.
Keep both files with the entry point. No script, private config or storage
changes are required. Restore all three documents together for rollback.

The entry point decreased from 18,989 to 6,036 UTF-8 bytes. Both installations
and the source have matching content, valid frontmatter and reachable links.
The guarded smoke check passed 8 of 8. Paired instruction exercises with GPT-6.3
Astra High covered current evidence, device history, two-topic closeout,
read-only boundaries and revision-safe corrections. Both versions met those
checks. This verifies routing examples, not production recall or total token use.

## 2026-12-27 同号任务原件定位与单次查询开销

实际复现了同一项目、同一分支重复使用任务编号后，加上编号反而整组漏查的情况。现按去掉编号后的主题排序，在不同编号间轮流给出可核实的出处。同号结果只供定位，保留空摘要和不确定标志。限制为一条或按类型过滤也不提升可信度。询问发言归属、现行规则或历史日期仍要求唯一依据。父标题下明确写出单个子项编号的原文可返回定位，混合行、归档标题及没有子项原文的情形不能借用父项结论。

同一次查询内，祖先关系可按仓库和版本批量核验。任一提交缺失、分叉或核验条件改变就回到逐项检查。工作区、暂存区和各文件仍独立查验。仅在需要排序时启动本地语义进程，查询结束释放。超时、非法分值和失败回到词面依据。没有后台服务、额外记忆库或存储迁移。

旧记录可能在留存首份回执后追加附件。逐一检查已有快照会漏掉还没有快照的新附件。现按留存标识核对覆盖范围，漏项时提示复核，原有冲突和工作区变动等更强警告仍优先。用同一条记录依次验证追加前、追加后、核实后刷新和重复快照，覆盖本地文件和外部引用。检索本身不写回。

隔离回归覆盖同号排序与过滤、跨项目和跨分支、资源名、子项、工作区变化、历史、超时和进程回收。维护仓的 20 个测试程序及严格路由检查通过。本轮 24 个定位及范围样例由 10 项达到判据提升到 24 项。旧固定集仍通过 17/17，旧补充集仍为 15/16，未命中的是一条无编号的自然语言查询。以上是固定数据上的程序验证，不能推出后续会话采用率或总成本。新增标志为可选字段，原有消费者仍按 `applicability_state` 和出处核证。回退时同步恢复本轮脚本、测试和检索说明，保留现有数据布局。
