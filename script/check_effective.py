#!/usr/bin/env python3
"""『定义未执行』深度核验（单独手动执行）。

与 check_specs.py（每次改完规范必跑的完整性机械校验）不同，本脚本是**单独手动
执行**的体系化工具，回答一个 check_specs 回答不了的问题：

  规范里写的每条"必须/不得/严禁"条款，有多少是真正有可执行抓手（能被脚本或测试
  检测/拦住的）？有多少只是"文档定义、靠 agent 自觉遵守"——即"定义未执行"风险？

这类风险不会随每次调整暴露，故不随每次调整自动运行；由用户决定何时整体执行。

用法：
  python script/check_effective.py                 # 手动运行，输出抓手清单
  python script/check_effective.py --warn          # 有任何"无机械抓手"条款时以退出码 1 退出

说明：本脚本判定"抓手"只看机制文件/测试是否存在。若某强制条款无机械抓手，仅代表
它依赖 agent 遵守或人工 review，本身不一定是缺陷——脚本的作用是把这些风险点显式
列出来，供人工决定是否补充机制。

范围（重要）：本仓库的多数内容是给**其他项目**用的公共规范，故"有抓手"只认两类
可在本仓库机械校验的对象——① 公共内容本身（`AGENTS_COMMON.adoc`、`specs/` 的文本
与引用完整性）② 本仓库自身的维护工具与 CI。**引用方项目内部如何操作（含 delete+create
等）不在本仓库的可见范围**，不得记作"有抓手"（该铁律对其余项目靠遵守 + 各项目按
规范（`specs/general/git.adoc`）自行检查，本仓库只能把规范文本写清楚）。

**但边界不等于零抓手**：本仓库自己也是 git 工作区，其**暂存区状态行**可核对，故
`check_git_mv_selfcheck` 属"有抓手"——只覆盖本仓库自身侧那一半，引用方侧仍登记为
靠遵守（不许把两者混为一谈：把引用方侧记作"有抓手"是虚报，把自身侧记作"无抓手"
是漏报）。
"""

import argparse
import sys
from os import path

HERE = path.dirname(path.abspath(__file__))

# 输出列宽（中文按 2 字符宽对齐，避免手写空格导致清单错位）
NAME_WIDTH = 46

# 台账条目"没有机械抓手"的**唯一合法声明措辞**（有抓手条目须点名具体那一道防线或
# 工具/测试文件路径）。它与 `MECHANISMS` 同处——`script/check_specs.py` 的
# `check_guard_manifest` 会 import 它来核对"声明与实现是否一致"（常量定义在使用侧，
# 校验侧引用，避免两处各写一份字面值）。
NO_GRIP_DECLARED = "无机械抓手"

# 强制条款 → 可执行抓手映射。
# (条款名, 来源规范文件, 抓手相对路径[None=暂无机械抓手], 声明钉住本条的防线名, 备注)
#
# `grip_name` 是**逐条声明**：这条规范到底由哪一道防线钉住。它是本台账最容易被
# 改坏的一格——只写 `grip`（文件路径）时，判据是"script/check_specs.py 这个文件在不在"，
# 于是"有抓手 105"这个数字可以靠**把备注里的防线名删掉**来维持（删名字比删防线容易得多），
# 读者也会以为有抓手、而实际那一道早没了。
# 取值：有抓手条目填**具体那一道** `check_*_guard`（`check_guard_manifest` 会核它真实存在
# 且真的会被调用）；随规范分发的**工具文件**或配套测试文件等同理填其路径本身（须与 `grip`
# 一致、文件真实存在）；无抓手条目填「无机械抓手」（对应 `grip=None`）。同一道防线钉住
# 多条时逐条照写（不合并、不省略）。
# **核对边界不在本表逐条复述**：机械核对覆盖不到的两类（`运行时事实`／`语义判断`）
# 取其定义与「这两类一律交人/子 agent 复核、不得由机械判定」的处置，见
# `script/check_specs.py` 的 `GUARD_CHECK_LIMITS`（唯一定义处）。本表的 `note` 列因此
# 只写**该条独有的边界**（如"只覆盖本仓库自身侧那一半"）、抓手实际核到的面与它所属的
# 真源；**凡 `note` 只给出"钉住什么"、未写边界的条目，其边界即上列两类之一**——
# 逐条照抄那一句属同义反复（同一句写 90 遍），也把"边界是什么"绑在人的记性上。
MECHANISMS = [
    ("规范调整后须真正验证（要点防线）",       "AGENTS.adoc",                 "script/check_specs.py",
     "check_principle_guard",      "check_specs 的 check_principle_guard 校验该条仍存在"),
    ("内部链接须用相对路径、禁根绝对",           "specs/general/doc.adoc",           "script/check_specs.py",
     "check_link_refs",      "check_link_refs"),
    ("规范引用文件必须真实存在",                 "AGENTS.adoc",                 "script/check_specs.py",
     "check_refs_exist",      "check_refs_exist"),
    ("技术栈登记与文件一致",                     "AGENTS_COMMON.adoc",        "script/check_specs.py",
     "check_stack_consistency",      "check_stack_consistency"),
    ("私有工程约定不入全局规范",                 "specs/general/*.adoc",            "script/check_specs.py",
     "check_forbidden_patterns",      "check_forbidden_patterns"),
    ("不保留无用的历史来源声明",                 "AGENTS.adoc",                 "script/check_specs.py",
     "check_historical_notes",      "check_historical_notes"),
    ("文档须高质量（准确/完整/可执行/有价值/简洁/可验证）", "specs/general/doc.adoc",   "script/check_specs.py",
     "check_refs_exist",      "可验证性由 check_refs_exist/check_link_refs/check_section_refs 兜底，其余交人 review"),
    ("入口模板代码块逐字保留（换行/空行不丢失）", "AGENTS_COMMON.adoc", "script/check_specs.py",
     "check_install_codeblock",      "check_install_codeblock"),
    ("tmp/ 的布局与命名（一级按用途分、任务目录可定位、规划与进度分家、副本与产出分家、分档只改形态）",
     "specs/core/execution.adoc", "script/check_specs.py",
     "check_tmp_layout_guard",
     "check_tmp_layout_guard 钉住「tmp/ 的布局与命名」小节与「`tmp/` 索引的形态与并行取值」（通用层）的要点仍在（用途四类与不按日期/轮次分、任务目录以任务命名且规划与进度各成一份、进度逐次更新与新任务即时补进规划、副本当只读输入且结论另按对象归集、分档只改展开粒度并回指档位来源），并核提示词公共片段同口径一条；"
     "另核『一次多任务逐条登记进 tmp/ 并实时更新』本体（通用层 execution-detail.adoc）、必加载层底线与提示词片段同口径一句；"
     "「这次任务把文件放对了没」「某份文件算不算产出」「这次有没有真逐条登记、有没有实时更新」属运行时事实与语义判断"),
    ("完整性校验配套测试",                       "AGENTS.adoc",                 "script/check_specs_test.py",
     "script/check_specs_test.py", "20+ 用例"),
    ("每次操作自带可判定的时限、超时后排查并换手段继续（不限于子 agent 派发）", "specs/general/collab.adoc", "script/check_specs.py",
     "check_checklist_guard", "check_checklist_guard 核该条与『时限取值须有判据』『超时的处置』的多处要素仍在；「某次操作实际有没有设时限、超时后有没有真去排查」属运行时行为，交人/子 agent 复核"),
    ("每一步执行都须有可判定的时限，且须落到机械抓手（不靠临场记得加）："
     "配置侧逐执行单位核时限 / 运行侧给每次命令执行套墙钟时限并保留已产出输出",
     "specs/general/collab.adoc + specs/general/ci-cd.adoc", "script/guard/check_pipeline_timeout.py",
     "check_operation_timeout_guard",
     "check_operation_timeout_guard 钉住两处条文的要点、`script/guard/` 六份抓手文件的存在性，"
     "以及**本仓库 CI 里真有一步执行配置侧守卫**（抓手在那儿却没人跑它＝"
     "『声明了校验手段却从未执行』的同一形式）；抓手自身的判定力由 `script/guard/` 的三份配套测试"
     "承担（正例＋反例：缺 step 时限 / 解析失败 / 无配置可核 / 卡住的命令到点被终止且保留已产出输出）；"
     "「某次操作实际有没有设时限、超时后有没有真去排查、卡住时有没有留下输出」属运行时事实，"
     "交人/子 agent 实跑复核"),
    ("用户要求是第一优先级、不得降级；做不到或做不全时终止当前方向并停下来问用户",
     "specs/core/execution.adoc + AGENTS_COMMON.adoc + specs-project-maintainer/priority.adoc",
     "script/check_specs.py",
     "check_user_requirement_guard",
     "check_user_requirement_guard 按**条目自己的正文**核（不是整节：「指令执行」的相邻条目"
     "「逐字执行用户指令」「歧义先问、不自行假设」「每个任务都当尽力、严禁糊弄」字样相近，"
     "按整节核会把抽走的要点兜住）：判据本体（用户要求排在其余一切约束之前 + 做不到或做不全时"
     "终止当前方向并把卡点与可选做法交给用户定 + 五条判定标准 + 与「歧义先问」的分工 + 依据）"
     "在必加载层，另两处是登记（公共入口「最高优先级铁律」、维护方不可降级清单 P8）；"
     "「某次交付是不是真的降级了、卡点是不是真的提给了用户」属运行时事实与语义判断，"
     "交人/子 agent 复核"),
    ("完成＝按任务要求走到最后一步、并逐条核对每一步（不得做一部分就问用户要不要继续）",
     "specs/core/execution.adoc + prompts/_common.txt", "script/check_specs.py",
     "check_task_completion_guard",
     "check_task_completion_guard 按**那条 bullet 自己的正文**核（不是整节：「事做完才算做完」判\"事\"、"
     "「一次执行里可做几件事」判\"几件事做没做\"，字样相近，按整节核会把抽走的要点兜住）：判据本体"
     "（完成＝走到最后一步 + 逐条核对每一步 ＋ 做一部分再问『要不要继续』按未完成判 ＋ 四条判定标准 ＋ "
     "与「用户要求是第一优先级」的分工『做不完才问，做得完不许问』 ＋ 依据行含取舍归属）在必加载层，"
     "复制面是提示词公共片段 `intro-rules`（会被未知项目执行）；"
     "「这次到底做完没有、有没有中途把『要不要继续』交回去」属运行时事实与语义判断，交人/子 agent 复核"),
    ("用户打错字不是他的真值：先纠正、按纠正后的意思做", "specs/core/execution.adoc + library/corrections.adoc", "script/check_specs.py",
     "check_correction_guard",
     "check_correction_guard 按**该条 bullet 自己的正文**核（不是整节：「逐字执行用户指令」带『明显打错字除外』、"
     "「歧义先问、不自行假设」也讲『读不准』，字样相近，按整节核会把抽走的要点兜住）：判据本体"
     "（不得把明显打错当真值照做 ＋ 先按能读出的正确词纠正再执行 ＋ 纠正须在输出里显式告知 ＋ "
     "判定标准「照错写的那一处即违规」＋ 纠正方式属做法 ＋ 三条边界 ＋ 与『逐字执行』例外的接口 ＋ 依据行）"
     "在必加载层，依据侧是图书馆主题 `library/corrections.adoc`（**不在默认引用面内**）＋ 入口「主题登记」表登记；"
     "**机制边界如实标注**：「打错」与「故意这么输」在文本上不可判，故抓手只到文本要点；"
     "「这次到底纠正了没有、纠正得对不对」属运行时事实与语义判断，交人/子 agent 复核"),
    ("定义未执行核验配套测试",                   "AGENTS.adoc",                 "script/check_effective_test.py",
     "script/check_effective_test.py", "本工具的自测"),
    ("专家与技能：默认按角色/技能逐段移交、主 agent 只编排；现行方式同样成立", "specs/general/collab.adoc", "script/check_specs.py",
     "check_role_skill_handoff_guard", "check_role_skill_handoff_guard 钉住角色卡三问（职责 / 该读哪些落点 / 交出什么）、技能文档不造条文、"
     "默认逐段移交、主 agent 只持编排表（不持有、不复述各角色的读本）、移交物可核对、自切换同样成立；"
     "加载门（AGENTS_COMMON.adoc「多 agent 协作」的识别特征）、公开面与依据侧一并核；"
     "『某次执行到底有没有按角色切开、读了哪些、移交物是不是真的可核对』属运行时事实与语义判断，交人/子 agent 复核"),
    ("技能文档：单独成篇、不自成第二份判据、入口登记", "specs/general/collab.adoc", "script/check_specs.py",
     "check_skill_doc_guard", "check_skill_doc_guard 钉住「专家与技能」的落点登记（技能文档按模板类内容单独成篇、写文件与登记是同一个动作）"
     "与「技能文档不得自成第二份判据」两条，并核已抽象出的技能文档声明自己不是判据本体、回指规范，及其在维护方入口的登记；"
     "「某份技能文档里的某句话算不算新造的条款」属语义判断，交人/子 agent 复核"),
    ("变更日志只记影响、不记过程（重点优先、拒细枝末节）", "specs/general/changelog.adoc", "script/check_specs.py",
     "check_section_refs", "check_section_refs 钉住「应当记录/不应当记录/条目书写」三节引用不悬空；条目内容的详略判断交人 review"),
    ("发现的问题/事项备注落点与表述按适用范围判定（全局性问题不进范围性落点，全局备注也不夹带范围性内容）", "specs/general/review.adoc", "script/check_specs.py",
     "check_review_guard", "check_review_guard 钉住判据条与两个方向的约束（去限定词后仍成立=全局性 / 只有某一处能触发=范围性 / 全局性问题不得写进范围性落点 / 全局备注不夹带范围性内容 / 范围性问题不上升为全局规范）仍在，并要求必加载层执行原则与 doc-design「信息归属」两处引用未断"),
    ("文件移动/重命名必须 git mv（防历史断裂）", "specs/core/execution.adoc",       "script/check_specs.py",
     "check_git_mv_selfcheck",      "check_git_mv_selfcheck 覆盖**本仓库自身侧**（暂存区不得出现 delete+add 形态）；**引用方侧**本仓库看不到、仍靠遵守 + 各项目按 git 规范自检"),
    ("一份变多份的历史归属（同类只让一份继承历史，三级判据）", "specs/general/git.adoc", "script/check_specs.py",
     "check_split_history_ownership_guard", "check_split_history_ownership_guard 钉住三级判据（相似度高者优先 / 相似度相同时集中到一个模块 / 模块取能继承数量最多者且一经选定即固定）、判定标准四条与不可降级清单回指仍在；加载门（AGENTS_COMMON.adoc「git 操作」的识别特征）一并核；『两个模块各算几个能继承的文件』『哪一份相似度更高』"),
    ("测试文件后缀式命名（禁 test_ 前戳）",       "specs/general/testing.adoc",      None,
     "无机械抓手",
     "无机械抓手：靠遵守；Java 测试类另须与源类同包路径、类名为「被测类名 + 测试类型后缀」（specs/stack/java-testing.adoc「测试类命名」：Tests/BootTests/PerfTests/IntegrationTests/SandboxTests，一律以 `Tests` 结尾），存量为随动迁移、不一次性收敛（specs/core/execution.adoc「规范变更的存量处理」）"),
    ("Java 测试类五类后缀命名契约（Tests/BootTests/PerfTests/IntegrationTests/SandboxTests，一律以 Tests 结尾）", "specs/stack/java-testing.adoc", "script/check_specs.py",
     "check_java_test_naming", "check_java_test_naming 钉住规范与 AGENTS_COMMON 调度器登记两侧都含五类后缀判据"),
    ("引用 javadoc 的文档路径基准按引用所在位置（项目根或模块根相对，推荐、不限制文档路径）", "specs/stack/java.adoc + specs/general/doc.adoc", "script/check_specs.py",
     "check_javadoc_path_base_guard", "check_javadoc_path_base_guard 钉住两处同口径（Java 栈「javadoc」的推荐面 + 两条理由 + **英文双引号包裹**；通用层「引用路径」的平台无关那一处），**反向拦「口径被改回强制、或推荐面被收窄成只剩一种」**——"
     "强制面下项目里以仓库根为基准的既有 `@see` 只能靠搬文档处置（本条对应用户提出的真实偏差）；"
     "『某条 `@see` 相对谁、路径层数对不对』属语义判断，交人/子 agent 复核"),
    ("Java 测试类命名是推荐（允许自定义、AI 生成用默认名字；五类后缀非禁令，构建边界仍强）", "specs/stack/java-testing.adoc", "script/check_specs.py",
     "check_java_test_naming_hint_guard", "check_java_test_naming_hint_guard 钉住命名口径的**级别与默认名字**（推荐、非必须 / AI 生成用默认名字 / 允许自定义类名且『自定义不是违规』）与后缀面（五类后缀是推荐、不是禁令；**构建配置一侧的取值仍为 L1**）；"
     "与 `check_java_test_naming` 分工——那道核五类后缀与拆分裁决的判据仍在、本条核级别，**反向拦「强制面复活」**"),
    ("Java 里「永不自动执行」的实验代码用 `SandboxTests` 后缀（三重落点：`@Tag` + 构建配置排除 + `@Disabled`）", "specs/stack/java-testing.adoc + specs/general/testing.adoc", "script/check_specs.py",
     "check_java_test_playground_guard", "check_java_test_playground_guard 钉住取名口径（后缀 `SandboxTests`、不叫 `Manual*`）、命名面只取 JUnit/Maven 约定内的名字（五类后缀一律以 `Tests` 结尾、命中 JUnit 平台默认类名过滤与 surefire 默认 includes）、执行边界不靠名字承担、三重落点、不得混入其他后缀五条，"
     "以及通用层跨语言口径与调度器/README 登记；"
     "『某次构建到底有没有跑到它』属运行时事实（构建日志），交人/子 agent 复核"),
    ("Java 手工取数/调试用例走 `SandboxTests`（一个用途一个 `@Test` 方法、结果走日志、不写 main、不放 tmp；排除项可被命令行置空；凭据留空运行时给）", "specs/stack/java-testing.adoc", "script/check_specs.py",
     "check_java_test_playground_guard", "check_java_test_playground_guard 钉住「取数/调试用例」一节的五条要点（用途判定与承载 / 一个用途一个 `@Test` 方法 / 不另立入口 / 手工打开的取值 / 凭据不进源码）与调度器、README 登记；"
     "『某个类到底是取数还是该被自动验证』『某次手工执行有没有真的置空排除项』属语义判断与运行时事实，交人/子 agent 复核"),
    ("构造器注入的被测对象由框架注入、不在测试里手动 new（JUnit+Mockito 用 @InjectMocks）", "specs/stack/java-testing.adoc", "script/check_specs.py",
     "check_java_mock_bean_injection_guard", "check_java_mock_bean_injection_guard 钉住「用例编写」那一条的要点（框架注入 @InjectMocks/MockitoExtension / 不得手动 new 与逐个传 mock / 判定标准 / 理由 / 边界 / 依据与取舍）与 README 登记（调度器沿用「测试类命名与拆分」识别特征，不另加独立特征）；"
     "『某个类算不算构造器注入的 bean』『某次依赖变化是不是真的让测试跟着改构造器』属语义判断与运行时事实，交人/子 agent 复核"),
    ("Java 测试类拆分裁决（一个被测类可拆多个类，但同分类同属性须归一类、不得滥拆）", "specs/stack/java-testing.adoc", "script/check_specs.py",
     "check_java_test_naming", "check_java_test_naming 钉住规范侧三段判据（可拆声明 / 同分类同属性须归一类 / 禁止滥拆）与调度器侧同口径——「可拆但不得滥拆」是单一语义，只剩一半即被读成『每个场景一个类』或『一个被测类一个类』"),
    ("校验范围只限公共内容与本仓库工具（不检查引用方项目工作区）", "AGENTS.adoc", "script/check_specs_test.py",
     "script/check_specs_test.py", "TestScopeStaysOnCommonContent 钉住 check_specs.py 不得读 git 工作区状态/HEAD；『某次真的没看引用方项目』由该断言核"),
    ("最高关注项不得被删或降级（P1/P2/P3/P5/P6 条款 L1、P4 条款 L2、同列最高关注项）", "specs-project-maintainer/priority.adoc", "script/check_specs.py",
     "check_priority_guard", "check_priority_guard 钉住公共侧分级定义与最高关注项（含保留形态）、维护方侧 P1-P6 各自级别与『依据』行（P6 另钉正文口径：强制同 Agent 须在、旧口径『换外部来源』不得复活），以及 P1/读取/破坏性操作/来源真实性的必加载层落点；『条目级别是否与其实际后果相符』无机械抓手（等级越高验证越严：ISO/IEC Directives Part 2），由人/子 agent 复核承担"),
    ("定级口径（定级四问 + 条款类型判定表）不得被删", "specs-project-maintainer/spec-lifecycle.adoc", "script/check_specs.py",
     "check_spec_admission_guard", "check_spec_admission_guard 钉住『如何给一条规范定级』『与条款类型一一对应』『归属谁』『归类举证』『级别变更与复盘』五个节仍在（口径被删则级别重新混乱）"),
    ("定级方法论与元规范不得涨回常驻层（常驻层只放 L1 底线与最高关注项）", "specs-project-maintainer/priority.adoc", "script/check_specs.py",
     "check_priority_guard", "check_priority_guard 拦住常驻层再次出现『设级别』等定级方法论节"),
    ("规范集合自身重构须按固定顺序（先判归属 → 再判层级 → 再判重复 → 压缩表述）", "specs-project-maintainer/spec-lifecycle.adoc", "script/check_specs.py",
     "check_spec_admission_guard", "check_spec_admission_guard 钉住重构顺序三要点仍在（顺序颠倒会把放错位置的内容直接删掉）"),
    ("同一条规则的两种读法（执行侧只给'怎么走'、依据与取舍归思考/决策侧）", "specs-project-maintainer/spec-lifecycle.adoc", "script/check_specs.py",
     "check_spec_admission_guard", "check_spec_admission_guard 钉住「同一条规则有两种读法」节；常驻层侧由 check_priority_guard 钉住『怎么走』形态声明与各最高关注项的『依据』行（依据不得被整段删掉）"),
    ("重构后须核对规范有效性（两形态分离 / 可执行性不降级 / 可见性不丢）", "specs-project-maintainer/spec-lifecycle.adoc", "script/check_specs.py",
     "check_spec_admission_guard", "check_spec_admission_guard 钉住「重构后须核对规范有效性」节；判据是否真未被压成口号"),
    ("读取按最小必要、长会话简单任务在干净上下文执行（P4）", "specs/core/execution.adoc", "script/check_specs.py",
     "check_priority_guard", "check_priority_guard 钉住 P4 存在性与 execution.adoc 对 context.adoc 的引用"),
    ("去重不得误删最高关注项的引用", "AGENTS.adoc", "script/check_specs.py",
     "check_priority_guard", "check_priority_guard：最高关注项的存在性机械钉住（引用是否被删由该防线兜底发现）"),
    ("从属者（子 agent/被引用方）加载由已加载入口驱动、不靠自报", "AGENTS_COMMON.adoc", "script/check_specs.py",
     "check_delegation_guard", "check_delegation_guard 钉住『从属者』机制仍在（否则子 agent/被派发任务可'没被告知'为由跳过加载）"),
    ("改完规范须验证三视角：①完整性 + ②有效性与认知质量 + ③接纳面（同一子 agent）", "specs/general/verify.adoc", "script/check_specs.py",
     "check_verify_guard", "check_verify_guard 钉住公共「验证总纲」「规范验证」「验证的效力等级」「验证的适用边界」「运行契约」各节、三视角与标准出处、②的判据、'三视角合用一个干净子 agent'、'每次验证换干净上下文'，并核对维护方落点两处口径一致"),
    ("验证须能枚举\"验了什么、怎么算过、依据哪个标准\"（防退化成跑绿脚本、慢慢脱离初衷）", "specs/general/verify.adoc", "script/check_specs.py",
     "check_verify_guard", "check_verify_guard 钉住「验证总纲」节与标准出处（ISO/IEC Directives Part 2 / RFC 2119 / ISO 10007 / ISO/IEC/IEEE 25010 / IEEE 1028 须在）"),
    ("交付产物验收：对『做完了』独立反查，自证与测试全绿不作签收依据、按最初需求原文反查、用起来实测一次", "specs/general/verify.adoc", "script/check_specs.py",
     "check_delivery_acceptance_guard", "check_delivery_acceptance_guard 钉住「交付产物验收」七组要点（自证不作依据 / 按原文反查给实现与反证并回指 spec / 用起来实测一次并回指 testing 集成测试 / 可观察结果精确到具名数据的期望取值并用精确值断言、回指 testing Test Oracle、弱断言列为不合规 / 与执行侧完成、测试有效性、汇报分工不重复 / 判定标准 / 边界与效力）、字典登记行、台账、调度器入口与公开面四处登记；用户口径（用户（明非）Issue）：测试全绿却下游用不了/做了一半。「某条交付到底算不算被下一个场景用起来」属语义判断，交人/干净子 agent 复核"),
    ("公共内容不得声明机械防线的存在（防线属维护方、随规范分发即宣称与实际不符）", "specs-project-maintainer/spec-lifecycle.adoc", "script/check_specs.py",
     "check_no_mechanism_claims_in_public", "check_no_mechanism_claims_in_public 拦住『当前由某防线钉住』式声明句与裸防线名；该表述是否真在宣称机械防线随规范分发属语义判断"),
    ("公共内容须自足：不得引用引用方看不到的私有落点（一个文件可同时装公共与项目规则）", "AGENTS_COMMON.adoc + specs/", "script/check_specs.py",
     "check_public_content_is_self_contained", "check_public_content_is_self_contained 机械拦住公共内容里指向维护方自查层（specs-project-maintainer/）的引用——该层不随公共内容分发，引用方读到的只是死链"),
    ("公共内容被未知项目加载时的可控性（影响面/成本/可控性）", "specs/general/verify.adoc", "script/check_specs.py",
     "check_adoption_guard", "check_adoption_guard 钉住「运行契约」节、三维判据与维护方承接清单登记；另由 check_public_content_has_no_private_refs 拦住\"公共内容把本仓库私有物当抓手引用\"（引用方读到的死链）"),
    ("任务各节点须自查（提出/理解/方案/执行/验证/交付/复盘）", "specs/core/execution.adoc", "script/check_specs.py",
     "check_lifecycle_guard", "check_lifecycle_guard 钉住节点清单以表格行存在、并钉住『哪些节点不设』的独立声明"),
    ("CI 校验链完整：流水线须跑全既定校验（含配套测试），测试文件须能被框架自动发现", "specs/general/ci-cd.adoc", "script/check_specs.py",
     "check_ci_cd_guard", "check_ci_cd_guard 钉住「校验链完整」节与『只跑主校验脚本』『能被测试框架自动发现』两要点（实证：CI 只跑 check-specs.py，配套测试长期零执行、其中一个测试文件因命名无法被自动发现）"),
    ("校验器的扫描范围须覆盖它声明要校验的对象（校验器不得只扫子集却报全量通过）", "specs/general/ci-cd.adoc", "script/check_specs.py",
     "check_ci_cd_guard", "check_ci_cd_guard 钉住「校验器的扫描范围须覆盖它声明要校验的对象」判据本体与模板落点 templates/checker-coverage.adoc；实证 ai-hub 的 check-doc-links.mjs 声明校验仓库内文档链接、实际只扫 DOC_ROOTS 两个目录，落在其它目录的 .adoc 断链永远查不到；与 verify.adoc「验证须覆盖项目的全部既定校验手段」分工（那条管该跑的校验都跑了、本条管跑的校验真扫到声明的全部对象），「某类对象算不算在声明范围内」属语义判断交复核"),
    ("校验手段依赖的工具须在本地实际装齐、不得因缺工具而静默跳过（声明的校验手段不得『从未执行却报绿』）",
     "specs/general/ci-cd.adoc", "script/check_specs.py",
     "check_toolchain_present_guard",
     "check_toolchain_present_guard 钉住三处落点同口径（公共条文 `specs/general/ci-cd.adoc`「校验链完整（定义未执行防线）」的条文本体/L1/判定标准/降级路径/安装方式 + 本仓库落点 `AGENTS.adoc` 点名 `check_asciidoctor_syntax`、缺工具即报错与安装命令 + CI 的安装步骤**与同一步骤内的装后校验**——按「登记处只留一层」的口径，处理器次序与效力边界只由公共条文承载、本仓库落点不复述，CI 判据按**每步实际执行的命令**取值、不看步骤名与注释），并钉住 `check_asciidoctor_syntax` **缺处理器即报错**（不再走『跳过』分支）、**只装到降级实现（Python 版 `asciidoc`，无 `--failure-level`、拦不住 WARNING）时同样报错、不得记作通过**（条文的『降级实现不算通过』一句由锚点组钉住、函数体须按 `ASCIIDOC_REQUIRED_PROCESSOR` 判定合格实现是否就位）、覆盖范围与 `collect_adoc_files` 同源（`_collect_adoc_files` 单一实现、根由 `ADOC_ROOTS` 给定）与 `--failure-level=WARN` 的效力边界；**本仓库实证**：脚本里写着 AsciiDoc 语法段、环境长期没有处理器、该段走跳过分支而 `check_specs.py` 始终报 OK；只装 Python 版时该段打一句告警就照常绿、告警级问题（含多余 `|` 造成的表格不完整）长期未被拦下（本轮实装 `asciidoctor` 后即报出并据以修复）；『某次是否真的装了工具、某台机器上装没装成』属运行时事实，交人/子 agent 实跑复核；本条为**新增**，台账条数 117→118（有抓手 115、无机械抓手 3）。"
     "**本仓库实证补第二道**：`check_asciidoctor_stub_guard` 钉住『语法段不得只剩壳』"
     "——上面这道钉的是探测代码与 CI 安装步骤的**文本**，而『真的编了每一份 .adoc』本身"
     "没有 CI 级断言：实测把 `check_asciidoctor_syntax` 的函数体换成 `phase(...); "
     "phase_done(); return 0` 后脚本仍报 OK、本道照样全绿（探测代码不在那个函数里）。"
     "新道把『函数体真的探测 + 缺工具即 `err(` + 按 `ADOC_ROOTS` 逐个 `_adoc_compile_cmd`』"
     "与『CI 有一步真的执行 `check_specs.py`』变成可核对的；『某次 CI 里那几份 .adoc 是否真的都被编译了』属运行时事实"),
    ("测试跑得快也是校验链的一部分（按文件并行分片、单片自成时限、只报结论不留全量输出）",
     "specs/general/ci-cd.adoc", "script/check_specs.py",
     "check_ci_sharding_guard",
     "check_ci_sharding_guard 钉住两件事：① 公共条文（`specs/general/ci-cd.adoc`「校验链完整」的"
     "『跑得快也是校验链的一部分』那一条，含 L1、三条判定标准与失效形态）；② CI 里跑测试的那一步"
     "**实际执行的命令**须有后台并发（`&` + `wait`）、按片时限与『日志落文件』形态"
     "（`_workflow_runs` 取命令、不看步骤名与注释）；"
     "『这次 CI 到底并行跑了几片、省了多少时间』属运行时事实，交人/子 agent 实跑复核"),
    ("配置文件的字符串取值须加双引号（防被隐式类型推断转义：数字/英文/特殊符号组成的字符串被读成浮点/布尔/空值/日期一类）",
     "specs/general/encoding.adoc", "script/check_specs.py",
     "check_yaml_string_quote_guard",
     "check_yaml_string_quote_guard 钉住 `specs/general/encoding.adoc`「配置文件的字符串取值须加引号」整节要点"
     "（规则本体与 L1 ＋ 取值＝被双引号包着、不依赖解析器推断 ＋ 判定标准含『不得把 1.10 改写成 1.1 顶替加引号』"
     "＋ 须加引号的取值形态逐类 ＋ 双引号优先于单引号并统一 ＋ 加引号不改值 ＋ 与「不信任外部输入」的分工），"
     "导语里的适用范围、范围收窄（不向 JSON/TOML 扩用）与依据行另起一步核（不在 bullet 内）；"
     "**分段核对**：首条 bullet 用截断标记分前后两段核，防『判定标准』把『必须用双引号』兜住；取不到 bullet 时报红（不再静默跳过——把标题连同要点改掉时整组一条都不报）；"
     "规则数据在 `script/specs-rules/encoding.toml`；"
     "**落点归位**：原落在 `specs/general/ci-cd.adoc`，该条管的是配置文本里字符串怎么书写、与『怎么跑流水线』无关（用户指出后迁到「文件编码与换行符」层）——"
     "**效力边界**：只核该节与各锚点在不在，「某一处裸值到底算不算语义上的字符串」属语义判断，交人/子 agent 复核"),
    ("CI 触发路径须覆盖校验对象、上游依赖须实测可用、执行须有可判定超时", "specs/general/ci-cd.adoc", "script/check_specs.py",
     "check_ci_cd_guard", "check_ci_cd_guard 钉住「触发与作用范围」「依赖与外部资源可用性」「超时与资源」关键要点（实证：引用不存在的镜像在 Prepare 阶段失败、流水线长期 pending）；『具体取值是否合理』交人 review"),
    ("平台上的派发与复核须钉定 commit sha（分支名不是稳定标识）、确认执行者可用", "specs/platform/cnb.adoc + specs/general/collab.adoc", "script/check_specs.py",
     "check_ci_cd_guard", "check_ci_cd_guard 钉住 CNB 侧『派发与复核须钉定 commit sha』『压缩提交/强推会替换对象』『git fetch -f』『派发前确认执行者实际可用』『流水线不无界挂起』与 collab 侧『派发对象须钉定 commit sha』『派发前确认执行者可执行』"),
    ("要复用的验证场景归入测试源码、不落成一次性脚本（验法本身是留还是扔）",
     "specs/general/verify.adoc", "script/check_specs.py",
     "check_reusable_scenario_guard",
     "check_reusable_scenario_guard 钉住「编译/运行验证」里「这个场景以后还要不要再验一次」的判据问句、会重复就写进测试源码、只有一次性才可留在 tmp/、判不准按会重复、不该进自动阶段时走永不自动执行那一类（不是留 tmp/）与随动迁移、判定标准三条与两条边界，并核四处同口径（通用测试规范与 Java 测试规范的回指、调度器识别特征、提示词公共片段、README）；「这个场景以后还要不要验」「某份脚本算不算临时产物」属语义判断"),
    ("测试用例只允许在本机跑（严格控制在本地电脑范围内，不依赖任何其他电脑、服务器）",
     "specs/general/testing.adoc", "script/check_specs.py",
     "check_local_only_guard",
     "check_local_only_guard 钉住「环境与兼容」里判据问句「把所有其他电脑和服务器都拔掉，这套用例还跑不跑得通」、执行范围严格控制在执行者本机、「不得把某台机器上有那套环境当作用例成立的前提」、本机可起的替代品、唯一例外（用户主动声明、仅当次生效、不泛化），判定标准三条与两条边界（只管用例落点、不放开运行环境与项目声明一致；存量随动迁移），并核四处同口径（Java 落点的载体、调度器识别特征、提示词公共片段、公开面 README）；「某条用例到底连没连远端」「某个地址算不算本机」属运行时事实与语义判断，交人/子 agent 复核"),
    ("用例涉及请求服务时须有断言把落点限制在本机（不在口头上限制）",
     "specs/general/testing.adoc", "script/check_specs.py",
     "check_local_service_assert_guard",
     "check_local_service_assert_guard 钉住「环境与兼容」里『请求服务须有本机断言』的条文与判据问句（把目标地址换成内网 IP 或域名会不会失败）、断言形态（先解析成地址再判回环、不比字面量、命中即失败、不得静默跳过）、判定标准三条（无断言／只比字面量／以连得上自我豁免）与边界（只管用例侧发出请求的落点、被测代码自身访问外部资源不在此列）、与上条同一处例外，并核三处载体（Java 侧的断言位置与取值来源、调度器识别特征、公开面 README）；可执行的一半在 script/guard/local_service_assert.py（断言件 + 现场自检，用例在本机跑绿即『这条判据在本机成立』的取值）；「那条断言跑起来到底拦不拦得住」属运行时事实"),
    ("写出可能被别人读到的内容时，取自用户或其运行环境的取值一律脱敏（用户贴过来不算授权）",
     "specs/general/desensitize.adoc", "script/check_specs.py",
     "check_test_data_desensitize_guard",
     "check_test_data_desensitize_guard 钉住「脱敏规范」整份判据本体——取值口径（识别→归类→换法：标识名称换同类型虚构值、地址换文档用占位地址、"
     "可落到人的信息优先删掉、凭据只留来源引用、业务与运行事实只保留形态）、判定标准四条、边界；范围（一处真实取值＝一次全量清扫、"
     "『用户提供过不构成授权』、拿不准按敏感处理）；落点（文件/提交信息/平台正文与评论/外发产物，日志与报错写入前掩码、对外响应只给必要字段）；"
     "截图与附件（先核后发），并核各处载体（调度器识别特征、提示词公共片段的复制面、公开面 README、测试规范的一跳引用）与依据行"
     "（ISO/IEC 29100、NIST SP 800-122/800-188、OWASP ASVS 与 Logging Cheat Sheet）；"
     "『这个取值算不算真实环境信息』『这次是不是真换全了』属语义判断，交人/子 agent 复核"),
    ("界面/CSS 的「看着对不对」在开发期落成会失败的判据（组合态为必查维度）",
     "specs/general/verify.adoc", "script/check_specs.py",
     "check_verifiable_ui_guard",
     "check_verifiable_ui_guard 钉住「编译/运行验证」里『可判据的界面检查』的条文与判据对象、"
     "取值三条（程序化断言优先/渲染快照·视觉回归/仅①②取不到才手工走查且截图不作判据）、"
     "覆盖形态四档（状态/组合—含『单个没问题，组合起来有问题』/响应式与主题/无障碍可达）、"
     "判据落点（会重复的写进测试源码、基线须人工确认且不得为过测直接覆盖）、判定标准五条、"
     "边界与依据行；并核加载门、提示词公共片段与公开面 README 同步；"
     "『某条 DOM 断言本机成不成立』『某次快照差异是不是预期的』属运行时事实与语义判断，交人/子 agent 复核"),
    ("验某项功能时的手法取「能出判据的最轻路径」", "specs/general/verify.adoc", "script/check_specs.py",
     "check_lightest_path_guard", "check_lightest_path_guard 钉住「编译/运行验证」里最轻路径的取值、实例、判定标准三条与完整流程的两类例外（被判据的就是那道重流程本身、轻手段实际试过取不到），并核加载门、提示词公共片段与 README 同步；「这一处算不算更轻」「轻手段在本机可不可行」属运行时事实与语义判断"),
    ("需要看显示效果时，取那个目标自身的画面、不接管用户的桌面（不截整屏、不抢焦点）",
     "specs/general/verify.adoc", "script/check_specs.py",
     "check_no_desktop_takeover_guard",
     "check_no_desktop_takeover_guard 钉住「编译/运行验证」里看显示效果时的取证手法（取值四级：能不开界面就不开／界面别落在用户眼前／按窗口-进程取那一个目标的画面且『不在最上层、被盖住也取得到』／可 diff 的视觉快照，"
     "判定标准四条、该走完整流程的两类例外、边界与『调试工具优先、操作电脑是最后一条路』），"
     "并钉住『界面显示的运行形态统一』（无桌面/有无容器都不另立一套标准、按能不能出画面取手段、命令行用无头浏览器取同一判据、容器只是可选载体、不构成第三类例外），核加载门/提示词/README 三处登记；"
     "『这一处能不能离屏取到』『某次是不是真抢了焦点』属运行时事实与语义判断"),
    ("Windows 下不为跑界面而把窗口开到用户眼前（隐藏或后台即可，不抢焦点、不摆到前台）",
     "specs/stack/windows.adoc", "script/check_specs.py",
     "check_windows_window_guard",
     "check_windows_window_guard 钉住「开窗口不得影响正在用这台机器的用户」里『不得把窗口开到用户眼前』（隐藏窗口或后台运行、不从弹窗看结果）与『要画面就按那个目标取、不接管桌面』（不切前台窗口、不动鼠标键盘、被别的窗口盖住也取得到、『隐藏/在后台也能达到目的』为取值边界）、"
     "两类例外（判据就是用户手动操作这条路径本身、隐藏/后台手段实际试过取不到），并核加载门（调度器技术栈层登记 + 识别特征）、提示词公共片段与 README 同步；"
     "「某次启动到底有没有把窗口摆到前台」「隐藏启动在本机这个版本上可不可行」属运行时事实与语义判断"),
    ("review 增量复核：同一 sha 不重审，只审上次复核 sha 之后那一段", "specs/general/review.adoc + specs/platform/cnb.adoc", "script/check_specs.py",
     "check_incremental_review_guard",
     "check_incremental_review_guard 钉两处判据本体：① 通用层「增量复核」一节——**同一个 sha 不重审**（以 commit sha 为对象、不得重打一遍结论）、"
     "**检查面＝`X..Y` 的那一段**且**两处不可省**（接缝处回到 Y 的完整内容上判、不是省判据）、**上一轮结论不作数的四种情形**（被否／未确证／"
     "该 sha 已不在分支历史里／换了承载位置，一律按没审过处理）、**记账落在对象上**（上次复核 sha + 结论；没留证按首次复核）与**不新增平台状态位**、"
     "与「改完即审」的分工（增量不是降档）、存量边界；② 平台层「对象钉定与可追溯」的落点（上次审到哪记在 PR 结论里、查不到按首次复核处理）。"
     "「这一轮到底有没有真的续接上」「上一轮的结论还成不成立」属运行时事实与语义判断，交人/子 agent 复核"),
    ("一个功能的实现跨模块算代码问题、须查出来；重构须处理（不得只记为已发现）", "specs/general/module.adoc + prompts/review.adoc + prompts/refactor.adoc", "script/check_specs.py",
     "check_cross_module_feature_guard",
     "check_cross_module_feature_guard 钉**判据本体**（不是节名，落 `module.adoc`「功能不跨模块」）：『一个功能的实现跨模块属代码问题（L1，必查）』这一定性、四条判定标准（调用方须跨模块各调一遍／"
     "同一份契约两处各有一份完整定义／依赖另一个模块的内部细节／拆开的理由是体量而非职责）、**与「存量不动」的边界**（存量里已经跨模块的功能同样要报）、"
     "**与范围控制的边界**（报出与处置分开、不发动全库改造）、**重构须处理这一形态**（进重构清单并落地、不得只记为已发现）；另核三处落点：字典检索键、"
     "review 提示词的检查面、refactor 提示词的重构清单。"
     "「这一处算不算同一个功能的跨模块实现」「收敛到哪一层才合适」属语义判断，交人/子 agent 复核"),
    ("复发即面：同一处改到第二遍就升级检查（产物须是判据）、反复修改的功能须落可入库的设计基线",
     "specs/general/planning.adoc + specs/general/self-check.adoc + specs/general/doc-design.adoc",
     "script/check_specs.py",
     "check_recurrence_escalation_guard",
     "check_recurrence_escalation_guard 钉『复发即面』的**判据本体**（不是节名）：『改到第二遍即升级检查』（第二遍要改的是这一类事的判据、不是这一处的写法）、"
     "『升级的产物是判据、不是提醒』（一句'下次注意'不改变下次的判定）、『反复修改的功能须自己落可入库的设计基线』（不等用户提、不停在会话与 `tmp/`、"
     "也不写成与代码互抄的第二份说明书）、反向边界（升级不得把面扩成别人的面）与边界（要求变了不算复发，判据是成因是否同一个）；"
     "另核四处落点：自检关口那一问、`doc-design.adoc` 的编写时机、调度器「动手前」一行的识别特征、公开面与台账登记。"
     "「这次算不算第二遍」「成因是不是同一个」「这一遍到底升没升级到判据」属语义判断与运行时事实，交人/子 agent 复核"),
    ("站点正文区的 include 预装配：`PROMPTS.adoc` 承诺「正文区可直接原样复制」，须与渲染实现一致",
     "PROMPTS.adoc + prompts/_common.txt", "script/site-include-check.js",
     "check_site_include_guard",
     "check_site_include_guard 钉的是**装配结果**而不是「源码里有没有那段函数」：把仓库里真实的 `.adoc`"
     "喂进 `index.html` 的展开逻辑（`script/site-include-check.js` 从 index.html 切出真实实现执行、不另写一套），"
     "核三件事——① 展开/填充/取回三个函数都在；② `renderDoc()` 真的把 `fillPrimary(expandIncludes(...))` 的结果交给 "
     "`asciidoctor.convert()`（**本仓库实证**：这段逻辑写完整却一次都没被调用过，页面正文区是十六处 "
     "`Unresolved directive`，而当时 `check_specs` 与 CI 全绿）；③ 三份提示词的装配结果里片段全到位、"
     "`{主侧重}` 已填、题面是一整段（被 include 进来的片段自带同级 `----` 时外层可复制块会从中间截断）。"
     "另一面同样只有跑起来才看得见：**切片与属性支持那几支走不到**（仓库里的写法都规规矩矩），"
     "故逐例喂「孤立 `end::` / 没有该 tag / `lines=` / `tags=` / 取不到片段」并比对输出——"
     "这几支一旦退回旧行为就静默给出**错误内容**（空串、整文展开），比留着原指令更难发现；"
     "第三个面是**取回与失败的口径**：被渲染的那一份须**每次重新取**（把它一并塞进片段缓存后，按 hash "
     "切回同一份文档看到的是上一次的字节）、片段缓存**不跨轮**（主文档是新的、片段还是旧的，页面新旧混拼）、"
     "同一轮里重复引用同一份片段只取一次（与上一条成对，防「干脆不缓存」）、主文档取不到时须把原因带上"
     "（折成一个 null 时网断了会显示成「该文件可能不在本仓库」）、片段取不到**不算整轮失败**（正文照出、"
     "缺的那一处保留原指令）。「渲染出来好不好看」属语义判断，交人/子 agent 复核"),
    ("review 结论的记账形态：固定六列、一句事实、不复述判据原文、总账按三态分栏", "specs/general/review.adoc", "script/check_specs.py",
     "check_verdict_ledger_guard",
     "check_verdict_ledger_guard 钉**列本体与那句『不做什么』**（不是『有没有一节叫记账形态』）：六列逐列在且次序写明（问题／P 级／位置／一句事实／证据／判断）、"
     "**证据须是可核对的取值**（『已确认』不算）、**不复述判据原文**（只写引用坐标）、**总账按三态分栏且与逐行不重复**、汇报口径（『本次未发现问题』是完整结论、"
     "数字须与逐行对得上）、**存量不回改历史行**；另核本仓库三处交付面（提示词 review.adoc、verify.adoc 的三态台账、本条自己的六列）同指一处。"
     "「某条结论写没写清、证据够不够」属语义判断，交人/子 agent 复核"),
    ("验证须覆盖项目全部既定校验手段、验证对象须钉定 commit sha、按需验证不滥验证", "specs/general/verify.adoc", "script/check_specs.py",
     "check_ci_cd_guard", "check_ci_cd_guard 钉住验证侧『验证须覆盖项目的全部既定校验手段（L1，仅限收尾那一次）』『验证对象须钉定 commit sha』『按需验证、不滥验证』三要点；『按需验证』须含五要素（该不该验/没做完就不验/能合就合/能简化就简化只覆盖改动范围/先信已验过的不重复验）"),
    ("子 agent 复核须自带硬超时、到点视为失联并放弃（防任务永久挂起）", "specs/general/collab.adoc", "script/check_specs.py",
     "check_checklist_guard", "check_checklist_guard 钉住『硬超时』『超时的处置』两要点仍在（否则“派了就一直等”重新出现，实证为外部评审卡 1h+ 未回传）"),
    ("子任务强制同 Agent、不得点名外部 Agent/NPC", "specs/general/collab.adoc", "script/check_specs.py",
     "check_delegation_guard", "check_delegation_guard 钉住五处要求的多要素（同 Agent 判据 / 不得点名外部 NPC / 可核对的判定标准 / 同 Agent 不可用时的降级路径 / 优先一次性调用）仍在，并**双向**钉住口径：新口径须在、把外部来源重新放宽的旧口径措辞（备选/次选/(也)可换外部/优先同源）不得复活（含清单概览行与公共侧各落地处，禁止式表述与反例引用除外）"),
    ("语义复核留证须是三态台账（通过 / 未发现问题 / 悬置，不得合并）", "specs/general/verify.adoc", "script/check_specs.py",
     "check_checklist_guard", "check_checklist_guard 钉住『三态』『悬置』两要点仍在"),
    ("验证按改动性质取值（代码类走机械判据、规范类才做三视角与全局核对）", "specs/general/verify.adoc", "script/check_specs.py",
     "check_lifecycle_guard", "check_lifecycle_guard 钉住「验证的适用边界」节、两类改动、唯一判据问句、『不得互串』『取更严的一侧』与『每次验证换干净上下文』"),
    ("规范何时该拆分（默认不拆、三条硬条件、拆后逐项自洽核对）", "specs-project-maintainer/spec-lifecycle.adoc", "script/check_specs.py",
     "check_lifecycle_guard", "check_lifecycle_guard 钉住「一条规范何时该拆分」与「拆分后的自洽核对」两节及三条硬条件、默认不拆、单独过准入九问"),
    ("执行环境能力先自评、无机制走降级路径且不空自评", "specs/general/self-check.adoc", "script/check_specs.py",
     "check_delegation_guard", "check_delegation_guard 钉住『环境能力自评』节仍在（否则环境无清空/无子 agent 时会照抄'已清洁上下文/已委派'）"),
    ("常驻层体积与调度器条目数不得无上限膨胀", "AGENTS_COMMON.adoc", "script/check_specs.py",
     "check_budget_guard", "check_budget_guard 钉住必加载层字节上限与调度器条目数上限"),
    ("节名引用的落点：`xxx.adoc「某节」` 须指向承载该节的那一份", "全部 .adoc（随规范集合维护的文档）", "script/check_specs.py",
     "check_section_ref_landing_guard",
     "check_section_ref_landing_guard 按 `collect_adoc_files` 的**全部 .adoc**逐份核 `文件.adoc「节名」` 形态的引用：被引用的文件存在、但其中没有以该关键词开头的节时，"
     "先在通用编码规范族内找含该节的那一份——找到即报红并给出正确落点（路径与节名各自都在、只是不在同一份里，读者顺着引用找不到判据），找不到则留给 `check_section_refs`（两处不重复报）。"
     "本条治的是**按主题拆族之后逐条各自错**：节搬去同族另一份而引用仍写族入口，别的检查一条都发现不了（本仓库实测：一次拆分里 17 处漏改、2700+ 单测全绿）。"
     "「两条引用是否该合并、节名写得够不够精确」属语义判断，交人/子 agent 复核"),
    ("单个规范文件的软阈值（超线只提醒、不强制拆分）",
     "specs-project-maintainer/spec-lifecycle.adoc「单个规范文件的软阈值」",
     "script/check_specs.py",
     "check_file_size_hint",
     "check_file_size_hint 钉住『超线须有提示』且『**不得**进 errors/退出码』两件事（提醒与硬上限的分界）、"
     "范围边界（常驻层与图书馆不吃本阈值）；"
     "『某个超线的文件到底该归位、该拆、还是确实不拆』属体量/层级的语义判断"),
    ("源码文件不得长成\"什么都往里写\"：一个文件只做一件事、公共部分放别人取得到的位置、超体量提醒线须给出定论、按职责判拆不拆",
     "specs/general/coding.adoc「源码文件的规模」", "script/check_specs.py",
     "check_source_file_scale_guard",
     "check_source_file_scale_guard 钉住「源码文件的规模」节的判据本体十二组要点（一个文件只做一件事与判定标准三条／公共部分放别人取得到的位置／"
     "约 500 行与约 30 KB 的先到者为准提醒线／**超线必须给出定论、不得沉默放过**／须拆三条／不拆的正当形态三条／"
     "按职责切而不按体量切且每份自足／拆完的收口／判定标准五条／存量边界与不得借『文件太大』大改／依据行与取舍归属），"
     "并钉住规则步骤真被接线；**本条只钉要点文本仍在**——"
     "『这个文件到底该不该拆、拆到哪一步』属体量/职责的语义判断"),
    ("提示词主侧重（方向前提）与优先级不得被删/降级", "PROMPTS.adoc", "script/check_specs.py",
     "check_prompts_primary", "check_prompts_primary 钉住 PROMPTS.adoc 主侧重登记、各提示词 primary 声明与 priority-rules 的 L1/L2/L3"),
    ("对外能力的可替换点须有唯一装配点、须有可用默认（接入成本是设计指标）", "specs/general/coding.adoc", "script/check_specs.py",
     "check_abstraction_adoption_guard", "check_abstraction_adoption_guard 钉住「抽象与接入成本」节的两条 L1（唯一装配点、可替换点须有可用默认或显式必填声明）与其判定特征、四条要点齐全、L1/L2 级别标注、依据行在、Spring「配置」侧引用承接"),
    ("既有实现与先例优先（先查项目已有能力与先例，禁止手写原生写法绕过）", "specs/general/coding.adoc", "script/check_specs.py",
     "check_reuse_precedent_guard", "check_reuse_precedent_guard 钉住通用层两条 L1 条文与典型反例（UUID 手写、集合判空手写）、Java 栈 java-syntax.adoc 优先级顺序（项目自有/已引入库须排在 JDK 之前）、java.adoc 的识别特征与 README 同步；『某次编码是否真的先查了先例』"),
    ("跨语言执行脚本须放资源文件夹、扩展名取被调语言的扩展名，且按性能敏感度决定读取时机（不写字符串拼接/模板、热点路径不每次读）", "specs/general/coding.adoc", "script/check_specs.py",
     "check_external_script_guard", "check_external_script_guard 钉住通用层「跨语言执行脚本的落点（资源文件夹，不写字符串拼接/模板）」的四条 L1（落点／扩展名取被调语言，无通用扩展名时取该技术支持的文件形式如 MyBatis 的 `*.xml`／按资源读取后执行／加载时机：性能敏感路径首次读取一次并缓存、需求要求内容可变的不适用缓存）、可逐条核对的判定标准与典型反例、依据行，以及 Java 落点（`sql`/`lua` 放 `src/main/resources/`、Redis 用 `DefaultRedisScript` 按静态常量声明、MyBatis 的 `${}` 白名单、`EVALSHA` 复用）与 Java 侧加载时机、Spring 引用承接、调度器两处登记与 README 同步；『某次编码是否真的把脚本放进了资源文件夹、是否真的只读一次』"),
    ("changelog 的默认动作是不新增、不修改：只在用户本次主动声明时才写、不得自动追加；"
     "未声明时一律不写、不改；声明是例外而非默认（仅当次生效、不得泛化）；"
     "用户要求移除时删指定条目、保留其余与既有版本号不动、不得自造新版本号顶上",
     "specs/general/changelog.adoc「登记时机」", "script/check_specs.py",
     "check_changelog_timing_guard",
     "check_changelog_timing_guard 钉住通用层的默认动作条（变更日志不是自动追加区、默认动作是不新增、不修改／只在用户本次主动声明时才写、不得自动追加／声明是例外而非默认、仅当次生效、不得泛化）"
     "、未声明的越界形态（未提到该文件／只要求更新文档或 README／只说『改动了什么』／只要求『调整项目规范』）"
     "、顺手补一条、规范文件变更不入变更日志、用户要求移除时的处置（删指定条目、既有版本号不动、不得自造新版本号顶上，含防『同版本号换个说法记一遍』）"
     "以及与抓手登记；『某次是否真的自行新增或改写了条目、用户声明到底成不成立』"
     "属运行时行为与语义判断（提交内容与评论记录），机械无法判定"),
    ("变更日志默认不动须在**读入端**可见：公共片段 `env-guard` 的专用口径写明禁令、"
     "每个提示词注入该片段且读入说明提到「变更日志」、本仓库落点写明**本仓库没有任何例外**",
     "prompts/_common.txt + prompts/ + AGENTS.adoc", "script/check_specs.py",
     "check_changelog_timing_prompt_guard",
     "check_changelog_timing_prompt_guard 钉住 `AGENTS.adoc` 的『登记时机』回指、"
     "『本仓库没有任何例外』与『有没有得到这条指令』（缺前者则口子重新打开，每一轮都能自认该记一条；"
     "缺后者则『例外』只剩一个名字、按自己的理由往里装）；片段与提示词那两半由 `check_env_marker_guard` 核"
     "（专用口径含 `CHANGELOG.*`、每个提示词读入说明提到「变更日志」）。"
     "**本仓库实证**：判据本体、公共片段、专用防线三处都在，条目仍被自行追加——"
     "平台按评论唤起时执行者读到的是提示词的读入清单，清单里没有这条；"
     "用户后续口径『changelog 修改只有一种情况下，那就是人工主动声明，不管是什么原因』，"
     "故原先『维护这套规范集合自身的对外变更』那条例外已撤。"
     "『这次到底有没有得到用户声明』属运行时事实"),
    ("规范保持通用（规则与实例分离）：本仓库默认不写实例——用户原话、本机路径、`tmp/` 文件名、轮次与日期、内部代号"
     "一律不进规范文件、公共内容与提示词；实例只登记在图书馆（`library/adoption.adoc`／`library/sources.adoc`）",
     "AGENTS.adoc「规范组织与自身重构（本仓库落点）」", "script/check_specs.py",
     "check_rule_instance_separation_guard",
     "check_rule_instance_separation_guard 钉住本仓库该条（**规范保持通用**／默认动作是「不写」／实例的登记落点／失效形态与出处）"
     "与它在 check_effective 的登记"),
    ("规则以对象定义、不给具体操作：写规范时只定义「是什么、取什么值」（取值写成带占位符的形态，如 `mvn -T <核心数>`），"
     "「这个量怎么得到」属执行动作、不进规范；新增、修复、review 三类动作都按此判定，例外只在按定义做不出唯一动作时开口",
     "specs-project-maintainer/spec-lifecycle.adoc「以对象定义规则、不给具体操作」", "script/check_specs.py",
     "check_declarative_rule_guard",
     "check_declarative_rule_guard 钉住本条判据本体（定义与取法的分界／只定义取值不定义取法含三条判定标准／"
     "兜底不写具体写法／例外只在有歧义时开口／生效面为新增·修复·review／抽掉专有名词的判定标准／依据行），"
     "并核两处已按新口径收敛的落点（`specs/stack/maven.adoc` 与 `prompts/_common.txt` 的 `build-parallel` 片段）；"
     "『某条新写的规则里到底算不算多写了取法』"),
    ("Java 序列化：已实现 `Serializable` 的类型须显式声明 `serialVersionUID`（缺省 `1L`）、局部变量优先 `val`、链式调用一律换行",
     "specs/stack/java.adoc「序列化（`Serializable`）」+ specs/general/coding.adoc「表达式与调用写法」",
     "script/check_specs.py",
     "check_java_serial_guard",
     "check_java_serial_guard 钉住三处判据本体（不是轴名——只核『这几节在不在』属防线空转）：① 序列化——已声明实现 `Serializable` 的类型**必须显式声明** `serialVersionUID`（含父类已实现）、`lombok.config` 实时取值、缺省 `1L`、`@Serial`（JDK 14+）、**不得为未实现者补字段或顺手加 `implements Serializable`**、不得以抑制代替显式声明、判定标准与存量口径、依据行含『1L 属本集合取值』；② 局部变量——**优先 `val`、确实可变才 `var`**（`var` 是例外档不是并列选项）、用 `var` 却没重新赋值即违规、例外只认两类**实测形态**（编译直接报错／编译通过但泛型实参丢失）、`void` 表达式写明「不构成例外」（无可退的显式类型），并明写「不属例外」的一侧、未引入 lombok 时按 `var` 兜底、字段不得使用、依据与『属本集合取值』定性；③ 链式调用——**一律换行、长度不是判据**、同行两处及以上环节即违规、例外、只改形态不改语义的边界、依据与『严于通行风格（按行宽）』定性；并钉调度器三处识别特征（含通用层『所有语言』）与图书馆两处依据落点。**本条防的不是『没写规则』而是『写了规则却仍留裁量点』**——裁量点（要不要加 UID / `val` 还是 `var` / 多短算短）留给临场发挥时，同一项目里会并存两种形态；『某个类该不该算已实现 `Serializable`、某条链是否真的拆到了每一环节』"),
    ("不得新增只做条件取值的方法（没有现成工具方法就加一个通用方法、不就地抽专用方法）",
     "specs/general/coding.adoc「表达式与调用写法」+ specs/stack/java-syntax.adoc「工具类使用约定」",
     "script/check_specs.py",
     "check_ternary_extraction_guard",
     "check_ternary_extraction_guard 按**条目/行自己的正文**核（不是整节）：它与相邻的「三元表达式为最低优先级」「判空/默认值兜底优先用工具方法」在同节相邻、字样相近，按整节核时会把抽走的要点兜住。"
     "钉住三处判据本体：① 新条「不得新增只做条件取值的方法」——**不得让方法体只剩一处条件取值**、核心理由（没有自己的语义）、判定标准三条（含『把本条读成禁止所有取值方法』的反面）、"
     "例外与边界（已有先例／先加通用工具方法／响应式管线）与存量边界（既有此类方法不视为违规、不告警、不发动全库改造）；"
     "② 相邻条「判空/默认值兜底优先用工具方法」的去向——**没有现成工具方法时的去处是加一个通用工具方法、而不是就地抽专用方法**及其判定标准、例外、『本集合取舍』定性与依据名；"
     "③ Java 落点（`java-syntax.adoc`）——现成入口（hutool 三个方法）+ 补通用方法的落点是项目自有工具类。"
     "**本条防的不是『没写规则』而是『写了规则却仍留裁量点』**——『某个方法算不算只做条件取值』『该处是否已有先例』"),
    ("弃用类/API 一律改用替代者（替代者优先取升级类/同名新类），且默认不动依赖与版本",
     "specs/general/coding.adoc「警告与弃用」+ specs/general/dependency.adoc「升级与废弃」",
     "script/check_specs.py",
     "check_deprecated_api_guard",
     "check_deprecated_api_guard 钉住两处**同向**落点的判据本体（不是轴名——只核『警告与弃用』这一节在不在属防线空转）："
     "① 代码侧 `coding.adoc`——**不得使用被弃用的类/API、须改用替代者**（标识弃用的形态：`@Deprecated`/`deprecated`/文档标注废弃）、"
     "**替代者优先取升级后的新类、或同名新类**、判定标准三条（直接使用弃用者／以『旧写法也能跑』自我豁免／替代者选成同类弃用者）、"
     "例外（替代者在依赖面内不存在时写明理由保持原状）与 **『默认不调整依赖、也不动依赖版本』**；"
     "② 依赖侧 `dependency.adoc`——**弃用迁移默认不动依赖面**并回指 `coding.adoc`、判定标准（改动里出现依赖清单/版本变化却未走升级流程即违规）；"
     "另**单独拦**『存量条（内部弃用不迁移）未写明不构成对新代码的豁免』——两条同处一节，后条抵消前条是最易发生的读法。"
     "**本条防的不是『没写规则』而是『替代者取向被抽掉、或借迁移顺手改依赖版本』**——"
     "『某个类算不算被弃用、某个替代者是否等价』"),
    ("Java 字段接口只加 get、不加 set（只约束接口；下游可能加 `@Accessors(chain = true)`，接口里的 setter 会让下游编译不过）",
     "specs/stack/java.adoc「编码」", "script/check_specs.py",
     "check_java_interface_accessor_guard",
     "check_java_interface_accessor_guard 钉住 Java 栈「编码」的**判据本体**（不是轴名——只核『这一节在不在』属防线空转）：**只约束接口**（`interface` 与「类不适用本条」须同现——判定面被放大到类上会把正常的 lombok setter 判红）、**允许 get / 禁止 set** 两侧、**理由与后果**（下游可能加 `@Accessors(chain = true)` ⇒ **编译不过**——缺则读者不知道要防什么，遇到『接口不加 set 怎么写入』会把 setter 补回去）、**判定标准四条**（接口里声明了 set，含接口上的 lombok 访问器注解 / 以『没法写入』为由补 setter 而未走主动声明 / 自我豁免）、**存量口径**（用户点名『已经有的不管，也不告警』：不视违规、不告警、不整改、随动迁移）、**豁免面与范围**（除非主动声明、仅对该处生效、不得泛化）与依据行，并反向钉住通用层不得出现框架专名 `@Accessors`、技术栈层是判据的唯一落点；另钉调度器识别特征、README 同步与图书馆两处落点。**本条防的不是『没写规则』而是『判定面被放大或理由被抽掉』**——『某个接口算不算字段接口』"),
    ("Java 数据对象模板：新建时整段照抄；补注解时已提交的类默认不加 `@Accessors`、无参不加 `@AllArgsConstructor`、集合默认加 `@Singular`（review 不查存量缺注解属全局口径）",
     "specs/stack/java.adoc「编码」+ templates/java-object.adoc（模板文件）", "script/check_specs.py",
     "check_java_object_template_guard",
     "check_java_object_template_guard 钉住两处结构：① **模板文件** `templates/java-object.adoc`（**模板、不是规范文件**——"
     "『要么不读、要么整份读完』的整段清单）须写明自身定位与触发特征（『没有以上目的时不加载』）、五项注解齐备、"
     "**三条照抄约定各自回指判据本体**（取值只列一次、理由与判定标准只在 `specs/stack/java.adoc`「编码」写一份："
     "模板文件自称『不重复那些判据』，在此再抄一份即第二真源；**两档生效面取值与依据行亦只回指、不复述**）；"
     "② **判据本体**在 `specs/stack/java.adoc`「编码」的『数据对象模板』条**自己的正文里**，本条承载三处取值的取值/机制/判定标准，"
     "**以及 review 回指**（『review 不查存量缺注解』已升为全局口径——`specs/general/review.adoc`「review 的默认检查面」，判据本体与模板侧只留一行回指；缺则该边界无从找到真源）；"
     "**核对面须防兜底**：按整份文件核时同文件相邻条目的同样字样会兜住缺项、按整条 bullet 核时同一 bullet 末尾的"
     "依据行会兜住清单缺项——故取『条目正文』与『清单句』两级（`bullet_tokens` 的 `anchor`/`until`）；"
     "**模板侧另有反向核对**（`file_forbidden`）：机制、判定标准、取舍声明与两档生效面取值**不得**在模板侧再抄一份；"
     "③ 加载门（调度器技术栈层登记 + 识别特征）与 README 目录说明（须写条目名 + 『模板文件、非规范文件』，只留子串会被路径兜住）。"
     "**本条防的是『模板文件被并回规范』『判据本体被抽走只剩一份清单』『取值在模板侧另抄一份』三种失效**"),
    ("能用现有依赖（含间接依赖）满足时不新增直接依赖；间接依赖带入的库可直接使用",
     "specs/general/dependency.adoc「引入依赖」+ specs/stack/maven.adoc、specs/stack/gradle.adoc 的「依赖」",
     "script/check_specs.py",
     "check_dependency_direct_add_guard",
     "check_dependency_direct_add_guard 钉住**判据本体**（不是节名）：条文与 L1、判定标准三条"
     "（含『找不到这个类是从哪来的』这一形态）、三档例外（**要钉版本→落版本约束而不是多一条声明**、"
     "传递路径可能失效、对外编译期契约）与『为什么默认不新增』，反向口径（**间接依赖带入的库可以直接使用**，"
     "本条不是『没声明就不许用』），两份栈文件的载体条**回指通用层、不复述**，旧口径"
     "（『传递依赖不直接使用』『传递依赖已满足时不显式声明』）**不得写回**，以及依据两侧"
     "（`library/sources.adoc` 的 Maven 官方原文——它给的是**相反**建议；`library/adoption.adoc` 的本站取舍与同义性差异）。"
     "**本条防的不是『没写规则』而是『规则被读成官方建议』**——官方恰恰主张显式声明直接使用的依赖，"
     "本集合按用户口径取更严一侧，依据两侧缺一处读者就分不清它是不是官方要求；"
     "『这次新增的那条依赖，其能力是不是现有依赖面里已有』属运行时事实（要解析依赖树），交人/子 agent 复核"),
    ("构建期命令与工具须经依赖声明保证可用（不得依赖 7-zip 一类手动安装的第三方软件）",
     "specs/general/dependency.adoc「构建期命令与工具的可用性」+ AGENTS_COMMON.adoc、README.adoc",
     "script/check_specs.py",
     "check_build_tool_dependency_guard",
     "check_build_tool_dependency_guard 钉住**判据本体**（不是节名）：条文与 L1（工具须作为依赖或由构建工具声明式获取、不得依赖手动安装未纳入声明的第三方软件）、三条判定标准（未出现在依赖清单/构建声明的外部命令、只在部分平台可用或须人工下载放路径、以本机能跑代替声明保证）、下载渠道例外的条件（稳定渠道 + 约定位置 + 写明跨端保证，只写『先装某软件』不算理由）、依据行与本集合取舍定性，以及加载门（调度器识别特征）与公开面 README 的登记。**本条防的是『本机装了能跑』的假绿**——工具不在依赖声明里，换端即失败而本机全绿；『某工具是否有包依赖形态、某下载渠道是否可靠』属运行时事实与语义判断，交人/子 agent 复核"),
    ("项目已有构建脚本时以其为唯一入口、脚本有问题就地修（存在 build.bat/build.sh 即强制走它、报错就地修不得绕过）",
     "specs/general/build.adoc「项目已有构建脚本时以其为唯一入口」+ specs/core/execution.adoc、AGENTS_COMMON.adoc、README.adoc",
     "script/check_specs.py",
     "check_build_script_guard",
     "check_build_script_guard 钉住**判据本体**（不是节名）：条文与 L1（存在约定构建脚本时一切构建强制走它、不得绕开手敲等价命令或另起第二套）、失败就修不绕过（脚本报错修脚本及其同组配置/依赖/工具、不得换命令把失败藏起来）、两条判定标准、两类例外（根本没有脚本退回宽口径、诊断绕行但结论须回脚本复核）与依据行及本集合取舍定性；另核 `specs/core/execution.adoc`「命令执行」的最短回指、调度器构建行的识别特征与公开面 README 的登记，以及依据两侧（`library/sources.adoc` 只给方向未点名该类对象、`library/adoption.adoc` 本站取舍）。**本条防的是绕开脚本手敲命令的本机假绿、脚本一报错就被绕过把真实问题藏起来**——原「命令执行」只有宽建议，没有强制档与『失败就修』；『某项目到底算不算有约定构建脚本、某次构建是不是真走了它』属运行时事实与语义判断，交人/子 agent 复核"),
    ("记录只落项目文档，不进任何『记忆』类载体（项目记忆/临时记忆/长期记忆/其他类型）",
     "specs/general/doc.adoc「注释与文档」+ specs/general/context.adoc、AGENTS_COMMON.adoc、prompts/_common.txt、README.adoc",
     "script/check_specs.py",
     "check_no_memory_store_guard",
     "check_no_memory_store_guard 钉住**判据本体**（不是节名）：落点写死成**项目自身**、"
     "点名的载体类型含『其他类型』（只拦三个名字时换个名目——知识库/长期存储/自定义指令——就绕过）、"
     "三条判定标准（只存在于记忆类载体里、以『已经记住了』为由不写文档、把它当成比项目文档更权威的真源）、"
     "边界（管落点、不禁用其存在；会话上下文与 `tmp/` 本来就不是持久落点）、"
     "为什么只能是项目（换机器/账号/工具即取不到、读的人手里只有这个项目）与依据行；"
     "另核四处承接面：`specs/general/context.adoc`「结论交给持久文档与规范」的同口径一句、"
     "调度器识别特征、提示词公共片段（会被复制到未知项目执行）、公开面 README。"
     "**本条防的是『看起来已经留档了』**——『已记进记忆里』会让写的人以为已交付，"
     "而项目里查不到任何东西；『这次到底记没记进记忆类载体、项目里那一份算不算数』"
     "属运行时事实与语义判断，交人/子 agent 复核"),
    ("交付汇报须真的送到发起人手里（写了汇报 ≠ 发出去了）",
     "prompts/_common.txt 的 `delivery` 片段 + specs/platform/cnb.adoc「评论唤起新实例」",
     "script/check_specs.py",
     "check_report_delivery_guard",
     "check_report_delivery_guard 钉住**两处各一半**：通用侧 `delivery` 片段须写明『写了汇报』不等于"
     "『发出去』、平台上**必须在该任务单下新增一条评论**、**判据是这条评论发出去没有**、有改动却没评论"
     "按**没有交付**判；平台层须有对称的回程条（送达形态**只有一个**、执行者自己的输出与会话自述与"
     "提交说明**都不算送达**、三条判定标准、与「不得以评论派发唤起自己」的分工、内容口径回指交付片段）。"
     "**本条防的是『写了但没发』**——本仓库实证：一轮任务改动做完、校验全绿、`git push` 也推了，"
     "任务单下**一条新评论都没有**，发起人只能追问『你的结果回复到哪里了』；"
     "『这次到底发没发那条评论、发的内容算不算汇报、评论与推送的先后』属运行时事实与语义判断，交人/子 agent 复核；本轮扩面：再钉**评论时机**——先全部完成、再发那条唯一的收尾评论、最后才 `git push`，平台层与交付片段两处同口径，禁未完成就发过程评论/一次两条/先推后评，唯一例外『必须停下确认』；"
     "本轮再扩面（第二次纠正『一条输出』主题，升到**渠道面**）：再钉**一条任务结论只走一个投放渠道**——普通评论/`submit-review` 评审结论/行级评论/`@` 点名评论**都算渠道**，一次执行**跨投放渠道合计只发一条**，不得同一结论两渠道各发一遍；"
     "本仓库实证：一次 review 任务既提交了 `submit-review` 评审结论、又发了内容相同的 PR 评论，发起人收到两条——根因是旧口径按『评论』计数、评审结论不算评论；"
     "「评论语言」管语言与理由、本条管发几条走哪个通道，互不替代"),
    ("Maven 未配置过仓库/镜像且外网出口 IP 在中国大陆时，须用指定中央仓库",
     "specs/stack/maven.adoc",
     "script/check_specs.py",
     "check_maven_mirror_guard",
     "check_maven_mirror_guard 钉住该节仍在、指定仓库地址、**触发前提**（未配置过 Maven 仓库/镜像"
     "**且**外网出口 IP 在中国大陆——两半缺一即等于放行，只写『未配置过才做』会被读成无条件）、"
     "优先用该仓库、换源边界（**仅当它不可用**才可改用**在境内**的其他镜像站——该限定缺位即等于放行境外源）"
     "与『已配置过即不做』；配置方式不在本规范约定（按 Maven 官方机制自行完成），"
     "**实际是否真的用上了该仓库**属引用方运行时事实（构建日志与环境配置，本仓库不可见）"),
    ("Maven 既有的构建并行度配置以配置为准，没配过时默认按核心数启用多线程构建（取值以命令行参数形态显式传）",
     "specs/stack/maven.adoc「构建并行度」",
     "script/check_specs.py",
     "check_maven_parallel_guard",
     "check_maven_parallel_guard 钉住该节仍在、默认值口径（没配过就默认开 `-T`、**取值按当前构建设备的核心数**"
     "——**不得写死 `-T 1C`**，`C` 是 core multiplied、不必然等于当前设备核心数）、"
     "既有配置优先（`.mvn/maven.config` 为项目级落点、不得覆盖不得重复追加；命令行总是在项目配置文件之后生效，"
     "故再传一次 `-T` 即覆盖）、**取值必须以命令行参数形态显式传**（不得改用 `MAVEN_OPTS` 一类环境变量载体）、并行只到模块粒度、"
     "构建并行与测试并行是两件事（`forkCount`/`reuseForks` 显式写）与依据名，"
     "以及三处落点（调度器识别特征、图书馆官方原文与本站取舍、提示词公共片段 `build-parallel` 与两个提示词的引入）"
     "——缺『以配置为准』这一半时执行者会去改引用方的构建配置（用户点名要防的一面）；"
     "**『某次构建到底有没有真的并行、取了几核』属引用方运行时事实（构建日志与命令，本仓库不可见）**"),
    ("性能测试：测量须可核对（离散度与样本量、公平比较、计时区间与消费结果）、记录须有落点（方案组合与成绩、优化日志、瓶颈归因与方向、迭代至收敛）",
     "specs/general/testing.adoc「性能测试」「测试用例性能」",
     "script/check_specs.py",
     "check_performance_guard",
     "check_performance_guard 钉住该节仍在、测量那一半（对比测试含当前实现作基准／排除初始化干扰／测量口径可核对／"
     "至少 3 次有效采样并报离散度且差异小于离散度视为无显著差异／公平比较／计时区间与消费结果／按性能敏感度判定是否要做）、"
     "记录那一半（落点／每次运行的必留证据四项／成绩取数与方案组合矩阵／优化日志／只记结果不记过程／闭环迭代至收敛／"
     "瓶颈归因与方向／结论落点与时效／优化不得改变行为）与两处落点（调度器加载项与识别特征、Java 栈的承载与执行边界）、"
     "以及图书馆依据主题 library/performance.adoc（JMH 与 ISO 编号＋本站取舍的分界锚点）；"
     "另钉「测试用例性能」节：贯穿全流程的检测动作（设计→编写→执行→文档，缺任一阶段即未达成）、"
     "逐阶段检测表、执行期取值来源与文档期落点、与被测对象性能测试的分工；"
     "**本条只钉要点文本仍在**——『某次测试到底采了几次、成绩是不是真的可复现、有没有真的回头复测瓶颈、"
     "某套用例到底有没有在执行期取到耗时统计』属运行时事实与语义判断"
     ""),
    ("代码质量（新产出即高质）：十项逐条自检须可判定（坏味道/职责与嵌套/命名/可读性/失败与边界/资源/并发/性能退化/测试与文档/交付前自检）",
     "specs/general/coding.adoc「代码质量（新产出即高质）」",
     "script/check_specs.py",
     "check_quality_guard",
     "check_quality_guard 钉住该节仍在、十项要点与判定标准、存量边界与依据行，以及调度器识别特征与图书馆依据主题 library/quality.adoc（坏味道与可读性依据＋同义性差异与取样状态）；"
     "「失败与边界」那一项的**条件例外**（`Enum.valueOf` 一类查找式 API 允许空 `catch`：准入三条 + 两类扩大方向的排除）另由 `check_java_enum_valueof_catch_guard` 逐条钉住（判据本体在本条、Java 落点与加载门在那边）；"
     "**本条只钉要点文本仍在**——『某次交付的代码质量到底过不过』"),
    ("生成效率：先定完成判据、一次做对做完、延后验证一次到位、失败一次查根因、按需读取、不重做已做完的事",
     "specs/general/context.adoc「生成效率（同等质量下最少往返）」",
     "script/check_specs.py",
     "check_generation_efficiency_guard",
     "check_generation_efficiency_guard 钉住该节仍在、十条要点与其判定标准（含『本轮交付之后是否需要再改同一批文件』的运行判据）、"
     "**边界条『效率不得越过质量』**与调度器识别特征；"
     "**本条只钉要点文本仍在**——『某次任务到底跑了几轮、有没有把可合并的动作拆开、有没有靠重试撞对』"),
    ("token 纪律：利用率与节省不是一回事；输入须被用到、约束放外部、少复述多引用、不重复读贴、只记结论与取值；以不损害功能完整性/代码质量/验证完整为前提",
     "specs/general/context.adoc「token 纪律（提高利用率与节省开销）」",
     "script/check_specs.py",
     "check_generation_efficiency_guard",
     "check_generation_efficiency_guard 钉住该节仍在、概念区分的三句（不是一回事／手段大幅重叠／两者的取向）、"
     "利用率判据（答不出用途即无效输入）、约束放外部、少复述多引用、不重复读贴、只记结论与取值，"
     "**以及边界条『三件事不得为省 token 让步』（功能完整性／代码质量／验证完整）**与『不设必须量化 token 的要求』；"
     "**本条只钉要点文本仍在**——『某次任务有没有为省 token 少给信息、有没有复述已知内容』属产物内容与运行时行为"),
    ("改动后的 review：每次改动都在同一轮内复核一次（按改动性质取值；规范类按五件事）",
     "specs/general/review.adoc「改动后的 review（每次改完都得复核一次）」",
     "script/check_specs.py",
     "check_after_change_review_guard",
     "check_after_change_review_guard 钉住该节仍在、『每次』与『按性质取值』、改完即审的固定动作（跑机械手段／比基线／核原话／留证）、"
     "『规范类改动不得只跑机械手段』与复核者不可用时的处置，以及依据行（IEEE 1028 / ISO 10007）；"
     "**本条只钉要点文本仍在**——『某次改动到底有没有复核、跑没跑机械手段』"),
    ("review 的默认检查面：只查问题（代码/文档/用例三类）、存量不动随动迁移、唯一例外是主动声明（用户点名）",
     "specs/general/review.adoc「review 的默认检查面（只查问题，不动存量）」", "script/check_specs.py",
     "check_default_review_scope_guard",
     "check_default_review_scope_guard 钉住**判据本体**三组要点（默认检查面 L1：三类问题清单 + 其余取向性要求对存量默认不查不报不整改／存量不动随动迁移、review 不得据此提出问题／唯一例外是主动声明且仅当次生效不得泛化），"
     "并钉两处**既有单项豁免已收敛为回指**——`specs/stack/java.adoc`「数据对象模板」与 `specs/general/coding.adoc`「成员与方法次序」各留一行指向全局真源，且旧单项措辞（review 不得据此提出问题／review 不是第三个生效面等）不得在原处复活（防第二真源）。"
     "『某条意见算不算取向性要求的缺失』『用户的声明算不算主动声明』"),
    ("review 时的干净子 agent 复核：强制开干净上下文、通道先实测后派发（用户点名）",
     "specs/general/review.adoc「review 时的干净子 agent 复核（强制）」", "script/check_specs.py",
     "check_clean_subagent_review_guard",
     "check_clean_subagent_review_guard 钉住该节自己的正文（不是整份文件：同文件的「改动后的 review」一节含同样字样，按整份文件核会把抽走的要点兜住）：强制用与执行者相同的 Agent + 上下文干净（改动方不得以自己那次执行充当复核的上下文）／通道先实测后派发（取不到按不成立、可执行性与『不承载本次会话上下文』两条判据、对象钉定）／派发优先一次性·边界明确·可超时·不带工具、每次换一次干净上下文／硬超时与到点处置／不得换外部来源／降级路径（本人串行 + 标独立性边界或标悬置）／三态留证与『实际读到的上下文范围』（逐态取值回指 verify.adoc、不在本处重抄）；"
     "另钉三处入口与一处放宽形态不得复活（『复用上一次复核用过的上下文』禁止出现在许可语态里）；**本条只钉要点文本仍在**——『这次到底有没有真开一次干净上下文、是不是沿用本次会话结论充当复核』属运行时事实与语义判断"),
    ("优化公共规范：命令照现行判据把公共规范全文过一遍、收敛冗余与无效内容（只对本项目生效 + 全项目范围含命令本身 + 八类扫描面 + 固定顺序 + 只减冗余不改规则）",
     "prompts/spec-refine.adoc「本项目任务提示词：优化公共规范」",
     "script/check_specs.py",
     "check_spec_optimize_guard",
     "check_spec_optimize_guard 钉住**判据本体**五组要点（边界的两个方向「内容不减少优先于删冗余」「只减冗余、不改规则」「判不准是否重复的一律保留」／固定顺序「先判归属→再判层级→再判重复→最后压缩表述」与「默认不拆」／**逐处核内容未减少**且**不得只看轴名是否齐全**／「判据一律取现成的、本命令不新立」与五处判据落点名（规范集合自身重构、条目准入与定级、精炼性、信息密度、数据字典）／主侧重与扫描步**只扫不改**）、**适用面两组**（只对本项目生效且不复制到其他项目／自定分类的边界）与 **`tmp/` 降级**一组，"
     "另钉四处**加载门与真源**（`PROMPTS.adoc` 登记表的四列与**三者分工**、`README.adoc` 目录说明、维护方自查层「规范集合的自身重构」的**触发面**含「用户声明的一次全库收敛」、通用层里**「冗余」**这个词的承载处）；"
     "**本条只钉要点文本仍在**——「某次优化到底删掉了什么、被判为重复的是不是真的重复、逐处核下来的对照清单对不对」属语义判断，交人/子 agent 复核"),
    ("变更编号只出现在提交信息里：Issue / 合并请求的编号不得出现在项目内容中（唯一例外是变更日志）",
     "specs/general/git.adoc「提交信息」",
     "script/check_specs.py",
     "check_change_number_scope_guard",
     "check_change_number_scope_guard 钉住**判据本体**四组要点（「编号只允许出现在提交信息中、不得出现在项目内容里」＋变更日志是唯一例外／**项目内容**的范围（规范、文档与说明、代码与注释、脚本与规则数据、配置、站点与模板）／判定标准三条（本平台编号形态 ／ 以「某项目的 #N」引用外部仓库的编号 ／ 拿编号顶替来由的表述）／边界「编号即内容本身的载体」的例外）；"
     "**机械侧另做项目内容的全文扫描**（扫描面与形态表外置在规则数据 `script/specs-rules/git/`：`scan_prefixes` / `scan_root_files` / `scan_suffixes` / `exempt_files` / `allow_patterns` / `number_patterns`——变更日志豁免、标准名里的编号（`PKCS #5`）与防线清单序号放行）；"
     "**本条只钉「项目内容里没有变更编号」这一件可机械核对的事实**——复核条目见 `script/check_specs.py` 的 `GUARD_CHECK_LIMITS`"),
    ("精炼性：同一描述只写一处（重复面是必查项、收敛形态、与内容不减少的边界）",
     "specs/general/review.adoc「精炼性（同一描述只写一处）」+ prompts/_common.txt `delivery` 片段",
     "script/check_specs.py",
     "check_refinement_guard",
     "check_refinement_guard 钉住**判据本体**七组要点（重复面是必查项 L1 且与『没查过』分得清／判定标准『以完整表述出现』『改一处要记得改 N 处』／收敛形态『一处完整定义 + 其余位置只留一行引用』／与 P3 的边界『删的只能是重复表述、须留下可达的引用、无法确定的一律保留』／两类不得被当成重复收敛（最高关注项与其引用、各自的承接）／篇幅与重复是两件事／依据行 ISO 10007 与 ISO/IEC/IEEE 29148），并钉住**两处动作落点**——① 改完即审的固定动作里要真的核重复面（否则精炼性于每次改动都不生效）② 提示词公共片段 `delivery` 的「重复面的处理」（review/refactor 两个提示词都 include，一处维护两处生效）；"
     "**机械抓手两道**（都在 `script/specs-rules/duplicate/`，阈值与例外理由写在规则数据里）：`check_duplicate_scan_guard`（逐字重复扫描——全仓逐字重合超阈值即报红，**是下界**）与 `check_pointer_no_verbatim_guard`（**自称回指的行不得同时复述取值**——补前者的下界：阈值 40 只报『长度极显著』的重合，而回指句顺手抄取值的公共子串常只有二十几字，前者核不出来。**被指文件不限于 `.adoc`**：回指的落点还可能是随规范分发的脚本/入口/规则数据（`.py`/`.sh`/`.bat`/`.cmd`/`.ps1`/`.toml`）与提示词片段（`.txt`）——原实现只抽 `*.adoc`，指向脚本头部的回指**整类漏检**（本轮实证：`AGENTS_COMMON.adoc` 一行自称『本节不复述』却把 `script/fetch-specs.py` 头部的退出码语义逐字抄了 35 字，全绿）；正当重合按规则数据豁免并注明理由——防线清单与它描述的那份规则数据之间逐字重合是该层预期形态（`exclude_refs`）、自足提示词内联的装配判据属必要重复（`ignore`））；"
     "**本条只钉要点文本仍在**——『这次到底查了几处、收敛了哪些、有没有把必要内容当重复删掉』"),
    ("信息密度：每句须承载（与「精炼性」的分工、判定标准、与 P3 的边界、适用面、依据行）",
     "specs/general/doc.adoc「信息密度（每句须承载）」+ library/sources.adoc「GB/T 7713 系列」",
     "script/check_specs.py",
     "check_info_density_guard",
     "check_info_density_guard 钉住**判据本体**七组要点（与「精炼性」的分工『同一描述有几处』对照『单处里有多少句是废话』且明写『仍可能通篇是废话』／每一句都要有承载 L2 含四条判定标准『复述·空话·同义反复·可有可无的铺垫』／限定语不得降格为表意不明／与 P3 的边界『内容不减少优先』『只有这一句没有承载才是』『压成口号属违反 P3』／适用面『不适用于代码与测试断言』／存量随动迁移／依据行 GB/T 7713.2-2022、GB/T 7713.1-2025、ISO/IEC Directives Part 2、ISO/IEC/IEEE 29148），并钉住**两处入口互引**（`doc.adoc`「简洁」条正文里那半句、`review.adoc`「精炼性」的『与「信息密度」的分工』一行——只核节名不核这半句属防线空转）与**图书馆依据落点**（`library/sources.adoc` 的 GB/T 7713 系列主题段须含标准号、『已废止』换版关系与『同义性』取舍面）；"
     "**本条只钉要点文本仍在**——『某次产出里到底有没有废话』"),
    ("SQL 不得写进宿主语言代码注解（禁止 `@Select` 一族，字符串模板须四条同时成立才可用）",
     "specs/general/sql.adoc「SQL 写法」（两条 bullet：禁止面 + 字符串模板例外；Java 落点与加载门在栈文件与调度器）",
     "script/check_specs.py",
     "check_sql_annotation_binding_guard",
     "check_sql_annotation_binding_guard 钉住**判据本体**六组要点（禁止面（L1，点名 `org.apache.ibatis.annotations.Select`、一律禁止）／禁止的理由与 `*.xml` 落点／判定标准／字符串模板例外须同时成立四条且『例外而非默认』／四条取值（原生支持、`#{` 预编译占位符、文本带库名、映射文件优先）／例外侧判定标准与反向越界／依据行含取舍归属）、**Java 落点**（`specs/stack/java.adoc`「跨语言执行脚本（SQL / Lua 等）」须点名禁止面与 `\`*.xml\``、并一跳引用真源）与**加载门**（调度器「写/改 SQL」识别特征含『代码注解』『字符串模板』）；"
     "**本条只钉要点文本仍在**——「某处算不算把取值拼进了 SQL 文本」「某语言是否原生支持字符串模板」"),
    ("分发产物的体积与按需加载（体积哨兵响了消成因不调上限、按需加载、可达依赖须可静态消除、派生件与本体同一构建步骤、前端载体）",
     "specs/general/coding.adoc（「警告与弃用」的跨语言那一条 + 「分发产物的体积与按需加载」整节）+ specs/stack/web.adoc（只给前端载体、回指唯一真源）",
     "script/check_specs.py",
     "check_bundle_size_guard",
     "check_bundle_size_guard 钉住**判据本体**十二组要点（体积上限是质量哨兵／不得调高上限、含两条判定标准／成因按序判三类／唯一可调情形＝取值定错且须给可核对依据／边界不整类关闭／按需加载的取值形态与判定标准／可达依赖须可静态消除且**判据取形态、不取体积**／公共部分只留一处／**派生件与本体同处一个构建步骤、同属一个构建产物**（同一次构建里产出、同一个构建产物的两个组成、不由人工手作）／存量随动迁移／前端载体四组（路由与重区块按需加载、按名引入与副作用声明、不得用上限值掩掉告警、派生件与本体同一构建步骤）／依据行含取舍归属），并钉住**技术栈层只给载体、回指唯一真源**（`specs/stack/web.adoc` 的「与通用层的关系（防第二真源）」）、**告警载体与不把告警当噪音**、**加载门**（调度器须登记该栈文件与『打包告警』『构建配置』识别特征）与 README 同步；"
     "**本条只钉要点文本仍在**——「这一处算不算首屏要用的」「某个依赖是否真被消除」属语义判断与运行时事实"),
    ("界面与样式（框架与开源样式方案优先、同一形态只许一个样式来源、`!important` 是最后一步、从零写的唯一正当情形、存量边界）",
     "specs/general/coding.adoc「界面与样式」+ specs/stack/web.adoc「界面（载体）」（只给前端载体、回指唯一真源）",
     "script/check_specs.py",
     "check_ui_style_guard",
     "check_ui_style_guard 钉住**判据本体**十三组要点（适用面与识别判据『任何语言、任何端』／框架与开源样式方案优先／同形基础件不得重写／同一形态只许一个样式来源／同形两种外观即违规／框架默认外观与主题只在一处改／`!important` 是最后一步（取用次序、以它覆盖它即违规、判定只在写它的那处算）／无障碍与语义属性取框架所给／从零写的唯一正当情形＝对齐既有界面或**实际试过取不到**／正当情形**只覆盖需要对齐的范围**／从零写也须收在一处（含跨端复用）／存量随动迁移／依据行含取舍归属），并钉住**技术栈层只给载体、回指唯一真源**（`specs/stack/web.adoc`「界面（载体）」与「与通用层的关系（防第二真源）」；含 `!important` 的落点）、**加载门**（调度器「任何代码活动」与前端栈两处须登记界面识别特征）与 README 同步；"
     "**本条只钉要点文本仍在**——「这一处算不算同一形态」「现成方案到底取不取得到」「某个页面是不是在复刻范围内」「这一处算不算频繁加 `!important`」属语义判断与运行时事实"),
    ("同一件事只有一个来源（功能与工具类也算：两档后果、一次收敛、自证、例外与存量边界）",
     "specs/general/coding.adoc「界面与样式」（「同一件事只有一个来源」小节）+ specs/stack/web.adoc 与 specs/stack/java-syntax.adoc（只给载体）",
     "script/check_specs.py",
     "check_same_thing_one_source_guard",
     "check_same_thing_one_source_guard 钉住**判据本体**十组要点（两档后果『没有判据的一档只能靠人眼／有判据的一档不一致会自己冒出来／能查出来不等于会收敛』／识别判据『业务上同义、不取代码相似度』／同一件事只许一个来源与判定标准／第一处就该是能被取用的那一处／实现已存在时不得另写一套（一跳引用、不另定查法）／一次收敛不逐处漂移／**重复须有能自动发现它的手段**／例外『两侧分属无法共享的运行边界、判据是契约』／存量随动迁移／依据行含取舍归属），并钉住**上一节指回这一档**（处置次序：先界面、再其余）、**栈层只给载体**（`specs/stack/web.adoc`「前后端各一份时的契约载体」、`specs/stack/java-syntax.adoc`「工具类使用约定」）、**加载门**（调度器「任何代码活动」须登记『同一件事长出第二份来源』的识别特征）与 README 同步；"
     "**本条只钉要点文本仍在**——「这两处算不算同一件事」「某一处该不该抽公共方法」「某次是不是真收敛了」属语义判断与运行时事实"),
    ("取值的唯一来源（任何会被两处用到的取值只许一处定义：取值放数据取法进代码、缺项即报错、文档只引一句不复述、配置随分发时读取就近优先）",
     "specs/general/coding.adoc「取值的唯一来源」+ 本仓库落点 script/specs-config.toml、script/pathconfig.py、script/fetch-specs.py（取值只在一处，两侧都来取）",
     "script/check_specs.py",
     "check_paths_single_source_guard",
     "check_paths_single_source_guard 钉住**判据本体**（通用层「取值的唯一来源」十三组要点：识别判据与『不限语言、不限取值类别』／它为什么比重复代码更值得单列／一个功能/一类配置集中一处定义、按统一形态存取与判定标准及边界／取值只有一处定义与判定标准／取值放数据取法进代码／两侧都来取且缺项不退回默认值与『只收敛写的一侧』／文档只引一句不复述／两侧自足时取值仍只有一处／配置随分发时读取就近优先／生效面含**新增·修复·review·重构**／三条例外／存量随动迁移／依据行含取舍归属），并钉住**本仓库落点的四项**（配置在且键齐／两侧常量必须从配置算出、代码里不得留第二份字面量／文档·注释·规则数据·维护方台账**一律不复述**取值——引擎原语 `prose_mentions` 按**段落**判、同段有回指才放行，取值与回指标记从 `_tokens.toml` 的 `PATH_VALUE_*` 清单取而不写取值本身／读取层须就近优先 `config_beside_module()`）；规则数据在 `script/specs-rules/coding/`，取值清单在 `_tokens.toml` 的 `PATH_VALUE_SOURCES`；"
     "另钉需求开发/问题修复时按配置值与配置项分别处置（独立锚点清单 `CONFIG_DISPOSITION_ANCHORS`；值与项分别判、存量不动不覆盖本次碰到的那一处、删项连读取与文档示例一同删）；"
     "**本条只钉形态仍在**——「这些取值定得对不对」「某处算不算复述」「哪一份配置才算这个仓库的」「某配置项是否多余或干扰」属语义判断与运行时事实"),
    ("界面的性能（按维度列而不按场景列：规模、交互与绘制、常驻成本、起步、时效、降级；判据取形态不取当前数据量与当前机器）",
     "specs/general/coding.adoc「界面的性能」+ specs/stack/web.adoc「界面的性能（载体）」（只给前端载体、回指唯一真源）+ specs/general/ui.adoc「连续交互与拖动调整的性能」（手势中的每帧代价）+ specs/general/testing.adoc「性能测试」（要不要做性能结论的触发特征）",
     "script/check_specs.py",
     "check_ui_performance_guard",
     "check_ui_performance_guard 钉住**判据本体**十四组要点（识别判据与立项理由『开发期看不出来、数据量大了才知道哪一处卡』／按维度列而不按场景列的取法／形态一至形态四的规模四档／形态五、六的交互与绘制／形态七的常驻成本／形态八的起步／形态九的时效／形态十的降级与可感知／性能结论回指测试规范与存量随动迁移／依据行含取舍归属），并钉住**测试规范那一档**（`specs/general/testing.adoc`「性能测试」的「何时需要」须含界面与连续交互那一档，且『界面不默认加、也不默认不加』）、**技术栈层只给载体、回指唯一真源**（`specs/stack/web.adoc`「界面的性能（载体）」与「连续交互的载体（拖动、缩放、滚动）」）、**加载门**（调度器「任何代码活动」与前端栈条两处须登记识别特征）与 README 同步；"
     "**本条只钉要点文本仍在**——「这一处算不算一次取回整份集合」「这一档算不算慢」「一次拖动该对全表算几遍」属语义判断与运行时事实"),
    ("界面的形状、尺度、颜色与交互（跨端一套令牌、端差异只三处、交互按输入设备判；含风格与调性、界面上的文字）",
     "specs/general/ui.adoc（判据本体）+ templates/ui-tokens.adoc、templates/ui-targets.adoc、templates/ui-styles.adoc、templates/ui-voice.adoc、templates/ui-patterns.adoc（模板文件：取值、选型、风格族、文案词表、容器与呈现的决策路径，均回指判据本体）",
     "script/check_specs.py",
     "check_ui_spec_guard",
     "check_ui_spec_guard 钉住**判据本体**十组要点（字典：端/设计令牌/字号尺度/密度/对比度/可供性；与既有三道界面防线的分工；跨端总纲『一个可访问基线 + 一套令牌 + 端差异只三处』与先定令牌再拼页面；颜色按语义命名且层级用色阶不用透明度、对比度按文本大小分两档、两套主题成对、色彩不承担唯一信息、焦点可见；字号只取一档序列、行高成比例、间距用序列、控件高度按端取值、命中区不小于端的下限、层级具名；端差异只许落在密度/版式/导航三类、断点按内容、功能不缺、位置与返回可预期；交互按输入设备判（指针类与触摸类各一条、手势只做加速、反馈三态、危险操作按可逆性分档、键盘与读屏是基线、动效可关、等待有形状）；组件一处外观、七态成套、空/加载/出错三态是组件、表单标签常驻、表单字段先后按任务流程（段内被依赖在前、段序按频率、破坏性垫底、数据库列序不参与界面排序）且提权仅在门控/主目的/高频首屏三者之一成立时段内不超过两个、判别字段与受控字段同段前置就近但按普通字段等权重落地（不做视觉特殊块、分析术语不进界面，随 X 变化由组标题承担）；容器按进入与返回成本判且同一层级一种容器、模态由背后可否操作定、层数上限两层、新增/修改写操作默认弹窗且换容器须落到可核对理由、**无需输入、除可能的一次确认外没有弹窗的操作放记录行或展示卡片且不进编辑/修改弹窗**（本体/模板/公开面三处接线）；**固定且少量选项优先平铺、可选项多或要检索才用下拉**（本体/取值模板/前端载体/调度器四处锚点，平铺不放宽标签错误命中区、存量随动迁移）；结构化值原文与读法并存且编辑不得重新序列化；表格列宽自适应且上下限只有一处；**表格优先不出现滚动条**（真实数据渲染证伪、调列宽/换行至三行/省略号+悬浮全文且提示限宽/详情弹窗/最后一档才滚动的处置阶梯、列少时按数据宽度比例铺满整宽但属偏好非硬判据由界面设计取舍、公共表格组件一处定义、判定标准与验法回指 verify 且不在本仓库落实现）；**界面状态的保留与恢复四组要点**（回到上次按后果分两档——位置类恢复、动作类不恢复；只存上次可用的那份、失效引用降级并说明；按对象记在本机且可清；恢复要能看出来发生过）；**页面主框架与 tab 布局的滚动归属**（主框架不滚、滚动归内容区；tab 水平时只内容区滚且 tab 条自身翻页、tab 垂直时 tab 栏固定且与内容区隔离；与「表头与分页控件跟随滚动容器」分工，四处接线本体/模板/载体/加载门）；**可用性与紧凑同为一等目标**（宽高按值域定而不按容器剩余空间定、不把单短字段拉成整行、不用内层滚动承载本可一屏的内容、紧凑不压缩可读性、一屏优先只到表单与短任务；**输入组件按真实数据渲染定宽、空白或过长改列数/收窄弹窗、组内统一按代表值域取齐（长度正常取最长、有离群过长值取覆盖至少 70% 样本的 70 分位、不为极端值拉宽整组、样本不足以分开极端时按非极端实值取齐）**）、**以表格为主的弹窗按表格真实渲染宽度定尺寸**（列少时不为凑固定宽档留白、别的组件另说）、**同形只许一套项目内公共组件、三方有自定义设置须再包一层**（表格／折线图一类数据展示组件数据映射与三态一处定义、按形态盘点名单非边界）、**弹窗共用一套项目内公共组件：尺寸随内容自适应、点遮罩层不关闭**（真实渲染后太空即收窄、关闭只走显式出口）；核对清单与依据行含取舍归属；**数值的单位**（按形态判不按名单判、展示按值取适当单位且数值与单位同一处给出、输入按字段语义定单位且标注与提交口径一致、换算基准与进制口径一处定义且交于界面而非用户、自动换档稳定且用户选单位优先、例外与存量边界与依据行的取舍归属）、**UI 的可量化描述载体**（按具名 / 一处定义 / 文本可 diff / 可按名消费 / 六面覆盖五条件判可量化、设计 / 原型工具只作上游参照与输入而非唯一真源、形态取现成不另造 DSL、六面落点逐一可指、随界面同步与存量边界、与既有令牌/风格判据分工及依据行的取舍归属），模板侧取值口径与调度器「展示或录入带单位的值」「把 UI 落成可量化、可进代码的标准」两个识别特征一并核），并钉住**五份模板的回指**（不得另立判据）、**风格与调性**（每个带界面的项目先定风格、没定按判据从候选清单补一族且清单非封闭集合、风格不是一个定语而是一组取值、由场景定不由品类定、只取一个主风格族、八项必写项落成令牌、装饰手法过三问、通用陷阱是默认值不是禁令、观感只有一个可编辑来源；模板侧「清单是候选不是配额」与「没定风格怎么补」的可复制动作）、**界面上的文字**（动作名写动词加对象、错误说清问题与出路、用户的话优先于内部叫法、五种状态成套、语气一处定义、文案唯一落点、按最长语言留位）与**模板里的校验时机**（逐键不说结论、失焦说清改法、提交时摘要与字段定位并存、同一处错误不因时机换说法、失败不清空已填、异步唯一性校验要有处置）、**栈层载体**（`specs/stack/web.adoc`「风格与文案（载体）」「表单与控件的尺寸（载体）」只给落点并回指通用层）、**加载门**（调度器「任何代码活动」与「Web 前端打包产物」两处，按那一行核）与 README 同步； **本条只钉要点文本仍在**——「这一处的对比度实际是多少」「这个端的密度取哪一档」「某个组件算不算已有一个外观来源」「这个产品该取哪一族风格」「这一处文案算不算说清了出路」属语义判断与运行时事实"),
    ("举例不是面（要求里带举例时先取出这一类事、按维度列而不按场景列、面要落到能被下次加载的载体上，反向不得扩到不相干范围）",
     "specs/general/planning.adoc「举例不是面」（判据本体，落在规划层、不限界面）+ specs/general/collab.adoc「任务的读懂」的回指 + specs/general/coding.adoc「界面的性能」的回指",
     "script/check_specs.py",
     "check_example_not_surface_guard",
     "check_example_not_surface_guard 钉住**判据本体**六组要点（识别判据＝例子与问句的对象不是同一个层级／先把面取出来再动手／按维度列而不按场景列／面要落到能被下次加载的载体上／反向不得把面扩成别人的面／三条例外与依据行），并钉住**读任务那一侧的回指**（`specs/general/collab.adoc`「任务的读懂」）与**界面一侧的回指**（`specs/general/coding-ui.adoc`「界面的性能」为什么按维度列）；"
     "**本条只钉要点文本仍在**——「这一问带不带面」「取出的面全不全」属语义判断，交人/子 agent 复核"),
    ("反馈与提示（五类反馈成套、按层产生且语义不走样、错误码与文案同表、通道与打扰预算、通知台账与回执、跨端一致与可访问性）",
     "specs/general/feedback.adoc（判据本体）+ templates/ui-feedback.adoc（模板文件：错误码表、通道选择表与五类文案模板，回指判据本体）+ specs/general/ui.adoc「界面上的文字」的回指",
     "script/check_specs.py",
     "check_ui_spec_guard",
     "check_ui_spec_guard 钉住**判据本体**十组要点（字典：反馈/五类取值/层/通道/打扰预算/回执；与既有五处判据的分工与『反馈只出现在人可见的边界上』；总纲三件『五类成套』『按层产生、语义不得跨层走样』『错误码与文案同表』；错误条五条『三句话+出路』『按人能不能自助解决分四档』『可机读与给人看分开』『校验就地、批量、逐字段』『内部细节不进提示』；成功/警示/提示/进度/防重入五条；通道五条『三问取』『一屏至多一条打断型』『不吞输入』『节制』『不再提示可撤』；通知三条『台账先于投递』『未读数一处算』『投递分档』；跨端三条『语义一致形态按端』『播报强度与焦点』『文案只从资源取并按最长语言留位』；记录两条『追踪标识对得上』『记录不替代提示』），并钉住**模板的三张表**（错误码表七列与填法、通道选择表与打扰预算取值、五类文案模板的必填位）与**加载门**（调度器「任何代码活动」须登记『定提示与反馈面』的识别特征）、**`ui.adoc` 的分工回指**（『本节只管文案怎么写』）；"
     "**本条只钉要点文本仍在**——「这条提示算不算打扰」「这一处该不该留痕」「这个错误归哪一档」「这条文案有没有给出路」属语义判断与运行时事实"),
    ("一个 issue 一个 PR、一个任务一个分支——该 issue 下每一次执行的改动都落在同一个分支与同一个 PR；新开分支/PR 须用户显式允许，找不到承载它的 PR 时按环境取值（CI 直接建、本地才问）",
     "specs/platform/cnb.adoc「分支与合并请求统一」（本条的同节条，判据本体）+ prompts/_common.txt 的 `delivery` 片段（提示词会被未知项目复制执行）",
     "script/check_specs.py",
     "check_pr_scope_guard",
     "check_pr_scope_guard 钉住**判据本体**六组要点（一个 issue 只对应一个 PR、一个任务只对应一个分支，含用户原话并且**不论任务是哪一类**／**承载位置不随任务内容变化**：改的不是同一批文件、议题看着像另一件事、原 PR 已经很大都不构成另开一处，并行任务共用同一分支／新开分支与 PR 属**派发者**的动作、须用户**显式允许**且**声明须点名这件事**／**找不到承载它的 PR 时按环境取值：CI 直接新建、不停下问，本地才问**／判定标准四条『另建新分支或新 PR』『以理由自开』『同一处改动落在两处』『声明缺失时自行新建』／边界两句『只限定承载位置、不是少交付的许可』与『原 PR 已关闭时另开属承继、不属私开』）与**同节既有规则仍在**（『并行任务共用这一个分支』不得被新条顶掉），并钉住**提示词侧**（`prompts/_common.txt` 的 `delivery` 片段须含同口径那条、缺失承载 PR 时按环境取值（CI 直接建、本地才问）、许可来源与承继边界）；"
     "**本条只钉要点文本仍在**——「哪个 PR 才算承载该 issue」「用户有没有真的允许」属语义判断与运行时事实"),
    ("环境已给出承载分支时不得另建分支/另开 PR（动作侧）——文本侧只证「规则写着」，证不了「动作没做」",
     "specs/platform/cnb.adoc「分支与合并请求统一」与 prompts/_common.txt 的 `delivery` 片段（这两处只写规则）",
     "script/check_specs.py",
     "check_branch_reuse_guard",
     "check_branch_reuse_guard 核**动作侧**四组要点：承载分支**从环境取**（`CNB_PULL_REQUEST_BRANCH` / 非默认分支的 `CNB_BRANCH`，取不到不猜）、「另建」的判据落成**分叉自当前 HEAD**、核对面是**本仓库的 `refs/heads`**（并给出核对命令）、报错点名规则与「用户说了这件事不构成授权」；"
     "**本条只拦「另建」这一动作**——「这个分支该不该建」「用户到底有没有允许」属语义判断与运行时事实"),
    ("SQL 写法（同表同类操作合并、独立成文件、带库名）",
     "specs/general/sql.adoc「SQL 写法」（SQL 写法的唯一真源；SQL 是跨语言写法，不埋在技术栈文件里）",
     "script/check_specs.py",
     "check_alter_merge_guard",
     "check_alter_merge_guard 钉住**判据本体**六组要点"
     "（规则本体「同类操作」的定义与「目标数据库支持」前提、合并不了时的例外与须写明原因、"
     "可逐条核对的判定标准、依据行 MySQL 官方文档、存量边界；"
     "**本轮追加一组**：**DML 合并 + 「用户主动写的除外」例外（不改、不告警）+ 例外只适用于 DML**"
     "（DDL 一定会锁表、故 DDL 侧无例外））"
     "与**加载门**（调度器**通用层**登记 `specs/general/sql.adoc` + 识别特征 `ALTER TABLE`/`.sql`/库名/`INSERT`、`specs/stack/java.adoc`「跨语言执行脚本（SQL / Lua 等）」的**一跳引用**、登记路径须能被取回脚本的 `specs/*.adoc` 清单解析命中——本轮实测的失效形态是「文件建对了、判据也齐，但登记与引用两处都没接上」，判据存在而执行者走不到它）、**图书馆依据落点**"
     "（`library/sources.adoc` 的 MySQL 官方文档条目（ALTER TABLE 与 Online DDL）"
     "与「官方材料并未规定必须合并」的同义性标注）"
     "——**同一事项只有一个真源**：用户追加的另两条写法（SQL 须独立成文件、写库名）"
     "及其依据**不在这里再钉一份**（判据本体由 `check_external_script_guard` 钉，见"
     "`specs-project-maintainer/spec-lifecycle.adoc`「新增规范的提案校验」的"
     "「同一事项不得留两处真源」）；只核「有没有这条」属防线空转；"
     "**本条只钉要点文本仍在**——「某条迁移到底该不该合并、有没有真的按表合并输出、"
     "某次改的是不是用户主动写的 DML」"),
    ("改完规范必做五件事：机械手段必跑全、干净子 agent 三视角复核不可漏（有了就忽略、没有就加）、三态台账、复核者不可用时的降级留证",
     "specs/general/verify.adoc「改完规范必做的五件事（机械手段必跑，干净子 agent 复核不可漏）」",
     "script/check_specs.py",
     "check_after_change_review_guard",
     "check_after_change_review_guard 钉住该节仍在、五件事逐条（①机械手段先跑且跑全含『报红就地修复』②干净子 agent 三视角不可漏含『有了就忽略、没有就加』③三视角一次读取分栏④三态台账『不得合并』⑤降级路径『不得跳过复核／不得换外部来源／标注独立性边界』）、"
     "**只对规范类改动的边界**，以及维护方两处落点（specs-project-maintainer/verify.adoc 与 AGENTS.adoc）；"
     "**本条只钉要点文本仍在**——『某次到底跑没跑机械手段、有没有真的起一个干净子 agent、台账实际填没填』"),
    ("执行吞吐：独立调用须合并（禁试探式往返）、构建与校验输出一次取到、长流程不零信息空转",
     "specs/general/context.adoc「执行吞吐」",
     "script/check_specs.py",
     "check_throughput_guard",
     "check_throughput_guard 钉住该节仍在、L1 两条（独立调用必须合并＋试探式往返的判定标准／构建与校验的输出须一次取到）"
     "与 L2 五条（读到即沉淀、不重复读，**含判定标准『同一路径在一次任务里被读第二次即违规』**／"
     "缓存与镜像就近且**已配置过即不覆盖不重配**／长流程不留零信息等待）、"
     "常驻层两处引用（最高关注项段落与「任务编排与上下文管理」）与调度器识别特征；"
     "**本条只钉要点文本仍在**——『某次任务到底往返了几轮、有没有把可合并的调用拆成多轮』"
     ""),
    ("CNB 平台侧执行吞吐：一次唤起=一次完整加载、状态与用量按汇总先取再下钻、不空转等待",
     "specs/platform/cnb.adoc「执行吞吐（平台侧的两处特有代价）」",
     "script/check_specs.py",
     "check_throughput_guard",
     "check_throughput_guard 同时钉住平台侧该节仍在与四条要点（一次唤起=一次加载／"
     "状态先取汇总再下钻／不用零信息往返等长流程／AI 用量与请求明细是本平台的可观测面）；"
     "**本条只钉要点文本仍在**——『某次执行到底做了几轮状态查询、有没有空转等待』"
     ""),
    ("文档中提及类型优先写类名 + import（不写类全名）", "specs/general/doc.adoc", "script/check_specs.py",
     "check_doc_type_notation_guard", "check_doc_type_notation_guard 钉住通用层「注释与文档」下的该条（**L2**：先短类名、需要解析时在就近代码示例里写一条 import，不得用类全名充当标识）与三个必要情形（同名类冲突／无代码示例可承载 import／**该类型不在本仓库的 classpath 内**——即用户口径的『除非不在 classpath 才能写类全名』，写成『不在本仓库/本项目内』即偏严、classpath 内但属他仓/外部的类型会被误禁）、三个例外边界（路径与坐标不是类型名、字符串与配置里必须全限定的场合（@ConditionalOnClass 类名、main-class、反射按名加载、import 本身）、文档自身的文本引用）、不做存量一次性替换的口径；Java 栈「javadoc」的落点（含 {@link}/@see 成员引用与配置/反射照常全限定的边界）与调度器两处识别特征。**为 L2 且判据是语义的（java.util.UUID 一类外部类型全限定属合规），本防线只钉条文与判据仍在、不扫存量文档**——「某处到底该不该写全限定」"),
    ("无参/必参/全参构造优先用 lombok、不手写构造方法", "specs/stack/java.adoc", "script/check_specs.py",
     "check_lombok_constructor_guard", "check_lombok_constructor_guard 钉住 Java 栈「编码」的条文与 L1、三种构造注解（`@NoArgsConstructor`/`@RequiredArgsConstructor`/`@AllArgsConstructor`）、并存写法、可逐条核对的判定标准、例外（注解表达不了的动作才可手写并写明原因）与存量边界，以及调度器识别特征与 README 同步；措辞回退成建议（尽量用/可手写）亦被拦下。『某个具体类该不该手写构造』"),
    ("数据库实体类不得作为接口的请求/响应参数（L1，跨语言；用户声明可豁免、存量不管）",
     "specs/general/coding.adoc「数据契约的载体（数据库实体类不进对外契约）」",
     "script/check_specs.py",
     "check_entity_dto_guard",
     "check_entity_dto_guard 钉住通用层「数据契约的载体（数据库实体类不进对外契约）」的**判据本体**"
     "（不是轴名——只核『这一节在不在』属防线空转）：不得作为对外契约的请求参数与响应值（L1，且级别"
     "须标在这一条上）、**必须点名请求参数与返回值两侧**、**嵌套面**（入参/返回值里不得嵌套，"
     "含集合元素/对象字段/分页包装体）、**识别判据**（按『以表结构为来源』判对象、**不看类名**）、"
     "**给出去路**（载体取该接口自己的请求/响应类）、**判定标准四条**、**两条边界**（纯内部调用不在"
     "范围内 / 持久化自身的出口不受约束）、**冲突次序**（项目自身规范可加严或收窄、以项目自身规范为准）、"
     "**存量口径（用户点名『已经用了不管』**：不视违规、不告警、不要求整改、随动迁移不发动全库改造）、"
     "**豁免面与范围**（除非用户主动声明、仅对该次该处生效、不得泛化）与依据行；并反向钉住两件事——"
     "**通用层不得出现框架专名**（`@Entity`/`MyBatis`，替换主语测试）、**技术栈层不得另立第二真源**；"
     "另钉调度器识别特征（须落在『要判定对外接口的请求/响应参数与返回值用什么类承载』这一可判读条件上，"
     "不得只写『数据契约』这类口号）与图书馆取向登记（本集合更严取舍、如实标注外部材料未规定）。"
     "『某个接口算不算对外』『某次改动是否真的只动了新增接口』属语义判断与"),
    ("多层嵌套对象转换优先声明式映射、JVM 下优先 MapStruct（建议、非强制）", "specs/general/coding.adoc + specs/stack/java.adoc", "script/check_specs.py",
     "check_conversion_guard", "check_conversion_guard 按**建议层口径**钉住通用层「对象转换（多层嵌套对象的转换）」——首选声明式映射、判据是**目标式**的（同一转换只有一处来源、结构变化不静默漏字段）、等价路径（深拷贝/序列化中转/手工构建器）同样合规、除主动声明外优选声明式映射且手写须备注原因、**无嵌套（单层）不在本条范围内**（且不得被抄窄成按字段数判）、例外与边界、存量随动迁移与依据行；**反向钉住条文与栈层不得被写成强制面**（「不允许手写转换代码」「一律用」），并反向钉住通用层不得出现框架专名（`MapStruct`/`@Mapper`/`@Mapping`——替换主语测试）；Java 栈「对象转换（MapStruct）」的优先 MapStruct/建议不手写、`@Mapper` 声明形态、嵌套/集合由映射方法表达、不并存两套写法、**构建接线（映射实现由编译期处理器生成、处理器进 `annotationProcessorPaths`/`annotationProcessor`、与 lombok 共存须 `lombok-mapstruct-binding` 成组）**、**未映射目标字段须在构建期报错（`unmappedTargetPolicy` 取 `ERROR`）**、**映射接口进 Bean 容器（`componentModel` 取 `spring`）且取用一律走依赖注入（禁 `Mappers.getMapper`/`INSTANCE`/`new` 实现类自取、生成实现的注入策略取构造器）**、通用层同节的取用一条、非强制与例外；调度器两处识别特征与 README 同步、图书馆取向与如实取样状态登记。'某个具体转换该不该用映射库、该结构能否由映射声明表达'"),
    ("数据访问边界：IService 成员方法只许在本子类内用、实体 Mapper 只由其对应实体的 Service 调用、跨表业务另建 BizService、调库前先判空（集合返回空集合）", "specs/stack/java.adoc + specs/stack/spring.adoc", None,
     "无机械抓手",
     "无机械抓手：判据是语义判断（某个调用点算不算跨类调 `IService` 成员方法、某次查询算不算补充性单表查询），机械只核文本会空转、且与 `check_persistence_access_guard` 成第二真源，故不设机械抓手，靠遵守 + 人/子 agent 复核。原 `check_orm_boundary_guard` 已删（删除记账见 `specs-project-maintainer/guards.adoc`「已删除的防线（删除记账，按次序留档）」）"),
    ("构建工具迁移按目标构建工具的规范定义（不得强凑源构建工具的结构）", "specs/stack/build-tool-migration.adoc", "script/check_specs.py",
     "check_build_tool_migration_guard", "check_build_tool_migration_guard 按**三段**核技术栈层 `specs/stack/build-tool-migration.adoc`（公共内容、源与目标任一组合皆适用）的判据本体：① 核心口径（以目标构建工具的规范为基准、**『效果不变』指构建结果而非形态**、**不得强凑源构建工具的结构**（用户点名的形态：Maven 父子关系迁到 Gradle 后照搬层级）、机制与形态分离的可核对判据『删掉这个结构后构建结果是否变化』、多档位差异按目标工具表达能力表达且须互斥、存量边界与本集合取舍定性）；② 构建结果不变的验收面（坐标 / 发布元数据 / 构建期行为 / 对外可见入口 / 运行环境声明 / 不得顺手改动的面）；③ 验收与留证（基线必做且逐项对照、『能编译过』不是验收、未确证不得记作通过）；另钉加载门（调度器技术栈层的迁移条目）。『某个结构算不算只为对应源工具而存在』『删掉它构建结果会不会变』属语义判断"),
    ("Gradle 构建（依赖版本落点/平台与 BOM/项目依赖/本地仓库、产物目录与档位、发布注册条件）", "specs/stack/gradle.adoc", "script/check_specs.py",
     "check_gradle_guard", "check_gradle_guard 按**三段**核技术栈层 `specs/stack/gradle.adoc` 的判据本体：① 依赖（版本只在版本目录 / 同一依赖只有一个版本声明落点 / BOM 用平台表达且不落在参与发布的配置上 / **项目显式取值须压过上游 BOM**（Gradle 默认取最高版本与『以 BOM 为准』不是一回事）/ 模块间用项目依赖 / **不得默认使用本地仓库解析** / 可选能力须在发布元数据里可见）；② 构建与产物（**产物目录按档位分家**、**档位差异源码目录须互斥**（用户点名的形态）、档位取值口径只认一处、专项测试按命名契约默认跳过、构建选项与源工具对齐）；③ 发布（**注册条件是『地址可用』、不是『凭据齐全』**、凭据来自项目声明的配置面、配置缓存友好、迁移来的项目须核发布元数据）；**迁移口径**在 `specs/stack/build-tool-migration.adoc`（另由 `check_build_tool_migration_guard` 核）、此处不重复。『某次解析实际取到哪个版本』『某次发布到底上传了没有』属运行时事实"),
    ("Maven 迁出时须一跳指向迁移规范与目标工具栈文件（不搬 Maven 特有形态）", "specs/stack/maven.adoc", "script/check_specs.py",
     "check_maven_migration_crossref_guard", "check_maven_migration_crossref_guard 只核 `specs/stack/maven.adoc` 的**适用面行**那一跳（判据本体在 `specs/stack/build-tool-migration.adoc` 与 `specs/stack/gradle.adoc`，另由两道各核一份）：① 目标工具栈文件（Gradle 按 `specs/stack/gradle.adoc`）；② 迁移规范（从 Maven 迁到别处（或反之）时还须加载）；③ 用户点名的形态（**不把 Maven 特有形态（如父子关系）搬过去**）。**为什么单列这一道**：另两道核的是判据本体，本体在、而 Maven 侧的那一跳没了时两道**都报绿**——从 Maven 迁出的项目读 maven.adoc 读不到任何指引、照着源工具的形态继续写。一跳引用是**跨构建工具对**的，故逐对登记（规则数据 `_tokens.toml` 的 `MAVEN_MIGRATION_CROSSREF_ANCHORS`）；新增一个源/目标构建工具时须同步补一项。『某次迁移该不该迁、迁到哪个目标』属语义判断"),
    ("持久化访问强制走统一入口与类型安全查询构造 API（不 new 构造器、不用字符串写列名）", "specs/general/coding.adoc", "script/check_specs.py",
     "check_persistence_access_guard", "check_persistence_access_guard 钉住通用层「持久化访问（数据库/缓存等）」的三条 L1（统一入口／优先类型安全·声明式查询构造 API／替代优先）、可逐条核对的判定标准（构造器 `new`／字符串写列名／绕过统一入口）、例外与边界（不禁止 mapper `*.xml` 承载）、存量随动迁移与依据行；Java 栈「持久化访问（MyBatis-Plus / JPA 等）」的四个 `IService` 成员方法（`lambdaQuery`/`lambdaUpdate`/`ktQuery`/`ktUpdate`）、禁止面（`new QueryWrapper` 及其子类含 `new LambdaQueryWrapper`，**并入 `Wrappers` 一族静态构造方法**——`Wrappers.lambdaQuery()` 一类同样绕过统一入口）、`IService` 之外的落点（Mapper 注解/映射文件、Mapper 默认方法）与例外口径、**`IService` 的最终实现类须继承 `ServiceImpl` 或其子类（抽象类可不继承）**；调度器两处识别特征与 README 同步。『某个具体类该不该 new 构造器、该条件能否由 lambda 形态表达』"),
    ("配置类不写逻辑（配置类只保持 POJO 基本功能、逻辑下沉 utils/service）", "specs/general/coding.adoc", "script/check_specs.py",
     "check_config_class_guard", "check_config_class_guard 钉住通用层条文（含『任何情况都不允许』与去向）、判定标准、Java/Spring 识别特征与 README 同步"),
    ("执行前自检（非平凡任务须逐项自检，防'加载了却没执行'）", "specs/general/self-check.adoc", "script/check_specs.py",
     "check_self_check_guard", "check_self_check_guard 钉住自检规范文件、适用边界与 execution.adoc 必加载层落点"),
    ("不得编造事实与来源（引用真实、标准不编、宁可不引）", "specs/general/source.adoc", "script/check_specs.py",
     "check_source_guard", "check_source_guard 钉住来源规范要点；引用存在性另由 check_refs_exist/check_section_refs 兜底"),
    ("不可逆操作先确认（删除/清空/强推，P5）", "specs/core/execution.adoc", "script/check_specs.py",
     "check_priority_guard", "check_priority_guard 钉住 P5 存在性与「破坏性操作」落点"),
    ("引用坐标不得靠位置（引用式写目标全名、位置式不得用）", "specs/general/source.adoc", "script/check_specs.py",
     "check_reference_coord_guard", "check_reference_coord_guard 钉住引用坐标的两类形态（位置式坐标 / 只写文件名的引用式坐标）；名称所指的节是否真实存在另由 check_section_refs 兜底（本仓库实测的 7 处失效里只有 1 处落在它覆盖面内，故本轮补了这道）"),
    ("skill 里的引用须就地落盘（指到兄弟文件的引用在目标项目里落空）", "specs/general/source.adoc", "script/check_specs.py",
     "check_skill_ref_coord_guard", "check_skill_ref_coord_guard 钉住 skill 文档里指到 `references/`、`scripts/` 这类**兄弟文件**的引用（安装后真正落到落点的只有 `SKILL.md`）；配套文件怎么就地落盘"),
    ("换行符按解释器分流（LF 基准、.bat/.cmd 必须 CRLF、.gitattributes/.editorconfig 固定；仓库根缺这两个落盘口即补齐）", "specs/general/encoding.adoc", "script/check_specs.py",
     "check_line_ending_guard", "check_line_ending_guard 钉住编码规范的分流判据（LF 基准、`.bat`/`.cmd` CRLF、`core.autocrlf`/`.gitattributes`/`.editorconfig` 落盘口）、bash/python/powershell 栈文件的行尾要求，以及「须接成提交前/CI 阻断门禁」的执行落点；本仓库工作区的逐字节实扫由本地-only 的 `script/check_line_ending.py` 承担；两道门禁落点分别是 CI 步骤与受版本控制的 `.githooks/pre-commit`（经 `script/guard/install_git_hooks.py` 接进 core.hooksPath，由 `check_precommit_guard` 核齐备），均不在默认引用面内；引用方那道由随规范分发的 `install-line-ending-hook.py` 经取规范脚本 `--install-git-hooks` 一键装进目标项目（`check_line_ending_hook_distribution_guard` 钉住分发与开关），引用方工作区的门禁本体属引用方侧、本仓库看不到，按规范由引用方自查"),
    ("代码安全底线（输入校验/输出编码/凭据不硬编码）", "specs/general/security.adoc", None,
     "无机械抓手",
     "无机械抓手：具体实现属语义判断（输入校验/输出编码做得够不够）"),
    ("依据不得只剩名称：图书馆须可查到、可逐字核对、引用不悬空", "AGENTS.adoc", "script/check_specs.py",
     "check_library_guard", "check_library_guard 钉住图书馆（仓库根 library/，不在默认引用面内）入口与主题文件存在且被项目规范入口登记、入口登记与实际主题双向一致、外部标准逐字引文锚点仍在、馆内引用可解析（悬空即依据链断在这里）"),
    ("馆无体量上限：引用方不全量下载即准确定位依据（主键为内容、非路径）", "AGENTS.adoc", "script/check_specs.py",
     "check_library_locating_guard", "check_library_locating_guard 钉住图书馆入口的『定位协议』要点（作者侧/取用侧之分、入口 = 常驻层的固定地址、三步取值、版本固化只是可选加固、不解析页面结构）、usage 侧的使用判据（取用侧只有 https、主键是内容不是路径、终止条件、不承载派生落点）、sources 侧的机制原文与如实取样状态（git 内容寻址 / RFC 7233，且须标站点与平台视图均未实测到 Range）、**『先取 commit 再拼地址』这一取用前置形态不得回退**、**馆内主题文件名不得过长（≤32 字符：名字不是检索键、却会被读进每次链接与目录列举）**、以及项目规范入口的口径"),
    ("依据该何时写、怎么反查（写入判据与关联协议）", "AGENTS.adoc", "script/check_specs.py",
     "check_library_guard", "check_library_guard 钉住『依据的写入与关联』主题（library/usage.adoc）的要点锚点：写入触发特征、不写判据、入库必写项、关联协议与**只取一份不遍历**的反查解析算法、**默认引用面与非引用面**的边界"),
    ("写依据先查重并入，不新开同依据的段（已定义过就合并、不新开章节）", "AGENTS.adoc", "script/check_specs.py",
     "check_basis_dedup_guard", "check_basis_dedup_guard 钉住 library/usage.adoc「先查重并入，不新开同依据的段」的查重/并入判据与三类判定标准、library/sources.adoc 取值优先级依据已并入既有段的落点且旧独立段不得回退、本仓库项目入口的加载门；『两条依据是不是同源』属语义判断"),
    ("落点口径须写对：不得把本仓库内容写成\"私有/不对外发布\"", "README.adoc", "script/check_specs.py",
     "check_ref_scope_wording_guard", "check_ref_scope_wording_guard 钉住本仓库维护范围内的 .adoc 不得出现\"本仓库私有…不随规范分发\"\"私有内容不随规范分发\"\"不随规范分发\"三类错误形态（平台事实：本仓库所有内容都会被发布，区别只在\"默认引用什么\"），并豁免引用/纠正该表述本身的句子与\"私有落点/私有抓手名\"这类自足性用语、豁免 CHANGELOG 历史条目；『某处该不该被引用方按入口加载』属判定"),
    ("引文段落不得用裸 `>` 起头（会被解析成 callout list 而中断整份文档编译）", "AGENTS.adoc", "script/check_specs.py",
     "check_quote_line_guard", "check_quote_line_guard 钉住仓库维护范围内全部 .adoc 的引文行形态：行首 `> ` 即命中（该形态被 AsciiDoc 的 `listdef-callout` 吃掉、`index` 取空串后在 `List.calc_style()` 里 `assert False`，整份文件编译失败；页面侧 Asciidoctor.js 渲染成引用块、看不出问题）；行内 `>`（比较运算符、shell 重定向）不误伤；写引文用 `[quote]` + 正文行；『某段确实该是引文还是该改写成正文』"),
    ("变更日志只被「人改」、不被「追加」（重写型文件、同一版同一变更点就地并入、脚本与流水线同受约束），条目按一句话的体量写（不写验证过程与『对引用方的净影响』）", "specs/general/changelog.adoc「登记时机」「条目书写」", "script/check_specs.py",
     "check_changelog_writable_guard",
     "check_changelog_writable_guard 钉住两处要点：① 写入方式（重写型文件、不得以 `>>`/`tee -a`/`os.O_APPEND`/`append` 模式落盘、同一版同一变更点就地并入不另起一条、脚本与流水线同受约束）；② 体量（「条目书写」的体量判据：不写验证过程与『对引用方的净影响』这类过程性内容）。缺口来源：用户口径『解决 changelog 频繁被加内容的问题』——旧判据只管「怎么记一条」，没管「怎么往里写」，追加式写入让同一版本被记成多条、每条越写越长，且没有一步读回全文；『这一条算不算一个变更点、够不够影响的份量』"),
    ("变更日志只允许在主动声明的那一轮修改，一次提交只记当前版本（版本线连续）", "specs/general/changelog.adoc「登记时机」「组织形态」", "script/check_specs.py",
     "check_changelog_edit_guard",
     "check_changelog_edit_guard 钉住三处要点：① 修改面（**只允许在主动声明的那一轮修改**、同一任务的后续轮次未获新声明时也不得回头再改、**例外只一种**——已写入的条目本身有错可就地订正且不得借订正顺手添内容）；② 提交面（**一次提交只记当前版本**，把别的版本组的条目一并带进本次提交即追加）；③「组织形态」的**版本线连续**（不重号不断号，没有内容的版本整组删掉、不留空号、不得自造假条目补号）。缺口来源：用户口径『日志只被「人改」、不被「追加」，只允许主动声明时修改 changelog』——前几轮钉住了「什么时候记一条」与「怎么写进去」，缺的是**谁可以在哪一轮动它**与**一次提交动到哪些条目**；机械面的一半（追加标志、版本线）随变更日志机制一并删除（删除记账见 `specs-project-maintainer/guards.adoc`「已删除的防线」）。『这次到底有没有得到声明』『这轮是不是同一任务的后续轮次』"),
    ("卡住时先自证：缺什么自己找、有问题自己排、有疑问自己查（缺组件先自取、不把能查到的答案回问人；选哪个都可以的方向性事项按通行做法做完、不中断去问；排查时先用真实场景里的调试工具取事实、不靠猜）",
     "specs/general/planning.adoc + specs/general/collab.adoc + prompts/_common.txt", "script/check_specs.py",
     "check_self_serve_guard",
     "check_self_serve_guard 按**该节自己的正文**核（不是整份文件：同文件「换一条路时的收尾与穷尽」含『换源/换参数/最小复现』一类同样字样，"
     "按整份文件核会把抽走的要点兜住）：判据本体（缺组件先自取、不在缺件处停下 ＋ 有问题先自排、做到取到证据 ＋ 有疑问先自查、须能说出查了哪几处/换过哪些手段 ＋ "
     "与「猜到的行为先报」的分界『取事实』还是『做取舍』 ＋ 交回人的唯一形态 ＋ **选哪个都可以的方向性事项按通行做法做完、不中断**及其与「要求读不准」的分工 ＋ 依据行）在通用层，"
     "**取证用跑在真实场景里的工具、取真实证据**（官方/靠谱的调试工具优先——DevTools 协议、框架的 DevTools、进程与运行日志；次序是先取工具给出的事实、再推断、最后才改代码加日志；不得拿简化样例替代真实场景、不得以工具没装/不熟为由退回猜测；推断只是待验证假设）＋ "
     "承接面在「操作超时与超时后的处置」一条 bullet、验证侧的『调试工具与自动化手段能代替的优先代替』同口径，复制面是提示词公共片段 `timeout` / `final-verify` 与公开面 README（会被未知项目执行）；"
     "「这次到底装过没有、查过几处、是不是真的一问就能答上来、某个方向性事项有没有真去查通行做法、这处该用哪个工具」属运行时事实与语义判断，交人/子 agent 复核"),
    ("降级式表述：本可自行取到证据的事不得写成『已记录/已说明』就收尾（review 必查、一键优化规范借用同一份判据）",
     "specs/general/review.adoc + specs/general/planning.adoc + prompts/review.adoc + prompts/spec-refine.adoc",
     "script/check_specs.py",
     "check_degradation_scan_guard",
     "check_degradation_scan_guard 按**该节自己的正文**核（不是整份文件）：判据本体（降级式表述属必查的问题形态 ＋ 三条判定标准 ＋ "
     "『两份命令共用这一条、本条是真源』）落在通用层「review 的默认检查面」，两侧只点名与回指（review 题面的检查面、一键优化规范的扫描面与『借用而不重写』），"
     "复制面是提示词公共片段 `timeout`；「这次到底有没有把没做成的写成做过的」属运行时事实与语义判断，交人/子 agent 复核"),
    ("规范自洽性审视：规范声明的加载/准入/分层规则不得被规范自身条文违反（review 必查、一键优化规范借用同一份判据）",
     "specs/general/review.adoc + prompts/review.adoc + prompts/spec-refine.adoc",
     "script/check_specs.py",
     "check_self_consistency_audit_guard",
     "check_self_consistency_audit_guard 按**该节自己的正文**核（不是整份文件）：判据本体（规范自洽性审视属必查的问题形态 ＋ 三条判定标准 自相矛盾/加载规则不自洽/声明未兑现 ＋ 『两份命令共用这一条、本条是本审视的唯一真源』）落在通用层「review 的默认检查面」，两侧与统一入口登记表只点名与回指（review 题面的检查面、一键优化规范的扫描面与『借用而不重写』）；「某处声明与写法到底对不对得上、是不是有意的例外」属运行时事实与语义判断，交人/子 agent 复核"),
    ("知识提炼 + 优化文档的步骤：判据本体在文档规范（两维结构 + 一次迁移所有引用 + 按需拆分合并 + 知识提炼），执行归重构、从 review 移除",
     "specs/general/doc.adoc + specs/general/refactor.adoc + prompts/refactor.adoc + specs/general/review.adoc + prompts/review.adoc + prompts/spec-refine.adoc",
     "script/check_specs.py",
     "check_knowledge_distill_guard",
     "check_knowledge_distill_guard 按**各节自己的正文**核（不是整份文件）：判据本体在通用层 `doc.adoc` 的两节——「知识提炼（步骤文档沉淀）」（三条判定标准 ＋ 可沉淀的面清单回指既有判据 ＋ 落点与边界、声明为本节唯一真源）与「优化文档的步骤」（两维结构〔物理+逻辑〕+ 一次迁移所有引用 + 按需拆分合并一次性收敛 + 一次性的触发与边界 + 执行归重构不从 review 发起）；归类口径（本体归内容规范、执行归活动规范，放反即归位并把教训记进公共规范）在 `doc.adoc`「判据归内容规范、执行归活动规范」；执行规范在通用层 `specs/general/refactor.adoc`（与 review 并列的重构活动规范，逐面回指 doc.adoc 本体），执行步骤在 `prompts/refactor.adoc` 的文档重构检查面与实施步；`specs/general/review.adoc` 与 `prompts/review.adoc` 不得再承载这两面（file_forbidden 钉住）；一键优化规范 `prompts/spec-refine.adoc` 与登记表 `PROMPTS.adoc` 只点名与回指判据本体，可沉淀面（步骤/前置确认/要求与限制/易误用点/决策依据/验收清单/能力边界）各自回指既有判据、不新立第二套；『某类工作算不算反复做过、该不该沉淀、文档写得好不好、该不该拆并』属语义判断与运行时事实，交人/子 agent 复核"),
    ("变更日志排序方向恒为时间倒序（版本倒序即时间倒序）并以发布版本为一级分组、版本内按类型分组；两种条目形态（流水式/表格式）择一，表格式须有分组列/类型列/变更点/影响四列且影响列不得退化为变更点的同义重复、破坏性变更须逐行标注", "specs/general/changelog.adoc", "script/check_specs.py",
     "check_changelog_structure_guard",
     "check_changelog_structure_guard 钉住三处：①组织形态（**排序方向恒为时间倒序、版本倒序即时间倒序**——版本单调递增时二者一致，故不存在『两种要择一的排序』、正序即错；按版本分组为默认、版本号即发布标识、两种分组口径择一且**不并存**、类型闭集、空分组不写）；②表格形态的判据（四列列义、判据依赖关系与三条反向禁令（不得用类型分级代替破坏性变更标注 / 不得把影响写成变更点的同义重复 / 影响列写不出读者要做的动作即说明不该记）、破坏性变更逐行标注、表格里一条=一个变更点、要素齐备底线四项（类型/变更点/影响/标记））；③图书馆依据（Keep a Changelog / Conventional Commits / Conventional Changelog 三者齐备，且**如实标注是业界约定而非标准**——Keep a Changelog 自述没有标准格式）。实证失效（用户报告）：一个版本改了很多东西时单行流水式日志不可检索，用户对比两个 tag 后要求「根据模块和功能分类，做成一个表格」；反向失效是**换成表格后把影响列省掉**、**用类型列代替破坏性变更标注**，以及**把排序方向写成正序**或把『版本倒序』与『时间倒序』读成两种可择一的排序（用户口径：排序方式还是时间倒序、版本是越来越大的、版本倒序和时间倒序是一样的）。『某条条目是否真的写清了影响、表格是否真的可检索』"),
    ("提交信息须带类型前缀、破坏性变更须显式标注（`!` 或 `BREAKING CHANGE:` 页脚）", "specs/general/git.adoc", "script/check_specs.py",
     "check_commit_message_guard", "check_commit_message_guard 钉住「提交信息」节的形态（`<type>[(scope)]: <subject>` + 类型固定闭集）、可逐条核对的判定标准（首行无类型前缀即不合规）、破坏性变更须 `!` + `BREAKING CHANGE:` 页脚且**不得把某个类型默认为破坏性的**、正文写「为什么」与边界、以及**如实标注依据是业界约定而非标准**（Conventional Commits 自述 a lightweight convention on top of commit messages）；缺口来源：本集合早已把 Conventional Commits 1.0.0 原文收进图书馆，却只用它支撑变更日志的展示形态——提交信息这一「上游」空着，变更日志的「按类型分组」只能人工归类。『某条提交信息是否真的写清了影响』属语义判断；『某次提交有没有带类型前缀』可由提交历史机械判定，属引用方项目的运行时事实（本仓库不可见），靠引用方的提交检查或人 review"),
    ("HTTP 方法与状态码按协议语义使用（安全方法不得产生状态变更、幂等与重试对齐、状态码不得一律包 200、错误响应可统一为 Problem Details）", "specs/general/coding.adoc", "script/check_specs.py",
     "check_http_semantics_guard", "check_http_semantics_guard 钉住「HTTP 接口语义」三处：①条文与级别（安全方法不得产生状态变更 **L1**、幂等与状态码 **L2**、Problem Details **L3 可选**——级别不得被顺手改动）；②适用范围（无 HTTP 接口的项目不适用，避免高频误伤）；③图书馆依据（RFC 9110 安全方法/幂等/状态码与 RFC 9457 的**逐字**引文、以及「判据化取值 vs 标准原文」的同义性差异如实标注）。缺口来源：此前只覆盖路径命名风格，方法与状态码语义未覆盖（`GET` 承载写操作会被爬虫/预取在无人操作时触发副作用；错误包成 `200` 会让重试、缓存、监控与网关策略全部失效）。『某个接口实际用的是哪个方法、返回什么状态码』"),
    ("对外接口原则上 3s 内返回，非豁免长任务须转异步并留可查回执（豁免按接口语义判、不按名单判）", "specs/general/coding-runtime.adoc", "script/check_specs.py",
     "check_http_semantics_guard",
     "check_http_semantics_guard 钉住 `specs/general/coding-runtime.adoc`「接口响应时限与异步处理」六组锚点"
     "（3s 上限与异步受理、两类语义豁免与声明要求、受理落记录与幂等去重、异步任务进度与无界面时的进度/回执留痕、依据行与判据化取舍），"
     "以及调度器触发特征、族登记与公开面 README；『某个接口实际耗时多少、某处算不算数据接口或挂起响应接口』"
     "属运行时事实与语义判断，交人/子 agent 复核"),
    ("公共内容覆盖面须有清单且与实际一致（安装入口/公共片段/随规范分发的工具同样会被引用方取到）", "PUBLIC.adoc", "script/check_specs.py",
     "check_public_content_coverage", "check_public_content_coverage 钉住入口清单存在且被项目规范入口登记、两个公开入口都在清单里、清单点名的文件真实存在；『某文件到底算不算公共内容』属判定"),
    ("安装取文件须有随规范分发的抓手：清单从入口自身解析、一次取全（不手拼逐条下载命令）", "AGENTS_COMMON.adoc", "script/check_specs.py",
     "check_spec_fetch_guard", "check_spec_fetch_guard 钉住随规范分发的抓取脚本与其同名平台入口（`.sh`/`.bat`）存在、清单从入口的调度器登记解析（退回手工清单即回到「新增规范就漏一份」）、增量语义、落点边界校验、「不是站点首页」的判据（站点对未命中路径回落 200 + HTML，只判状态码会把 HTML 存成规范）、退出码语义、薄壳三件事与 `.bat` 纯 ASCII+CRLF，以及 AGENTS_COMMON/README 两处登记同步；**清单以外的附随文件**（站点索引页，`FOLLOWUP_FILES` ＋ `refresh_lagging_followups`）由 `check_fetch_self_update_guard` 钉住「每轮另核一遍」——它不在清单里、自更新又只在脚本自身变了时才动手，两处各管一半、不得互相顶替"),
    ("取规范须显示下载进度与明细、下载完成不关窗口（进度逐份即吐、入口按需停住）",
     "script/fetch-specs.py", "script/check_specs.py",
     "check_fetch_progress_guard",
     "check_fetch_progress_guard 钉住用户口径「fetch-specs 显示文件下载进度及其他明细，下载完成"
     "不要关闭窗口」的两半、且两半互不替代：①**进度与明细**在逻辑代码一侧（逐份打完即吐、直接写 "
     "stderr 并 flush、进度行带份数/状态/字节/耗时且**分子只数终态**（重试那一行不推进，否则收尾"
     "会出现 `[48/47]`）、收尾有总账、进度走 stderr 而结果走 stdout，并把 `threading.Lock` 不可重入"
     "这条自锁陷阱写进注释）；②**跑完停住**在入口一侧（`.sh` 不得用 "
     "`exec` 换掉壳——换了之后取退出码与停住那两段一行都不跑、窗口照旧秒关；停住只认「自己开着"
     "一个终端」（判据取**标准输入**挂在终端上，`/dev/tty` 在重定向时照样可写、不能当判据），"
     "管道/重定向/CI 里立刻退出；`.bat` 用 `cmd /c \"… & pause\"` 且**先把退出码存下来**"
     "再返回——`pause` 自己会改 errorlevel）。规则数据在 `script/specs-rules/execution/`；"
     "「某台机器上双击到底有没有新开窗口」「隐藏/后台在本机这个版本上可不可行」属运行时事实与"
     "语义判断"),
    ("重新执行安装须能更新现有副本（安装脚本经常更新：以远程为准、内容不同才刷新，失败保留本地那一份）",
     "AGENTS_COMMON.adoc", "script/check_specs.py",
     "check_spec_fetch_guard",
     "check_spec_fetch_guard 钉住抓取脚本的默认语义是**以远程为准**（每份文件取回的字节与本地比较、"
     "不同才原子落盘；`--keep` 才回到「本地已有即不动」）与**取回失败保留本地已有的那一份**"
     "（不得把副本删掉换成没有），以及 AGENTS_COMMON/README 两处文档写明该语义——"
     "防退回「本地既有就跳过」：它把安装结果绑在「本地以前取过什么」上，远端修好了、加了一节规范，"
     "用户重跑安装仍旧什么都不做（用户实测诉求）；反向也拦「失败也把本地删掉」这把「没更新」"
     "变成「没有」的形态。『某次重跑是否真的取到了最新内容』"
     "靠实测与留证（本仓库按逐字节比对、`--keep`/刷新三态各跑一遍复核）"),
    ("长方法的反复调用点在本处加透传（跨类重复才上公共落点）",
     "specs/general/coding.adoc", "script/check_specs.py",
     "check_repeat_call_passthrough_guard",
     "长方法的反复调用点（用户提出）：同一处多次调用一个参数很多的（很长的）方法时，在本类加一层透传（方法体只是一句委托、参数原样交给被调方法），"
     "不得把长调用原样抄在每个调用点；透传的数量由本处调用点决定、不由被调方法的长度决定。**多条透传的去向按序取最先成立的一条**："
     "① 改被调方法自身的形态（参数对象 / 提级取值）让调用点本来就短；② 该操作已有等价入口时改用那个入口；"
     "③ 上两条都不成立（同一份透传在多个互不相干的类里各写一遍、且跨类透传改不动被调方法）才在公共落点加一处透传或只加一次的公共创建/取值方法。"
     "判据本体唯一落点在 specs/general/coding.adoc「代码复用」的该条 bullet，由 `check_repeat_call_passthrough_guard` 钉住——**按该条自己的正文核**（bullet_tokens：「代码复用」节相邻条目含"
     "「公共方法」「抽离」「重复」等字样，按整节核会把抽走的要点兜住）；另核 Java 栈载体行、锚点清单条数（anchor_count）、调度器识别特征与 README 同步。"
     "**双向拦**——既拦「去向分档被抽走」，也拦「短调用也被要求加透传」。"
     "只钉「判据是否仍在」——「某一处算不算很长」「某两个类算不算互相不相干」属语义判断，交人/子 agent 复核"),
    ("取规范脚本先更新自身、再照新清单取全（脚本自己的清单解析口径变了也不漏取）",
     "script/fetch-specs.py", "script/check_specs.py",
     "check_fetch_self_update_guard",
     "check_fetch_self_update_guard 钉住脚本侧 `script/fetch-specs.py`：**真的**有取回自身的"
     "执行体（`update_self`）、**当轮即生效**（新版本落到**本次真正在跑的那份**：`_real_script` 按 `sys.argv[0]` "
     "认真身，就地换成后 `os.execv` 当轮重启、退出码来自重启后的那一轮，由新版跑完这一轮；"
     "**不得**只“留个标记等下一轮”——那只作换不动真身时的兜底，用户追问“更新的时候，就要及时生效吧？还等下一次？”）、"
     "换法**跨进程可见**（`hand_off_self` + `SELF_HANDOFF_SUFFIX` 后缀文件，"
     "**不得**退回环境变量——子进程设的变量回不到调起它的壳，本轮实测：机制形同没有）、"
     "留不下待换标记时**如实警告**、`--keep`/`--list` 不做。**公共入口不写这一条**（用户口径："
     "『fetch-specs.py 自己更新就行，不需要写出来』——脚本自己更新是脚本内部的事，取规范的人不必知道"
     "『脚本会换自己』），故本道只核脚本自己那一份、不核 `AGENTS_COMMON.adoc` 里有没有这条。"
     "失效形态：清单解析口径在脚本里，远端改了脚本时旧脚本只会照旧口径取、新东西静默不进副本"
     "（『看着取全了、其实少了几份』）。『某次是否真的当轮换上了』属运行时事实，交人/子 agent 复核"),
    ("多模块项目的模块间依赖须有完整依赖关系文档（UML 表述、查依赖先读它、缺失即新增、不重复声明）", "specs/general/doc-design.adoc", "script/check_specs.py",
     "check_dependency_view_guard", "check_dependency_view_guard 钉住「依赖关系文档（模块间依赖的唯一视图）」节的要点（完整 / UML 优先 / 固定路径可直达 / 先查本文档 / 缺失即新增 / 同提交同步 / 不重复声明 / 与构建工具边界）与两处指向（加载调度器、依赖规范）；『某个项目的依赖视图是否真的完整、有没有过期』"),
    ("取规范副本的落点取完即只读、严禁任何项目改动它（不仅是规范里定义，文件本身也变只读）",
     "AGENTS_COMMON.adoc", "script/check_specs.py",
     "check_readonly_landing_guard",
     "check_readonly_landing_guard 钉住两处、互不替代：① 脚本侧 `script/fetch-specs.py` **真的**算权限位"
     "（`_READ_ONLY_FILE_MODE`/`_READ_ONLY_DIR_MODE`）并**真的**调 `chmod` 把落点收紧成只读"
     "（`_make_read_only`）、落盘前只恢复本脚本所需的最小写位（`_ensure_writable`，故只读不挡"
     "「默认以远程为准」的更新）、入口脚本保留执行位；② 规范侧 `AGENTS_COMMON.adoc`「取规范到"
     "本地副本」与入口模板写明「落点只读」「严禁任何项目改动它」与「只读由本机文件系统保证」。"
     "用户口径的重点是「**不仅仅是规范里定义，文件本身下载后要变成只读**」——只核文本时落点仍"
     "可写、项目照旧能就地改规范副本。『某个项目到底有没有改过落点』属运行时事实"
     "（本仓库看不到引用方的工作区），交本机文件系统与实测复核（只读位让它从『看不出来』变成"
     "『当场失败』）；『有没有真的生效』可由端到端用例实测（只读树上的更新、非特权调用方的写入被拒、"
     "`--no-scripts` 下入口执行位照旧恢复）；"
     "**平台边界也核**（PR 返工）：`os.chmod` 在 Windows 上只切只读属性，故「目录去掉写位＝"
     "不能在其中增删改名」这句**须带平台限定**——脚本头部「已知限制」、`_make_read_only` 的 "
     "docstring 与规范侧三处都要写明，无条件断言会让 Windows 读者以为落点真被强制；"
     "**收尾不得被异常跳过也核**（PR 第二遍返工）：`http.client` 的 `HTTPException`"
     "（`IncompleteRead`/`BadStatusLine`）**不是** `OSError`，若不归一就穿过只 `except OSError` 的"
     "取文件逻辑、把整脚本掀掉——那条「整棵树收紧成只读」的收尾一次都不跑，落点留在 `755`/`644` 的"
     "可写态且毫无提示（一次网络抖动就让本防线收益归零），故 `fetch_text` 须把网络层异常归一成 "
     "`OSError`，且取文件那一段须有兜底（单个文件任何异常都不得掀掉整批）"),
    ("入口占位须保留三要点：优先取到本地副本 / 取不到就直接读远程 / 需要最新规范时再运行一次即是更新",
     "AGENTS_COMMON.adoc", "script/check_specs.py",
     "check_shared_cache_guard",
     "check_shared_cache_guard（内含 `_check_install_entry_placeholder_lines`）钉住入口模板那行的三个要点"
     "——缺『优先取到本地副本』则网络不可达时本地那份可读副本没有了、缺『取不到就读远程』则把可选的一步"
     "读成前置条件、缺『再运行一次即是更新』则用户重跑安装仍拿本地旧副本（而入口占位还会被判成与模板一致、"
     "连那几行都不更新——用户实测两次点名『还是没改』）；`check_install_codeblock` 只核每行独立成行 + 空行完好，"
     "拦不住措辞回退（本轮实测复现：把要点删掉/合并后 `check_specs.py` 仍报 OK）。**本条只钉『优先取到本地副本』、"
     "不钉具体落点**——入口占位那一行只说『取到本地副本』，落点路径在下一行单独写；"
     "『取不到/更新』的实际行为由 `script/check_specs_test.py` 的端到端用例（本机 HTTP 服务当远端）与人工复核承担"),
    ("防线清单与删除记账：防线个数、反例用例的落点、台账点名的防线名三者都不得在无记账的情况下减少（清单本身不得出现断号）",
     "AGENTS.adoc + script/check_effective.py", "script/check_specs.py",
     "check_guard_manifest",
     "check_guard_manifest 把四件事变成可核对的：①接线数按 `CHECKS` 序列**现算**、"
     "与清单表整段对账（**删一道防线**即少一行，diff 里必然可见）；②每道防线的反例"
     "落点在不在，看它自己那一份行正文在不在——那个数由测试类名现数、**不再另记一个总数**"
     "（总数同文件内删一条加一条就能维持，删了什么一个也看不见）；③台账**逐条声明**的抓手须"
     "真实存在且真的会被调用——『定义了但没人调』的防线看起来还在、却永远不会执行，"
     "**且没声明就没核对**（旧判据只核『备注里点名的名字存在』，于是『有抓手』这个数字可以靠"
     "把备注里的防线名删掉维持——删名字比删防线容易得多）；④脚本头部清单不得出现断号。"
     "实证失效（本轮实测复现）：一道防线被从 `main()` 摘掉、它的 8 条反例用例一并被删，"
     "`check_specs.py` 报 OK、单测全通过、台账上的『抓手数』也没变；台账里的防线名改成不存在的"
     "名字仍报『有抓手』；清单两条被整条删掉仍报绿。『某次删除是否该被批准』"
     ""),
    ("已被证否的旧口径不得写回：口径被现场实测证否后，描述该口径『旧错法』的特征措辞不得再写回脚本注释/文档字符串",
     "AGENTS.adoc（本仓库自身工具）", "script/check_specs.py",
     "check_stale_wording_guard",
     "`check_stale_wording_guard` 把**实测证否**的口径的**特征措辞**外置成规则数据"
     "（`script/specs-rules/_tokens.toml`）、逐条核『有没有被写回来』。失效形态：口径被证否后"
     "改掉的是**方向**，而『旧的错法长什么样』只留在改动记录里——下一个人照旧句子复述一遍就把"
     "错口径带回注释（本仓库实证：`def test_` 的旧计数口径在被证否之后仍在多轮沿革里成串出现）"
     ""),
    ("入口文档须给『隔一次会话还认得回来』的清单：安装与取回口径的落点路径与取规范脚本路径、副本检索路径、取回与更新方式、要跨会话保留的本项目信息（落点只有用户家目录下的一处）",
     "specs/general/entry-doc.adoc + AGENTS_COMMON.adoc", "script/check_specs.py",
     "check_entry_doc_manifest",
     "check_entry_doc_manifest 分两处核：①**判据真源** specs/general/entry-doc.adoc"
     "（唯一持久落点/新实例只看到项目里的文件/与临时产物的分界/项目自身规范优先/『唯一真源』声明）；"
     "②**入口模板** AGENTS_COMMON.adoc「安装与更新」只核**路径链与副本两要点**（规范入口与"
     "取规范脚本两条路径齐；缺取规范脚本路径则新实例不知道"
     "如何去下载规范，用户实测点名；落点=用户家目录/用户路径下的 `.cache/agent-specs`，按**要点**核"
     "『用户侧词的任一写法 + 落点名同现』、不核某一种写法的字面值；`fetch-specs`+『再运行一次』；"
     "下载来的**安装脚本**（取规范脚本与其平台入口）同样落这一处——"
     "用户口径是『所有下载的文件』，故 `check_shared_cache_guard` 另钉住脚本侧那几件"
     "（`INSTALL_SCRIPTS` 清单、落点里只保留文件名、落点里的入口须能直接跑），"
     "公共入口侧则钉住『下载的文件一律只落这一处』这条要点），"
     "**不核模板的小节结构**——模板写成什么样**以用户手工编辑的形态为准**（用户点名不要 "
     "`= Agent 规范入口` 标题与『规范与安装文档的位置/规范副本的位置/本项目持久化到入口文档的信息』"
     "三节；上一版判据按节标题核，结果是把用户删掉的三节又『补』了回去，等于拿机械判据盖掉用户的"
     "手工编辑，故已撤）。落点那一档曾核字面值，核字面值时一次措辞精炼就让判据空转（本轮实测："
     "`~/.cache/agent-specs` 的写法被旧判据判为缺失），故改按要点核；"
     "**『取回与更新方式』那一档只在模板那一段内核，且模板里本来就有 `fetch-specs`+"
     "『再运行一次』——故它管不到「取规范到本地副本」一节被抽空**；该节现已收敛为『只写落点 + "
     "回指真源』，故『怎么取、怎么更新』由 `check_spec_fetch_guard` 收尾调用的 "
     "`_check_install_no_python_section` 核**真源那一侧**（`script/fetch-specs.py` 的头部注释："
     "一次取全 / 清单从入口自身解析 / 以远程为准 / `--keep` / `--base` / 解释器兜底与处置次序）"
     "写全，并核入口那一节**仍有落点与指向真源（及其部位）的回指**。用户口径是『这一节重复了』"
     "——同一件事实写两处即两处漂移，故判据**不得**再要求入口复述那些句子"
     "（要求复述=把重复判成合规）；反向：入口只剩指针、真源被抽空，两种形态都报红。"
     "『某次安装是否真把项目信息写进入口文档』"),
    ("安装流程的幂等更新：用户手工编辑过的模板内容不自动改回（用户改过的以用户改过的为准）",
     "AGENTS_COMMON.adoc「安装与更新」的「本流程可重复执行、且以远程为准」", "script/check_specs.py",
     "check_install_repeat_update_guard",
     "check_install_repeat_update_guard 钉住该节的三项要点——**用户手工编辑过的模板内容一律照原文"
     "保留**、**不自动改回**、不一致时**在汇报里指出等用户定**；缺它时『与最新模板不一致即就地"
     "更新为最新模板』会孤立生效。实证失效：上一轮实施据此把用户手工删掉的标题与三节『补』了回去，"
     "用户点名『我手动删的，你不要给我补上去』『以我的为准』——只在脚本注释里写『模板形态以用户"
     "手工编辑为准』挡不住下一次，实施者读的是安装流程本身。『某次安装是否真的没改回用户的手写』"
     ""),
    ("模板类内容须单独归类：要么不读、要么读全部的内容（代码模板）不与规则混放、各自独立（例外：有关联性或内容不多暂不拆）",
     "specs-project-maintainer/spec-lifecycle.adoc + AGENTS.adoc + specs/general/context.adoc", "script/check_specs.py",
     "check_template_separation_guard",
     "check_template_separation_guard 分栏核三处落点的**判据本体**：①真源在维护方自查层"
     "『要么不读、要么读全部的规范』（归类判据与三条判定标准、不得混放与其逐条判定标准、"
     "『各自独立』与例外、依据行）；②`AGENTS.adoc` 登记该落点（缺则执行者读不到这套判据）；"
     "③`specs/general/context.adoc`「生成效率」的公共侧一跳引用（公共侧只给方向、不写判据本体，"
     "避免同一条规则两处真源）。判据本体落在**维护方层**是归属判定：它描述的是『规范集合自己"
     "怎么组织』，对引用方项目不成立，写进公共内容即放错受众。"
     "『某份内容到底算不算模板类内容』"),
    ("取规范入口的解释器兜底：不把「机器上有 python3」当前提，且入口不得代为安装运行时",
     "specs/general/script.adoc + AGENTS_COMMON.adoc", "script/check_specs.py",
     "check_spec_fetch_guard",
     "check_spec_fetch_guard 钉住两个入口**按次序探测解释器、找不到就报错退出**"
     "（`_check_interpreter_fallback_entry_lines`：键须落在**同一条可执行行**上、次序只在"
     "候选代码行之间比较——只核全文关键词时，注释里写一句、或把某一级分支整条删掉都能骗过，"
     "本仓库实测复现；缺一即「没有 python 的机器上装不上规范」；`.bat` 一侧按 **PATH 判定**"
     "（`%$PATH:1` 那串判定）而**不试跑**——试跑跑的是逻辑代码，配置不在旁边时它自己以 2 退出，"
     "每个候选都像「跑不起来」，机器上明明有 python 却报没有可用解释器），"
     "以及**取回与处置口径的真源**"
     "（`_check_install_no_python_section` 核 `script/fetch-specs.py` 的**头部注释**：先按本平台"
     "既有软件分发方式装一个 python 3、只装 python2 不算「一个都没有」、入口不得代为安装运行时、"
     "报错退出非 0 不得静默继续、`curl … | python3 -` 那条远程执行形态同样要 python——"
     "真源侧被抽掉即报红；同时核公共入口那一节**仍有落点与指向真源（及其部位）的回指**，"
     "入口只剩一枚指针同样报红）——同一件事实只写一处，不得要求入口复述；"
     "反向钉住 `specs/general/script.adoc`「跨环境脚本」的边界条——**入口不得为「让逻辑跑起来」"
     "安装/下载/解压运行时**（改系统状态、要权限、对调用方不可预期；判据 ISO 9241-110），"
     "并钉住「可以做把逻辑层当命令直接跑的薄壳」这条，防把正当形态一并禁掉；"
     "『某台机器上到底有没有解释器、装了哪一个』"),
    ("对外接口命名带所属域/项目前缀（Feign 接口的 `Api` 前须带该域固定前缀，先例优先、无先例取项目名词首组合）", "specs/general/coding.adoc + specs/stack/java.adoc", "script/check_specs.py",
     "check_api_naming_guard", "check_api_naming_guard 钉住通用层条文与 L1、先例优先、无先例取词规则与实例（`user-center` → `UcUserApi`、`open-user-center` → `OucUserApi`）、可逐条核对的判定标准与存量口径，以及 Java 栈落点（Feign、指向通用条）、加载调度器两处识别特征、README 目录说明与图书馆依据落点（含如实取样标注）"),
    ("分页查询的返回类型与转换（普通接口 `Result<IPage<Rsp>>`、Feign 接口 `Result<自定义Page<Rsp>>`、字段转换走 `page.convert` 而不是新建 page）",
     "specs/stack/java.adoc", "script/check_specs.py",
     "check_pagination_guard",
     "check_pagination_guard 钉住**判据本体**（不是轴名——只核『有没有这一条』属防线空转）："
     "`specs/stack/java.adoc`「持久化访问（MyBatis-Plus / JPA 等）」里该条的两侧返回类型"
     "（普通接口 `Result<IPage<Rsp>>` / Feign 接口 `Result<自定义Page<Rsp>>` 并跟随先例）、"
     "`convert` 的**禁止面**（不得新建 page 再逐个搬运字段）、保留分页元数据这一理由"
     "（当前页/每页条数/总记录数/总页数——缺理由则本条的级别与处置被降级）、"
     "可逐条核对的判定标准（普通接口侧不合格 / Feign 侧 `new` page / 两侧先例互改 / 自我豁免）、"
     "与相邻条目的分工（元素不得是实体类、字段转换优先声明式映射）与存量随动迁移、"
     "依据行须如实写明这是本集合的取舍。失效形态：同一项目并存两套分页模型；"
     "**新建 page 时漏搬总页数既不报错也不提示、只在运行期表现为翻页失效**。"
     "『某个分页接口算不算普通接口、该处该不该用自定义 page』"),
    ("方法名与逻辑删除的对应（查询方法名即删隐面）——默认面取该技术是否自动附加删除标志条件、非默认面须带特征词，同一实体同一删隐面不得并存两个名字",
     "specs/general/coding.adoc + specs/stack/java.adoc", "script/check_specs.py",
     "check_logical_delete_naming_guard",
     "check_logical_delete_naming_guard 钉住**判据本体**（不是轴名——只核『有没有这一条』属防线空转）："
     "`specs/general/coding-objects.adoc`「持久化访问（数据库/缓存等）」三级小节里的默认面取值"
     "（不自动附加＝含已删 / 自动附加＝只取未删）、非默认面须带特征词、可逐条核对的四条判定标准、"
     "理由（删隐面只能从技术配置反推）、默认面的唯一例外（项目自身规范或既有先例、项目内只保留一种）、"
     "边界（只管按实体/表查询的方法名；显式参数形态与特征词等同）、存量随动迁移与依据行；"
     "Java 落点只给框架专名（`@TableLogic` 自动附加、`@SQLDelete` 不自动附加）并把判据回指通用层；"
     "图书馆侧登记本集合取舍。失效形态：同一条 `list()` 在未启用逻辑删除的库里返回含已删数据、"
     "在启用的库里返回只含未删数据，**名字一个字都没变**。"
     "『某个方法算不算按实体查询、这个名字算不算带了特征』"),
    ("成员与方法次序（新增成员按流程次序落点、可插前面或中间、重载相邻、数据转换方法跟随查询；只对新增成员生效）",
     "specs/general/coding.adoc + specs/stack/java.adoc", "script/check_specs.py",
     "check_method_placement_guard",
     "check_method_placement_guard 钉住**判据本体**（不是轴名——只核『有没有这一条』属防线空转）："
     "通用层的成员与方法次序（L1）、**允许加在前面（含最前面）或中间**、**不得一律追加到末尾**、"
     "重载相邻、先初始化/先被用到的在前、被依赖者在前（`ObjectMapper` 在 `RestTemplate` 之前）、"
     "例外（数据转换方法跟随查询）、对「位置即次序信息、追加序不报错」这一理由、可逐条核对的五条"
     "判定标准、边界（只管新增落点、不重排既有）、存量边界（只对新增成员生效、review 对既有位置"
     "不提出问题）与依据行（含本集合取舍声明）；Java 落点只给字段/方法/重载载体并把判据回指通用层；"
     "调度器两处识别特征、README 目录说明与图书馆取舍登记一并钉住。失效形态：新增成员一律追加到"
     "类末尾（历史追加序成了第二个次序来源），**新增的位置不报错**、次序无声漂移；重载被别的成员"
     "隔开、转换方法跑到查询之前。"
     "『某个方法的调用方与被调用方各是哪一个』『某次改动算不算新增』"),
    ("链式赋值顺序随字段顺序（链式调用里的赋值环节按字段顺序书写；实体类取映射表列序、其他类取成员次序，不另定一套顺序）",
     "specs/general/coding.adoc + specs/stack/java.adoc", "script/check_specs.py",
     "check_chain_assignment_order_guard",
     "check_chain_assignment_order_guard 钉住**判据本体**（不是轴名——只核『有没有这一条』属防线空转）："
     "通用层的赋值顺序随字段顺序（L1）、**字段顺序不另定**（回指既有两条、不得自成第二个次序来源）、"
     "赋值再排一个序即同一份字段清单的第二处呈现这一理由、可逐条核对的三条判定标准、语义例外"
     "（覆盖赋值与依赖前值；部分赋值按相对先后核对）、边界（只规定书写次序、不改求值语义、不要求补全字段）、"
     "存量随动迁移与依据行（含本集合取舍声明）；Java 落点只给载体（链式 setter、builder 链）并把判据回指通用层；"
     "模板文件的照抄约定、调度器识别特征与图书馆取舍登记一并钉住。失效形态：赋值次序与字段次序各自成序，"
     "**只改了字段、忘了赋值处时不报错**，次序无声漂移。"
     "『这次构建算不算同一处、这两次赋值的先后算不算语义相关』"),
    ("对象初始化：手动创建对象时链式初始化优先（builder > 链式 setter > 逐条 `set`，builder 优先跨语言任何支持 builder 的语言）、严禁有参构造初始化（唯一例外是对象内构造方法调用构造方法）",
     "specs/general/coding.adoc + specs/stack/java.adoc", "script/check_specs.py",
     "check_object_init_guard",
     "check_object_init_guard 钉住**判据本体**（不是轴名——只核『有没有这一条』属防线空转）："
     "通用层的对象初始化（L1）、**链式初始化 > 逐条 `set`**、**builder > 链式 setter（跨语言，任何支持 builder 的语言）**"
     "（builder 在 `build()` 前拿不到半成品）、**严禁 `new X(a, b, …)` 手动创建**（靶心：位置参数语义"
     "只在调用点凭顺序成立、加字段/调顺序时**调用点无一报错**）、**唯一例外是对象内的构造方法调用"
     "构造方法**（含「误用形态」防被读宽）、**框架驱动的创建不属手动初始化**、可逐条核对的四条判定标准、"
     "边界（不管对象内部/不管框架创建/不管次序）、存量边界（不发动全库改写）与依据行（含本集合取舍声明）；"
     "Java 落点只给载体与分档并回指本体；模板文件的照抄约定、调度器两处识别特征、README 两处同步与"
     "图书馆取舍登记一并钉住。失效形态：逐条 `set` 把创建打散成多行、中间态可被跨行读到；有参构造让"
     "字段增删**不报错**，错值运行期才现形。"
     "『某个创建点算不算手动初始化、某个类型有没有可用的链式形态』"),
    ("请求/响应类优先移动复用（给已有接口加内部调用接口时不新建一套，例外只有数据库实体类与含三方类型的类，本项目自身的依赖不算三方依赖）", "specs/general/coding.adoc", "script/check_specs.py",
     "check_api_contract_reuse_guard", "check_api_contract_reuse_guard 钉住通用层条文与 L1、两种例外（数据库实体类除声明外不移动 / 类里引用了第三方类型）、边界（**本项目自身的依赖不算三方依赖**——该字句缺位等于给出一个随时可套用的豁免口）、「移动而非复制、同步更新原引用」的动作、可逐条核对的判定标准（另建同构类 / 同名或仅差包名 / 复制不改原引用 / 以「依赖本项目其他模块」为由拒绝移动 / 移动数据库实体类而无声明）、存量随动迁移与依据行，以及调度器识别特征与 README 同步；『某次是否真的移动了类、是否真的跟随了项目先例』"),
    ("HTTP 接口路径优先用中划线（kebab-case）（不得用下划线或驼峰；服务路由/网关前缀与已发布对外路径照旧）", "specs/stack/spring.adoc", "script/check_specs.py",
     "check_api_contract_reuse_guard", "check_api_contract_reuse_guard 钉住**唯一落点**（技术栈层 `spring.adoc`）的条文与 L1、禁止下划线与驼峰、两处照旧（服务路由/网关前缀、已发布且外部依赖的对外路径）、判定标准（出现 `_` / 路径片段用驼峰或大写 / 同一接口内混用）、存量随动迁移，以及**通用层不得出现「HTTP 接口路径」专条**（该判据只在 Web 框架语境下有定义）与调度器 Spring 条目的识别特征；『某个接口路径该怎么写、是否属两处照旧』"),
    ("索引页只在目录已承载实质文档时要求，空目录不建、索引只做导航", "specs/general/doc.adoc", "script/check_specs.py",
     "check_index_page_guard", "check_index_page_guard 钉住「索引页的触发判据」（已承载实质文档才建 / 空目录与仅有索引页自己的不建 / 索引只做导航不得复制上一级内容 / 模块级导航由模块 README 承担）与 specs/general/doc-module.adoc 的「按需」口径（doc/ 下有实质文档才放 README、无则不建）；实证失效：AI 把「每级目录须有索引页」读宽成「每个模块都建 doc/README.adoc」，批量生成 48 个同构空壳索引）"),
    ("每次任务完成后同步更新受影响文档（设计/功能全览/进度/代码注释），注释也算、同一提交内、变更日志不在此列", "specs/general/doc.adoc", "script/check_specs.py",
     "check_doc_sync_guard", "check_doc_sync_guard 钉住 `specs/general/doc.adoc`「每次任务完成后同步更新文档」八组要点（识别特征与背景、每次完成后同步且同一提交内完成漏一项与没做同判、核对面四类逐个问并给出更新或为何不受影响的落点、注释也算文档一并核对、按信息归属落点不另造第二份、变更日志不在此列、执行经过与阶段过程不在此列〔文档按阶段收敛、git 管理的文档只留最终结论与取舍，动手前计划/进度/修复复核过程与临时文件名路径写完测完须去除，过程进度要写就只能是临时文档不进 git——用户口径『谁让你加的流水账』〕、依据行与取舍声明），并核必加载层 `specs/core/CORE.adoc` 的浓缩底线（四类核对面 + 回指判据本体，保证纯代码任务也每次核对）与公开面 README 两处登记同口径；用户口径（Issue）：『每一次任务完成后，都需要更新文档（设计文档、功能全览文档、进度文档及其他文档，包括但不限于），注释也算哦』。失效形态是收尾清单里没有「文档随改动对齐」这一步，读者按文档读到的仍是旧行为；「某次改动到底影不影响某份文档」属运行时事实与语义判断，交人/子 agent 复核"),
    ("一个功能只有一套端到端流程、多入口走同一条逻辑（按业务语义判同义、迁移以切换代替并存、第二套须能被查出）", "specs/general/module.adoc", "script/check_specs.py",
     "check_single_flow_guard", "check_single_flow_guard 钉住 `specs/general/module.adoc`「一个功能只有一套流程、走同一条逻辑」八组要点（识别特征与背景按业务语义判、一个功能只许一套端到端流程多入口汇聚按业务语义判同义、第二条流程须收敛到第一条不留并存、新旧迁移以切换代替并存、多入口与分层不算例外防误伤、第二套流程须有能被查出的手段、存量随动迁移、依据行与取舍声明），并核调度器模块识别行与公开面 README 两处登记同口径；用户口径（Issue 标题）：『同一个功能只有一套流程走同一条逻辑』。失效形态是同一功能长出第二套流程（新旧并存、多入口各编排一遍），两套底层逻辑各写一份、靠当前走哪条决定行为，而静态代码相似度检查看不出（两套编排完全不同）；「某两处算不算同一功能的两条流程」属运行时事实与语义判断，交人/子 agent 复核"),
    ("层间隔离：互不影响的层，写入不被另一层的资源闸门阻断（本地仓库槽位/竞争不得穿透到缓存写入；判据本体在 module.adoc）", "specs/general/module.adoc", "script/check_specs.py",
     "check_layer_isolation_guard", "check_layer_isolation_guard 钉住 `specs/general/module.adoc`「层间隔离：互不影响的层，写入不被另一层的资源闸门阻断」七组要点（识别特征与背景按职责是不是本无依赖判、层按职责划分依赖单向、一层内部闸门/等待/失败不得成为另一层写入前置条件且边界只禁无关层穿透、写入边自足不因无关层竞争丢失或改写并回指缓存三条硬约束、与流程唯一/缓存三约束/共享状态归属分工各自成立互不替代、存量随动迁移、依据行与取舍声明），并核调度器模块识别行与公开面 README 两处登记同口径；用户口径（用户 Issue（职责分层））：『职责分层，互不影响的各层不能互相影响；git-fleet 同步里本地仓库的槽位/竞争影响了缓存写入导致丢失仓库，写入缓存本身不受任何因素影响』。失效形态是缓存写入被排进本地仓库槽位队列、槽位被占时写出过期快照乃至空结果、仓库从缓存丢失；「某两层是不是本无依赖、某写入是不是被无关层槽位穿透」属运行时事实与语义判断，交人/子 agent 复核"),
    ("正交功能开关隔离：作用域开关不得穿透到另一功能（每个用户可见概念单一真源、开关关闭≡概念不存在的逐字段等价、依赖单向只读、同义开关不得空转、归属变更同提交全口径同步；判据本体在 module.adoc）", "specs/general/module.adoc", "script/check_specs.py",
     "check_orthogonal_switch_guard", "check_orthogonal_switch_guard 钉住 `specs/general/module.adoc`「正交功能开关隔离：作用域开关不得穿透到另一功能」七组要点（识别特征与背景按关掉 A 的开关 B 是否逐字段等价判、单一真源一方开关只门控自己名词下的行为、开关关闭≡概念不存在逐字段等价含可核对验收判据、跨概念依赖单向只读归属是派生字段、同义开关不得并存空转、概念归属变更同提交全口径同步、与层间隔离/公共层分支/取值唯一来源/架构例外登记分工及存量边界与依据行），并核调度器模块识别行与公开面 README 两处登记同口径；用户口径（用户 Issue（源与分组禁用））：『源和分组是两个概念……禁用分组时却无法推送拉取仓库，影响到源的功能，要调整公共规范从根上解决』。失效形态是分组开关经组归属写入、组态参与选源/推送、同义开关空转与术语/实现漂移穿透到源功能；「两个概念是不是本该正交、某开关是否只门控自己的行为」属语义与运行时判断，交人/干净子 agent 复核"),
    ("按主题抽象层级选检索载体：概念/建模类主题按七类可核对资产换检索载体（判据本体在 planning.adoc）", "specs/general/planning.adoc", "script/check_specs.py",
     "check_seven_way_carriers_guard", "check_seven_way_carriers_guard 钉住 `specs/general/planning.adoc`「按主题抽象层级选检索载体（L2）」三组要点（概念/建模类主题答案不长在业务仓库源码里、②③④路逐路换载体、七类可核对资产与判定标准），并核公开面 README 登记同口径；用户口径（用户 Issue（源与分组禁用））：『这种概念问题，不会有针对这种概念去新增仓库什么的……七路调研的公共规范需要优化一下』。失效形态是概念性主题按业务实现仓库与风格指南找，第②③④路空转却自称七路查完；「某主题属哪个抽象层级、取哪条素材」属语义判断，交人/干净子 agent 复核"),
    ("概念归属判定：动手前先判归属/显式关系/依赖方向，未定则一次问清（判据本体在 planning.adoc）", "specs/general/planning.adoc", "script/check_specs.py",
     "check_concept_ownership_guard", "check_concept_ownership_guard 钉住 `specs/general/planning.adoc`「概念归属判定（L1，动手前闸门）」四组要点（动手前判归属/关系/方向/是否写进对方字段且未写明不得写接口表字段开关、与确定事项/方向性事项分界、先自查后一次问清的四条门槛、判定标准与边界），并核公开面 README 登记同口径；用户口径（用户 Issue（源与分组禁用））：『我提到主源，结果把主源这个概念变成了源的概念……概念搞错归属』『该如何在 ai 搞错概念和频繁向用户询问之间找一个平衡？』。失效形态是把「用户提到某名称」误判成确定事项直接动手；「某名称归属哪个概念、自查后是否该问人」属语义判断，交人/干净子 agent 复核"),
    ("概念间关系与关联隔离：关系不进数据字典与功能全览，先判 Free 再声明最小单向关联，身份与引用分家（判据本体在 terminology.adoc）", "specs/general/terminology.adoc", "script/check_specs.py",
     "check_concept_relationship_guard", "check_concept_relationship_guard 钉住 `specs/general/terminology.adoc`「概念间关系与关联隔离」六组要点（识别特征与为什么单列、关系须有唯一真源逐条写明归属/基数/依赖方向/身份与引用归属/停用行为、先判 Free 再显式声明最小单向关联、身份与关联分家引用不授予所有权、关系落地与漂移核查及与既有条目分工和存量边界、依据行与取舍声明），并核 review.adoc 必查回指、refactor.adoc 重构须落地检查面、功能全览一行入口、任务提示词承接面与 `templates/concept-relationship.adoc` 模板同口径；用户口径（用户 Issue（源与分组禁用））：『数据字典确定了某个东西是什么，但是和其他东西的关系，有定义吗？功能全量文档里会记录吗？……类似于 user_id 是属于 user 表的id，概念与概念之间如何去关联与隔离？』『review、重构时，这算问题要查出来，然后要改』。失效形态是归属被顺手写进基础概念的配置/状态/持久字段；「两个概念本该是什么关系」属语义判断，交人/干净子 agent 复核"),
    ("架构约束的有意例外须逐条登记、未登记按违规处理（判据本体在 doc-design.adoc）", "specs/general/doc-design.adoc", "script/check_specs.py",
     "check_arch_exception_guard", "check_arch_exception_guard 钉住 `specs/general/doc-design.adoc`「架构约束与例外登记」六组要点（识别特征与背景按有意例外还是抽象泄漏判、有意例外须逐条登记含位置/违反哪条/为何必须/代价、未登记按违规处理且举证责任在登记方、例外清单可核对只减不增改动触达同提交核、与依赖视图/层间隔离/一功能一流程分工且存量随动迁移、依据行与模板指向），并核模板 architecture-exception.adoc 与公开面 README 登记同口径；用户口径（多项目调研取长）：调研所列项目各自结构/架构/设计问题、对比公共规范取长补短补缺失规范与模板、全网调研各项目最佳实践；实证是 ai-hub 显式登记三处有意反向边使读者分得清有意取舍与抽象泄漏；「某条反向边是不是有意例外、理由成不成立」属语义判断，交人/子 agent 复核"),
    ("身份键只由稳定语义构成、可变元数据不参与身份（判据本体在 coding-objects.adoc）", "specs/general/coding-objects.adoc", "script/check_specs.py",
     "check_identity_key_guard", "check_identity_key_guard 钉住 `specs/general/coding-objects.adoc`「身份键的稳定性」六组要点（识别特征与背景按本质未变时键是否稳定判、身份键只由稳定语义构成不得掺可变元数据、可变元数据只旁挂不参与身份相等判定、身份算法一处定义其余取用、缓存键/路由键是查找坐标不等于身份键按问是不是同一东西还是问在哪个槽位找到分工、存量边界与身份键变更按破坏性变更及依据行），并核族入口 coding.adoc 与公开面 README 登记同口径；用户口径（多项目调研取长）：同上；实证是 any-file 的 FileId=BLAKE3(manifest) 且 mtime 不参与身份、query-harbor-url 用路由键作查找坐标；「某字段算不算可变元数据、身份键该怎么取」属语义判断，交人/子 agent 复核"),
    ("块初始化变量：一个变量一个块、块紧挨变量（人眼在变量处就能看到值，判据本体在 coding-shape.adoc）", "specs/general/coding-shape.adoc", "script/check_specs.py",
     "check_block_init_adjacent_guard", "check_block_init_adjacent_guard 钉住 `specs/general/coding-shape.adoc`「块初始化变量：一个变量一个块、块紧挨变量」六组要点（识别特征与背景按是不是块初始化判、一个变量一个块不得一块多变量、块紧挨变量站在变量处一眼看到值、与成员次序/链式赋值分工与执行次序语义优先的边界、存量随动迁移、依据行与取舍声明），并核调度器「任何代码活动」、族入口 coding.adoc 加载表、公开面 README 三处登记同口径；用户口径（Issue）：『如果要通过块（静态块、构造块）初始化变量，则一个变量一个块，变量后面紧挨着块，不然后面越来越多人眼找不到值』。失效形态是多个变量的初始化塞进一个块、块与变量隔得远，变量一多就对不上号、人眼找不到值；「某处到底是不是块初始化、块与变量是不是真紧挨」属运行时事实与语义判断，交人/子 agent 复核"),
    ("错误码码值形态：点分分层字符串（形态与取值由约定给出、不写死，判据本体在 feedback.adoc）", "specs/general/feedback.adoc", "script/check_specs.py",
     "check_error_code_shape_guard", "check_error_code_shape_guard 钉住 `specs/general/feedback.adoc`「错误码的码值形态：点分分层字符串（形态与取值由约定给出、不写死）」七组要点（识别特征与背景按定码值形态判与位数/数值解析/过长的失效、点分分层怎么分段由本集合约定给出不写死不设段数下限与上限不规定首段角色各段取值也不写死、按段伸缩不按位宽切分长度给建议但不写死具体数值也不规定必须设上限、父段可单用写法由约定统一不写死段内分隔符、只做字符串等值或按 . 切段前缀比较不得按数值解析、已发布码不改改语义新增码并标弃用旧码且码表唯一真源文案分列、依据行与取舍声明），并核调度器「定提示与反馈面」、公开面 README 两处登记同口径；用户口径（Issue + PR 评论）：『错误码形态＝点分分层字符串；段数不要限死（不要『至少两段』）、首段与后续段内容都可由约定给出任意内容，不一定是 HTTP 状态码、可自定义；长度给出建议不写死、不要长篇大论，错误码/状态码尽可能中立通用』。失效形态是用固定位数划段业务一多规则反复改、纯数字流水码难检索、把码当数字解析 parseInt 静默折叠成父码，以及码长到各系统吃不下；「某条码值到底合不合规、某段算不算见名知义」属运行时事实与语义判断，交人/子 agent 复核"),
    ("新增 SQL 文件默认临时、不进正式文档与 git（判据本体在 sql.adoc；按路径判在 common-dir.adoc）", "specs/general/sql.adoc", "script/check_specs.py",
     "check_sql_file_role_guard", "check_sql_file_role_guard 钉住 `specs/general/sql.adoc`「SQL 文件的角色（新增默认临时）」四组要点（识别判据与和 SQL 写法的分工、新增 SQL 默认临时写入项目根 tmp 不进正式文档与 git 含判定标准、是不是临时按路径判回指公共判据不复制、临时目录通用规则回指不另立第二份的边界），并核调度器「写/改 SQL、新增 SQL 文件」、公开面 README 两处登记同口径；用户口径：『除非主动声明，否则所有新增的 sql 文件统一视为临时文件（写入 tmp），不进任何正式文档（临时文档可以进）、不进 git 管理』；按路径判那条已按用户更正抽到公共层 common-dir.adoc（由 check_temp_file_role_guard 钉住），本节只回指。失效形态是新增 .sql 落进正式文档目录或源码资源目录被当正式交付物提交；与 check_alter_merge_guard（钉同文件 SQL 写法、管语句怎么写）分工明确、不复制其正文；「某份 .sql 到底落哪个目录」属运行时事实与语义判断，交人/子 agent 复核"),
    ("是不是临时文件一律按路径判（临时目录内即临时、其外即正式，不按口头或形态猜；判据本体在 common-dir.adoc）", "specs/general/common-dir.adoc", "script/check_specs.py",
     "check_temp_file_role_guard", "check_temp_file_role_guard 钉住 `specs/general/common-dir.adoc`「四类公共底线」新增的公共判据（一份文件算不算临时唯一看路径：临时目录含 tmp 及其子目录、包括但不限于此类落点内即临时、其外即正式，不按后缀/形态/口头猜；主动声明了路径就按路径落位再判、口头与路径不得相反；对一切文件成立的公共判据 tmp/keep 共用，各类文件只写默认落点并回指不复制；三类判定标准），并核调度器本地目录条目、公开面 README 两处登记同口径；用户口径：『是否视为临时文件的标准是文件是否在临时目录下（比如 tmp 目录下，包括但不限于），根据文件的路径判断；这个是临时文件的规范，不是 sql 的规范，调整公共规范』；「某路径到底算不算临时目录」属运行时事实与语义判断，交人/子 agent 复核"),
    ("文档默认放项目根目录下的文件夹，仅功能专属时才放模块下（判据本体在 doc.adoc）", "specs/general/doc.adoc", "script/check_specs.py",
     "check_doc_location_guard", "check_doc_location_guard 钉住 `specs/general/doc.adoc`「文档默认放项目根目录下的文件夹，仅功能专属时才放模块下」四组要点（判据本体默认落项目根目录文件夹按主题建子目录不按模块铺开且仅功能专属才下沉模块、四条判定标准、四条边界含专属按功能归属判与代码注释不变与脚本例外与阶段模块回指、依据行与取舍声明），并核 doc-design/doc-lifecycle/doc-module 三处回指、调度器「注释与文档」行、公开面 README 同口径；用户口径：『除非有必要，否则文档统一放项目根目录下的文件夹里，慎重放到模块下的文件夹里，除非功能真的只涉及到此模块』。失效形态是文档按模块就近铺开、跨模块读者从根文档目录找不到、同一主题要翻多个模块才凑齐；「某份文档到底算不算功能专属、该不该下沉模块」属运行时事实与语义判断，交人/子 agent 复核"),
    ("设计文档第一步先给定义（先定名、再设计）：名称与定义先定下来，再写接口/表/错误码/用例；定义一改、下游同提交一起改", "specs/general/doc-design.adoc", "script/check_specs.py",
     "check_design_definition_first_guard", "check_design_definition_first_guard 钉住 `specs/general/doc-design.adoc`「第一步先给定义（先定名、再设计，L1）」五组要点（判据本体第一步先给定义且未定不得开写、三条判定标准、落点按作用域分档回指 terminology 不复制其判据、改定义＝改全部下游且同一提交并可引名称不复述、依据行与取舍声明），并核 planning 动手前那一面的承接、模板第 0 节的承接、doc-lifecycle 按批次增量写、调度器设计文档行与公开面 README 同口径。失效形态是接口/表/错误码/用例挂在一批命名上、而那个命名指什么从没定过（或只在一人口头）——定义错了后面全按错的写，改一处要连着改一串；「某次设计到底有没有先给定义、某个名称的定义算不算定全了」属运行时事实与语义判断，交人/子 agent 复核"),
    ("项目须有按功能组织的功能全览（每项能定位到实现与反证、行为变了同一提交内改它），需求事件流不承担这一职责", "specs/general/doc-lifecycle.adoc", "script/check_specs.py",
     "check_feature_overview_guard", "check_feature_overview_guard 钉住「功能全览（项目现有行为的唯一视图）」六组要点（按功能组织而不是按需求事件流、每项须给实现落点与反证判据并回指 spec/testing 的真源、细节按信息归属分写不得出现逐方法参数表、增删改同一提交内同步且移除须显式处置、落点按全局与模块分界且入口名固定 doc/features.adoc / <module>/doc/features.adoc 分份只按功能边界、每项按功能成节给功能级七项骨架且禁止按时间/Issue/改动批次成节），并核台账登记行、加载调度器入口与公开面目录说明三处登记同口径；用户口径（Issue）：『我的目的是需要有个项目的功能全览（包括细节），不是用户的需求流水账』。失效形态是**写成了事件流**——一份按时间/编号排的清单同样满足『要有一份全览』，却正好承担不了『项目现有行为』这一职责；「这一项到底算不算一个功能、边界画在哪」属语义判断，交人/子 agent 复核"),
    ("评论唤起新实例：评论即一次派发（要求须写清、可要求用干净上下文）", "specs/platform/cnb.adoc + specs/general/collab.adoc", "script/check_specs.py",
     "check_comment_dispatch_guard", "check_comment_dispatch_guard 钉住四处要点（平台层「评论唤起新实例（平台侧的派发入口）」节：入口形态/不放宽任何派发约束/一次评论=一次派发/干净上下文须显式要求且不是保证/仅点名不构成派发；通用层「派发入口」节同口径；AGENTS_COMMON.adoc 两处识别特征；README 目录说明同步），**重点拦『把该入口写成可放宽派发判据或可点名外部 Agent』与『把干净上下文写成默认』两种降级**"),
    ("改动范围边界：只改当前工作空间/当前项目，未声明即拒绝越界改动（引用 ≠ 授权）", "specs/general/scope.adoc + specs/platform/cnb.adoc", "script/check_specs.py",
     "check_scope_boundary_guard", "check_scope_boundary_guard 钉住两层同口径（通用层 scope.adoc 的「工作空间边界」与「平台上的仓库边界」两节 + 平台层 cnb.adoc 的当前项目口径与指向）+ 提示词公共片段 `scope-boundary` 同口径且两个提示词代码块内都引入"),
    ("机械防线的核对对象是判据本体、不是轴名（只核『要求/依据/判定标准』等轴名齐备即属防线空转）", "specs-project-maintainer/priority.adoc", "script/check_specs.py",
     "check_criteria_not_axis_guard",
     "check_criteria_not_axis_guard 钉住「机械防线的核对对象是**判据本体**，不是轴名（L1）」一节的四组要点仍在该节的**自身**正文里，"
     "且在维护方入口 `AGENTS.adoc` 可加载：①核对对象（钉判定标准里能拿去核对的那句话，不是轴名/条目标题）；"
     "②失效形态『只核轴名齐备即属防线空转』；③逐条可核对的判定标准（被钉的是轴名 / 抽掉判据句后仍不报红 / 靠相邻条目字样兜住）；"
     "④必配反例用例（『轴名齐全、判据被抽走』的改造下防线必须报红）。本轮实测：维护方最高关注项 P7 的『要求』被压成两句骨架，"
     "『要求/依据/判定标准』三个轴名都还在、防线全绿，而可核对的判据被整段抽掉；教训当时只写在 `script/check_specs.py` 与配套测试的注释里、"
     "**没有进规范正文**——下一个维护者读规范时看不到、只能靠翻脚本注释（判据存在但不可见=同构复发）。"
     "『某道防线具体钉的是不是判据本体』"),
    ("压缩提交：用户可明确要求、执行者应当照做（内容零变化、**默认压成一个提交**、只动本源分支、规则本体工具无关；平台侧另含先确认无人在用旧对象、force-with-lease、声明新旧 sha 对应关系）", "specs/general/version-control.adoc + specs/platform/cnb.adoc", "script/check_specs.py",
     "check_squash_commit_guard", "check_squash_commit_guard 钉住平台层「压缩提交」的追加口径（节 / 作用域只动本源分支 / 禁止形态的平台侧追加 / 先确认无人在用旧对象 / `--force-with-lease` 与「一般强推口径不适用」 / 与「NPC 禁合并」互不豁免 / 新旧 sha 对应关系声明 + 对象钉定侧的『合规动作』标注）**并钉住规则归属**：通用层 `specs/general/version-control.adoc` 承载工具无关本体、平台层须指向它（用户口称『版本管理』、未点名 git/CNB，规则本体留在平台层会让非 CNB/非 git 的引用方读不到）；**两边的降级都拦**（把条文删掉/降成建议、以及把用户可要求的压缩提交读成「强推违规」）；『某次压缩是否真的内容零变化、是否真没人基于旧 sha 工作、是否真的用了带租约强推』"),
    ("重命名与内容修改须分两个提交（P7）；且『合并成一个提交/压缩提交』的请求**未点名本条**时不覆盖它（其余提交仍默认压成一个）", "specs/general/git.adoc + specs/platform/cnb.adoc", "script/check_specs.py",
     "check_rename_split_guard", "check_rename_split_guard 钉住四处要点（git 规范「重命名与内容修改须分两个提交」整节的条目轴与要点、必加载层 `specs/core/execution.adoc` 的 P7 重申行、`AGENTS_COMMON.adoc`「最高优先级铁律」的登记、维护方清单 `specs-project-maintainer/priority.adoc` 的 P7 条目与级别），**并钉住与「压缩提交」的接口**：用户要求压缩提交/合并成一个提交而**未点名重命名与内容修改**时，其余提交默认压成一个、这两个提交**原样保留**（压缩后允许留下的唯一一组多提交；平台层「压缩提交」须写同口径，防平台侧自行把『要压缩』读成『压回一个』）；例外的『声明』须点名重命名与内容修改、须预先声明（只说合并/压缩不算）；**并按「条目自身」而非「整节关键词」核对**——边界条与平台层接口条的判据（未点名/临时中间提交/原样保留/判定标准）须在**该条自己的正文**里，被抽空或搬进相邻条目即报错（否则相邻条款的字样会兜住已消失的要求；本仓库实测：仅留轴标题、正文另议时旧法静默通过）；『某次是否真的分成了两个提交、压缩是否真的没把它们压掉』属运行时事实（git 记录），机械无法判定，交人/子 agent 用 `git log --follow --name-status`、`git diff <改名提交>^ <改名提交> -M --stat`、`git log --diff-filter=R -M --name-status` 复核"),
    ("压缩/解决冲突后须保留与目标分支的合并关系（目标分支仍是本分支的祖先、合并提交保留双亲、压缩不吞掉合并提交）", "specs/platform/cnb.adoc", "script/check_specs.py",
     "check_merge_relationship_guard", "check_merge_relationship_guard 钉住根因形态（照抄目标分支文件内容后另起单亲提交→目标分支不是祖先→平台仍报 code_conflict）、可核对判据（`git merge-base` 等于目标分支最新提交、`git merge --no-ff` 保留双亲 / `git rev-list --parents -n1`）、`--is-ancestor` 为假这一假绿信号、以及『压缩不吞掉合并提交（它是已并入的凭据）』；『某次合并是否真的建了双亲关系』属运行时事实（git 记录），机械无法在静态文本上判定，交人/子 agent 用 `git merge-base --is-ancestor` 与 `git rev-list --parents` 复核"),
    ("**压缩前须先并入目标分支的最新改动**——否则'压缩一次'就是'删一次'（分支停在旧基点时，相对目标分支的差异里混着'目标分支后来新加的东西'；**P0，用户提出**）",
     "specs/general/version-control.adoc + specs/general/git.adoc + specs/platform/cnb.adoc", "script/check_specs.py",
     "check_baseline_sync_guard",
     "check_baseline_sync_guard 钉住三处落点（**用户口称'版本管理'、未点名 git/CNB**，故判据本体在通用层）：① **通用层 `specs/general/version-control.adoc`「压缩提交」**——前置条（压缩前先确认已并入目标分支当前最新提交、未并入先并入再压缩、且这是压缩的**前置**）+ 可核对判定标准（一份为本分支算出的合并结果与仅按目标分支当前最新提交、同一基点算出的那份**逐条一致且为空**）+ **不得用'只把文件内容改成和目标分支一样'折衷**（内容上看不出来、而'已并入'并没发生过）+ 根因（差异里混进了目标分支后来新加的东西）+ 并入时**相对基线两侧核、不得整体取一侧**（含两档取值形态：文件级 / 内容级）+ **压缩前相对基线逐项核、两个方向都核**（目标分支在基线之后新增的一条不少 + 本分支在基线之后新增的一条不少）+ 与既有『解决冲突后须核查是否丢失内容』的**分工句**（那条核'冲突两侧'、本条核'分支自己的旧快照 vs 目标分支'，**另立一条不得互相替代**）+ 依据行（ISO 10007）；② **git 层**「冲突与压缩提交（git 侧落地）」——并入是否真实发生的**取值状态**、**'共同祖先恰好等于目标分支本身'时'目标分支是祖先'为真却不是'已并入最新'、不得以该关系为真顶掉本条**、相对基线的核对；③ **平台层**只补**本平台能观测到的后果**（既有关系判据与机械防线**全部报绿**、而压缩一次即整批删掉、且**随 PR 合并落进目标分支、不可逆**）+ 判定标准（交付说明里须给出取值、只说'分支是最新的'即不合规）+ 与既有条**互不替代**；另加 README 同步（公开面须点明既有那句关系判据在'没并入最新'的形态下**照样为真**、不能当凭据）。**失效形态（本仓库实证一次）**：一次外部实证里，源分支停在旧基点上、**从未同步过目标分支**，压缩一次即把目标分支上刚合入的两批改动带成删除（22 文件、+615/−1447）——而此时**全部既有文本防线与动作侧防线都报绿**（`git merge-base` 恰好等于目标分支本身，'目标分支是祖先'为真）；既有条文的前提'**若本分支此前已并过目标分支**'把这一形态**恰好排除在外**。**不得被判为既有条文的重复表述而合并**——两处各有分工句各钉一次。'某次压缩前到底并入过没有'属**运行时事实**（git 记录），机械只钉'要求文本仍在'，交人/子 agent 用 `git merge-base --is-ancestor <目标分支> HEAD`、按目标分支最新提交算出的差异检出复核"),
    ("本分支的返工基点须是目标分支的后代（`git merge-base --is-ancestor <基点> HEAD` 为真）——把分支重建在更早的分叉点上会**整批静默回退**基点之后合入的改动",
     "specs/general/git.adoc + specs/general/version-control.adoc", "script/check_specs.py",
     "check_base_ancestor_guard",
     "check_base_ancestor_guard 是**动作侧**（只读本仓库自身 git、不碰平台）：本次唤起时钉定的基点 sha **须是当前分支 HEAD 的祖先**——不是祖先即说明分支被重建成一条不再包含参照点的线，那正是『回退别人改动』的机械特征（与平台侧 `--is-ancestor <目标分支> <分支>` 为假是同一件事）。**用户口径（原话）：『靠 AI 自觉是不现实』**——故把『解冲突时两侧都留』从『自觉』落到**可核对的取值**上：内容侧天然看不出来（取一侧也编译得过、测试也全绿；规范要求的『两侧逐处并集』在被回退的工作区里已无迹可查），而『基点还是不是祖先』一句话能查、不依赖执行者记忆。与文本侧的 `check_merge_relationship_guard` **互不替代**（那条只核平台层条文写着，核不到本次动作）。**效力边界**：不给参照 sha（非 CNB 环境/平台未提供/该 sha 不在本仓库）时按**跳过**处理、绝不猜——那一半须靠平台侧保证。**本仓库实证**：一次『解冲突+压缩』把分支重建在更早基点上，`main` 上刚合入的一整批改动（8 文件 + 一整份规则文件 + 一道防线及其 23 条用例）被静默回退，而当时 `check_specs.py` OK、单测全通过、`check_effective.py` 缺失 0——全部防线都只读『工作区内容对不对』，没有一条读『基点对不对』"),
    ("冲突与压缩提交：先解冲突、再压缩（最终只有一个提交），且解冲突后须核查是否丢内容（**工具无关**——版本管理工具，不限 git/CNB）", "specs/general/version-control.adoc + specs/general/git.adoc + specs/platform/cnb.adoc", "script/check_specs.py",
     "check_conflict_resolution_guard",
     "check_conflict_resolution_guard 钉住三处（用户口称『版本管理』、未点名 git/CNB，故规则本体必须在通用层）：① **通用层 `specs/general/version-control.adoc`「冲突处理」**——三件要点（①先解冲突、再压缩、最终只有一个提交，含反向判据『拿还有冲突当不做压缩的理由』『拿要压缩当不解冲突的理由』；②**触发面写全**：『只被要求压缩、没被要求解决冲突也要先解冲突』——用户只要求压缩、没提解决冲突而分支实际有冲突时同样须先解冲突，含判定标准四态【用户本轮点名】；③解决冲突后须核查是否丢内容，含失效形态『整体取一侧收尾、不做逐处对照』与随对象定的三档核查判据）+ 工具无关性声明（点名 git 之外的版本管理工具如 SVN）+「压缩提交」节写明**压缩不等于解冲突**；② **git 层 `specs/general/git.adoc`「冲突与压缩提交（git 侧落地）」**（**按节取文本**——别处也提 `rename`、`--ours`，全文匹配会把『本节被掏空、命令搬到别处』读成齐备）——`--ours`/`--theirs` 取一侧这一失效、`git diff --name-status`/`rename` 强制核对、『最终只有一个提交』的 git 侧命令；③ **平台层 `specs/platform/cnb.adoc`**——只留追加口径且须**指向通用层规则本体**、交付形态按本平台表达，且**「冲突处理」与「压缩提交」两节都须写全触发面**（『只被要求压缩提交』时冲突处置不豁免、含祖先关系可核对判据与『解冲突不是合并』的边界；「压缩提交」节另须**按该节自己的正文**写明『先解冲突、不得留在原地只做压缩』的接口条——台账声明了本节写全触发面，那就得真的核到它）；另加调度器与 README 同步。**按节取文本**（同文件别处也提到『冲突』与『压缩』，全文匹配会把『条文从本节删了、别处还提了一句』读成齐备）；『某次解冲突是否真的两侧内容一条未丢、最终是否真的只有一个提交』属运行时事实（git 记录），机械只钉『要求文本仍在』"),
    ("CNB NPC（CI/CD 执行者）严禁合并 PR、人工要求或直授也必须拒绝", "specs/platform/cnb.adoc", "script/check_specs.py",
     "check_npc_merge_guard", "check_npc_merge_guard 钉住八处要点（禁令本体 / 无豁免含『授权不免除』 / 可逐条核对的判定标准含本平台实际合并入口 `cnb pulls merge-pull` / 与「冲突处理」不矛盾的边界 / **按执行环境保证**『与谁在跑无关、不得把「我知道这条规则」当保证、人以外的自动步骤不构成人工』 / **本仓库实证失效**记录与固定形态『最后一个动作的默认读法是交付到 PR 分支为止』 / 提示词公共片段 `delivery` 同口径 L1 条 / **题面开头 `intro-rules` 的『合并提交 = 把提交历史压成一个合规提交，不是合并 PR』** / 公开提示词入口 PROMPTS.adoc 同步）；**动作侧的 `check_merge_state_guard` 是第二道**（核**提交说明与分支状态**：提交说明里出现合并动作 + 已合并的话术即报红、源分支 HEAD 不等于并发唤起时钉定的 sha 即报红、本分支历史出现合并提交即报红）——这是本条**唯一**能覆盖『动作真没做』的一半：文本侧再全也只证规则写着。**本仓库实证**：曾把用户的『压缩提交』读成『合并 PR』、跳过其真正要求的那件事直接合并并回『已合并 ✅』，而当时三道文本防线**全部报 OK**"),
    ("提示词取值路径与装配状态：不得给『渲染视图下已展开』这类与路径绑不上的笼统说法", "PROMPTS.adoc + prompts/_common.txt", "script/check_specs.py",
     "check_prompt_delivery_surface_guard", "check_prompt_delivery_surface_guard 钉住公共片段「查看与复制方式」的按路径判据（装配过的：IDE 预览/asciidoctor/站点页面内渲染；未装配的：远程原始文件地址/本地读取——直出仓库字节、**逐字节一致**）、各提示词读取说明的判定口径、PROMPTS.adoc「取值路径与装配状态」的三行判据表与『不是三种版本的提示词』『L1 实证话术』两条、以及维护方入口的口径与抓手名；**本仓库实证**：把站点原始文件地址当渲染视图、据此以为片段已展开（实测该地址与工作区逐字节一致、指令仍在）；『某次取值实际是否装配过』属运行时事实，交人/子 agent 用 curl 原始文件地址逐字节比对复核"),
    ("不得自行发评论唤起自己：评论派发的\"下一次\"只能由人发起（防无限派发）", "specs/platform/cnb.adoc + specs/general/collab.adoc", "script/check_specs.py",
     "check_self_dispatch_guard", "check_self_dispatch_guard 钉住五处要点（平台层「评论唤起新实例（平台侧的派发入口）」的 L1 本体与判定标准四态（新增评论指向本次唤起名 / 以\"分两步更清楚\"自我豁免 / 实际发出 / 转交他人代发）+ 判据钉在\"这条评论发出去没有\"+ 正当形态（先停 + 一次\"停下确认\"、由人另发评论）；通用层「派发入口」的同口径条；两个提示词代码块内的同口径步骤；PROMPTS.adoc 与 README.adoc 的登记同步；调度器两处识别特征），**并钉住该禁令的适用面**（用户澄清\"这个只适用于 cnb\"）：平台层须写明\"须由与执行者相同的 Agent 承担验证\"**只在本平台成立**、**本平台之外不适用**、环境不提供同 Agent 子执行者时**不得援引该条拒做或把任务停在中间**且**验证与交付不因此缺失**；通用层须写明\"**不是无条件成立的规则、以平台层写明为前提**\"；`specs/general/verify.adoc` 须标注\"**适用面由平台层限定**\"——**重点拦\"把禁令删掉/降级成建议\"、\"把转由他人代发删掉\"、\"把适用面删掉（该要求被外推成平台无关的强制前提）\"三种降级**"),
    ("动手改文件前先读要改的那一处（不得按记忆写入——该处可能已被改过、会把本地内容覆盖掉；核对对象只到要改的那一处、无关部分不必读）", "specs/general/planning.adoc「要改的那一处是否已实际读过（改动面按处读）」", "script/check_specs.py",
     "check_dev_flow_guard", "check_dev_flow_guard 钉住**本文本的判据本体**（核对对象「要改的那一处现状」、三条判定标准、**边界**「不得读成每个文件都要通读」）+ 必加载层那句底线的锚点 + **本条是否回指两处落点**（`specs/core/execution.adoc`、`specs/general/self-check.adoc`）。**回指只证明「这条要求自己声明了两处落点」**——两处落点各自的内容另行核：必加载层由 `check_dev_flow_guard` 的 `execution.adoc` 组核，自检关口那一问由 `check_self_check_guard` 核（该问与判据回指各一条锚点）；『某次到底读没读要改的那一处』属运行时事实（读取动作发生在会话里），机械核不出来，交人 review"),
    ("需求先找参照物：调整内容（含新增）时须按**常设七条检索面**查（业界标准/权威约定、业界规范与权威风格指南、高星开源仓库的既有实现、竞品同类产品怎么做、反例与失效形态、领域专家的公开实践与工程博客、本项目先例），有更优的设计用更优的、素材先核前提再取，查不到须说出查证方式并标未确证；用户提出「调研」即按这七路自己逐路找全、不回问范围", "specs/general/planning.adoc", "script/check_specs.py",
     "check_dev_flow_guard", "check_dev_flow_guard 钉住 planning.adoc「需求先找参照物（L1）」的条（七条检索路常设）与「取舍次序与冲突」条（标准给下限与必须／高星与竞品给通行形态、多数做法不等于必须／反例只改方案不立规则／专家实践给理由与代价不单独成规／标准缺位时先例优先／先核素材前提）及六类判定标准（说不出参照物与检索动作 / 有标准可循却自造一套说法 / 有更优设计却按原口述照收且未说明理由 / 有现成实现或同类产品可查却一条没查 / 只抄素材结论不核前提与代价 / 拿流量与转述当权威）、必加载层的一行重申、公共片段 `baseline-and-compat` 与两个提示词题面的同口径句、PROMPTS 与 README 的登记"),
    ("新增与调整规范条目按规范性质归类、不按提出历史归类（用户口径：按「这是个什么规范」判，不是按「谁先提出来的」判；判据本体在通用层 planning.adoc）", "specs/general/planning.adoc", "script/check_specs.py",
     "check_dev_flow_guard", "check_dev_flow_guard 钉住 planning.adoc 的 L1 本体（按规范本身管哪一类事/对谁成立/判据形态归类、据此定进不进公共规范与哪一层哪一文件、不得按提出人/提出场景归位、边界与依据行）——失效形态是按提出历史归位导致同一类规范因提出人/场景不同散到不同层、规范性质没变位置却变了；『某条规范到底属哪一类事、对谁成立』属语义判断，交人/子 agent 复核"),
    ("规范收录侧提案校验第零步须先按规范性质归类、不按提出历史归类（判据本体回指通用层 planning.adoc）", "specs-project-maintainer/spec-lifecycle.adoc", "script/check_specs.py",
     "check_spec_admission_guard", "check_spec_admission_guard 钉住「新增规范的提案校验」第零步仍在（本处只接这一步、不复述通用层的判据本体）；缺则提案校验跳过归类、直接按来路收录"),
    ("规范收录侧须先找参照物、别自己造：提案校验须查现成业界标准与更优设计（存在比用户口述更优的设计时按更优的设计收）", "specs-project-maintainer/spec-lifecycle.adoc", "script/check_specs.py",
     "check_spec_admission_guard", "check_spec_admission_guard 钉住「新增规范的提案校验」的三处要点（先找参照物、别自己造 / 存在比用户口述更优的设计时按更优的设计收 / 检查是否已有标准与本项目条目）"),
    ("开发流程：先查现状/先调研最佳方案/先定基线（既有用例先跑通并留证、清单还要先核『够不够用』）、大范围改动先确认、不得绕开既有体系另写一套、老用例不得为迁就改动而改判", "specs/core/execution.adoc + specs/general/planning.adoc + specs/general/testing.adoc", "script/check_specs.py",
     "check_dev_flow_guard", "check_dev_flow_guard 钉住必加载层四条底线（动手前先摸清现状与最佳方案／不得绕开既有体系另写一套／大范围改动先确认／改动前先定基线，含『清单够不够用』的基线完整性要素、**基线的适用边界**：规范类必做/代码类默认不做（除大规模重构或会改动大部分内容）/移动重命名不算）与生命周期两节点、通用层 planning.adoc 的展开与依据（含「基线的适用边界」条与基线完整性 L2 条：先 review 既有用例、只补本次直接相关面、无关存量缺口不阻断）、verify.adoc 验证侧的『跑的那套够不够用』与『**汇报须与可核对的事实一致、不得狡辩**』（数字与实际统计一致 / 核对项全绿不得顶替直接回答 / 被质疑先复取值再答，外部实证）、testing.adoc 的『重构后须同时满足既有用例与新用例』『兼容性无法满足时先确认』『基线里的用例须按用例设计复核』、公共片段 `baseline-and-compat`/`compat` 与两个提示词的 include、调度器与 PROMPTS/README 登记"),
    ("运行环境须与项目声明一致（jdk1.8、python2 等；换别的版本也能跑通也不得换，声明不可得时标未确证）",
     "specs/general/ci-cd.adoc", "script/check_specs.py",
     "check_runtime_env_guard",
     "check_runtime_env_guard 钉住条文与 L1、判据两句、声明落点（不另立第二真源）、降级路径（未声明先确认 / 不可得标未确证不得记为通过）、依据行，以及必加载层、验证、基线三处引用与调度器识别特征、维护方与图书馆落点；『某次到底用了哪个版本』"),
    ("临时/中间产物与缓存的清理（本地占用）：按归责与可重建性清、先定位再走原生命令、禁通配扫删、不自动清回收站", "specs/general/cleanup.adoc", "script/check_specs.py",
     "check_cleanup_guard",
     "check_cleanup_guard 钉住通用层该节的适用面与边界（评论串不属本节、tmp/ 布局回指、依据行）、四类归责与回收站边界、可重建性须有锁文件/版本声明并回指 dependency.adoc、先定位走原生命令禁通配扫删、清理属本地动作不代为执行并回指破坏性操作、清理时机按有无生命周期锚点分两类（能绑定写入脚本、无锚点由人定点触发）、可重建不等于该清（清前先判后续是否还有用、重建代价计为保留价值、编译速度等拖慢即属仍有用）；并钉住 common-dir.adoc「四类公共底线」四条（分类/索引/来源与结论/不进版本库）仍在、两类虽名不同归责不同却同守四条的自述仍在，另由 check_tmp_layout_guard 钉住必加载层回指与 tmp-dir.adoc 的布局/清理、check_dispatcher_no_details_guard 钉住调度器对 tmp/公共底线/keep 三类触发面与三个落点的登记；「某次到底该不该清、某目录属哪一类」属运行时事实与语义判断"),
    ("评论只用中文、评审结论不得用 LGTM/PTAL 一类四字母英文简写空评论",
     "specs/platform/cnb.adoc + specs/general/collab.adoc + specs/core/execution.adoc + prompts/_common.txt",
     "script/check_specs.py",
     "check_comment_language_guard",
     "check_comment_language_guard 钉住四处落点（平台层「评论语言」节：适用面与边界、中文表达与点名 LGTM/PTAL 一类四字母套话、判定标准含嵌在中文句里与自我豁免不成立、不可译标识符不算违规、结论须带可核对的事实理由、与汇报送达的分工、存量与编辑同效的边界；通用层「派发入口」的平台无关同口径条且适用面由平台层限定；必加载层一行入口；delivery 片段给复制出去的那一份同口径）；**重点拦『四字母空评论重新被当成合格结论』与『把禁令外推成任何场合只能用中文』两种降级**；本轮再扩面钉『外部 skill / 工具默认文案不覆盖本规范』（评审 skill 的 `approve --body` 只有 LGTM、只走评审渠道一类默认不是例外，输出的语言/理由/渠道数以本规范为准）——堵住规范文本齐备却因 skill 默认反复复发；『某条具体评论是否违规、事实理由够不够』属运行时事实与语义判断"),
    ("评论不得删除：任何情况下不得删除 Issue/PR 的评论（含 NPC 生成的）",
     "specs/platform/cnb.adoc + specs/core/execution.adoc + specs/general/collab.adoc", "script/check_specs.py",
     "check_comment_preservation_guard",
     "check_comment_preservation_guard 钉住三处落点（平台层「评论不得删除（L1）」：禁令本体含 NPC 生成的评论、不可逆与留证落点的理由、编辑同效、更正而非抹掉的正当处置、四条判定标准、与清理本地临时产物和禁合并的边界；通用层「派发入口」的平台无关同口径条；必加载层「破坏性操作」写明本条**不是**『先确认即可执行』的一类）与调度器识别特征、README 目录说明同步；**重点拦『把禁令删掉』与『降级成先确认即可删』两种降级**"),
    ("脚本头部注释（文档头）先行：动手先把用途/用法/参数/环境变量/行为边界/关键约定与设计决策写进文档头（细节不随维护丢失）",
     "specs/general/script.adoc", "script/check_specs.py",
     "check_script_header_guard",
     "check_script_header_guard 钉住通用层「脚本头部注释（文档头）」的九条要点（文档头先行、脚本必须写文档头、条目含关键约定与设计决策、设计决策写成『决策 + 理由 + 边界』、取值写抽象描述或常量名而不写硬编码数值、决策留头部/文件级文档注释不落进方法体、超出块注释容量的内容移交独立文档并一行回指、篇幅不设上限、入口注释不复述逻辑层契约）、技术栈落点（`specs/stack/python.adoc` 用模块 docstring 承载且不另起块注释、bash/batch/powershell 各写明入口注释只写入口自己）、调度器识别特征与 README 同步、图书馆依据（adoption 登记为本站取舍并标未确证、sources 有 PEP 257/25010/29148/MADR 主题段与同义性差异）；『某份脚本的文档头是否真的先行、是否真的写了决策理由』属运行时/引用方行为（本仓库不可见）"),
    ("脚本文档的承载位置与协作粒度：脚本默认单打独斗、各脚本相互独立，文档随脚本落盘、不逐脚本另建独立文档（多行文档注释 → 多行块注释 → 普通注释；**用法只写在脚本自身的文档头里，外侧登记只写一句话用途**）",
     "specs/general/script.adoc + specs/general/coding.adoc", "script/check_specs.py",
     "check_script_selfdoc_guard",
     "check_script_selfdoc_guard 钉住「脚本文档的承载位置与协作粒度（默认写进脚本自身）」的要点（脚本默认单打独斗且多脚本彼此独立、承载方式的**三级优先级**、默认写在脚本里不另建独立文档、**不允许一个脚本对应一个文档**（判据：文档与脚本一一对应、个数同步增减即命中）、唯一例外是内容超容量时的移交、**按功能命名是实质要求而非擦边许可**（一篇文档由一组功能相关的脚本共同指向）、大规模团队式协作是例外不是默认、**外侧登记面只写一句话用途 + 链接、不搬脚本的用法**）、`specs/general/doc-design.adoc`「信息归属」的**通用条**（**用法与细节写在被使用的那一份里、外层登记只写这是干什么用的**，对代码/脚本/配置/工具一律成立——本条是「扩展到非脚本内容」的落点）、`specs/general/coding.adoc`「注释」的脚本例外条（缺则原文会被读成'脚本也要按类/方法那套、文档另建'）、技术栈落点（python 模块 docstring 且单文件脚本同样不另建文档；bash/batch/powershell 三个无机制栈各写明用多行块注释承载、批处理限 `rem`；powershell 用基于注释的帮助）、调度器识别特征与 README 同步；**本条只钉要点文本仍在**——『某个项目的脚本实际把文档写在哪、有没有为单个脚本另建文档』"),
    ("跨环境脚本：一份跨平台逻辑 + 各平台薄壳入口（逻辑不得写两遍、入口不得承载逻辑、参数与退出码原样传递、不拿裸 shell 当逻辑层）",
     "specs/general/script.adoc", "script/check_specs.py",
     "check_cross_platform_script_guard",
     "check_cross_platform_script_guard 钉住通用层「跨环境脚本（入口 + 跨平台逻辑 + 实现语言取舍）」的要点（逻辑只写一份放跨平台逻辑脚本；入口层不得承载逻辑并给可判定判据；参数与退出码原样转交/原样返回；不得在另一平台重写逻辑；入口按各自平台规范落盘；实现语言取舍的默认优先级与『不拿裸 shell 当逻辑层』；不假设逻辑脚本所处目录；**入口与逻辑脚本同处一目录、主名相同**；**入口语言按平台默认具备者选**（Windows `.bat`/`.cmd`、Linux/macOS `.sh`）；**调用方不加前后命令**（只给脚本名即可跑，必要参数除外）；入口不设前置步骤、不得为跑逻辑自加命令或给逻辑脚本塞参数）与技术栈三个脚本栈文件的引用承接与各栈落点/命名/入口语言要点、调度器识别特征、README 同步、图书馆同义性差异"),
    ("Windows 批处理（`.bat`/`.cmd`）的专属规则有独立栈文件：行尾 CRLF、纯 ASCII 不写 BOM、块语句延迟展开、`exit /b %errorlevel%` 原样返回退出码、不混写 PowerShell 语法",
     "specs/stack/batch.adoc + AGENTS_COMMON.adoc", "script/check_specs.py",
     "check_cross_platform_script_guard",
     "check_cross_platform_script_guard 钉住批处理栈文件存在、承载 BATCH_STACK_KEYS 全部要点（编码/行尾、薄壳与 `exit /b %errorlevel%`、延迟展开、引号与 `%~1`、`@echo off`、未定义变量、不混写 PowerShell 语法）、指向通用层「跨环境脚本」节，以及 powershell.adoc 反向指向它（引用不复制）与调度器技术栈层登记"),
    ("数据字典按作用域归档、只引名称、新增与调整内容时即生效", "specs/general/terminology.adoc + AGENTS_COMMON.adoc", "script/check_specs.py",
     "check_data_dictionary_guard",
     "check_data_dictionary_guard 钉住通用层《数据字典》的判据本体（不是轴名——只核『这一节在不在』属防线空转）：只引名称不引定义、**作用域分档表逐档在表里**（判定按表行 `| <档位>`，含**当前文档档=定义写在该文档开头**——用户点名的那句）、每档只一处、分档判据可核对、条目形态照 ISO 1087 且定义与使用说明分列、反膨胀判定标准、**每次新增与调整内容时都须判定**（用户原话「每次新增、调整内容时都应该生效」）、图书馆等不在默认引用面内的落点按其自身规则走、**落点须是承载该内容的文档本身、入口/索引不得代位**（项目全局档不作 agent 规范入口——用户口径『术语为什么要写进规范入口』）；并钉住四处落点同口径（调度器登记与识别特征、`doc.adoc`「文档组织与导航」与 `encoding.adoc`「术语统一」两处互引）；**本条防的不是『没写规则』而是『写了规则却仍然膨胀、仍然各写一遍』**以及**错误码/状态码等闭值码表属数据字典的一种、按作用域取唯一真源、只引码不复制、机器码与人读文案分列**（用户口径「应该属于数据字典的一种」）、**字典数据载体外置优先（第三方接口/数据库/配置）、写死只在后端代码、前端不得内嵌一份**（用户口径「从接口取/存数据库或配置、不会只写死在代码里；存代码里原则上在后端、不允许在前端」）；『某个名称到底该归哪一档、某处是否真的复述了定义、某处码表是否真取自唯一真源』"),
    ("交付形态与报告落点：不得只冒一句过程性叙述、不得只交付不汇报", "prompts/_common.txt + PROMPTS.adoc", "script/check_specs.py",
     "check_delivery_guard", "check_delivery_guard 钉住 `delivery` 片段的报告落点（过程性叙述不得作为独立评论发出）+ **输出通道只有两条**（最终汇报 / 必须停下确认，且『除这两条之外的任何中间话一律不发』——只写例外形态不写默认动作时，执行者会自造第三条通道、判据回到执行者手里）与交付形态两态（有改动却未提交未推送 / 无改动却未说明）、两个提示词内的『交付即汇报』步骤（同含两条通道）、以及 PROMPTS.adoc 与 README.adoc 的登记同步、**`_common.txt` 的每个片段都须被某份提示词 `include`**（防『定义了但没人 include』的死内容——本轮实测：`no-self-dispatch` 片段写好、两个提示词只在末句复述其大意，include 一次都没有，该 L1 在装配层为空）；**本轮实测失效**：一轮 NPC 任务唯一对外的输出就是一句过程性叙述、既无汇报也无任何提交，旧版片段只写『有改动必须提交推送』、恰漏『无改动也是完成态』与『过程性叙述不得外发』"),
    ("问与答对齐：答的是发起人问的那件事、漏下没说与没做同判、换路后须收尾", "specs/core/execution.adoc + prompts/_common.txt", "script/check_specs.py",
     "check_intent_answer_guard",
     "check_intent_answer_guard 钉住「指令的完整性」「输出的对齐与唯一落点」两小节与「一件事的定义与展开」一节"
     "（事/步的定义、事做完才算做完、替代不是完成、重复表述不另计），以及四处承接面"
     "（collab 的「任务的读懂」、planning 的「换一条路时的收尾与穷尽」、self-check 的「⑨ 回读」与"
     "「已完成项的复读」、cnb 的「执行吞吐」两条）与题面侧两处（交付片段两条 + PROMPTS.adoc 索引）；"
     "**本条防的不是『没写要认真回答』而是『写了却仍然答到另一件事上』**——"
     "『这次到底答没答到发起人的问句』属语义判断，交复核（见 `GUARD_CHECK_LIMITS`）"),
    ("方法参数不得以键值容器承载（须用具名对象）", "specs/general/coding.adoc", "script/check_specs.py",
     "check_param_carrier_guard",
     "check_param_carrier_guard 钉住通用层「数据契约的载体」的该条（条文、判定标准、例外与边界、存量口径、「本集合取舍」定性与依据名）以及调度器「任何代码活动」下的识别特征；「某个参数算不算本可由具名对象承载」"),
    ("接口实现字段名与接口 getter 名不一致须手动桥接并忽略序列化", "specs/stack/java.adoc", "script/check_specs.py",
     "check_getter_bridge_guard",
     "check_getter_bridge_guard 钉住 Java 栈「编码」的该条（条文与机制、判定标准、边界、存量口径与依据名）与调度器 Java 技术栈识别特征；「某个类是否已发布、序列化属性名是否真被外部依赖」"),
    ("构造器注入的 lombok 注解优先用 @AllArgsConstructor", "specs/stack/spring.adoc", "script/check_specs.py",
     "check_constructor_injection_guard",
     "check_constructor_injection_guard 钉住 Spring 栈「注入」节的该条（条文与 L2、不取 `@RequiredArgsConstructor`、判定标准、与 java.adoc 构造注解语义的边界、存量随动迁移、依据名与取舍定性）；『某处算不算注入构造器、存量该不该改』"),
    ("方法参数校验入口统一用 @Validated（@Valid 只作字段级联）", "specs/stack/spring.adoc", "script/check_specs.py",
     "check_validation_entry_guard",
     "check_validation_entry_guard 钉住 Spring 栈「参数校验」节（条文与级别、分工、判定标准、影响面与依据名）与调度器 Spring 技术栈识别特征"),
    ("控制器方法须显式声明 HTTP 方法", "specs/stack/spring.adoc", "script/check_specs.py",
     "check_http_contract_guard",
     "check_http_contract_guard 钉住 Spring 栈「HTTP 接口（控制器与声明式客户端）」节的这一条（条文、判定标准、存量口径、依据名与取舍定性）"),
    ("声明式客户端与提供方共用同一份契约接口", "specs/stack/spring.adoc", "script/check_specs.py",
     "check_http_contract_guard",
     "check_http_contract_guard 钉住同节的契约共用条（只定义一份契约、客户端继承而提供方实现，含判定标准与依据名）"),
    ("契约的路径前缀只定义一次", "specs/stack/spring.adoc", "script/check_specs.py",
     "check_http_contract_guard",
     "check_http_contract_guard 钉住同节的契约前缀条（前缀由客户端声明与提供方映射各一处、契约方法上只写相对路径，含判定标准、存量口径与依据名）"),
    ("内部调用接口的参数以请求体承载、不逐个散参", "specs/stack/spring.adoc", "script/check_specs.py",
     "check_http_contract_guard",
     "check_http_contract_guard 钉住同节的参数承载条（以请求体承载参数对象、查询参数用整对象映射 `@SpringQueryMap`、不得把参数清单逐个声明，含判定标准、例外与存量口径）"),
    ("AsciiDoc 表格行不得以行尾管道收尾（行尾多出的管道符 = 多一个空单元格的残缺行）",
     "specs-project-maintainer/guards.adoc",
     "script/check_specs.py",
     "check_table_row_pipe_guard",
     "check_table_row_pipe_guard 按**维护范围内的全部 .adoc**逐份文档核（覆盖范围与语法编译段同一处收集实现，本道不另列维护根清单）「`|===` 之间的表格行是否以管道符收尾」：收尾即报红。"
     "**与处理器版本无关**（不装 `asciidoctor` 也能核）——这正是本条的立项理由："
     "本机装不出处理器时 `check_asciidoctor_syntax` 报错而非报出问题，"
     "行尾多出的管道符因此长期留在这套文件的清单表里（本仓库实证两处，当时在 `guards.adoc`），"
     "除编译告警外没有任何检查会发声，而它同时让整表单元格错位、报错行号落到别的行上。"
     "**只钉这一种形态**——「表格该有几列」「某行是否漏写单元格」属语义判断（列数可随表格改、补法不唯一），"
     "仍由 `check_asciidoctor_syntax` 的编译验证承担。规则数据在 `script/specs-rules/table.toml`"),
    ("AsciiDoc 平面列表范围内不得缩进（缩进的列表项 / 缩进的续行 = 读到的条目边界与实际解析不一致）",
     "script/specs-rules/list.toml",
     "script/check_specs.py",
     "check_list_structure_guard",
     "check_list_structure_guard 按**维护范围内的全部 .adoc**逐份文档核（覆盖范围与语法编译段同一处收集实现，"
     "本道不另列维护根清单）：平面列表的范围（顶格列表项起、到小节标题或顶格非列表正文止）之内出现"
     "**缩进的列表项**或**缩进的续行**即报红，范围之外与定界块内部不判。**与处理器版本无关**（不装 `asciidoctor` 也能核）"
     "——这正是本条的立项理由：文本一字不少、按锚点核的防线全绿，而 AsciiDoc 把缩进行读成上一项的续行／嵌套，"
     "读者按'看到的条目边界'理解规则、规则于是变了形；本机装不出处理器时编译验证只报'缺工具'，这类问题长期缺席。"
     "**只钉缩进本身**——「这段内容该归哪一条」「代码块该不该插在列表中间」属语义判断，交人/子 agent 复核。"
     "规则数据在 `script/specs-rules/list.toml`"),
    ("工具类不得继承另一个工具类（任何语言；公共部分去向是组合或静态导入）",
     "specs/general/coding.adoc「类设计」+ specs/stack/java-syntax.adoc「工具类定义」",
     "script/check_specs.py",
     "check_tool_class_inheritance_guard",
     "check_tool_class_inheritance_guard 按**条目/行自己的正文**核（不是整节）：本条与相邻的"
     "「纯数据结构类中不写逻辑」「配置类不写逻辑」同节相邻、字样相近，按整节核时会把抽走的要点兜住。"
     "钉住两处判据本体：① 通用层「工具类不继承另一个工具类」——条文（不得以 `extends`/`:` 继承、"
     "**继承链里不得出现两个工具类相邻**）、理由（能力面须平铺、可按名直接找到；工具类无状态、无多态）、"
     "公共部分的两条去向（组合／静态导入）、判定标准三条、边界（**只管工具类之间的继承**）与"
     "存量边界（既有这类继承不视为违规、不告警、不发动全库改造）；② Java 落点（`java-syntax.adoc`）——"
     "认类看命名与用法、`@UtilityClass` 自带私有构造器故不可被继承、不新起工具基类，"
     "并回指 `java.adoc`「命名」把 JDK 扩展类/补齐类排除在工具类之外。"
     "**本条防的不是『没写规则』而是『判据被抽成一句口号』**"
     ""),
    ("重构时也不许用三段式：写法判据在重构里同样成立、不区分写新代码与重写既有代码",
     "specs/general/coding-shape.adoc「表达式与调用写法」", "script/check_specs.py",
     "check_refactor_style_guard",
     "check_refactor_style_guard 按**条目自己的正文**核（不是整节：「表达式与调用写法」节相邻条目"
     "同样满是「三元」「三段式」字样，按整节核会把抽走的要点兜住）：判据本体在「三元表达式为"
     "最低优先级」条上——① 该条是本集合的 L1 判定面（可替代写法存在就绝不用三段式）；"
     "② **重构不构成豁免**（适用面对任何写下来的代码生效、不区分写新代码与重写既有代码；"
     "判定标准两条：新增或改写的那一行出现三段式、以「保持原样、减少 diff」为由保留该处）；"
     "③ 例外面（只搬动不改内容时先判换不换得动，确实换不动的原样搬动是正当例外）与存量边界"
     "（未触达的存量随动迁移、不发动全库改造）。"
     "**本条防的不是『没写规则』而是『重构被当成另一套规则』**"
     "——「某处算不算三段式」「这一次算不算重构」属语义判断，交人/子 agent 复核"),
    ("没有多态时不得为 service 类加有相同方法的父接口（未使用的父接口不得存在）",
     "specs/general/coding.adoc「类设计」+ specs/stack/java.adoc「编码」",
     "script/check_specs.py",
     "check_service_interface_guard",
     "check_service_interface_guard 按**条目/行自己的正文**核（不是整节）：「类设计」节相邻条目"
     "（工具类继承、纯数据结构类、配置类）含大量「接口」「实现」字样，按整节核会把抽走的要点兜住。"
     "钉住两处判据本体：① 通用层「没有多态时不得为 service 类加有相同方法的父接口」——条文（L1、"
     "只有唯一实现且无人按父类型依赖时不为它另建声明同样方法的父接口）、**「没有多态」的判据**"
     "（一个实现 + 没有任何注入点/参数/返回值/集合以该接口类型声明）、理由（不承担替换与解耦、"
     "方法清单与类逐条重复）、去向（**直接用该类**）、例外三档（存在第二个实现／框架由接口生成"
     "实现的契约／该处已有先例）、判定标准（含拦「反向误用」）与存量边界（批量删接口、批量改注入"
     "类型均属全库改造）；② Java 落点（`java.adoc`「编码」）——认类看 `XxxService`/`XxxServiceImpl` "
     "成对、多态成不成立看注入与声明类型、去向是直接用该类、框架契约不在核对面。"
     "**本条防的不是『没写规则』而是『判据被抽成一句口号』**"
     "——「某处算不算多态」「某个接口算不算框架契约」属语义判断，交人/子 agent 复核"),
    ("取兼容性更好的那一个：同一能力两个及以上等价入口并存时取兼容性更好的那一个（适用所有语言、不限编程）",
     "specs/general/coding.adoc「警告与弃用」+ specs/stack/spring.adoc「参数校验」", "script/check_specs.py",
     "check_compat_preference_guard",
     "check_compat_preference_guard 按**本条 bullet 自己的正文**核（不是整节：「警告与弃用」节相邻条目含 `@Deprecated`、`弃用`、`替代者`、"
     "`依赖面`、`随动迁移` 等字样，按整节核会把抽走的要点兜住）：判据本体（取值口径三条且**有先后次序**「迁移风险更小 / 两代以上版本支持 / 技术支持方是标准组织」＋"
     "适用范围『效果相同』＋**完整能力面是取用前提**＋判据形态『同一组条件下两个候选各自成立』＋判定标准四条（含反向拦『凡是新的就取』）＋"
     "例外三档（效果有差异 / 依赖面内取不到 / **符合标准的既有形态可径取**）＋边界与依据行）在通用层；"
     "栈侧（`specs/stack/spring.adoc`「参数校验」）是**一跳引用**，只给本栈取用方向（`jakarta`/新命名空间形态）与"
     "『`javax.validation` 并未被标记弃用』这一处实证失效形态；加载门两处（调度器「任何代码活动」条与 Spring 技术栈条）一并核。"
     "「某两个入口算不算等价」「效果有没有差异」属语义判断，交人/子 agent 复核"),
    ("本仓库的规范条目取哪一档规格（默认 first、规格并入被改的那一条、只有还没有长期载体时才临时 anchored）",
     "specs-project-maintainer/spec-lifecycle.adoc", "script/check_specs.py",
     "check_spec_driven_guard",
     "check_spec_driven_guard 按该节自己的正文核（不是「这一节在不在」）：四组锚点各钉一条可判定的取值"
     "（默认 first 且理由写明「规范条目本身就是该行为的长期真源」、去向是并入被改的那一条、"
     "临时 anchored 须当场写清将来的常驻地、不改准入与定级）；"
     "「某次改规范到底取了哪一档」属语义判断，交人/子 agent 复核"),
    ("界面数据来源与查询成本（界面表格/列表/计数/统计优先读结构化记录，记录与文件分家、没有记录就在事实发生处补；汇总与明细分家、汇总随事实同步）",
     "specs/general/coding-data.adoc", "script/check_specs.py",
     "check_ui_data_source_guard",
     "check_ui_data_source_guard 按各节自己的正文核（不是「这一节在不在」）：「记录与文件分家」四组锚点"
     "（识别判据与为什么、优先读现成记录 L1、没有记录就补记录 L1、文件/日志/三方接口不是界面数据源 L1）、"
     "「汇总与明细分家」三组锚点（汇总读汇总明细读明细 L1、汇总随事实同步不允许失效缓存 L1、增量索引与水位一致 L2）、"
     "「界面读口与可核对性」三组锚点（查询契约一处定义 L1、写读同源归属唯一 L1、存量边界与依据行），"
     "另核三处接线（族登记 `specs/general/coding.adoc`、调度器「任何代码活动」识别特征、公开面 README）。"
     "本条防的是界面把目录枚举、日志/流水扫描、逐条三方调用当成数据源，以及概览/统计在展示时实时算全量；"
     "「某处界面到底是不是实时扫了目录/流水」「某张汇总表与明细是否真的同步」属运行时事实与语义判断，交人/子 agent 复核"),
    ("规格写到什么程度、什么时候写、留多久（每条要求一项验收标准、只到行为面、按行为影响面分档、默认只服务本次任务）",
     "specs/general/spec.adoc", "script/check_specs.py",
     "check_spec_driven_guard",
     "check_spec_driven_guard 按**各节自己的正文**核（不是「这一节在不在」）：判据本体"
     "（写到什么程度／按什么分档／一个功能只有一份需求文档／维护深度与去向／需求会变时改规格、不冻结与不设变更流程节点）各成一组锚点，抽掉任一条可判定的取值"
     "都会报出它缺了哪一句。**两头的失效各有一条抓手**：①「该写不写」按锚点组核；"
     "②「写成一本书」（条目一条不少、篇幅翻几倍）按**可逐行判定的形态**核（`shape_ban`："
     "多级小节/表格/定界块/子条目/条目之后的顶格续写）。另核三处落点——调度器通用层按名登记 + "
     "识别特征、公开面 README 目录说明、**本仓库自己取哪一档**（`spec-lifecycle.adoc` 的"
     "「本仓库的规范条目取哪一档规格」：规范条目默认 first、不长期带一份 anchored 规格）；"
     "「这一次到底该取哪一档」「这份规格里那条要求算不算可判定」「这段该不该并进设计文档」"
     "属语义判断，交人/子 agent 复核"),
    ("套壳 exe 的持久存储的禁用 Web Storage / 宿主落盘机制（Tauri / Electron）",
     "specs/stack/shell-exe.adoc", "script/check_specs.py",
     "check_desktop_storage_guard",
     "check_desktop_storage_guard 钉住 `specs/stack/shell-exe.adoc`「套壳 exe 的持久存储」这一唯一真源节的禁用/宿主落盘机制七组锚点（适用面与唯一真源、禁用 Web Storage 一律落宿主可写目录、一处入口与键规则在宿主侧、应用数据与产物分家、内核用户数据目录与应用数据分层[L2：应用数据可完全禁用浏览器存储、内核用户数据目录隔离/退出清理/隐私 profile、不追求内核零写入]、敏感取值不走明文缓存、存量边界与依据行）、调度器识别特征、公开面 README 与台账登记；同节形态取值由 check_desktop_app_guard 钉住、缓存判据本体由 check_cache_guard 钉在通用层，三道按锚点分工、本道不复述；『某次是否真写到磁盘、某目录算不算宿主可写目录』属运行时事实与语义判断"),
    ("易变的取值不得写死（看门狗/脚本/容器/代码等一切产出物）",
     "specs/general/coding-runtime.adoc", "script/check_specs.py",
     "check_volatile_value_guard",
     "check_volatile_value_guard 钉住 `specs/general/coding-runtime.adoc`「易变的取值不得写死」七组锚点（节名与覆盖一切产出物、按形态判不按名单判、一律不写死取值只在配置/环境、与取值的唯一来源的边界含首次落点、换环境要不要改产出物的判定问句、三类例外与存量边界、依据与取舍声明）、调度器加载门、公开面 README 与台账登记；『某处取值是否真随环境变、是否真构成写死』属运行时事实与语义判断"),

    ("多处要用的取值按在线配置→离线配置→枚举→常量的优先级择一处定义、各处引用该处、禁止在使用点写死",
     "specs/general/coding-runtime.adoc", "script/check_specs.py",
     "check_definition_priority_guard",
     "check_definition_priority_guard 钉住 `specs/general/coding-runtime.adoc`「取值的唯一来源」的取值定义优先级 L1（按在线配置→离线配置→枚举→常量的先后择最先可用的一档、在线配置可覆盖离线配置且两者是默认值与运行期覆盖的一种定义关系、不常改的优先放离线配置、条件分支/参数逻辑判断的可考虑放枚举、URL 类取值不看次数（含拆开写的域名/路径）、没用上/只用一次也按本条办、可用性按载体在该项目/语言确实存在且能承载判、低优先档不复制同值、选中处是「取值只有一处定义」的唯一真源且各处引用不写字面量、六条判定标准、边界与易变写死/唯一来源各立且用户点名优先且语言就地写一次只写一次并回指且对外契约冻结常量不迁移且存量随动迁移、依据与取舍声明）、调度器加载门、公开面 README 与台账登记；『某载体是否真可用、使用点是否真写死』属运行时事实与语义判断"),
    ("配置变更以热生效为取向、不得把重启当默认答案（按载体定性、只能重启生效的须显式声明并纳入受控变更）",
     "specs/general/coding-runtime.adoc", "script/check_specs.py",
     "check_volatile_value_guard",
     "check_volatile_value_guard 钉住 `specs/general/coding-runtime.adoc` 的配置热生效 L1（按改了值要不要重启才生效的形态判、按载体定性不按名单判、每次取用现读属可热生效、只在启动时读一次属天然只能重启生效须显式声明理由并纳入受控变更与审计、四条判定标准、与取值唯一来源/缓存有效期/security 的边界、存量随动迁移）、调度器加载门、公开面 README 与台账登记；判据本体在「取值的唯一来源」节、以独立锚点清单 CONFIG_HOT_RELOAD_ANCHORS 核（易变取值原有七组不变），沿用本道不新开第二真源；『某处配置实际是不是现读、某次变更是否真可热生效』属运行时事实与语义判断"),
    ("安装程序（setup exe）三种运行模式、覆盖/日志/界面/进度状态/超时与系统托盘",
     "specs/general/coding-artifact.adoc", "script/check_specs.py",
     "check_installer_modes_guard",
     "check_installer_modes_guard 钉住 `specs/general/coding-artifact.adoc`（产物规范）「安装程序（setup exe）的运行模式与停服务/关进程归口」十五组锚点 +「系统托盘图标的交互」两组（按界面是否显示/是否弹提示与阻塞/失败呈现/日志/退出码五形态定义三模式不按模式名判、无人值守自动确认含下一步/许可/覆盖不等待且失败停错误界面成功关界面、静默无界面日志落文件含错误不阻塞返回正确状态码、同版本默认覆盖、全流程日志落文件错误入日志且控制台双通道、界面跟随系统语言、每流程步骤给状态、每操作设超时并回指 collab.adoc、状态码回指 script.adoc「退出码约定」与日志回指 coding.adoc「日志」不另立第二套、两模式都不得把错误做成无人知、停服务关进程强制归口安装程序、兜底默认关闭显式开启才生效、执行 setup exe 前调用方不得先关进程/停服务/触发卸载而由 setup 自身关进程覆盖旧文件、托盘单击开窗右键菜单含重启服务[如果有]+退出且退出关界面停服务、依据与取舍声明）+「安装包与对外产物的命名规则」三组（默认结构 产品标识-版本-平台与架构[-用途].扩展名、五条判定标准、边界与依据取舍声明），另核族入口 coding.adoc 加载表、调度器加载门、公开面 README 与台账登记；只钉文本与落点，『某安装程序实际是否真按某模式运行、失败是否真返回正确状态码、是否真按系统语言呈现』属运行时事实与语义判断"),
    ("桌面应用单实例/测试隔离/关窗行为与套壳 exe 数据落盘（本地、我的文档、统一缓存、点号小写中划线）",
     "specs/general/coding-artifact.adoc + specs/stack/shell-exe.adoc", "script/check_specs.py",
     "check_desktop_app_guard",
     "check_desktop_app_guard 钉住 `specs/general/coding-artifact.adoc`「桌面应用的单实例、测试隔离与关窗行为」六组锚点（默认单实例交给既有实例并退出、测试另开独立进程绕过单实例[换配置/换端口/测试开关/无界面入口]且验收被测那份在跑+在用实例没被动过、关窗默认最小化到托盘、多个一级窗口的窗口状态各自隔离[按一级窗口各记一份、只读写该窗口自己那份]、普通窗口几何留存后直接以留存值创建[不先默认后跳]且全屏只存全屏状态并真全屏恢复[不记几何不冒充全屏]、依据与取舍声明）与 `specs/stack/shell-exe.adoc`「套壳 exe 的持久存储」这一唯一真源节的形态取值六组锚点（适用范围与唯一真源、所有数据默认落本地磁盘不写浏览器存储、遵守统一缓存管理、保存路径取我的文档经 KnownFolder 现取不写死不拼环境变量、文件名点号开头小写中划线、存量边界与依据行），另核族入口 coding.adoc 加载表、调度器识别特征、公开面 README 与台账登记；同节禁用/宿主落盘机制锚点由 check_desktop_storage_guard 钉住、缓存判据本体由 check_cache_guard 钉住，三道按锚点分工、本道不复述；『某次测试是否真另开进程、是否真没触及在用实例、某文件是否真落在重定向后的我的文档』属运行时事实与语义判断"),
    ("缓存动作纪律：缓存只加速读不决定写、失效优先于 TTL、正/负缓存分开、单飞与最小间隔不挡状态跃迁", "specs/general/coding-runtime.adoc", "script/check_specs.py",
     "check_cache_action_discipline_guard", "check_cache_action_discipline_guard 钉住 `specs/general/coding-runtime.adoc`「缓存（统一管理、先缓存后在线）」的三条动作纪律（缓存只加速读不决定写、动作判据来自真源且读失败/节流/未知不得当已做或未做、动作路径强一致回源；失效优先于 TTL、写后定向失效与事件/输入版本为主、正/负缓存分开且失败绝不回写旧正值并重置时间戳；单飞与最小间隔只保护上游、跨自然边界与上游明确翻转须清节流），与 check_cache_guard 共用 CACHE_ANCHORS 但分组互补、不另立第二真源，另核调度器、族入口、公开面与台账登记；只钉文本与落点；『某次动作判据是否真来自真源、某次失败是否回写旧正值』属运行时事实与语义判断，交人/干净子 agent 复核"),
    ("用户个人目录每次现取真实路径（文档/桌面/下载/音乐/视频/收藏一类可重定向目录，不写死、不拼环境变量、不跨时点缓存）",
     "specs/general/coding-runtime.adoc「用户个人目录须每次现取真实路径（不写死、不缓存）」+ specs/stack/windows.adoc、specs/stack/shell-exe.adoc", "script/check_specs.py",
     "check_personal_dir_live_read_guard",
     "check_personal_dir_live_read_guard 钉住 `specs/general/coding-runtime.adoc`「用户个人目录须每次现取真实路径（不写死、不缓存）」六组锚点（按用途认目录不按名单判、每次用都现取真实路径不写死不拼环境变量不跨时点缓存且含判定标准、按用途取对应目录取不到就报错不静默换地方、与取值唯一真源/易变取值不得写死各立互不豁免、生效面与存量边界、依据与取舍声明且端侧机制只回指技术栈），另核 Windows 栈个人目录节给出 KnownFolder 取值形态（文档/桌面/下载/音乐/视频/收藏按用途取、`%USERPROFILE%` 与我的文档两件事）并回指本体、套壳 exe 数据根节只给本端取值形态并回指本体、族入口加载表、调度器识别特征、公开面 README 与台账登记；只钉文本与落点，『某目录是否真被重定向、某程序是否真每次现取』属运行时事实与语义判断，交人/子 agent 复核"),
    ("未捕获错误必须有全局兜底（任何端，脚本错误/资源加载失败/未处理异步拒绝统一接管）",
     "specs/general/feedback.adoc", "script/check_specs.py",
     "check_global_error_guard",
     "check_global_error_guard 钉住 `specs/general/feedback.adoc`「未捕获错误必须有全局兜底」七组锚点（按形态判、唯一一处接管给可读原因与出路、三类失败都接入、任何问题与接口报错须有可见反馈且可恢复错误不得升成崩溃页、崩溃页仅真不可恢复时准入且须带明细、注册早于被保护代码且自身不递归只显示首因、诊断留痕但普通通道不给人看内部细节），另核前端载体 `specs/stack/web.adoc`「全局错误兜底的载体」、调度器加载门、公开面 README 与台账登记；只钉文本与落点，『某界面是否真白屏、某错误是否真被接住、崩溃页明细是否够排查』属运行时事实与语义判断"),
    ("未主动声明严禁兜底，兜底改抛异常、问题在日志与界面可见、兜底与报错落文档待办项",
     "specs/general/coding.adoc", "script/check_specs.py",
     "check_no_silent_fallback_guard",
     "check_no_silent_fallback_guard 钉住 `specs/general/coding.adoc`「未主动声明严禁兜底、问题须可见（L1，最高优先级）」六组锚点（用户口径与最高优先级、兜底与主动声明定义、未声明一律不兜底改抛异常含判定标准、问题在日志与界面可见只允许确定性部分含判定标准、兜底与报错落文档待办项含判定标准、边界与已声明例外及全局错误兜底分工与依据行），另核 `specs/general/doc-design.adoc`「须记录的内容」的文档待办项承接、族入口加载表、调度器识别特征、公开面 README 与台账登记；只钉文本与落点，『某处代码算不算兜底、是否真抛异常、是否真落文档』属运行时事实与语义判断，交人/干净子 agent 复核"),
    ("无人值守的周期性后台任务（开关、状态、日志、告警成套、失联检测）",
     "specs/general/feedback.adoc", "script/check_specs.py",
     "check_unattended_task_guard",
     "check_unattended_task_guard 钉住 `specs/general/feedback.adoc`「无人值守的周期性后台任务」五组锚点（按面判不按样本判、四件套共用一条运行记录、状态分两层与失联检测、告警闭环与回执与配置变更审计、指标同源与敏感信息与执行约束与依据行），另核调度器加载门、公开面 README 与台账登记；只钉文本与落点，『某任务是否真失联、某告警是否真闭环』属运行时事实与语义判断"),
    ("界面 review / 重构时按实际显示效果核对显示缺陷（空白、对齐、遮挡、溢出、滚动、组合态）",
     "specs/general/review.adoc", "script/check_specs.py",
     "check_ui_display_defects_guard",
     "check_ui_display_defects_guard 钉住 `specs/general/ui.adoc`「界面显示缺陷的六个维度」四组判据本体锚点（按维度查的六档、命中即报与看一眼不算判据与组合态必查、回指 review/verify 不另立第二套规范、实际显示效果为准与存量不动边界）与「整体先于局部、按整页/弹窗关系核对」条（六档之外的组装层判据：先分语义组再成对核对组间与跨段同级关系、整页/弹窗为判关系最小单位、令牌合规不等于组合成立）与 `specs/general/review.adoc`「review 的默认检查面」的检查面回指（显示缺陷属代码问题、六档回指 ui.adoc、判定标准与存量不动、不复述正文）以及『事件流触发渲染的缺陷属代码问题、必查』（review 报出且须修复、回指 coding-ui 形态十一）；另核调度器 review 与重构两处、公开面 README 与两份提示词登记；只钉文本与落点，『某处显示缺陷实际有没有、某处渲染是否真出错』属运行时事实与语义判断"),
    ("业务流程须由集成测试走通（补了方法用例不等于流程通）",
     "specs/general/testing.adoc", "script/check_specs.py",
     "check_integration_flow_guard",
     "check_integration_flow_guard 钉住 `specs/general/testing.adoc`「业务流程须由集成测试走通」七组锚点（按流程判不按方法数判与 N/A 适用范围、流程入口产出按真实形态取、流程走不通即为缺口、集成用例按真实流程从入口跑到产出与测试替身边界、集成层缺口不得由更细用例顶替、已有等价流程级证据可复用、依赖形态不降低 L1 判定与依据行），另核调度器加载门、公开面 README 与台账登记；只钉文本与落点，『某流程实际走没走通、某断言是否落在产出』属运行时事实与语义判断"),
    ("选执行/脚本手段按『能不能拿到、拿到能不能稳定跑』排序（全端，系统内嵌优先）",
     "specs/general/script.adoc", "script/check_specs.py",
     "check_shell_availability_guard",
     "check_shell_availability_guard 钉住通用层 `specs/general/script.adoc`「手段可得性排序：按能不能拿到、拿到能不能稳定跑（全端）」五组锚点（条文与排序方法、系统内嵌先取、命令与脚本两种形态一视同仁、拿不到就退回内嵌且不为它加获取环节、各端取值回指不列全端清单且标本站取舍非标准规定），并核调度器脚本语言栈行的识别特征、公开面 README 登记、Windows 平台取值对该通用方法的回指；Windows 平台的具体取值（PowerShell 与三方软件的次序、两道风险）另由 check_windows_ps_priority_guard 钉住，形态不同不属双份真源。按『规则与实例分离』只固化通用判据、不抄原话与本机环境；『某端本机到底自带哪些入口、某手段是否真装得上』属运行时事实与语义判断，交人/子 agent 复核"),
    ("Windows 上系统自带优先、PowerShell/VBS 排在需另装的三方软件之前（VBS 与 PowerShell 一样除非无法替代否则不使用；防隐藏式拦截与语法易写错）",
     "specs/stack/windows.adoc", "script/check_specs.py",
     "check_windows_ps_priority_guard",
     "check_windows_ps_priority_guard 钉住 `specs/stack/windows.adoc`「命令与脚本形态的取舍：系统自带优先，PowerShell/VBS 排在不可靠三方软件之前」七组锚点（系统内嵌优先与三方软件排最后、命令与脚本两种形态都算、VBS 与 PowerShell 同档且除非无法替代否则不使用、两道风险（隐藏式调用被拦与语法易写错反复重试，含 wscript/cscript 静默起脚本）、专属能力或三方软件不可得的例外、判定标准、不否定 PowerShell 栈自身规则且不读成优先用 PowerShell/VBS 的边界），并核调度器 Windows 行的『选命令/脚本手段』识别特征、公开面 README 登记、PowerShell 栈对该优先级的回指；用户口径：系统内嵌优先、VBS 和 PowerShell 一样除非无法替代否则不使用、排在需另装的三方软件之前；防两件事——安全软件拦隐藏式 PowerShell/VBS 调用、语法易写错反复重试。按『规则与实例分离』只固化通用判据、不抄原话与本机环境；『某件事到底能不能被批处理替代、本机三方软件是否真装得上、本机是否真被拦』属运行时事实与语义判断，交人/子 agent 复核"),

    ("日志文件落盘路径与命名（一律进 LOG ROOT + 按日期分目录两套模板 + -level 设计期人工判定 + -n 从 1 起 + 1G 建议默认）",
     "specs/general/coding.adoc「日志」的「日志文件的落盘路径与命名」+ AGENTS_COMMON.adoc、README.adoc",
     "script/check_specs.py",
     "check_log_path_guard",
     "check_log_path_guard 钉住判据本体（不是节名）：一律进可配置覆盖的 LOG ROOT、两套按日期分目录的路径模板（多类 `<log type[-level]>`、一类 `<level>` 且 level 就是日志级别）、-level 设计阶段人工判定不由框架自动生成、-n 以 `-` 分隔从 1 起且只有一个文件不带序号、1G 是建议默认可调整、判定标准与依据行；另核调度器识别特征与公开面 README 登记、依据两侧（library/sources.adoc 只给方向、library/adoption.adoc 本站取舍）。**本条防的是日志落点散在不可预期位置、命名与轮转各自为政让排障找不到文件**；「某次日志实际是否落在 LOG ROOT、是否真按级别拆分、轮转是否真按 1G」属运行时事实与语义判断，交人/子 agent 复核"),
    ("唯一真源核查：同一事实多处完整表述须统一合并取唯一真源（review 必查 + 重构清单 + 优化规范借用）",
     "specs/general/review.adoc「review 的默认检查面」+ prompts/review.adoc + prompts/refactor.adoc + PROMPTS.adoc",
     "script/check_specs.py",
     "check_single_source_check_guard",
     "check_single_source_check_guard 按判据本体节自己的正文核：唯一真源项属必查的问题形态（判定标准三条、统一合并取唯一真源的收敛形态、判据本体唯一、本条是本核查的唯一真源），并钉四处回指——review 检查面、refactor 重构清单（命中处须统一合并落地）、spec-refine 扫描面借用、PROMPTS 三行登记；分主题落点（coding-runtime 取值唯一来源、coding-ui 同一件事只有一个来源、terminology 数据字典、review 精炼性）是被回指的本条分主题、非第二真源。用户口径：重构时检查唯一真源项、归 review 就加到 review、统一合并取唯一真源；本条只钉文本与回指仍在，『某两处算不算同一事实、该收敛到哪一处真源』属语义判断与运行时事实，交人/子 agent 复核"),
    ("设计模式优先：先设计后写、不满足才普通写、本可替换算问题、重构时用更优设计处理",
     "specs/general/design-pattern-first.adoc + AGENTS_COMMON.adoc + README.adoc",
     "script/check_specs.py",
     "check_design_pattern_first_guard",
     "check_design_pattern_first_guard 按判据本体核：术语定义（可复用成熟设计套路、不钉具体模式名）、L1 主判据、判定标准四条、『无法满足』才退回的三条可核对口径、不做过度设计边界、存量边界、唯一真源声明与依据行；并钉三只承接面只回指不复述（review 检查面 + 字典、refactor 重构清单、planning 动手前）与调度器登记。用户口径：功能设计/代码编辑/设计先经设计模式出方案、不满足才普通写、本可替换算问题、重构处理；『某次改动是否真有结构决策、设计模式是否真给得出更优方案、本可替换算不算问题』属语义判断与运行时事实，交人/子 agent 复核"),
    ("提示词装配体量防线：review/refactor/spec-refine 装配后公共片段体积受控（不降判据）",
     "prompts/_common.txt + prompts/review.adoc + prompts/refactor.adoc + prompts/spec-refine.adoc",
     "script/check_specs.py",
     "check_prompt_assembly_weight_guard",
     "check_prompt_assembly_weight_guard 钉住单份提示词装配后的公共片段体量上限（取值在 script/specs-rules/prompts-weight/tokens.toml）与轻量引导片段 baseline-lean 的接线：-complete 口径仍在 baseline-and-compat 一处、运行时按改动面取最小集、不跑全量热身；用户口径：优化 review 速度，公共规范问题即改；「某次任务是否需要读完整口径」属运行时判断，交人/干净子 agent 复核"),
    ("架构骨架与自动修复三项补全：主动审方案给出更优解、先定架构骨架再在扩展点上加功能、review/重构确定性代码质量问题自动修复",
     "specs/general/planning.adoc + specs/general/doc-design.adoc + specs/general/review.adoc + specs/general/refactor.adoc + templates/architecture-skeleton.adoc + AGENTS_COMMON.adoc + README.adoc",
     "script/check_specs.py",
    "check_arch_skeleton_autofix_guard",
     "check_arch_skeleton_autofix_guard 钉住三处判据本体：planning.adoc「主动审方案、给出更优解（L1）」按七路核用户方案前提与代价、有更优即提出并落地、仍照收须写明理由；doc-design.adoc「架构骨架视图：先定结构再加功能」唯一骨架视图（项目结构/功能结构/设计模型/主数据流）、先在骨架补扩展点再落实现、骨架与实现同提交同步、结构约束须可核对、按批次增量；review.adoc「确定性代码质量问题自动修复（L1，用户提出）」唯一修法且不改判既有取值的代码/文档/用例问题同轮自动修复、有取舍仍待确认；并钉承接面 refactor.adoc、两份提示词、调度器、README、模板 templates/architecture-skeleton.adoc 与台账。用户口径：全库查修修补补、主动帮用户调研更靠谱方案、一开始就定好结构让 AI 在骨架上加功能、review/重构检查并自动修复代码质量问题；「某方案是否更优、某处是否该挂扩展点、某问题是否唯一修法」属语义与运行时判断，交人/干净子 agent 复核"),
    ("让程序自己结束：优雅关闭优先于强制终止（先请求程序自行退出并给收尾时间，强制终止只作无出口或超时未退的兜底）",
     "specs/general/coding-runtime.adoc「让程序自己结束：优雅关闭优先于强制终止」+ AGENTS_COMMON.adoc、README.adoc",
     "script/check_specs.py",
     "check_graceful_shutdown_guard",
     "check_graceful_shutdown_guard 钉住 `specs/general/coding-runtime.adoc` 的「让程序自己结束」一节（识别判据按行为命中不按手段名、默认先请求自行退出并给收尾时间、强制终止收窄为无出口或超时未退两类兜底、请求须经程序声明的关闭能力、收尾时间可判定、兜底仍按既有归口与失败面并回指 collab.adoc 与 coding-artifact.adoc、依据与取舍声明）+ 调度器识别特征、族入口 coding.adoc 加载表、公开面 README 登记；只钉文本与落点，『某程序是否真按请求自行退出、收尾是否真完成』属运行时事实与语义判断，交人/子 agent 复核"),
    ("副作用记录落在唯一真源核心节点（日志/通知/留痕/审计/埋点一类记在哪、默认同步异步须声明）",
     "specs/general/coding.adoc「副作用必须落在唯一真源核心节点（日志/通知/留痕/审计一类）」+ AGENTS_COMMON.adoc、README.adoc",
     "script/check_specs.py",
     "check_side_effect_at_core_guard",
     "check_side_effect_at_core_guard 钉住 `specs/general/coding.adoc` 的「副作用必须落在唯一真源核心节点」一节（核心节点＝真做那件事的执行点不是前面的计算、先收敛唯一真源再挂记录、记录只落唯一真源核心节点一处、位置只按保证在核心流程里判不限手段、默认同步且异步须显式声明丢失窗口并仍由核心节点触发、存量边界、依据与取舍声明）+ 调度器识别特征、族入口 coding.adoc 加载表、公开面 README 登记；只钉文本与落点，『某处是否真是核心节点、记录是否真在核心流程里发生、异步丢失窗口处置是否真落地』属运行时事实与语义判断，交人/子 agent 复核"),
    ("会消耗不可逆认证额度的验证（网页验证选内核避免把 Windows 账号锁死）",
     "specs/general/verify.adoc「编译/运行验证」+ AGENTS_COMMON.adoc、README.adoc",
     "script/check_specs.py",
     "check_auth_lockout_verification_guard",
     "check_auth_lockout_verification_guard 钉住 `specs/general/verify.adoc`「编译/运行验证」的「会消耗不可逆认证额度的验证：选内核/客户端避免把账号锁死」条（按形态判不按产品名、先判验证会不会留下真实失败计数、按内核认证计数形态选手段、未确认阈值安全前不得用会走 Windows 认证链的内核自动化登录、只能用该内核时须先取得阈值已放宽否则停下交用户、失败码先按内核与登录路径辨因不当口令重试、判定标准与边界、依据行与取舍声明、新名称入字典）+ 调度器识别特征、公开面 README 登记；只钉文本与落点，某内核在真实部署上到底计不计入失败计数、阈值是多少属运行时事实与语义判断，交人/子 agent 复核"),
    ("Go 项目本仓库代码引用用 module、仓库 URL 统一管理、一处定义各处引用",
     "specs/stack/go.adoc「本仓库代码的引用（用 module，统一仓库 URL）」+ AGENTS_COMMON.adoc、README.adoc",
     "script/check_specs.py",
     "check_go_module_guard",
     "check_go_module_guard 钉住 `specs/stack/go.adoc`「本仓库代码的引用（用 module，统一仓库 URL）」一节（识别判据为 Go 项目对本仓库代码的引用、第三方 Go 依赖回指 dependency.adoc、用 module 路径引用不写仓库 URL 与判定标准、仓库 URL 按 `specs/general/coding-runtime.adoc`「取值的唯一来源」择一处集中定义改名换址只改那一处与判定标准、依据与取舍声明）+ 调度器识别特征、公开面 README 登记；只钉文本与落点，『某处是否真用 module 引用、仓库 URL 是否真收敛到一处』属运行时事实与语义判断，交人/干净子 agent 复核"),
    ("Go 技术规范文件（Go 专属规则统一收口、三方库引用场景）",
     "specs/stack/go.adoc + specs/general/coding-runtime.adoc",
     "script/check_specs.py",
     "check_go_stack_guard",
     "check_go_stack_guard 钉住 `specs/stack/go.adoc` 的 Go 专属规则承接面：三方库被其他 Go 项目引用时的 module/URL 隔离与迁移口径（模块路径不变时 URL 变更只在调用方 replace/包源配置一处定义；模块路径必须换时本仓库受控版本发布新路径并在一处登记迁移映射）、模块路径第一段带域名与否按「会不会被别的模块作为依赖拉取」分档（main module 可不带域名、作三方库发布前须换成带域名且可被 Go 工具链解析的路径、主版本 2 及以上带 /v2）、静态检查落点（golangci-lint/depguard）、Go 包源与 go.mod/go.sum 可重现，以及调度器技术栈层与公开面 README 登记；本仓库代码引用判据本体在 `specs/stack/go.adoc` 由 check_go_module_guard 钉住，通用层只留「取值的唯一来源」回指。『某处 Go 代码是否真按 module 引用、URL 是否真收敛到一处』属运行时事实与语义判断，交人/干净子 agent 复核"),
    ("为文档提规则前先声明临时文档还是正式文档（未声明即正式、声明须与路径一致）、三态收敛（临时细节与用例→代码与注释承接→临时文档废弃，git 文档只落最终结论与取舍）",
     "specs/general/doc.adoc「文档角色声明（临时文档 / 正式文档，写规则前先声明）」+ specs/general/common-dir.adoc + specs/general/testing.adoc",
     "script/check_specs.py",
     "check_doc_sync_guard",
     "check_doc_sync_guard 的 DOC_ROLE_SECTION_ANCHORS 与 check_temp_file_role_guard 的 TEMP_FILE_ROLE_SECTION_ANCHORS 钉住 `specs/general/doc.adoc`「文档角色声明（临时文档 / 正式文档，写规则前先声明）」与 `specs/general/common-dir.adoc` 的角色声明回指、调度器与 README 登记；用户口径：『为文档提规则时，需要先声明是临时文档还是正式文档（可以默认不声明就是正式文档吗？但是感觉不声明的话，容易搞混）因为临时文档很多规则会和正式文档的规则冲突，帮我调研后按最佳实践添加』；角色唯一判据仍是路径，声明只用于选规则面、不能改变角色；设计文档只承载验收规格不承载完整用例设计与断言实现（回指 testing.adoc）；`prompts/_common.txt` 的 `doc-role-convergence` 片段把三态收敛、角色先声明与设计文档验收规格同步到 `prompts/` 复制面，三份提示词与各份「给 AI 的读取说明」一并装配，由 `check_doc_sync_guard` 的复制面锚点组钉住；「某段算结论还是过程、某份算临时还是正式」属语义判断交人/干净子 agent 复核"),
]


def display_width(text: str) -> int:
    """按终端显示宽度计算字符串宽度（CJK 字符按 2 列计）。"""
    return sum(2 if ord(ch) > 0x2E80 else 1 for ch in text)


def _pad(text: str, width: int = NAME_WIDTH) -> str:
    """条款名右侧补空格到统一列宽，保证多行清单左对齐。"""
    return text + " " * max(0, width - display_width(text))


def evaluate(root: str = HERE) -> list:
    """逐条判定抓手状态。root 可注入以便测试（不依赖真实仓库）。

    判定仍只看**抓手文件在不在**（这是"有无机械抓手"的机械判据）；`grip_name` 的
    存在性、可调用性与一致性由 `script/check_specs.py` 的 `check_guard_manifest` 核对
    ——两处分工不同：这里判"有没有"，那里判"说的是不是那一道"。
    """
    rows = []
    for name, source, grip, grip_name, note in MECHANISMS:
        if grip is None:
            status = "no-grip"
        elif path.isfile(path.join(root, grip)):
            status = "has-grip"
        else:
            status = "grip-missing"
        rows.append({
            "name": name, "source": source, "grip": grip,
            "grip_name": grip_name,
            "status": status, "note": note,
        })
    return rows


def main(argv: list[str] | None = None) -> int:
    """命令行入口：解析参数、输出抓手清单并按 --warn 决定退出码。"""
    parser = argparse.ArgumentParser(
        description="『定义未执行』深度核验：列出规范强制条款对应的可执行抓手")
    parser.add_argument(
        "--warn", action="store_true",
        help="存在『无机械抓手』的强制条款时以退出码 1 退出（默认仅展示清单，始终返回 0）")
    parser.add_argument(
        "--list", action="store_true",
        help="只打印台账逐条（条款 -> 抓手 -> 备注，不打印分栏清单）——"
             "供按依据名反查「这条规范由谁钉住」时取用")
    args = parser.parse_args(argv)

    # 默认按仓库根（script/ 的上级）解析抓手相对路径
    root = path.dirname(HERE)
    rows = evaluate(root)
    if args.list:
        # 逐条台账：依据名反查的入口（与 `check_specs.py` 的防线清单表分工——
        # 那张表答"有哪些防线、按什么次序跑"，本输出答"某条规范有没有抓手"）。
        for r in rows:
            grip = r["grip"] or NO_GRIP_DECLARED
            print(f"{r['name']}\t{r['source']}\t{grip}\t{r['note']}")
        return 0
    by_status = {"has-grip": [], "no-grip": [], "grip-missing": []}
    for r in rows:
        by_status[r["status"]].append(r)

    print("定义未执行核验：规范强制条款 <-> 可执行抓手")
    print("=" * 70)
    print("\n[有机械抓手]（存在脚本/测试可检测或拦住）")
    for r in by_status["has-grip"]:
        print(f"  [+] {_pad(r['name'])} <-  {r['grip']} ({r['note']})")
    print("\n[无机械抓手]（定义未执行风险，仅靠遵守/人工）")
    for r in by_status["no-grip"]:
        print(f"  ! {_pad(r['name'])} --  {r['source']} ({r['note']})")
    if by_status["grip-missing"]:
        print("\n[抓手缺失]（声明了抓手但文件不存在）")
        for r in by_status["grip-missing"]:
            print(f"  !! {_pad(r['name'])} <-  {r['grip']} 不存在！")

    print("\n" + "=" * 70)
    print(f"共 {len(rows)} 条，有抓手 {len(by_status['has-grip'])}、"
          f"无机械抓手 {len(by_status['no-grip'])}、"
          f"抓手缺失 {len(by_status['grip-missing'])}。")
    if args.warn and by_status["no-grip"]:
        print("检测到无机械抓手的强制条款（--warn 触发非零退出）。")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
