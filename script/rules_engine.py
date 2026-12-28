#!/usr/bin/env python3
"""规则校验引擎：把"规则数据"（配置文件）与"校验实现"（脚本）隔离。

定位与用途
----------
本仓库的 `check_specs.py` 里每道防线都在做同一件事：**在指定文本的指定范围内，逐组核对
"须同时命中的锚点"**。此前锚点、节名、文件路径与"缺失它为什么会失效"的说明**全部硬编码
在防线的函数体里**——于是任何一条规范措辞调整都要改脚本（规则一变就改代码），
且同一套"取节 → 逐组核锚点 → 报错"的实现被复制了近百遍。

本模块把两类东西分开：

* **规则数据**（`script/specs-rules/` 目录）：要核哪个文件、哪一节、哪些锚点分组、
  缺失时的说明——**改规则只改规则文件，不改脚本**；规则文件**一类规则一个**（按被测
  落点切分），加载侧**按目录自动扫描**（加一个规则文件不必动脚本）；
* **校验实现**（本模块 + 各防线函数）：只有一套通用的
  "读文件 / 取节 / 核锚点 / 报错"原语，不承载任何具体规范措辞。

**边界（L1）**：本模块只做**机械可判定**的事（某段文本里有没有某个锚点、某个文件在不在）。
"这条规则今天还成不成立""内容是不是废话"属**语义判断**，不得由本模块判定
（判据见 `specs-project-maintainer/guards.adoc`「机械防线的核对对象是」。

用法
----
    from rules_engine import Rules, load_rules

    rules = Rules(load_rules(path), ctx)      # ctx 见下「上下文契约」
    rules.run("<防线名>")                     # 按防线名跑该防线的规则

上下文契约（`ctx`）
-------------------
调用方须提供三件事，本模块**不直接读仓库**（便于单测注入夹具）：

* `ctx.err(msg, path="", line=0)`——报一条违规；
* `ctx.read(rel)`——按仓库根相对路径读文本，读不到返回 `None`；
* `ctx.section(text, title)`——取某二级节的正文（取不到返回空串）；
* `ctx.bullet(section, prefix)`——取节内以 `* **<prefix>` 开头的 bullet（取不到返回 `None`）。

行为与副作用
------------
只读文件、只把违规写进 `ctx.err`，不写任何文件、不依赖网络与第三方库、无全局状态。

关键约定与设计决策
------------------
* **规则数据用 TOML、不用 Python 字面量**：TOML 是**纯数据格式**（无 import、无可执行
  代码、无表达式），改措辞时不可能"顺手改出脚本行为"——这正是"规则与脚本隔离"要买的东西。
  它与我们数据的形态也对得上：一类规则一个文件、逐条是 `[[guards.<防线名>]]` 表，
  **同名键（重复防线名）由 TOML 自己的语法直接拒绝**，不比等加载期才发现。
  放弃了两条：①"数据写成 `.py` 常量"（数据与代码仍在同一模块里，改规则仍要动脚本）；
  ②JSON（纯数据性同样成立，但**长锚点串的多行可读性差**、报错只给行列不指位置，
  且与仓库其余配置的写法不统一）。
* **一类规则一个文件 + 按目录自动扫描**：规则文件按**被测落点**切分（不把所有文件的
  规则堆进一个文件——堆在一起时定位慢、且多个改动方在同一文件里各改一段、冲突面同源），
  加载侧只登记**目录**、按目录自动扫描（脚本里不出现规则文件名清单）。
  放弃了"单文件 + 逐个登记文件名"：那会让"加一条规则"又要动脚本。
* **锚点分组是 `[名称, [锚点...], 缺失说明]`**：名称与说明**给人看**、锚点**给机器核**。
  判定标准（何时算违规）与数据分离是刻意的：引擎只回答"命中与否"这一件确定的事。
* **取节失败即报错、不静默跳过**：节被改名/删除时须报红——"核不到"与"核过且通过"必须分得清。
* **配置文件缺失或 JSON 非法即致命错**：不退回硬编码——否则"配置丢了但脚本照跑"
  会让整批规则静默失效（`specs/general/verify.adoc`「验证的效力等级」的确定项不得空转）。
* **TOML 没有 null**：数据里"不指定某字段"一律写成**缺键**——写 `file = ""` 才是
  "显式指明了一个空路径"（引擎按"键不存在" 取默认值，故 `null` 不参与判据）。
* **规则数据全进程共用一份只读的**：合并只做一次（键＝这批路径 + 各文件摘要），交出去的是
  只读视图——步骤的 `_guard` / `_file` 在**合并期**写死，运行期什么也不写，故共用是安全的；
  往共用那一份里写即 `TypeError`（共用取值上一次就地写入会串给别的防线，那种串味最难查）。
  读盘按 `(mtime, size)` 取样缓存：路径与内容不一一对应，只按路径判命中会读到上一次那份。
* **兜底与已知限制**：本引擎不解析 AsciiDoc 结构，仅按行取节与做子串命中——
  锚点若被拆行或改写措辞，机械侧判不出"语义仍在"，那属语义复核的范围。
"""

import functools
import hashlib
import inspect
import os
import re
import tomllib

# 规则数据的默认落点：与脚本同目录的规则**目录**——一类规则一个文件，脚本只登记该
# 目录、按目录自动扫描加载（新增规则文件不必改脚本）。
RULES_DIR_NAME = "specs-rules"

# 规则文件的后缀：**纯数据格式 TOML**（标准库 `tomllib` 可读，无需第三方依赖）。
# 取 `.toml` 而不是 `.json`：多行长锚点串可读性更好、重复表头由语法直接拒绝，
# 且与仓库其余配置文件的写法统一（用户口径）。
RULES_FILE_SUFFIX = ".toml"
def default_rules_spec(script_dir: str) -> str:
    """返回规则数据的默认落点（规则**目录**，与脚本同目录）。

    加载侧登记的是这个**目录**（不是文件名清单）：新增一个规则文件不必改脚本，
    `load_rule_files` 会按目录自动扫描并把它们合并成一个数据集。
    """
    return os.path.join(script_dir, RULES_DIR_NAME)


class RulesError(RuntimeError):
    """规则数据本身的问题（文件缺失、JSON 非法、结构不符、kind 未知）——属致命错。"""


# ---------------------------------------------------------------------------
# 步骤实现：每种 `kind` 一个函数，签名统一为 (rules, step)。
# 每个函数只做"取文本 → 核锚点 → 报错"，不承载任何具体规范措辞（措辞全在 step 里）。
# ---------------------------------------------------------------------------

# 步骤的默认消息模板：配置文件可覆盖（`message`/`missing_*_message`），
# 缺省时用这里的通用模板——避免每条规则重复抄同一句话（信息密度条：同一描述只写一处）。
DEFAULTS = {
    "missing_file_message": "缺少 {file}——该条的落点无处承载（文件被删则判据一并消失）",
    "missing_section_message": "缺少 {file}「{section}」——该条的判据失去落点",
    "missing_bullet_message": "缺少 {file} 的 `* **{bullet}` 条目——条目级判据须落在该 bullet 正文上",
    "anchor_count_message": "规则数据里 `{file}` 的 `* **{bullet}` 一条只剩 {have} 项锚点（基线 {min}）"
                            "——锚点被删时规范正文一字不少、防线却少核一项，"
                            "报绿与「核过且通过」看起来一样；删锚点须与调基线一并发生",
    "missing_line_message": "缺少 {file} 的对应条目（{missing}）——没有登记行则该条实际失效",
    "missing_block_message": "缺少 {file} 的 `{marker}` 片段——该边界在提示词侧失去落点",
    "file_message": "缺少 {file}——该条的落点无从核对",
    "dup_message": "{a}:{line_a} 与 {b}:{line_b} 逐字重合 {overlap} 字：`{frag}`",
    "dup_missing_files_message": "逐字重复扫描的落点不足（{file}）——少于两个可核对文档时该防线空转",
    "missing_files_message": "{file} 一份都取不到——落点整个缺失时该判据空转（不得当成'没有内容就是通过'）",
    "missing_manifest_message": "取不到覆盖面清单 `{name}`（声明于 {where}）——清单缺失时这一步无从核对，"
                                "不得当成通过",
    "missing_corpus_message": "取不到收集规则 `{kind}` 的结果——覆盖面的对照面缺失时这一步无从核对，"
                              "不得当成通过",
    "corpus_mismatch_message": "覆盖面清单 `{name}`（声明于 {where}）与实际收集结果不一致："
                               "多出 {stale}、缺少 {missing}——清单少一项即那份文件永远不被扫，"
                               "多一项即指向不存在的文件",
    "manifest_where_unread_message": "覆盖面清单 `{name}` 的登记处 {where} 并不提这份清单——"
                                     "清单纯数据无处可读，读者只能靠登记行知道这道防线在核什么；"
                                     "指过去的落点里连清单名都没有时，那一跳等于空指",
    "manifest_duplicate_message": "清单 `{name}` 在 {where} 被再列了一遍——覆盖面清单只允许一处，"
                                  "这里只该按名引用（两处各列一份时，新增文件只进得去一处、"
                                  "另一处静默漏扫）",
}


# 报错文案里允许出现的占位符：`_check_groups` 按这几个名字填值。
# 文案里写了别的名字（如把 `{file}` 写成 `{rel_exec}`）`_fill` 填不进去，
# 报错正文就会原样带着 `{rel_exec}` 给读者看——加载期一律拒绝。
# 可用占位符（加载期校验 `message` 里不得出现白名单外的名字）。
# `ref`/`overlap`/`frag`/`line` 供 `dispatcher_no_verbatim` 报告"与哪个文件重合了多少字、
# 重合的片段是什么、在第几行"——写错的占位符会原样留在报错正文里，故同样在加载期拦住。
# `a`/`b`/`line_a`/`line_b` 供 `duplicate_scan` 报告"哪两处、各自在第几行"。
PLACEHOLDERS = ("file", "missing", "desc", "hit", "cite", "ref", "overlap", "frag", "line",
                "a", "b", "line_a", "line_b", "name", "where", "stale", "kind", "dir")


def _fill(msg, **kw):
    """把 `{占位符}` 填进文案（占位符名限 `PLACEHOLDERS`，加载期已校验）。"""
    for key, value in kw.items():
        msg = msg.replace("{" + key + "}", str(value))
    return msg


def _msg(step, key):
    """取步骤的自定义消息，缺省时用 `DEFAULTS` 里的通用模板。"""
    return step.get(key, DEFAULTS[key])


def _fmt_groups(missing, groups):
    """把"哪一组、缺了哪些锚点、为什么"整理成人可读的一行（说明取自规则数据）。"""
    parts = []
    for name, miss, why in missing:
        parts.append(f"{name}（缺 {miss}）——{why}")
    return "；".join(parts)


def _check_groups(err, rel, scope_desc, text, groups, prefix="", template=None):
    """核一组 `[名称, [锚点...], 说明]`；任一锚点缺失即报错（同组任一缺失即整组不成立）。

    `template` 给出该防线的原始报错文案（含 `{file}`/`{missing}`/`{desc}` 占位符）——
    报错文案是"为什么会失效"的承载，逐字保留，缺省时才用通用文案。
    逐组报错（每组一条）与原始实现一致：一组缺失不等于整批只有一条。
    """
    for name, tokens, why in groups:
        miss = [t for t in tokens if t not in text]
        if not miss:
            continue
        if template:
            msg = _fill(template, file=rel, missing=miss, desc=why)
        else:
            msg = f"{prefix}{scope_desc}缺失要点 {name}（缺 {miss}）——{why}"
        err(msg, rel)


def _read_file(ctx, rel):
    """读**这一份文件本身**的文本（逐字比对、语法类步骤用；不做任何族展开）。"""
    return ctx.read(rel)


def _read_family(ctx, rel):
    """按**族**读文本：上下文支持 `family_text` 时按族取，否则等同于 `ctx.read`。

    **为什么要有两个读法**：`specs/general/coding.adoc` 这一族按主题拆成多份，规则数据仍
    按族入口那一份写（一处登记）；"某条判据还在不在"要按**整族**取，而"两份文档有没有
    逐字重复"必须按**每一份真实文件**取——前者按族展开、后者绝不能。
    """
    getter = getattr(ctx, "family_text", None)
    return getter(rel) if callable(getter) else ctx.read(rel)


def _read_target(ctx, rel):
    """读"按整份/按节核要点"时用的文本：与 `_read_family` 同一实现（按族取）。

    **按节核的那条路不经过这里**：`_step_target` 取到节之后要**在这一节里**核对，而"哪一份
    文档里有这一节"由 `find_section` 回答（族内逐成员找、并交回成员路径）——原先那里先按族
    拼一遍、再用成员路径去找节，同一批文件被读了两遍，而拼出来的那份根本没用上。现在按节核
    只走 `find_section`，本函数只剩"按整份核"这一条路。
    """
    return _read_family(ctx, rel)


def _find_section(ctx, rel, title, subsection=False):
    """取节：上下文支持 `find_section` 时委托给它（族内逐成员找），否则取本文件。"""
    finder = getattr(ctx, "find_section", None)
    if callable(finder):
        return finder(rel, title, subsection)
    text = ctx.read(rel)
    if text is None:
        return "", rel
    found = (ctx.subsection(text, title) if subsection else ctx.section(text, title))
    return found, rel


def _step_exists(rules, step):
    """文件/路径须存在（`files` 给出路径列表，`why` 说明缺失为什么会失效）。"""
    ctx = rules.ctx
    for rel in step["files"]:
        if ctx.read(rel) is None:
            ctx.err(step["message"].replace("{file}", rel), rel)


def _step_section_groups(rules, step):
    """取某二级节 → 逐组核锚点（取不到节即报错、不退化到全文）。"""
    ctx = rules.ctx
    rel = step["file"]
    section, owner = _find_section(ctx, rel, step["section"])
    if not section:
        # 缺的是**哪一个**节须出现在报错正文里（`_msg` 不认 `{section}` 这类占位符，
        # 直接填节名）——否则读者只看到"某个句子缺了"、定位不到落点。
        ctx.err(_msg(step, "missing_section_message").replace("{file}", rel)
                .replace("{section}", step["section"]), rel)
        return
    groups = _groups_of(rules, step)
    if groups is None:
        return
    _check_groups(ctx.err, rel, f"「{step['section']}」节", section, groups,
                  prefix=step.get("prefix", ""), template=step.get("message"))


def _groups_of(rules, step):
    """取本步的锚点组：给 `token_list` 时从规则数据的**唯一一处**清单取，否则用 `step["groups"]`。

    **为什么要有它**：同一份锚点清单在 `section_groups` 里再抄一遍，就成了「同一数值的第二份
    写法」——两处各自漂移时没有任何判据会发声（本仓库实测：改 `collab.toml` 里抄的那一份、
    并把规范正文改成与它一致，`check_specs.py` 全绿；`anchor_count` 数的是 `_tokens.toml`
    那份，两处从此各说各话）。故清单**只写一处**（`_tokens.toml`）、本步按名引用。

    清单名取不到（未登记、写错）时**报错而非静默退化**：那会让整组锚点空转，而"核过且通过"
    与"没核"看起来一样。
    """
    # `token_list` 与 `groups_source` 同义：两者都指「锚点组来自 `_tokens.toml` 里的同名清单」。
    # 分两个名字是因为后者读起来是"另一份数据里的清单"、前者读起来是"一组词"——同义词只许
    # 有一处实现（本函数），别处不得各判一遍（见 `specs/general/coding-ui.adoc`「同一件事只有一个来源」）。
    named = step.get("token_list") or step.get("groups_source")
    if not named:
        return step["groups"]
    data = rules.ctx.tokens(named)
    if not isinstance(data, (list, tuple)):
        rules.ctx.err(f"规则数据里没有 `{named}`——本节各锚点的唯一来源缺失，"
                      "该步整组空转（`section_groups` 引了 `token_list` 就必须取得到）",
                      step["file"])
        return None
    return data


def _step_subsection_groups(rules, step):
    """取某三级小节 → 逐组核锚点（与 `_step_section_groups` 互补，判据对象是三级节）。"""
    ctx = rules.ctx
    rel = step["file"]
    section, owner = _find_section(ctx, rel, step["subsection"], subsection=True)
    if not section:
        # 同上：填入 `subsection`，缺的是哪个小节须出现在报错正文里。
        ctx.err(_msg(step, "missing_section_message").replace("{file}", rel)
                .replace("{section}", step["subsection"]), rel)
        return
    groups = _groups_of(rules, step)
    if groups is None:
        return
    _check_groups(ctx.err, rel, f"「{step['subsection']}」小节", section, groups,
                  prefix=step.get("prefix", ""), template=step.get("message"))


def _step_target(rules, step):
    """取本步的**核对对象**：给了 `section` 时取该二级节的正文，否则取整份文件。

    返回 `(文本, 落点描述)`；文件读不到、或 `section` 指定的节取不到时返回 `(None, 描述)`
    并由调用方报错——**"核不到"与"核过且通过"必须分得清**（同 `_step_section_groups`）。

    为什么要有这一个：按**整份文件**核"某小节里的要点还在不在"时，同一批字样在文件别处
    也会出现（本仓库实测：`specs/general/doc.adoc` 的「引用路径」节被抽空、只留标题，
    而别处仍有同样字样，检查全绿；`specs/stack/java-testing.adoc` 的节名与节内正文被改回
    强制面时，取节名之前那一段同样全绿）。判据是"**这一节**里的要点还在不在"，
    核对对象就必须是**这一节**。
    """
    ctx = rules.ctx
    rel = step["file"]
    section = step.get("section")
    subsection = step.get("subsection")
    if not section and not subsection:
        text = _read_target(ctx, rel)
        if text is None:
            ctx.err(_msg(step, "missing_file_message").replace("{file}", rel), rel)
            return None, ""
        return text, step.get("scope", "文件")
    title = subsection or section
    found, _owner = _find_section(ctx, rel, title, subsection=bool(subsection))
    if not found:
        ctx.err(_msg(step, "missing_section_message").replace("{file}", rel)
                .replace("{section}", title), rel)
        return None, ""
    return found, f"「{title}」节"


def _step_file_groups(rules, step):
    """整份文件（或 `section` 指定的二级节）逐组核锚点。

    判据对象默认是全文（如"该文件里必须出现这几组要点"）；给出 `section` 时收窄到该节
    （见 `_step_target`——按全文核"某节里的要点"会被别处的同形字样兜住）。
    """
    text, scope_desc = _step_target(rules, step)
    if text is None:
        return
    _check_groups(rules.ctx.err, step["file"], scope_desc, text, step["groups"],
                  prefix=step.get("prefix", ""), template=step.get("message"))


def _step_file_tokens(rules, step):
    """整份文件（或 `section` 指定的二级节）核一组平铺锚点（不分组，缺任一即报同一条说明）。"""
    text, _scope_desc = _step_target(rules, step)
    if text is None:
        return
    miss = [t for t in step["tokens"] if t not in text]
    if miss:
        rules.ctx.err(step["message"].replace("{file}", step["file"])
                      .replace("{missing}", str(miss)), step["file"])


def _step_line_tokens(rules, step):
    """找**包含 `anchor` 的那一行**，再核该行是否含全部 `tokens`（用于调度器登记这类"条目级"判据）。"""
    ctx = rules.ctx
    rel = step["file"]
    text = _read_target(ctx, rel)
    if text is None:
        ctx.err(_msg(step, "missing_file_message").replace("{file}", rel), rel)
        return
    # 给了 `section` 就**尽量收窄到该节**再找行：按整份（族）找行时，别处同形的依据行会把
    # 被抽走的那一行兜住——那正是本条要拦的形态（族按主题拆开后，同一句依据在几份里
    # 各出现一次，按整族找行必然先命中不相干的那一条）。
    # **取不到该节时退回整份**（不报红）：`section` 在 `line_tokens` 上只是"收窄提示"，
    # 节标题层级写成三级、或节名带可变后缀时取不到属常态，行锚点本身才是判据。
    if step.get("section"):
        scoped, _owner = _find_section(ctx, rel, step["section"])
        if scoped:
            text = scoped
    # 候选行可能不止一条（同形依据行在族内多份里各出现一次）：**先看有没有一条同时命中
    # 全部 tokens**——有即通过（族内换个位置不算丢要点）；都没有时，按"命中 tokens 最多"
    # 的那一条报缺项——报出来的才是真正要核的那一句，而不是恰好排在前面的一行
    # （本仓库实测：拆分后「代码复用」的依据行先命中，报的是不相干的缺项）。
    cands = [ln for ln in text.splitlines() if all(a in ln for a in step["anchor"])]
    line = ""
    if cands:
        tokens = step.get("tokens", [])
        full = [ln for ln in cands if all(tk in ln for tk in tokens)]
        line = full[0] if full else max(
            cands, key=lambda ln: sum(1 for tk in tokens if tk in ln))
    if not line:
        # 报错须同时给出**缺的是哪份文件**与**哪一行**：只说"没有对应条目"时，读者连
        # 是"整条被删"还是"列表标记被抽"都分不出（两种都表现为匹配不上）。
        head = (step.get("anchor") or [""])[0]
        ctx.err(_msg(step, "missing_line_message").replace("{file}", rel)
                .replace("{missing}", f"缺少 `{head}` 起头的那一行"), rel)
        return
    miss = [t for t in step["tokens"] if t not in line]
    if miss:
        ctx.err(step["message"].replace("{missing}", str(miss)), rel)


def _step_forbid_section(rules, step):
    """某节内**不得出现**任一禁用锚点（与 `_step_section_groups` 方向相反）。"""
    ctx = rules.ctx
    rel = step["file"]
    section, _owner = _find_section(ctx, rel, step["section"])
    if not section:
        ctx.err(_msg(step, "missing_section_message").replace("{file}", rel)
                .replace("{section}", step["section"]), rel)
        return
    hit = [t for t in step["forbidden"] if t in section]
    if hit:
        ctx.err(step["message"].replace("{hit}", str(hit)), rel)



def _step_file_forbidden(rules, step):
    """整份文件内**不得出现**任一禁用锚点（与 `file_tokens` 方向相反）。

    用于"同一件事只在别处写一份、此处不得再抄"这类要求：正向锚点只能证明"该写的还在"，
    证明不了"不该抄的没抄"。
    """
    ctx = rules.ctx
    rel = step["file"]
    text = _read_target(ctx, rel)
    if text is None:
        ctx.err(_msg(step, "missing_file_message").replace("{file}", rel), rel)
        return
    hit = [t for t in step["forbidden"] if t in text]
    if hit:
        ctx.err(step["message"].replace("{file}", rel).replace("{hit}", str(hit)), rel)


# 『写成一本书』那几类**结构性痕迹**：规格本该是一列"一条要求一句"的句子，一旦长出这些
# 形态，就说明方案、对照表与实现细节搬了进来。判据按**行**匹配，不做语义判断。
_BANNED_SHAPES = {
    "subsection": (re.compile(r"^={3,}\s"), "多级小节（`===`）"),
    "table": (re.compile(r"^\|={3,}$"), "表格（`|===`）"),
    "code_block": (re.compile(r"^(-{4,}|\.{4,})$"), "定界块（代码/示例块）"),
    "nested_list": (re.compile(r"^\*\*\s"), "条目下的子条目（`**`）"),
}


def _step_shape_ban(rules, step):
    """某文件或某节内**不得长出**指定结构性形态（`banned` 取 `_BANNED_SHAPES` 的键）。

    用于"写厚"这一头：`section_groups` / `bullet_tokens` 只能证明"该写的那几句还在"
    （该写不写），证明不了"没写成一本书"——条目一条不少、篇幅却翻了几倍时，逐条核锚点
    一路全绿。故把"书"的形态钉成可逐行判定的几类：多级小节、表格、定界块、子条目，以及
    **条目之后紧跟顶格正文**（本仓库的写法里，条目续写是顶格段落——一条要求跨了段落，
    这正是"一条要求没说成一句"的机械痕迹）。

    判据只到"这一行是不是这个形态"，"这一段该不该并进设计文档"属语义判断，交人复核。
    """
    ctx = rules.ctx
    rel = step["file"]
    banned = step.get("banned") or []
    # 写成字符串（`banned = "table"`）时按字符逐个核，形态名全不认识而一个都不报——
    # 与本段要防的"拼错名字却报绿"同一种失效，故类型也当场核。
    if not isinstance(banned, (list, tuple)):
        raise RulesError(f"{rel} 的 `shape_ban` 的 `banned` 须是数组（一项一个形态名），"
                         f"实际是 {type(banned).__name__}")
    unknown = [b for b in banned if b not in _BANNED_SHAPES and b != "entry_continuation"]
    if unknown:
        # 拼错名字时那一类形态**一条都不核**，而报绿与"核过且通过"看起来一样。
        raise RulesError(f"{rel} 的 `shape_ban` 里有引擎不认识的形态名 {unknown}——"
                         "可用的取值见 `_BANNED_SHAPES` 与 `entry_continuation`")
    text, _scope = _step_target(rules, step)
    if text is None:
        return
    template = step["message"]

    def _report(lineno, hit):
        ctx.err(template.replace("{file}", rel).replace("{line}", str(lineno))
                .replace("{hit}", hit), rel, lineno)

    for key in banned:
        if key == "entry_continuation":
            continue
        pattern, label = _BANNED_SHAPES[key]
        # 定界类形态（表格、定界块）**开与闭同形**：成对时按块报一次（报开的那一行），
        # 否则同一处会被报两遍——读者以为有两处书。
        paired = key in ("table", "code_block")
        seen = 0
        for lineno, line in enumerate(text.splitlines(), 1):
            if not pattern.match(line):
                continue
            if paired:
                seen += 1
                if seen % 2 == 0:
                    continue
            _report(lineno, label)
    if "entry_continuation" in banned:
        # **条目之后又起一段顶格正文**：条目本身是列表项，本仓库把"续写"写成顶格段落
        # （缩进另有 `list_structure` 管），故顶格非列表正文紧跟条目即"这一条跨了段落"。
        # 空行不打断判定（跨段的典型形态正是空一行再起一段）；标题、块属性与定界块不算。
        in_entry = False
        in_block = False       # 定界块内部（代码/示例/表格）：块内各行不是"续写"
        for lineno, line in enumerate(text.splitlines(), 1):
            if not line.strip():
                continue
            if _BLOCK_DELIM.match(line.strip()):
                in_block = not in_block
                in_entry = False
                continue
            if in_block or line.startswith("|"):
                in_entry = False
                continue
            if _HEADING.match(line) or _BLOCK_ATTR.match(line):
                in_entry = False
                continue
            if line[0] in " \t":
                continue
            if _LIST_ITEM.match(line):
                in_entry = True
                continue
            if in_entry:
                _report(lineno, "条目之后的顶格续写（一条要求跨了段落）")
                in_entry = False


def _step_split_block(rules, step):
    """按定界串切出一段（`split_by` 取最后一段，`end_by` 截断）→ 逐组核锚点。

    用于提示词公共片段（`tag::x[]`）与"最高优先级铁律"这类**非标准节**的文本块。
    """
    ctx = rules.ctx
    rel = step["file"]
    text = _read_file(ctx, rel)
    if text is None:
        ctx.err(_msg(step, "missing_file_message").replace("{file}", rel), rel)
        return
    if step["split_by"] not in text:
        ctx.err(_msg(step, "missing_block_message").replace("{file}", rel)
                .replace("{marker}", step["split_by"]), rel)
        return
    block = text.split(step["split_by"], 1)[-1]
    if step.get("end_by"):
        block = block.split(step["end_by"], 1)[0]
    _check_groups(ctx.err, rel, step.get("scope", "该段"), block, step["groups"],
                  prefix=step.get("prefix", ""), template=step.get("message"))


def _step_regex_section(rules, step):
    """按 `^== <节名>` 正则取节（到下一个 `== ` 或文末）→ 逐组核锚点。

    用于节名带可变后缀（如 `P6.`、`压缩提交`）的场合——节名的**前缀**由配置给出。
    """
    ctx = rules.ctx
    rel = step["file"]
    text = _read_target(ctx, rel)
    if text is None:
        ctx.err(_msg(step, "missing_file_message").replace("{file}", rel), rel)
        return
    m = re.search(step["pattern"], text, re.M | re.S)
    if m is None:
        ctx.err(_msg(step, "missing_section_message").replace("{file}", rel)
                .replace("{section}", step["label"]), rel)
        return
    groups = _groups_of(rules, step)
    if groups is None:
        return
    _check_groups(ctx.err, rel, f"「{step['label']}」", m.group(0), groups,
                  prefix=step.get("prefix", ""), template=step.get("message"))


def _step_bullet_tokens(rules, step):
    """取某节里以 `* **<bullet>` 开头的那个 bullet → 核其 tokens（条目内核对）。

    按整节核对时，相邻条款的字样会兜住被抽空的条目；故条目级判据须落在 bullet 正文上。

    `until` 给出**截断串**（可选）：核对对象只取 bullet 正文里该串**之前**的那一段——
    用于"同一 bullet 的后半句会兜住前半句缺项"的场合（实测形态：条目正文的**清单句**缺一项，
    而同一 bullet 末尾的**依据行**同样罗列这些名字，于是在 bullet 级核仍全绿）。
    截断串按**最后一次**出现切（清单句与其后首次复现之间可能夹着别的说明）。
    `anchor` 给出**起始串**（可选）：核对对象从 bullet 正文里该串**之后**那一段起算——
    用于"要核的是 bullet 里某一句，而该句前后的话都不该参与核对"。两者可同用（先切 `anchor`、
    再截 `until`）；都不给则核对整条 bullet。
    """
    ctx = rules.ctx
    rel = step["file"]
    section, _owner = _find_section(ctx, rel, step["section"])
    if not section:
        ctx.err(_msg(step, "missing_section_message").replace("{file}", rel)
                .replace("{section}", step["section"]), rel)
        return
    bullet = ctx.bullet(section, step["bullet"])
    if not bullet:
        ctx.err(_msg(step, "missing_bullet_message").replace("{file}", rel)
                .replace("{bullet}", step["bullet"]), rel)
        return
    scope = bullet
    anchor = step.get("anchor")
    if anchor:
        if anchor not in scope:
            ctx.err(step["message"].replace("{missing}", str(anchor)), rel)
            return
        scope = scope.split(anchor, 1)[1]
    if step.get("until"):
        scope = scope.split(step["until"], 1)[0]
    miss = [t for t in step["tokens"] if t not in scope]
    if miss:
        ctx.err(step["message"].replace("{missing}", str(miss)), rel)
    # 本步的锚点清单**自己**被删项时现场一字不少、上一句一次也不报错（"防线零证据"的形态，
    # 与 `anchor_count` 同一条道理）：`min` 取当前条数，删锚点须与调 `min` 一并发生。
    floor = step.get("min")
    if isinstance(floor, int) and len(step["tokens"]) < floor:
        ctx.err(_msg(step, "anchor_count_message")
                .replace("{file}", rel).replace("{have}", str(len(step["tokens"])))
                .replace("{min}", str(floor)).replace("{bullet}", step["bullet"]), rel)


def _paired_bullet_token_count(rules, step, guard):
    """取本步所指清单的锚点条数；**清单本身取不到时返回 `None`**（调用方须报红）。

    两种取法：① `token_list` 给出规则数据里的锚点清单名（`tokens` 段里的常量，形如
    `[[组名, [锚点...], 理由], ...]`）——**按组内的锚点项数逐项累加**，这样删掉一项锚点
    也会被本步接住（只取组数拦不住组内被削）；清单名拼错或被整段删掉时 `ctx.tokens()`
    给不出数据，此时条数是"取不到"、不是 0——返回 0 会被 `min` 判成"清单只剩 0 项"、
    把读者指向错误的原因（真因是清单名对不上）。② `file` + `bullet` 指向同防线同位置的
    那条 `bullet_tokens` 步骤，取其 `tokens` 条数（取不到成对那一步同样是"取不到"）。
    """
    if guard is None:
        return 0
    named = step.get("token_list")
    if named:
        data = rules.ctx.tokens(named)
        if not isinstance(data, (list, tuple)):
            return None
        total = 0
        for group in data:
            if isinstance(group, (list, tuple)) and len(group) >= 2 \
                    and isinstance(group[1], (list, tuple)):
                total += len(group[1])
        return total
    # 成对的那一步：同防线、同文件、同位置的 `bullet_tokens`（按条 bullet 核）或
    # `section_groups` / `subsection_groups` / `regex_section`（按节核）——这两种形态的
    # 锚点同样只写在规则数据里，删掉其中一项时现场文档一字未动、逐项核对全绿。
    paired_kinds = ("bullet_tokens", "section_groups", "subsection_groups", "regex_section")
    # 成对的判据：位置三元组（`bullet` / `section` / `label`）须**一致**——两侧写的落点不同时
    # 是两条各管一处，不是一对；`label` 是 `regex_section` 的节名。
    for other in rules.steps(guard):
        if other is step or other.get("kind") not in paired_kinds:
            continue
        if other.get("file") != step.get("file"):
            continue
        if other.get("bullet") != step.get("bullet") \
                or other.get("section") != step.get("section") \
                or other.get("label") != step.get("label"):
            continue
        # `anchor_count` 自身若写了 `token_list`，成对的必须是**同一份清单**那一组——
        # 否则同文件、同位置、不同清单的两步会被错配成一对（本仓库实测：一个文件里
        # 多份清单各成一对时，条数判据全部数到 0 或数到别人那一份）。
        if step.get("token_list") and other.get("token_list") != step.get("token_list"):
            continue
        if other["kind"] == "bullet_tokens":
            return len(other.get("tokens", []))
        groups = other.get("groups", [])
        total = 0
        for group in groups:
            if isinstance(group, (list, tuple)) and len(group) >= 2 \
                    and isinstance(group[1], (list, tuple)):
                total += len(group[1])
        return total
    return None


def _step_anchor_count(rules, step, guard):
    """核「锚点清单自身的条数」——**规则数据里的锚点被删**是唯一一种"防线零证据"的形态。

    其余步骤核的都是"现场文档里有没有这些锚点"；而锚点清单**自己**被删掉几项时（规范正文
    一字未动），现场什么都不缺、防线一次也不报错——`miss` 是空集，"核过且通过"与"没核"
    看起来一模一样。本步把清单条数变成可核对的：低于 `min` 即报错并给出本条清单的现值。

    实测（本仓库）：把规则数据里某条锚点整行删掉、规范正文一字未动，`python3 script/check_specs.py`
    仍报"OK 规范检查全部通过"——**判据被静默摘走一项**，且与"核过且通过"无从区分。

    `min` 取**当前条数**（不是理想条数）：本判据只拦"无声变少"，拦不住"本来就少"。
    删清单须与改 `min` 一并发生，于是这个动作在 diff 里可见。
    """
    ctx = rules.ctx
    have = _paired_bullet_token_count(rules, step, guard)
    if have is None:
        # 清单名拼错 / 成对的那一步被删：条数取不到时若当成 0，报错会写成"清单只剩 0 项"，
        # 读者按那句话去正文里找，而真因在规则数据这一侧——故单列一句、指向该清单。
        target = step.get("token_list") or f"{step.get('file')} 的 `{step.get('bullet')}` 条目"
        ctx.err(f"取不到锚点清单 `{target}`——`anchor_count` 核的是清单自己的条数，"
                "取不到成对的那一步/那一个清单名时该清单**没有任何机械抓手**"
                "（改错名字或删掉成对步骤都属这个形态）", step["file"])
        return
    floor = step["min"]
    if have < floor:
        ctx.err(_msg(step, "anchor_count_message")
                .replace("{file}", step["file"]).replace("{have}", str(have))
                .replace("{min}", str(floor))
                .replace("{bullet}", step.get("bullet") or step.get("token_list", "")),
                step["file"])


def _step_prompt_files_groups(rules, step):
    """对 `prompts/` 下每个任务提示词文件逐组核锚点。

    提示词的题面各有自己的措辞，"公共片段里有"不代表"题面里也有"——故题面侧须逐文件核。
    文件清单由 `ctx.prompt_files()` 给（跳过 `_` 前缀的公共片段）。

    **公共片段算入核对对象（`resolve_includes`，默认开）**：提示词的内容可以为"一处维护、
    两处生效"而由 `include::_common.txt[tag=…]` 引入——此时该条**在装配后的提示词里是有的**，
    题面侧要求的是"它须被引入"，不是"它须逐字抄在题面里"。故核对前把提示词正文里的
    `include::` 指令**就地展开**（按 `prompts/` 下的同名文件与 `// tag::<名>[]` 片段取）；
    贴片失败（文件缺失、tag 缺失）**即报错**——"引用了却展不开"等于该条在装配后的提示词里
    根本不存在，比"没引用"更坏（读者按片段名以为内容在、实际取不到）。
    """
    ctx = rules.ctx
    files = ctx.prompt_files()
    if not files:
        ctx.err(step.get("missing_files_message",
                         "prompts/ 下未找到任何任务提示词文档（除 `_` 前缀公共片段外）"),
                "prompts/")
        return
    resolve = step.get("resolve_includes", True)
    for rel in files:
        text = ctx.read(rel)
        if text is None:
            ctx.err(_msg(step, "missing_file_message").replace("{file}", rel), rel)
            continue
        if resolve:
            text = _expand_includes(ctx, rel, text)
        _check_groups(ctx.err, rel, step.get("scope", "文件"), text, step["groups"],
                      prefix=step.get("prefix", ""), template=step.get("message"))


def _expand_includes(ctx, rel, text):
    """把 `include::<文件>[tag=<名>]` 就地展开成被引片段（取不到即报错并原样留下指令）。"""
    def _sub(m):
        target, tag = m.group(1), m.group(2)
        folder = rel.rsplit("/", 1)[0] if "/" in rel else ""
        src = f"{folder}/{target}" if folder else target
        body = ctx.read(src)
        if body is None:
            ctx.err(f"{rel} 引用了 {src}，但该文件不存在——"
                    "装配后的提示词里这条会整段缺失（引用了却展不开，比没引用更坏）", rel)
            return m.group(0)
        begin = f"// tag::{tag}[]"
        if begin not in body:
            ctx.err(f"{rel} 引用了 {src} 的 `{tag}` 片段，但该 tag 不存在——"
                    "装配后的提示词里这条会整段缺失", rel)
            return m.group(0)
        rest = body.split(begin, 1)[1]
        end = f"// end::{tag}[]"
        return rest.split(end, 1)[0].strip("\n") if end in rest else rest.strip("\n")

    return re.sub(r"include::([A-Za-z0-9_.-]+)\[tag=([A-Za-z0-9_-]+)\]", _sub, text)


# `section_bullets` 的**截断标记**：分组里的锚点以它们收尾时，末段不是锚点而是**截断串**
# （`"**判定标准" + CUT_END`）——该组只核 bullet 里这一段之前（或之后）的正文。
#
# 为什么要有：`section_bullets` 按 bullet 核锚点，而**同一条 bullet 的相邻两句常共用
# 同一个词**（实测：『必须用双引号』与紧接着的『判定标准』里都出现『双引号』），于是
# 抽掉前一句的要点、后一句照样把它兜住——按整条 bullet 核时这一组形同虚设。
# 用后缀而不是另立 `kind`，是因为"该组只核 bullet 的前半句"与"核整条 bullet"共用同一套
# 加载期判据与报错文案，另立 kind 只会让规则数据里出现两套同形写法。
CUT_START = "~cut-start"   # 该串**之后**起算（等价 `bullet_tokens` 的 `anchor`）
CUT_END = "~cut-end"       # 该串**之前**截止（等价 `bullet_tokens` 的 `until`）


def _step_section_bullets(rules, step):
    """取节内**每个分组自身**的 bullet 文本，再核该组的其余锚点（条目内核对）。

    分组形态：`[标题, [标题, 锚点...], 说明]`——首项是 bullet 前缀、其余是须落在
    **该 bullet 正文**里的锚点。只核整节时，相邻条目的字样会兜住被抽空的条目。
    `ctx.bullet` 取不到该 bullet 时**跳过**（轴标题缺失由别的检查负责，避免重复发声）。

    `tokens` 里可再给两个**截断串**（`…, "<起始串>", "<结束串>"` 收尾）：与
    `bullet_tokens` 的 `anchor`/`until` 同口径，只为"一条 bullet 里前半句与后半句同锚点"
    的场合服务——同一 bullet 的后半句会把前半句缺项兜住时，把核对面收到前半句上
    （实测形态：『必须用双引号』与紧随其后的『判定标准』里都出现『双引号』）。
    """
    ctx = rules.ctx
    rel = step["file"]
    section, _owner = _find_section(ctx, rel, step["section"])
    if not section:
        ctx.err(_msg(step, "missing_section_message").replace("{file}", rel)
                .replace("{section}", step["section"]), rel)
        return
    for name, tokens, why in step["groups"]:
        prefix, marks = tokens[0], list(tokens[1:])
        anchor = until = None
        if len(marks) >= 1 and marks[-1].endswith(CUT_END):
            until = marks.pop()[:-len(CUT_END)]
        if len(marks) >= 1 and marks[-1].endswith(CUT_START):
            anchor = marks.pop()[:-len(CUT_START)]
        anchors = marks
        bullet = ctx.bullet(section, prefix)
        if bullet is None:
            # 首项是该组的 **bullet 前缀**，取不到它说明这条 bullet 没了（或被改名）——
            # 那是"核对面整个消失"，不能静默跳过：跳过等于该组判据在此处不生效，
            # 而规则数据里写着它该管这件事（本仓库实测：把 bullet 标题连同要点一起改掉，
            # 按 bullet 核的整组**一条都不报**）。
            ctx.err(f"{rel} 的「{section}」节里找不到以 `{prefix}` 起头的条目——"
                    f"『{name}』失去核对对象，该组判据无从生效", rel)
            continue
        scope = bullet
        if anchor:
            if anchor not in scope:
                ctx.err(f"{rel} 的『{name}』正文里找不到起始串 `{anchor}`——"
                        "核对面收不到该句上，本组判据无从生效", rel)
                continue
            scope = scope.split(anchor, 1)[1]
        if until and until in scope:
            scope = scope.split(until, 1)[0]
        miss = [t for t in anchors if t not in scope]
        if miss:
            msg = step.get("message", "{file} 的『{name}』正文缺失 {missing}——{desc}")
            ctx.err(msg.replace("{file}", rel).replace("{name}", name)
                    .replace("{missing}", str(miss)).replace("{desc}", why), rel)


def _step_text_block_groups(rules, step):
    """先按定界串切出一段，再核这组「须同时命中的锚点」（与 `_step_file_tokens` 互补）。

    用于"某段提示词/某个模块/某个以给定片段起头的区域必须同时包含这几句"这类判据——
    它们此前以 `for rel, keys, desc in (...)` 的形式硬编码在防线函数体里（同一段实现
    被复制 N 遍），故与锚点一并外置到规则数据。
    `anchor` 给出切分串（取它之后的全部文本）；缺省则判据对象是整份文件。
    """
    ctx = rules.ctx
    rel = step["file"]
    text = _read_target(ctx, rel)
    if text is None:
        ctx.err(_msg(step, "missing_file_message").replace("{file}", rel), rel)
        return
    want = step.get("anchor")
    if want is not None:
        if want not in text:
            ctx.err(step["message"].replace("{file}", rel).replace("{missing}", str(want)),
                    rel)
            return
        text = text.split(want, 1)[1]
    if step.get("forbidden"):
        hit = [t for t in step["forbidden"] if t in text]
        if hit:
            ctx.err(step["message"].replace("{file}", rel).replace("{hit}", str(hit)), rel)
            return
    miss = [t for t in step["tokens"] if t not in text]
    if miss:
        ctx.err(step["message"].replace("{file}", rel).replace("{missing}", str(miss)), rel)




def _step_dispatcher_no_verbatim(rules, step):
    """调度器条目**不得抄条目本体**：对每条调度行，取其括号内的说明，与**被引规范文件**的
    正文做最长公共子串检测——超过阈值即报红（说明是把本体的取值/判据抄进了调度器）。

    为什么需要它：`AGENTS_COMMON.adoc`（加载调度器）的职责是"登记 + 触发特征"，
    **落点承担什么、有哪些条、依据是什么一律写在被引文件里**（`terminology.adoc`
    「数据字典」的反膨胀、`doc-design.adoc`「信息归属」）。但"只核存在、不核唯一"的
    既有一组锚点只能证明"该写的还在"，证明不了"不该抄的没抄"——于是本体的**取值与判据**
    会被一句句抄进调度器、两处各自漂移（本轮实证：Java/Maven/Spring/CNB/通用层都在抄）。

    规则参数：
      * `file`：调度器文件（如 `AGENTS_COMMON.adoc`）；
      * `min_overlap`：最长公共子串的字符阈值（低于它视为巧合、不报）；默认 16；
      * `ignore`：不计入检测的整行子串（如"必加载层"这类本就只给路径的行）。

    只做**可逐字判定**的事：检索"整段逐字重合"。语义判断（这句是不是在复述本体）仍交人复核。
    """
    ctx = rules.ctx
    rel = step["file"]
    text = ctx.read(rel)
    if text is None:
        ctx.err(_msg(step, "missing_file_message").replace("{file}", rel), rel)
        return
    threshold = int(step.get("min_overlap", 16))
    ignores = step.get("ignore", [])
    # 只在指定节内核对（默认全文）：调度器守卫**只应作用于加载调度器那一节**——
    # 入口的「最高优先级铁律」是刻意写成"可先读、不必先加载其他文件"的**摘要**，
    # 与本条要拦的"把条目本体抄进调度器"是两件事，不应被误伤。
    scope_after = step.get("scope_after", "")
    scope_until = step.get("scope_until", "")
    # 起始行偏移：切走前缀后行号会变，报错时须还原成**文件里的真实行号**。
    lineno_offset = 0
    if scope_after:
        if scope_after not in text:
            ctx.err(_msg(step, "missing_block_message").replace("{file}", rel)
                    .replace("{marker}", scope_after), rel)
            return
        prefix, text = text.split(scope_after, 1)
        lineno_offset = prefix.count("\n")
    if scope_until and scope_until in text:
        text = text.split(scope_until, 1)[0]

    def _norm(s):
        # 去行内代码、去空白——只比较实义文字，避免路径/命令造成假命中
        s = re.sub(r"`[^`]*`", "", s)
        return re.sub(r"\s+", "", s)

    # 被引文件的自动机按归一化正文缓存：同一份文件被多行引用时只建一次，各行的说明段
    # 去走表——这道防线原来的耗时几乎全长在"每行为整份文件重建一次表"上（`b` 侧是整份
    # 被引文件、最大十万字符级）。改自动机后取最大值的定义不变，故判据与输出都不变。
    sam_cache = {}

    def sam_of(normalized):
        sam = sam_cache.get(normalized)
        if sam is None:
            sam = sam_cache[normalized] = _build_sam(normalized)
        return sam

    # 缓存被引规范文件正文（同一文件被多行引用时只读一次）
    spec_cache = {}

    def _spec_norm(path):
        if path not in spec_cache:
            body = ctx.read(path)
            spec_cache[path] = _norm(body) if body else ""
        return spec_cache[path]

    for lineno, line in enumerate(text.splitlines(), 1):
        stripped = line.lstrip()
        if not stripped.startswith("*"):
            continue
        if any(ig in line for ig in ignores):
            continue
        # 该行引用了哪些规范文件（`specs/... .adoc`，含 `specs-project-maintainer/`）
        refs = re.findall(r"[A-Za-z0-9_./-]*(?:specs|specs-project-maintainer)/[A-Za-z0-9_./-]+\.adoc", line)
        if not refs:
            continue
        # 只核该行的**说明段**（括号内），不含句首的加载项名——加载项名本就是主题名
        desc = "（".join(line.split("（")[1:]) if "（" in line else ""
        if not desc:
            continue
        ndesc = _norm(desc)
        if len(ndesc) < threshold:
            continue
        for ref in refs:
            # 只判"是否 ≥ 阈值"：够到即停，不必走完整份被引文件（最大十万字符级）
            overlap, frag = _lcs_against(sam_of(_spec_norm(ref)), ndesc,
                                         early_stop=threshold)
            if overlap >= threshold:
                ctx.err(step["message"].replace("{file}", rel)
                        .replace("{line}", str(lineno + lineno_offset))
                        .replace("{ref}", ref)
                        .replace("{overlap}", str(overlap))
                        .replace("{frag}", frag),
                        rel, lineno)


def _step_corpus_ownership(rules, step):
    """**覆盖面清单须与实际收集结果逐项相等**：清单替得了"按当前已知文件逐个列"，
    但替不了"新文件自动进核对面"——故这一式核的是**清单内容对不对**（多一项 = 列了不存在
    的文件，少一项 = 新文件永远不被扫）。收集规则只有一处实现，故"哪些文件算维护范围"
    不在规则数据里另列一遍；"别处有没有再列一份"是 `manifest_single_owner` 的事。

    为什么不做成 `kind="exists"` 的变体：那个 kind 只核"这几份文件在不在"，拿它当
    "清单覆盖全部文件"的核对正是本步骤要治的那种形似——文件在不在与清单全不全，是两件事。

    规则参数：`manifest`（清单名 → `[取清单的函数名, 登记该清单的规则数据]` 两段式声明，
    表本身只存在于脚本侧一处）；`corpus`＝收集规则的种类（`"adoc"`）；`exclude`＝按定义
    不参与的历史留痕文件。
    """
    ctx = rules.ctx
    # 清单声明表里**只认两段式的值**（`[函数名, 登记处]`）：同一张表上还挂着 `message` 一类
    # 文案键，按 `dict` 直接遍历会把它们当成清单名。
    declared = {k: v for k, v in (step.get("manifest") or {}).items() if isinstance(v, list)}
    for name, where in declared.items():
        # 两段式＝`[脚本侧取值函数, 登记处]`：函数名**必须真的用上**，否则改了声明不生效
        # （清单照旧解析，读者以为换了一层取值）。登记处只作报错落点与"指过去读得到"核对。
        getter, where = (where[0], where[-1]) if where else (None, None)
        entries = ctx.manifest(name, getter)
        if entries is None:
            rules.ctx.err(_msg(step, "missing_manifest_message").replace("{name}", name)
                          .replace("{where}", where), where)
            continue
        # **登记处须真读得到**：清单纯数据无处可读，"这道防线在核什么"只由登记行承载；
        # 指向一份不读它的文件时，读者顺着指过去什么也看不到（那份文件里连它的名字都没有）。
        if where and (ctx.read(where) or "").find(name) < 0:
            rules.ctx.err(_msg(step, "manifest_where_unread_message")
                          .replace("{name}", name).replace("{where}", where), where)
            continue
        corpus = ctx.corpus(step.get("corpus", "adoc"))
        if corpus is None:
            rules.ctx.err(_msg(step, "missing_corpus_message")
                          .replace("{kind}", step.get("corpus", "adoc")), where)
            continue
        excludes = set(step.get("exclude", []))
        expected = sorted(set(corpus) - excludes)
        listed = sorted(set(entries))
        if listed == expected:
            continue
        stale = [f for f in listed if f not in expected]
        missing = [f for f in expected if f not in listed]
        rules.ctx.err(_msg(step, "corpus_mismatch_message").replace("{name}", name)
                      .replace("{where}", where)
                      .replace("{stale}", str(stale)).replace("{missing}", str(missing)),
                      where)


def _step_manifest_single_owner(rules, step, guard):
    """**覆盖面清单只允许一处**：`guards_files` 里不得有步骤把同一份清单再列一遍。

    判据是"这份清单在别处也列着一份"（两处各维护一份时，新增文件只进得去一处、另一处
    静默漏扫），不是"清单内容对不对"——后者由 `corpus_ownership` 核。
    """
    ctx = rules.ctx
    names = set(ctx.manifests() or ())
    for rel in step.get("guards_files", []):
        # 核对对象是 `rel` **这一份规则数据自己的步骤**：它再列一遍同名清单，清单就有了第二个
        # 载体、两份必然各自漂移。按**合并结果**遍历会让 `guards_files` 失去意义（任何一处再列
        # 都报，点名的那份并不比别处更该核），也漏掉"表头写漏一行、步骤因此挂到上一道防线
        # 名下"那一格——按合并结果看它本来就在，那一格要按文件读才看得见。
        for other in rules.file_steps(rel):
            for name in names:
                if other.get("files_from_manifest") == name:
                    continue
                if name in (other.get("files") or []):
                    ctx.err(_msg(step, "manifest_duplicate_message")
                            .replace("{name}", name).replace("{where}", rel), rel)


def _step_pointer_no_verbatim(rules, step):
    """**自称"回指"的行不得同时复述被指文件的取值**：对给定的行（默认：含回指标记的行），
    取出该行引用的规范文件的正文，做最长公共子串检测——超过阈值即报红。

    为什么需要它：`duplicate_scan` 的阈值（40）是**下界**，只报"长度极显著"的重合；而
    "回指句 + 顺手把取值也抄一遍"这种形态的公共子串常常只有二十几字（本轮实证：
    `library/mirrors.adoc` 自称"本文件只给实测记录/取舍本体见 adoption.adoc"，却仍把
    "每级先实测可用、不跳级、不覆盖既有配置" 21 字逐字写在同段里），`duplicate_scan`
    **核不出来**。这类行的自相矛盾是**可逐字判定**的：既然同一行里既说"见别处"、
    又把别处的话写了一遍，那它至少是多写的。

    判据见 `specs/general/review.adoc`「精炼性（同一描述只写一处）」——同一件事只在一处
    完整定义、其余位置只留「这是什么 + 在哪」的一行引用。

    规则参数：
      * `files`：参与核对的文件列表（每个文件单独扫）；
      * `markers`：**回指标记**——行里含任一即视为"自称回指的行"，参与核对；缺省用
        一组通用措辞（`唯一落点`/`不复述`/`不重复`/`本处不重述`/`只给…记录` 等）；
      * `min_overlap`：最长公共子串阈值，默认 20；
      * `ignore`：含该子串的行不参与（如依据行、标准名括注这类本就该逐字一致的行）；
      * `exclude_refs`：被引文件中不参与比对的（如自指、或纯清单文件）。
    """
    ctx = rules.ctx
    threshold = int(step.get("min_overlap", 20))
    # 落点：`files`（就地列）或 `files_from_manifest`（按名取覆盖面清单，清单只有一处）。
    # 后者是**唯一落点**的形态——两处各列一份时，新增一个文件只进得去一处、另一处静默漏扫。
    files = step.get("files") or []
    from_manifest = step.get("files_from_manifest")
    if from_manifest:
        files = list(files) + list(ctx.manifest(from_manifest) or [])
    markers = step.get("markers") or [
        "唯一落点", "不复述", "不重复", "不在此重述", "本处不重述", "不在此重复",
        "只给实测记录", "只给索引", "只留索引", "不再复述", "不列其条目",
    ]
    ignores = step.get("ignore", [])
    exclude_refs = step.get("exclude_refs", [])

    def _norm(t):
        t = re.sub(r"`[^`]*`", "", t)
        return re.sub(r"\s+", "", t)

    spec_cache = {}

    def _spec_norm(path):
        if path not in spec_cache:
            body = ctx.read(path)
            spec_cache[path] = _norm(body) if body else ""
        return spec_cache[path]

    # 被指文件的自动机按文件缓存：同一份文件会被多条回指行各比一次，建表只做一遍
    sam_cache = {}

    def _spec_sam(path):
        if path not in sam_cache:
            sam_cache[path] = _build_sam(_spec_norm(path))
        return sam_cache[path]

    for rel in files:
        text = ctx.read(rel)
        if text is None:
            ctx.err(_msg(step, "missing_file_message").replace("{file}", rel), rel)
            continue
        for lineno, line in enumerate(text.split("\n"), 1):
            if not any(m in line for m in markers):
                continue
            if any(ig in line for ig in ignores):
                continue
            # **被指文件不限于 `.adoc`**：回指的落点还可能是随规范分发的脚本/入口/规则数据
            # （`.py`/`.sh`/`.bat`/`.ps1`/`.toml`），或提示词片段（`.txt`）——"真源在脚本头部
            # 注释里"这类回指正属本条的核对面。原实现只认 `.adoc`，于是**指向脚本的回指整类漏检**：
            # 本轮实测 `AGENTS_COMMON.adoc` 一行自称"真源是 `script/fetch-specs.py` 的头部注释、
            # 本节不复述"，却把那脚本头部的开关/退出码/解释器次序逐字抄了一遍（35 字重合），
            # 而遍历到的引用为空、直接跳过。扩展名按**可被回指的落点类型**取全，
            # 但**不扩到任意扩展名**（图片/二进制一类既无正文、也不承载取值）。
            refs = re.findall(r"[A-Za-z0-9_./-]*\.(?:adoc|py|sh|bat|cmd|ps1|toml|txt)", line)
            refs = [r for r in refs if r != os.path.basename(rel) and r not in exclude_refs]
            if not refs:
                continue
            nline = _norm(line)
            if len(nline) < threshold:
                continue
            for ref in refs:
                if ctx.read(ref) is None:
                    continue
                # 只判"是否 ≥ 阈值"：够到即停，不必走完整份被引文件（最大十万字符级）
                overlap, frag = _lcs_against(_spec_sam(ref), nline, early_stop=threshold)
                if overlap >= threshold:
                    ctx.err(step["message"].replace("{file}", rel)
                            .replace("{line}", str(lineno))
                            .replace("{ref}", ref)
                            .replace("{overlap}", str(overlap))
                            .replace("{frag}", frag),
                            rel, lineno)


def _norm_dup(s):
    """逐字重复检测的归一化：去行内代码、去空白。

    去行内代码是刻意的：路径/命令/标识符（`` `specs/general/script.adoc` ``）本身就该
    在两处出现，拿它们算重合只会刷出假命中；**比的是实义文字**。
    """
    return re.sub(r"\s+", "", re.sub(r"`[^`]*`", "", s))


def _strip_punct(text):
    """去掉**断句标点**（逗号/顿号/分号/冒号）：判据是"同一段文字被判据复制后随手断句"，
    标点位置不同不构成"两条不同的规则"——把标点也算进去，逐字相同的判据只要一处被
    加了逗号就核不出来。

    只去句读、不去句号：句号是"句子边界"，跨句的重复由逐句那一遍按句核。
    """
    return re.sub(r"[，、；：,;:]", "", text)


def _dup_units(rel, text):
    """把一份文档切成"实体"：**bullet 一级项**（含其换行承接的续行）各一个，其余每行一个。

    bullet 一级项须**整条**作为实体：这条规范的事实常常跨越 bullet 自己那行与它的续行
    （`** **范围性**…`），只按行切会把同一件事切碎、核不出来。
    """
    units = []
    cur = None
    for lineno, line in enumerate(text.split("\n"), 1):
        if line.startswith("* "):
            if cur:
                units.append(cur)
            cur = [lineno, [line]]
        elif cur is not None and line.strip() and not line.startswith("=="):
            cur[1].append(line)
        else:
            if cur:
                units.append(cur)
                cur = None
            units.append([lineno, [line]])
    if cur:
        units.append(cur)
    return [(ln, "\n".join(ls), _norm_dup("\n".join(ls))) for ln, ls in units]


def _build_sam(text):
    """后缀自动机：`nxt[i]` 是状态 i 的转移表、`link[i]` 是后缀链接、
    `length[i]` 是该状态代表的最长子串长度（状态 0 为初始状态）。

    单独成函数是为了让**同一个实体只建一次表**：'逐字重复扫描'要拿它跟上百个实体各比
    一次，建表正是其中最贵的一半；两份缓存都按"自动机建在更长的一侧"来存，走表那趟
    才是长串。
    """
    nxt = [{}]
    link = [-1]
    length = [0]
    last = 0
    for ch in text:
        cur = len(nxt)
        nxt.append({})
        link.append(-1)
        length.append(length[last] + 1)
        p = last
        while p != -1 and ch not in nxt[p]:
            nxt[p][ch] = cur
            p = link[p]
        if p == -1:
            link[cur] = 0
        else:
            q = nxt[p][ch]
            if length[p] + 1 == length[q]:
                link[cur] = q
            else:
                # 克隆状态：把 q 的转移表整份复制过来（`dict()` 复制是 C 级操作）
                clone = len(nxt)
                nxt.append(dict(nxt[q]))
                length.append(length[p] + 1)
                link.append(link[q])
                while p != -1 and nxt[p].get(ch) == q:
                    nxt[p][ch] = clone
                    p = link[p]
                link[q] = clone
                link[cur] = clone
        last = cur
    return nxt, link, length


def _lcs_against(built, a, early_stop=None):
    """拿 `a` 在**已建好的**自动机上走一遍，返回 (最长公共子串长度, 片段)。

    能走多远就是当前起点的匹配长度，断链时沿后缀链接回退——O(len(a))。

    `early_stop` 只用于**判定"是否 ≥ 阈值"**：最长值一旦够到它就打住，此时"够没够到"
    与走完全程同值（`_sam_lcs` 要精确最大值，不传）。
    片段在提前退出时退化为"走到的那一段"——报错文案里它只作定位提示，判据是长度本身。
    """
    nxt, link, length = built
    v = 0
    ln = 0
    best = 0
    end = 0
    for i, ch in enumerate(a):
        while v and ch not in nxt[v]:
            v = link[v]
            ln = length[v]
        to = nxt[v].get(ch)
        if to is None:
            v = 0
            ln = 0
        else:
            v = to
            ln += 1
            if ln > best:
                best = ln
                end = i + 1
                if early_stop is not None and best >= early_stop:
                    break
    return best, a[end - best:end]


@functools.lru_cache(maxsize=8192)
def _sentences(raw, min_len):
    """把实体按句号切开，返回**归一化后**不短于 `min_len` 的句子（去重、保序）。

    用于"折叠 vs 展开"那一次补核：同一事实在一处换了行、在别处铺成多行时，整条公共子串
    会被换行打断，只有按句才核得出来。归一化与实体侧同源（`_norm_dup`），否则比的是
    两种不同形态的文本。
    """
    seen = set()
    result = []
    for part in raw.split("。"):
        norm = _norm_dup(part)
        if len(norm) < min_len or norm in seen:
            continue
        seen.add(norm)
        result.append(norm)
    return result


def _sam_lcs(a, b):
    """最长公共子串（返回 (长度, 片段)）：后缀自动机建在**较长的一侧**，另一侧上去走一遍。

    为什么不用 DP：本条的核对对象是**全对**实体（近两千条实体、两万多对候选、单次调用
    十余万次），DP 的 O(len(a)·len(b)) 是逐字符的 Python 级循环，单这一道防线就十几秒
    （实测 10 s 占整条校验链的一半以上）。后缀自动机是 O(len(a)+len(b))，结果与 DP
    **完全相同**——都是"最长公共子串"的确定定义，不是近似。

    返回 (长度, 片段)——**完全匹配时片段可能不唯一**，报错文案里的片段只作定位提示，
    判据是长度本身。
    """
    if not a or not b:
        return 0, ""
    # 自动机建在长的一侧：走表只有一趟、建表才是贵的，故让建表那侧承担更长的串
    if len(a) < len(b):
        a, b = b, a
    return _lcs_against(_build_sam(b), a)


def _pairs_of(buckets):
    """把"桶 → 成员下标"聚成**去重、有序**的候选对（`i < j`，按 `(i, j)` 升序）。

    单独成函数：整条层与逐句层各聚一次，去重与排序的口径须一致——桶是字典、成员是列表，
    直接迭代会让报错次序随哈希漂移（同一份文档两次跑出两种次序）。
    """
    pairs = set()
    for group in buckets.values():
        if len(group) < 2:
            continue
        for x in range(len(group)):
            for y in range(x + 1, len(group)):
                a, b = group[x], group[y]
                if a != b:
                    pairs.add((a, b) if a < b else (b, a))
    return sorted(pairs)


def _step_duplicate_scan(rules, step):
    """**同一件事不得两处逐字重复**：对 `sources`（文件或目录）下每份文档切成语义实体，
    超阈值的重合即报红。判定面分两层：**整条实体**（比阈值还长的那一类才可能整条命中）
    与**句子**（`。` 切分，短行与长短混对全靠这一层）；两层各自按 n-gram 桶聚候选对，
    真正"算不算重复"一律由最长公共子串判，桶只负责"这一对值不值得算"。

    为什么需要它：`specs/general/review.adoc`「精炼性」把"重复面"列为必查项，但此前
    **只有语义复核、没有机械抓手**——"同一件事只在一处给真源"于是靠自觉。实证形态：
    * 两处逐字相同的段落（本仓库实测：同一段验收判据在 `verify.adoc` 与维护方 `context.adoc`
      各存一份；两个提示词的公共步骤逐字重复、却不在公共片段里）；
    * 一处**折叠**重复、一处**展开**重复（同一事实换行处不同、整条公共子串被换行打断）。
    只做**可逐字判定**的事：语义判断（这两句是不是在讲同一件事）仍交人复核——阈值以下、
    表述不同的重复核不出来，这是**下界**、不是"没有重复"的证明。

    规则参数：
      * `sources`：参与检测的文件或**目录**（目录递归取 `.adoc`）；
      * `min_overlap`：最长公共子串阈值（低于它可能是惯用语巧合、不报；默认 24）；
      * `min_sentence`：按句核对时单句的最短长度（默认同 `min_overlap`）——短于它的句子
        不参与逐句那一遍；
      * `min_text`：实体短于该长度即不参与（默认同 `min_overlap`）；逐句那一遍的阈值取
        两者**更小**的那个——`min_text` 是"整条太短不值得核"，不该顺带把"短到只有一句"
        的那类实体连整体一起挡在门外（阈值 40 时它们正是要核的那一类）；
      * `exclude`：不参与检测的路径子串（如历史留痕的大文件）；
      * `ignore`：含该子串的实体不参与（如"依据（标准名/编号）"这类本就该逐字一致的引用行）；
      * `ignore_units`：**例外清单**——含该子串的实体不参与，**每条理由须写在规则数据里**
        （如图书馆的逐字引文、带出处的用户原话），不得为了让检查变绿而加。
    """
    ctx = rules.ctx
    sources = step.get("sources") or [step.get("file")]
    threshold = int(step.get("min_overlap", 24))
    min_text = int(step.get("min_text", threshold))
    min_sentence = int(step.get("min_sentence", threshold))
    excludes = step.get("exclude", [])
    ignores = step.get("ignore", []) + step.get("ignore_units", [])

    files = []
    for src in sources:
        if not isinstance(src, str) or not src:
            continue
        if src.endswith("/"):
            files.extend(ctx.list_files(src, ".adoc"))
        else:
            files.append(src)
    files = [f for f in sorted(set(files)) if not any(x in f for x in excludes)]
    if len(files) < 2:
        ctx.err(_msg(step, "dup_missing_files_message").replace("{file}", str(sources)),
                str(sources or ""))
        return

    # 实体表：每项 (文件, 行号, 原文, 归一化)。`ignore` 命中的实体**不参与核对**——
    # 判据是"这些实体本就该逐字一致/本就是带出处的记载"，不是"给它们开个后门"。
    # **`min_text` 只管整条那一层**：整条短于它时"跨换行整条命中"无从谈起，但其中一句
    # 仍可能够到阈值——故这类实体照样收进来（报错由逐句那一遍判）。
    units = []
    for rel in files:
        body = ctx.read(rel) or ""
        for lineno, raw, normalized in _dup_units(rel, body):
            if len(normalized) < min(min_sentence, min_text):
                continue
            if any(ig in raw for ig in ignores):
                continue
            units.append((rel, lineno, raw, normalized))
    if len(units) < 2:
        ctx.log("  ^ 逐字重复扫描：可核对实体不足，本次未形成有效扫描面")
        return

    # **桶只负责"这一对值不值得算"**：n-gram 按判定阈值的长度取——只有共享一个阈值长的
    # 片段，才可能够到阈值。取短了（早期按 8 字）长实体之间几乎必然共享某个片段，桶就白
    # 聚一遍（实测候选对 ≈ 全对数）；比阈值还短的实体整条不可能命中，直接不进桶。
    gram = max(2, threshold)
    hit = 0
    reported = set()
    # 自动机按实体缓存：同一实体要跟上百个实体各比一次，建表比走表贵得多，
    # 每次重建成这一道防线的主要开销
    built_units = {}

    def _whole(i, j):
        """整条实体比一遍（自动机建在更长的一侧：走表那趟才是长串）。"""
        na = units[i][3]
        nb = units[j][3]
        if len(na) >= len(nb):
            if i not in built_units:
                built_units[i] = _build_sam(na)
            return _lcs_against(built_units[i], nb, early_stop=threshold)
        if j not in built_units:
            built_units[j] = _build_sam(nb)
        return _lcs_against(built_units[j], na, early_stop=threshold)

    def _report(i, j, size, frag):
        rel_a, ln_a = units[i][0], units[i][1]
        rel_b, ln_b = units[j][0], units[j][1]
        ctx.err(_msg(step, "dup_message").replace("{a}", rel_a).replace("{b}", rel_b)
                .replace("{line_a}", str(ln_a)).replace("{line_b}", str(ln_b))
                .replace("{overlap}", str(size)).replace("{frag}", frag), rel_a, ln_a)

    whole_buckets = {}
    for idx, (_rel, _ln, _raw, normalized) in enumerate(units):
        if len(normalized) < gram:
            continue
        for g in {normalized[pos:pos + gram] for pos in range(len(normalized) - gram + 1)}:
            whole_buckets.setdefault(g, []).append(idx)
    whole_hits = []
    for i, j in _pairs_of(whole_buckets):
        # **同一实体不算重复**（一个实体内部的多个 n-gram 会聚成自配对）。
        if units[i][0] == units[j][0] and units[i][1] == units[j][1]:
            continue
        size, frag = _whole(i, j)
        if size >= threshold:
            whole_hits.append((i, j, size, frag))
            reported.add((i, j))
    for i, j, size, frag in whole_hits:
        hit += 1
        _report(i, j, size, frag)

    # 粗筛只聚"长到能整条命中"的那一层，**短行与长短混对**要靠下面这一遍补：
    # 判据与整条层**同一条**（最长公共子串 ≥ 阈值即报），只是核对面从"整条实体"换成
    # "句子"——整条命中的前提是两侧的公共子串跨得过换行，短行与被标点切开的句子都凑不出
    # 来。故不能要求"一句整句出现在另一句里"：那只是"两侧都够长、且没被标点切开"的特例
    # （实证：一条 34 字的判据在一处写全、另一处在字中间被逗号劈开，整条层最长只有 20、
    # 逐句层又要求整句命中，于是逐字重复被静默放行）。
    #
    # 桶的 n-gram 取阈值的一半：本层要接住的正是"阈值以下、但侧边被切开"的形态，
    # 取阈值长度时两侧凑不出共同的 n-gram（切点落在任何 n-gram 内部）；取一半，两侧至少
    # 各剩半个阈值长才可能被同一批候选对看见。
    sent_girs = max(2, threshold // 2)
    sent_buckets = {}
    sent_order = {}
    for idx, (_rel, _ln, raw, _normalized) in enumerate(units):
        for sa in _sentences(raw, min(min_sentence, min_text)):
            sent_order[(idx, sa)] = len(sent_order)
            for pos in range(len(sa) - sent_girs + 1):
                sent_buckets.setdefault(sa[pos:pos + sent_girs], set()).add((idx, sa))
    sent_pairs = set()
    for group in sent_buckets.values():
        if len(group) < 2:
            continue
        # 候选对按**首次出现次序**回收：桶是字典、集合是无序的，直接迭代会让报错次序
        # 随哈希漂移（同一份文档两次跑出两种次序）。
        members = sorted(group, key=lambda m: sent_order[m])
        for x in range(len(members)):
            for y in range(x + 1, len(members)):
                sent_pairs.add((members[x], members[y]))
    sent_hits = []
    built_sent = {}
    for (i, sa), (j, sb) in sorted(sent_pairs,
                                   key=lambda p: (sent_order[p[0]], sent_order[p[1]])):
        key = (i, j) if i < j else (j, i)
        if i == j:
            # 同一实体内部的两句也要比（折叠与展开常落在同一条 bullet 的相邻句里），
            # 但同**一句**不比。
            if sa == sb:
                continue
        elif key in reported:
            continue
        # 判据载体是**本句去断句标点后的样子**：同一段被判据复制后随手断句时，两侧的
        # 句子一对就错位（切口位置不同），而把断句标点去掉之后，一对句子仍要**同为那一句**——
        # 一刀切成两半的形态本层本就不该报（它由整条层按"跨过切口的那一整段"核），
        # 本层只管"同一句被标点切过"这一形态：切口在哪侧、切了几次，去标点后都对得上。
        ta = _strip_punct(sa)
        tb = _strip_punct(sb)
        if len(ta) >= len(tb):
            if (i, sa) not in built_sent:
                built_sent[(i, sa)] = _build_sam(ta)
            size, frag = _lcs_against(built_sent[(i, sa)], tb, early_stop=threshold)
        else:
            if (j, sb) not in built_sent:
                built_sent[(j, sb)] = _build_sam(tb)
            size, frag = _lcs_against(built_sent[(j, sb)], ta, early_stop=threshold)
        if size >= threshold and key not in reported:
            reported.add(key)
            sent_hits.append((key[0], key[1], size, frag))
    for i, j, size, frag in sent_hits:
        hit += 1
        _report(i, j, size, frag)

    if not hit:
        ctx.log(f"  ^ 逐字重复扫描：{len(units)} 个实体、"
                f"{len(whole_hits) + len(sent_hits)} 处重合")


def _step_table_row_pipe(rules, step):
    """**表格行不得以 `|` 收尾**：维护范围内的每份文档里，`|===` 之间的表格行（以 `|` 起头）
    若以 `|` 结尾即报红——AsciiDoc 把它读成**多出一个空单元格**的残缺行。

    为什么需要它：`check_asciidoctor_syntax` 是**确定项**校验，但它只在"本机能装出
    `asciidoctor`"时跑得出问题（本仓库实证：本机长期没有处理器，该段报错而不是报出问题，
    于是**行尾多出的一个 `|`** 安静地留在了 `guards.adoc` 的清单表里）。这类错字有两个
    恶果：① 编译告警（`dropping cells from incomplete row detected end of table`）；
    ② **整表错乱**——多一个空单元格会让后续单元格整体错位，报出的行号还落到**别的行**上。
    而它**不会**被任何按文本核锚点的检查发现（文本一字不少、锚点全在）。

    判据（可逐字判定，与处理器版本无关）：表格行**以 `|` 收尾**即报红；行内相邻单元格之间
    照旧以管道分隔。**行尾那个 `|` 之后的行内注释（`// ...`）与硬换行标记（`+`）先剥掉
    再看正文**——实测 `asciidoctor 2.0.26` 对"裸行尾管道""管道后跟注释""管道后跟硬换行"
    三种写法报的是同一句 `dropping cells from incomplete row detected end of table`，
    只核裸形态会把后两种**漏放**。只核这一种形态——"表格该有几列""某行的单元格是否
    漏写"属语义性判断，仍由 `check_asciidoctor_syntax` 编译验证承担。

    规则参数：
      * `files`（可选）：参与检测的**文件清单**；不给时取维护范围内的全部 `.adoc`
        （`ctx.adoc_files()`，与语法编译段**同一处收集实现**）——**不另列维护根清单**，
        否则"哪些文档算维护范围"就有两处真源、改一处必漏另一处。
    """
    ctx = rules.ctx
    files = step.get("files") or []
    if not files:
        # 维护范围**不外列清单**：`adoc_files()` 与语法编译段同源（同一处实现），
        # 规则数据再自列一份"哪些根算维护范围"就是第二真源——改一处必漏另一处
        # （本条立项的失效形态正是"两处各自漂移"）。未提供时按同源口径取全量。
        files = ctx.adoc_files() if hasattr(ctx, "adoc_files") else []
    files = sorted(set(files))
    if not files:
        ctx.err(_msg(step, "missing_files_message").replace("{file}", "维护范围内的 .adoc"),
                "")
        return
    for rel in files:
        text = ctx.read(rel)
        if text is None:
            ctx.err(_msg(step, "missing_file_message").replace("{file}", rel), rel)
            continue
        in_table = False
        for lineno, line in enumerate(text.splitlines(), 1):
            if line.strip().startswith("|==="):
                in_table = not in_table
                continue
            if not in_table or not line.startswith("|"):
                continue
            # 行尾那个 `|` 之后还可能有**行内注释**（`// ...`）或**硬换行**（`+`）——
            # AsciiDoc 同样把它们读成"多一个空单元格"（实测 `asciidoctor 2.0.26` 对
            # `| A | B | // x` 与 `| A | B | +` 都报同一句
            # `dropping cells from incomplete row detected end of table`）。故先把
            # 行内注释与硬换行标记剥掉，再看剩下的正文是否以 `|` 收尾——否则这两种
            # 真实残缺行会**漏放**（只核"裸行尾管道"一种形态时它们全绿）。
            body = line.rstrip()
            body = re.sub(r"\s*//.*$", "", body) if " // " in body or body.endswith("//") else body
            body = body.rstrip()
            while body.endswith(" +"):
                body = body[:-2].rstrip()
            if body.endswith("|"):
                ctx.err(step["message"].replace("{file}", rel)
                        .replace("{line}", str(lineno)),
                        rel, lineno)


# 平面列表结构（`list_structure`）的三个形态判据：AsciiDoc 的**节标题**（`== ...` 含更长层级）、
# **列表项**（`* ` / `. ` / `- `，与 `_bullet_text` 取条目时的口径同源）、**定界块边界**
# （`----`/`....`/`====`/`****` 一类，**只认至少 4 个同字符**——`===` 是三级节标题，不是块边界）。
_BLOCK_DELIM = re.compile(r"^(?:-{4,}|\.{4,}|={4,}|\*{4,}|_{4,}|\+{4,}|`{3,})$")
_HEADING = re.compile(r"^=+[ \t]")
_LIST_ITEM = re.compile(r"^\*{1,2}\s|^[.\-]\s")
# 块属性行（`[listing]`、`[cols="1,2"]`、`[NOTE]`）：紧跟其后的定界块仍属当前列表项
_BLOCK_ATTR = re.compile(r"^\[[^\]]+\]$")


def _step_prose_mentions(rules, step):
    """**同一取值在正文里被复述**：`sources` 下每份文档里，`values` 中任一取值**在正文中
    出现**即报红；只有**同一段落里同样出现 `cite_tokens` 之一**（那是对真源的一句回指）时
    才放行。

    为什么需要它（本仓库实证的失效形态）：`script/specs-config.toml` 立为"唯一真源"后，
    **代码侧**接上了（常量从配置算），**文档与规则数据侧**却照旧各抄一份——`specs-config.toml`
    自己的头部注释写着"配置文件自己叫什么"、"安装脚本名单"、"超时与并发"的取值，
    `pathconfig.py` 的 docstring 把落点写了一遍，维护方台账 `guards.adoc` 的那一行又把落点
    与其余取值复述了一遍。它们**都是正文**，而当时唯一的抓手只核"落点这一串在**代码文件**里
    出没出现"——于是改配置时这几处必然静默漂移，且检查全绿。

    判据是"**引用形态**"而不是"这些字不许出现"：谈这件事的地方天然要提它，规则要求的是
    **提真源的名字**、不复述取值。故 `cite_tokens` 是这条判据的开关——只提及、不引真源的
    那一处才是第二份来源。

    给 `section` 时只核该节（`_step_target` 同口径：整份文件里别处的同形字样会兜住缺项）。
    """
    text, scope_desc = _step_target(rules, step)
    if text is None:
        return
    del scope_desc
    values = step["values"]
    cites = step["cite_tokens"]
    hits = [v for v in values if v and v in text]
    if not hits:
        return
    paragraphs = _prose_paragraphs(text)
    for hit in hits:
        for para in paragraphs:
            if hit not in para:
                continue
            if any(c in para for c in cites):
                continue
            rules.ctx.err(
                step["message"].replace("{file}", step["file"])
                .replace("{hit}", hit).replace("{cite}", " / ".join(cites)),
                step["file"])
            break


def _step_prompt_assembly_weight(rules, step):
    """核单份提示词装配后的公共片段总体量不超过上限（提速不降判据）。"""
    ctx = rules.ctx
    limit = rules._tokens.get(step["limit_token"])
    if not isinstance(limit, int):
        ctx.err(f"取不到体量上限 `{step['limit_token']}`——判据的取值只在规则数据里定义，"
                "取不到时本道防线空转", "script/specs-rules/prompts-weight/tokens.toml")
        return
    common = ctx.read("prompts/_common.txt")
    if common is None:
        ctx.err("缺少 prompts/_common.txt——提示词公共片段无处装配", "prompts/_common.txt")
        return
    for rel in ctx.prompt_files():
        text = ctx.read(rel)
        if text is None:
            continue
        body = text.split("----", 1)[1].rsplit("----", 1)[0] if "----" in text else text
        # 与 AsciiDoc 装配一致：同一片段被 include 多次就计入多次，不按 tag 去重；
        # 否则重复 include 同一份大片段会绕过体量上限。
        chars = 0
        for tag in re.findall(r"include::_common\.txt\[tag=([a-z][a-z0-9-]*)\]", body):
            begin, end = f"// tag::{tag}[]", f"// end::{tag}[]"
            if begin not in common or end not in common:
                ctx.err(f"{rel} 引用了 `_common.txt` 的 `{tag}` 片段，但片段不存在——"
                        "装配后这条会整段缺失", rel)
                continue
            chars += len(common.split(begin, 1)[1].split(end, 1)[0])
        if chars > limit:
            ctx.err(step["message"].replace("{file}", rel)
                    + f"（实测 {chars} / 上限 {limit}）", rel)


def _step_registry_owner(rules, step, guard):
    """**声明**一处登记面（不核任何东西）：表在哪里、表头长什么样。

    为什么它也是一种步骤而不是脚本里的常量：这类声明的寿命与规则数据一样长——本轮定下
    "清单表的行正文按防线名分份、序号现算"，下一轮可能改成别的排布；改排布不该改 `.py`
    （`specs/general/script.adoc`「规则与脚本的隔离」判定标准①）。真正的**核对**仍由脚本做，
    因为"按 `CHECKS` 现算序号"这件事要读脚本自己。
    """
    del rules, step, guard


def _prose_paragraphs(text):
    """把文本切成段落（空行、标题行、代码块定界处断开）——判据的粒度是"同一段落里有没有回指"。

    不按整份文件判：一处给了回指、另一处复述时，按整份核会把复述那一处兜住（本仓库实测：
    文档里既有"取值见配置"的回指、又有一行把落点写全，按整份判即全绿）。
    """
    out, buf, in_block = [], [], False
    for line in text.split("\n"):
        stripped = line.strip()
        if stripped == "----":
            in_block = not in_block
            out.append("\n".join(buf))
            buf = []
            continue
        if in_block:
            continue
        if not stripped or re.match(r"^=+\s", stripped):
            out.append("\n".join(buf))
            buf = []
            continue
        buf.append(line)
    out.append("\n".join(buf))
    return [p for p in out if p.strip()]


def _step_list_structure(rules, step):
    """核**列表结构没被写坏**：平面列表范围内缩进了即报红。

    判据、范围与白名单的落点是 `script/specs-rules/list.toml`，本函数只实现它。
    规则参数：`files`（可选），不给时取维护范围内的全部 `.adoc`。
    """
    ctx = rules.ctx
    files = sorted(set(step.get("files") or (ctx.adoc_files() if hasattr(ctx, "adoc_files") else [])))
    if not files:
        ctx.err(_msg(step, "missing_files_message").replace("{file}", "维护范围内的 .adoc"), "")
        return
    for rel in files:
        text = ctx.read(rel)
        if text is None:
            ctx.err(_msg(step, "missing_file_message").replace("{file}", rel), rel)
            continue
        in_block = False       # 定界块内部：块内的缩进本来就用
        in_list = False        # 上一行之后，平面列表是否还在继续
        after_block = False    # 白名单：紧贴定界块收尾的**那一段**（遇空行即复原，防它悄悄扩散）
        for lineno, line in enumerate(text.splitlines(), 1):
            if not line.strip():
                # 空行不算列表断开（列表中间可隔着空段）；白名单只管**紧贴块收尾的那一段**，
                # 隔了空行即失效（否则"插完块再续写缩进"能绕开整道防线）。
                after_block = False
                continue
            if _BLOCK_DELIM.match(line.strip()):
                if in_block:
                    in_block = False
                    after_block = in_list
                elif not (line[0] in " \t"):
                    in_block = True
                    after_block = False
                continue
            if in_block:
                continue
            if _HEADING.match(line):
                # 节标题**不结束**列表范围：列表到"顶格非列表正文"为止，小节标题不是正文
                # （判据原文如此）。此处只把白名单复原——块刚收尾就换节时，那一段白名单失效。
                after_block = False
                continue
            if not (line[0] in " \t"):
                # 顶格行三种：**列表项**与**块属性行**（`[listing]` 一类，仍属条目内的块）
                # 让列表继续；**顶格非列表正文**则是列表范围的终点。
                if _LIST_ITEM.match(line):
                    in_list = True
                elif not _BLOCK_ATTR.match(line):
                    in_list = False
                after_block = False
                continue
            if in_list and not after_block:
                ctx.err(step["message"].replace("{file}", rel)
                        .replace("{line}", str(lineno)), rel, lineno)


KINDS = {
    "exists": _step_exists,
    "section_groups": _step_section_groups,
    "subsection_groups": _step_subsection_groups,
    "file_groups": _step_file_groups,
    "file_tokens": _step_file_tokens,
    "line_tokens": _step_line_tokens,
    "forbid_section": _step_forbid_section,
    "file_forbidden": _step_file_forbidden,
    "split_block": _step_split_block,
    "regex_section": _step_regex_section,
    "bullet_tokens": _step_bullet_tokens,
    "anchor_count": _step_anchor_count,
    "prompt_files_groups": _step_prompt_files_groups,
    "section_bullets": _step_section_bullets,
    "text_block_groups": _step_text_block_groups,
    "dispatcher_no_verbatim": _step_dispatcher_no_verbatim,
    "duplicate_scan": _step_duplicate_scan,
    "pointer_no_verbatim": _step_pointer_no_verbatim,
    "corpus_ownership": _step_corpus_ownership,
    "manifest_single_owner": _step_manifest_single_owner,
    "table_row_pipe": _step_table_row_pipe,
    "list_structure": _step_list_structure,
    "shape_ban": _step_shape_ban,
    "prose_mentions_generated": _step_prose_mentions,
    # 不是"核对"：声明一处**登记面**（表长什么样、行正文落在哪个目录）。判据由脚本按它
    # 现算后核（本仓库：`check_guard_order_guard` 装配清单表、`check_guard_manifest` 核条目），
    # 引擎只把声明交出去——判据不进引擎，措辞留在规则数据里。
    "registry_owner": _step_registry_owner,
    "prompt_assembly_weight": _step_prompt_assembly_weight,
}


class Rules:
    """一份规则数据 + 通用的核对原语。

    参数
    ----
    data : dict
        `{"guards": {<防线名>: [<步骤>...]}}`，步骤的 `kind` 取值见 `KINDS`。
    ctx : object
        上下文对象，须提供 `err(msg, path="", line=0)`、`read(rel)`、`section(text, title)`、
        `subsection(text, keyword)`、`tokens(name)`（`anchor_count` 按清单名取条数时用）
        （由调用方提供；本模块不直接依赖它，便于单测注入夹具）。
    """

    def __init__(self, data, ctx):
        if not isinstance(data, dict) or not isinstance(data.get("guards"), dict):
            raise RulesError("规则配置结构不符：须为 {'guards': {<防线名>: [<步骤>...]}}")
        # 同一套加载期判据，走 `load_rules`（按文件加载）与直接构造（单测注入）两条路
        # 都要过——只挂在前者时，直接构造的规则数据仍能把 `{section}` 写进报错正文。
        for name, steps in data["guards"].items():
            _check_placeholders("<内存>", name, steps)
        self._guards = data["guards"]
        self._tokens = data.get("tokens", {})
        self.ctx = ctx

    # ---- 查询 ----

    def has(self, guard: str) -> bool:
        return guard in self._guards

    def guard_names(self):
        return sorted(self._guards)

    def all_steps(self):
        """全部防线的步骤（按防线名分组）——给"跨文件核同一批数据"的判据用。"""
        return self._guards

    def file_steps(self, rel: str) -> list:
        """某个规则文件里的**全部步骤**（不按防线分组）。

        给"这份规则数据自己有没有再列一遍"这类按文件核的判据用：合并结果不记来源时，
        表头漏写一行会让那份文件的步骤挂到上一道防线名下，按来源（合并期写入的 `_file`）
        读才认得回来。
        """
        return [step for steps in self._guards.values() if isinstance(steps, list)
                for step in steps
                if isinstance(step, dict) and step.get("_file") == rel]

    def steps(self, guard: str) -> list:
        if guard not in self._guards:
            raise RulesError(f"规则配置里没有防线 `{guard}`——防线名与配置须一一对应，"
                             "缺配置时该防线会静默变成空转")
        return self._guards[guard]

    # ---- 执行 ----

    def run(self, guard: str) -> None:
        """跑某道防线的全部规则步骤（步骤相互独立：任一失败即报错、其余照跑）。

        `guard` 一路传下去（`_run_step` → 步骤函数），**不写进步骤**：步骤之间可以互相取用
        对方的信息（如 `anchor_count` 取同防线同 bullet 的 `bullet_tokens` 步的锚点条数），
        故步骤须知道自己属于哪道防线——这件事在**合并期**就写死在 `_guard` 里，运行期读、
        不写。原先的写法是运行期就地写 `_guard`，而规则数据现在全进程共用一份，就地写会把
        "这一次"的防线名串给下一次、下一道防线。
        """
        for step in self.steps(guard):
            self._run_step(step, guard)

    def _run_step(self, step, guard: str):
        kind = step.get("kind")
        handler = KINDS.get(kind)
        if handler is None:
            raise RulesError(f"未知规则步骤类型 `{kind}`——配置文件里有引擎不认识的 kind，"
                             "若是拼写错误则该规则会静默不生效")
        handler(self, step, guard) if _wants_guard(handler) else handler(self, step)


def _wants_guard(handler) -> bool:
    """这一步要不要防线名：**只给真的会用到它的步骤**（本仓库只有 `anchor_count`）。

    按签名判（有没有第三个形参），不在表里另记一份"哪些步骤要防线名"——那份记的东西
    比签名本身更容易漂：加一步、改一步时没人会记得同步那张表。
    """
    return len(inspect.signature(handler).parameters) >= 3


def load_rules(path: str):
    """读并解析**一个**规则文件；文件缺失或 TOML 非法时抛 `RulesError`（不静默退回）。

    单文件读法保留给"只想知道某一份里写了什么"的场合；防线侧一律走 `load_rule_files`
    （自动扫描规则目录、把全部规则文件合并成一个数据集）。
    """
    if not os.path.isfile(path):
        raise RulesError(f"缺少规则文件 {path}——规则数据与脚本隔离后，"
                         "规则文件是规则措辞的唯一来源，缺失即整批防线空转")
    return _load_toml(path)


def _load_toml(path: str):
    """按 TOML 解析一份规则文件；语法/结构非法一律抛 `RulesError`（不静默退回）。

    解析器用标准库 `tomllib`（Python 3.11+）——**不引入第三方依赖**：引擎是校验链的
    确定项，装依赖才跑得起来等于"缺工具就静默跳过"（见 `specs/general/ci-cd.adoc`）。
    TOML 自身的语法就是一层确定项：重复表头（同名防线/同名名单）直接被解析器拒绝，
    不必等加载期才发现"两处各写一半"。

    解析结果按**文件字节的摘要**缓存（键不是路径）：同一份规则从不同目录读出来（单测把
    规则原样落到各自的临时仓库根）只解析一次，改动任何一个字节即换键。交出去的是**浅拷贝**
    （两张表各是新字典、表内取值共用），只有"只想读一份"的调用方走这里——防线侧走的是
    `load_rule_files` 交出的那份**共用只读**数据（见 `_freeze`）。
    """
    seen = {}
    return _parsed(_digest(read_bytes(path, seen)), path, seen)


def _parsed(key, path: str, seen: dict = None):
    """按字节摘要取解析结果；没解析过就现读现解析（键与内容绑定，读一次即够）。"""
    if key not in _TOML_CACHE:
        raw = read_bytes(path, seen)
        try:
            _TOML_CACHE[key] = tomllib.loads(raw.decode("utf-8"))
        except (tomllib.TOMLDecodeError, UnicodeDecodeError) as exc:
            raise RulesError(f"规则文件 {path} 不是合法 TOML：{exc}")
    # 交出**浅拷贝**：`guards` / `tokens` 两张表各是新字典，表内的取值（锚点清单、报错文案）
    # 共用同一份。合并期只往这两张表里加键，不会改已有取值。
    return {k: dict(v) if isinstance(v, dict) else v for k, v in _TOML_CACHE[key].items()}


def read_bytes(path: str, seen: dict = None) -> bytes:
    """读一份规则文件的原始字节；**同一次加载里**同一份文件只读一次（去重靠 `seen`）。

    要省的是"合并期取一次摘要、解析期再取同一份字节"这一层重复读。**不跨调用缓存**：
    路径与内容不一一对应，而 `(mtime_ns, size)` 这类样本只是内容的**替身**、不是内容本身
    ——同尺寸的改写落在同一个 mtime tick 里时样本一模一样（本仓库实测：`min = 16` 改成
    `min = 17` 在同一毫秒内完成，100 次里 5 次读到上一次那份；用 `os.utime` 把时间戳还原
    回去时 100% 读到旧的，而夹具与构建脚本都干过这件事）。跨调用信任样本，等于把上一轮
    的字节当成这一轮的规则——`load_rule_files` 于是交出上一份合并结果，按清单条数核的
    反例静默假绿。故去重的范围就是**一次加载**：`seen` 由调用方建、随调用结束丢弃。
    """
    if seen is not None:
        hit = seen.get(path)
        if hit is not None:
            return hit
    try:
        with open(path, "rb") as fh:
            raw = fh.read()
    except OSError as exc:
        raise RulesError(f"规则文件 {path} 读不出来：{exc}")
    if seen is not None:
        seen[path] = raw
    return raw


def _digest(raw: bytes) -> bytes:
    return hashlib.sha256(raw).digest()


def _check_placeholders(name: str, guard: str, steps) -> None:
    """校验防线各步骤里的报错文案**只用得到 `PLACEHOLDERS` 里的占位符**。

    文案里写了别的名字（本仓库实测：把 `{file}` 写成 `{rel_exec}`）`_fill` 填不进去，
    报错正文会原样带着 `{rel_exec}` 交给读者——那是"缺失说明给不出缺失对象"，
    属规则数据本身的错，故在加载期就报错、不等跑起来才发现。
    """
    for step in steps if isinstance(steps, list) else []:
        if not isinstance(step, dict):
            continue
        for key, value in step.items():
            if not key.endswith("message") or not isinstance(value, str):
                continue
            for ph in re.findall(r"\{([a-z_]+)\}", value):
                if ph not in PLACEHOLDERS:
                    raise RulesError(
                        f"规则文件 {name} 的防线 `{guard}` 在 `{key}` 里用了引擎不认识的"
                        f"占位符 `{{{ph}}}`——可用的是 {list(PLACEHOLDERS)}；"
                        "写错的占位符会原样留在报错正文里，读者看不到缺失的是哪个文件")


# `tokens` 里"不给规则引擎用、只给脚本读"的纯数据表名（提到顶层供脚本直取）。
#
# 为什么要这张名单：规则文件里的措辞必须"改措辞不动代码"，但**不是所有措辞都是锚点组**
# ——例如『NPC 禁合并·动作侧』的措辞表（提交说明里哪些话术算"合并动作的痕迹"、哪些算
# "记录禁令的放行标记"）是纯数据表，规则引擎不认它的结构。故允许它包在 `tokens` 里
# 过纯度判据，再由本名单显式提到顶层。
DATA_TABLE_KEYS = ("merge_state_guard", "change_number_scope_guard",
                  "guard_test_floor")
# 其中**按防线名分片**的表：多处并行改动各改自己那一道的行，不再挤在同一行上
# （全局单值表是"两个并行 PR 必然撞同一行"的结构性成因，见 `guards.adoc`「记账沿革」）。
SHARDED_DATA_TABLE_KEYS = ("guard_test_floor",)


# 解析与合并结果都按**内容摘要**缓存（不按路径）：`tomllib` 是纯 Python，一批规则整体
# 解析 + 合并合计几十毫秒，而调用方每次都要"取同一批文件"——现场跑一次只要一次，
# **单测**却要跑上百次（每道防线的用例各自把规则原样落到临时目录、各自重建引擎实例；
# 路径每次都不同、内容一字不差）。键取字节摘要：任何一处改动都会换键，不存在"读到旧
# 规则"；路径不入键，才使"同一份规则从不同目录读"共用一次解析。
# 缓存里存**可变**结构，交出去的是浅拷贝（见 `_load_toml` / `load_rule_files`）——
# 引擎会就地把 `_guard` 写进步骤表，深拷一份冻结结构比省下的解析还贵。
_TOML_CACHE = {}
# 合并结果按**内容**缓存（见 `load_rule_files`）：键是"各文件基名 + 摘要"，不含路径。
_MERGED_CACHE = {}
# 最近一次 `load_rule_files` 的 `(spec, 键, 结果)`：一次校验里同一规则目录被反复请求
# （`check_specs.py` 导入期 69 次、运行期 180 次），跳过重复扫目录与重算 219 份摘要。
# 只记最后一份，夹具换目录时旧条目即被顶掉，不额外占内存。
_MERGED_LAST = None
# 读盘结果**不设进程级缓存**（见 `read_bytes`）：取样判不出同尺寸的改写，跨调用信任它
# 就会读到上一份规则。要省的那层重复读在一次加载之内用 `seen` 去重，用完即弃——于是
# "几百个夹具根各留一份字节、内存只增不减"这条路也不会出现（本仓库实测：全量单测
# 峰值曾到 654MB，其中读盘缓存占 365MB）。
# 合并结果的上限（同上）：一份合并结果约 1.6MB，键是"名字 + 内容"，正常的规则数据只有
# 个位数个不同版本，留 64 个足够；超出即丢最早的那份（丢了只是重算，不会读错）。
_MERGED_CACHE_LIMIT = 64


def _evict(cache: dict, limit: int) -> None:
    """缓存超出上限时丢最早写入的那几项（**只丢缓存，不影响正确性**）。"""
    while len(cache) > limit:
        del cache[next(iter(cache))]


def _merge_file(name: str, data, merged: dict) -> None:
    """把一份规则文件并进汇总数据集；**同键冲突即报错**（不静默覆盖）。

    `tokens` 段另允许承载**不给规则引擎用、只给脚本读的纯数据表**（如
    『NPC 禁合并·动作侧』的措辞表 `merge_state_guard`）：它们同样是"改措辞不动代码"
    的落点，包一层 `tokens` 只是为过"规则文件只承载 guards/tokens 两键"的纯度判据。

    **分片表**（`guard_test_floor`）：一张表里按**防线名**分键，而不是整张表只有一个
    数值——多处并行改动各改自己那一道防线的行，天生不同 hunk、不会撞在同一行上。
    整张表的键与数值仍由加载期逐份去重（同一道防线只能有一处落点）。
    """
    if not isinstance(data, dict):
        raise RulesError(f"规则文件 {name} 不是对象（顶层须为 `guards` / `tokens` 两张表）")
    # 本文件里出现**两次以上**的防线名（同一文件内追加表头）：它们的步骤按追加合并，
    # 而不是报"重复定义"——重复定义只在**跨文件**时才是那个形态。
    occurrences = list(data.get("guards", {}).keys())
    repeated = {k for k in occurrences if occurrences.count(k) > 1}
    same_file_guards = {}
    # 每个步骤带上**它来自哪份规则文件**：跨文件的判据（如"这份清单有没有在别处又列一遍"）
    # 要按来源核，而合并结果本身不记来源。
    for key, value in data.get("guards", {}).items():
        if isinstance(value, list):
            for step in value:
                if isinstance(step, dict):
                    # 步骤的两处"归属"都在**合并期**写死：来自哪份文件（`_file`，按来源核的
                    # 判据读它）与属于哪道防线（`_guard`，`anchor_count` 据此取配对步骤）。
                    # 原先 `_guard` 是运行期就地写的——那是"必须深拷一份规则数据"的唯一原因，
                    # 而共用一份的前提恰恰是：跑的时候什么都不写。
                    step.setdefault("_file", f"script/{RULES_DIR_NAME}/{name}")
                    step.setdefault("_guard", key)
        if key in repeated:
            # **同一份文件里续写下一张 `[[guards.<防线名>]]` 表头**：并按次序拼成一个列表，
            # 不是重复定义（跨文件才是，见下面那一句）。理由：一张表写满几组之后要另起一段
            # 注释（如"这条防线的另一半：入口跑得起来吗"）就得再开一张表头——不许时只剩
            # 两条路：把不相干的判据塞进同一个 `groups`，或者干脆删掉一组。
            # `_check_placeholders` 对**每一张**表各核一遍：续写的那一张同样承载报错文案。
            _check_placeholders(name, key, value)
            same_file_guards.setdefault(key, []).extend(value)
            continue
        # **空列表不算一处落点**：判据写在脚本里的那些防线，靠 `guard-scripts.toml` 里
        # 一个空数组占位（只为让"一道防线一份行正文"对两种形态都成立，见该文件表头）。
        # 判据本体所在的规则文件随后才把真步骤并进来——按"非空即重复"判的话，这一条
        # 占位与被占位的那道防线永远没法共存。
        if key in merged["guards"] and value and merged["guards"][key]:
            raise RulesError(f"规则文件 {name} 与其它规则文件重复定义了防线 `{key}`——"
                             "同一防线的规则只能有一处落点（第二处会让你改了其中一份、"
                             "另一份照旧生效；这正是'规则与脚本隔离'要防的形态）")
        _check_placeholders(name, key, value)
        if value or key not in merged["guards"]:
            merged["guards"][key] = value
    for key, value in same_file_guards.items():
        if key in merged["guards"] and value and merged["guards"][key]:
            raise RulesError(f"规则文件 {name} 与其它规则文件重复定义了防线 `{key}`——"
                             "同一防线的规则只能有一处落点（第二处会让你改了其中一份、"
                             "另一份照旧生效；这正是'规则与脚本隔离'要防的形态）")
        merged["guards"][key] = value
    for key, value in data.get("tokens", {}).items():
        # **分片表不走 tokens 这一层的整表去重**：它按分片键并入（见下），整表同名是常态
        if key not in SHARDED_DATA_TABLE_KEYS and key in merged["tokens"]:
            raise RulesError(f"规则文件 {name} 与其它规则文件重复定义了名单/锚点 `{key}`——"
                             "同一份名单只能有一处落点（两处会各写一半、彼此漂移）")
        merged["tokens"][key] = value
    # tokens 里的纯数据表（非锚点组）**提到顶层**：脚本按表名直取，不必知道它包在 tokens 里。
    # 注意：**检测重复用的是 `is not None`**——合并容器在开头就把这些键预置成了 None，
    # 用 `in` 判会一律命中"重复定义"（实测踩过）。
    for key, value in data.get("tokens", {}).items():
        if key in DATA_TABLE_KEYS:
            if key not in SHARDED_DATA_TABLE_KEYS:
                if merged[key] is not None:
                    raise RulesError(f"规则文件 {name} 与其它规则文件重复定义了数据表 "
                                     f"`{key}`——同一份数据表只能有一处落点")
                merged[key] = value
                continue
            # 分片表：按**分片键**（防线名）逐键并入，同一分片键出现在两份文件里即报错
            if not isinstance(value, dict):
                raise RulesError(f"规则文件 {name} 的分片表 `{key}` 不是对象——"
                                 f"它按防线名分片（`[tokens.{key}]` 下逐行 `<防线名> = <数值>`）")
            table = merged[key] if merged[key] is not None else {}
            # **两档层级**：`[tokens.<表>]` 下直接写 `<防线名> = n`（单张表时最省事），
            # `[tokens.<表>.<主题>]` 下一格一格写——一格是一份独立的编辑落点，并行改动
            # 各改自己那一格。一档是一张表的写法、另一档是一组小表的写法，**读到的结果
            # 是同一张**（脚本侧只认 `{防线名: 数值}`），否则"分片"就变成两种口径。
            for shard, num in _flatten_sharded(name, key, value).items():
                if shard in table:
                    raise RulesError(f"规则文件 {name} 与其它规则文件重复定义了分片表 "
                                     f"`{key}` 的分片 `{shard}`——同一道防线的记账只能有一处"
                                     "落点（两处会各写一半、彼此漂移，正是分片表要避开的事）")
                table[shard] = num
            merged[key] = table


def _flatten_sharded(name: str, key: str, value: dict) -> dict:
    """把分片表的两档层级**压成一张**（`{分片键: 数值}`）；形态不合即抛 `RulesError`。

    值只有两种合法形态：数值（该分片自己那一格），或**一层**同构的子表（`<主题>` 那一格）。
    再深就不收了：层级越深，"这条该写在哪一格"越没有唯一答案，而多一层只为省一次
    查找的便利换不来任何判据。
    """
    out = {}
    for shard, num in value.items():
        if isinstance(num, dict):
            for sub, n in num.items():
                if isinstance(n, dict):
                    raise RulesError(
                        f"规则文件 {name} 的分片表 `{key}` 只收两层（`[tokens.{key}]` 与 "
                        f"`[tokens.{key}.<主题>]`）——`{shard}.{sub}` 又套了一层")
                _merge_shard(name, key, out, sub, n)
        else:
            _merge_shard(name, key, out, shard, num)
    return out


def _merge_shard(name: str, key: str, out: dict, shard: str, num) -> None:
    """同一份合并结果内**同名分片**即报错（否则后者静默顶掉前者）。"""
    if shard in out:
        raise RulesError(f"规则文件 {name} 的分片表 `{key}` 里重复写了分片 `{shard}`——"
                         "同一道防线只能有一处记账落点")
    out[shard] = num


def load_rule_specs(spec) -> dict:
    """按 `spec` 展开成**规则文件清单**，并自动扫描其中是目录的那些。

    `spec` 允许字符串或列表，元素可以是"某个文件"或"某个目录"：

    * **目录**：自动扫描其下全部 `*.toml`（按文件名排序，次序稳定），该目录即"一类规则
      的落点"——新增一个规则文件**不必改任何脚本**（脚本只登记目录，不登记文件名）；
    * **文件**：只有确需单点指定的场合才写具体文件名。

    目录可以再套**一层**子目录：一个主题的规则多到"每加一道防线都往同一片区域追加"时，
    主题下再切一份一份（`<主题>/guards/<防线名>.toml`），扫描跟上这一层——
    否则分不分家都要求改脚本，等于没分。

    据此 `spec` 可以只是**一个目录**，脚本侧不必逐个列出规则文件——"自动扫描规则文件
    加载"要买的正是这件事：加一个规则文件不需要动 `.py`。
    """
    items = [spec] if isinstance(spec, (str, os.PathLike)) else list(spec)
    files = []
    for item in items:
        item = str(item)
        if os.path.isdir(item):
            found = _scan_rule_dir(item, top=True)
            if not found:
                raise RulesError(f"规则目录 {item} 里没有任何 *{RULES_FILE_SUFFIX}——目录是'一类规则的"
                                 "落点'，空目录意味着这一批规则整体消失（不得静默放过）")
            files.extend(found)
        else:
            files.append(item)
    return files


def _scan_rule_dir(path: str, top: bool = False) -> list:
    """扫一层目录下的规则文件；子目录**再下一层**（`<主题>/guards/*.toml`），不再更深。"""
    out = []
    for name in sorted(os.listdir(path)):
        full = os.path.join(path, name)
        if os.path.isdir(full):
            if top and name.startswith("."):
                continue
            out.extend(_scan_rule_dir(full))
            continue
        if name.endswith(RULES_FILE_SUFFIX) and not name.startswith("."):
            out.append(full)
    return out


def _file_digests(paths) -> tuple:
    """取 `(基名, 内容摘要)` 序列——合并缓存的键。

    缓存键只由文件名与内容决定（不含绝对路径，见 `load_rule_files`）：既让同一份规则
    从不同目录读共用一次，又让同尺寸改写、时间戳还原都换键，不读旧值。
    """
    seen = {}
    return tuple((os.path.basename(path), _digest(read_bytes(path, seen))) for path in paths)


def load_rule_files(spec) -> dict:
    """按 `spec` 加载并**合并**全部规则文件（自动扫描目录），返回 `{"guards":…, "tokens":…}`。

    合并不是"后一份覆盖前一份"：重复防线名/名单名一律抛 `RulesError`——两条规则同名时，
    读者会以为新的一条生效，而实际生效的可能是另一份文件里的那一条。

    **交出的是共用的一份只读数据**（按"各文件基名 + 内容摘要"缓存）：调用方从它构造
    `Rules`、按防线取步骤跑，**不得就地改**——改了会串给别的调用方、别的防线（本仓库实测：
    运行期就地给步骤写 `_guard` 时，共用一份会把"这一次"的防线名串给下一次）。故引擎里那两处
    原地改动都挪走了：`_guard` 与 `_file` 在合并期写死、步骤函数按 `guard` 形参收防线名；
    往这份数据里写即 `TypeError`（报错而不是静默吞掉）。
    """
    # 缓存键＝**这批文件的"名字 + 内容"**（按扫描次序），不含绝对路径：合并结果只由
    # 这两样决定（`_file` 取的是基名），故同一份规则从不同目录读出来只合一次。
    # 键里带路径时，每个临时根都成新键——单测几百个夹具根各留一整份合并结果，
    # 内存随用例数一路涨（本仓库实测：全量单测峰值 89MB → 654MB）。
    # **同进程内也按这把键认缓存**：`check_specs.py` 的 `_RuleTokensView._live()` 每次
    # 取 tokens 都要重算一遍 219 份文件的摘要（约 6ms/次，单次校验 250 次 ≈ 1.5s），
    # 而合并结果早就在 `_MERGED_CACHE` 里；只按路径记一份是不够的。
    global _MERGED_LAST
    paths = load_rule_specs(spec)
    if _MERGED_LAST is not None and _MERGED_LAST[0] == spec:
        key, hit = _MERGED_LAST[1], _MERGED_LAST[2]
        if key in _MERGED_CACHE and _file_digests(paths) == key:
            return hit
    key = _file_digests(paths)
    hit = _MERGED_CACHE.get(key)
    if hit is None:
        hit = _MERGED_CACHE[key] = _merge_all(paths)
        _evict(_MERGED_CACHE, _MERGED_CACHE_LIMIT)
    _MERGED_LAST = (spec, key, hit)
    return hit


def _merge_all(paths, seen: dict = None) -> dict:
    """把一批规则文件并成 `{"guards":…, "tokens":…}`；冲突即抛 `RulesError`。

    结果**只读**（见 `_freeze`）：合并只做一次、全进程共用，故"往它里面写"这条路要当场
    关掉——共用数据上一次就地写入会串到别的用例、别的防线，那种串味最难查。
    """
    merged = {"guards": {}, "tokens": {}, **{k: None for k in DATA_TABLE_KEYS}}
    for path in paths:
        if not os.path.isfile(path):
            raise RulesError(f"缺少规则文件 {path}——规则数据与脚本隔离后，"
                             "规则文件是规则措辞的唯一来源，缺失即整批规则静默失效")
        # 每份文件的解析结果**另抄一份树**再合并：解析缓存是全进程共用的（同一份规则从不同
        # 目录读出来只解析一次），而合并期要往步骤里写 `_file` / `_guard`——直接在缓存对象上
        # 写，第二次合并同一份内容就会撞上"共用数据不许写"。
        _merge_file(os.path.basename(path),
                    _mutable(_parsed(_digest(read_bytes(path, seen)), path, seen)), merged)
    for key in DATA_TABLE_KEYS:
        if merged[key] is None:
            del merged[key]
    if not merged["guards"]:
        raise RulesError("规则文件里一道防线的规则都没有——规则数据整体缺失，"
                         "所有防线会静默空转（不得当成'没有规则就是通过'）")
    return _freeze(merged)


class _FrozenTypeError(TypeError):
    """往共用只读规则数据里写（含 `del` / `pop` / `update` / `append` / `+=` / `|=`）时抛的错。"""


class _FrozenDict(dict):
    """**只读**字典：读照常，任何写入即 `TypeError`（报错而不是静默吞掉）。

    为什么要报错：合并结果是全进程共用的那一份，一处就地写入会串给下一个用例、下一道
    防线。故共用的那一份**不许写**，要改就自己另抄一份可写的（`dict(...)`）。
    """

    __slots__ = ()

    def _deny(self, *_args, **_kw):
        raise _FrozenTypeError(
            "规则数据是共用的一份只读数据，不得就地修改——就地改会串给别的防线、"
            "别的用例；要改请自己另抄一份可写的")

    __setitem__ = __delitem__ = _deny
    clear = pop = popitem = setdefault = update = _deny
    # `|=` 走 `__ior__`，不经 `update`：不写这一条时共用数据会被静默改掉
    __ior__ = _deny


class _FrozenList(list):
    """**只读**列表（同上）：锚点组、清单这类取值不许原地追加、排序、改写。"""

    __slots__ = ()

    def _deny(self, *_args, **_kw):
        raise _FrozenTypeError(
            "规则数据是共用的一份只读数据，不得就地修改——就地改会串给别的防线、"
            "别的用例；要改请自己另抄一份可写的")

    __setitem__ = __delitem__ = _deny
    append = clear = extend = insert = pop = remove = sort = reverse = _deny
    # `+=` / `*=` 走 `__iadd__` / `__imul__`，这两个不查 `append` / `extend`：
    # 不写这两条时共用清单会被静默加长（本仓库实测：`lst += [3]` 之外一声不响）
    __iadd__ = __imul__ = _deny


def _mutable(value, _memo=None):
    """给合并期一份**可写**的树（解析缓存里那份是共用的，不能就地写）。

    按 `id` 记忆：解析缓存里的同一份锚点清单常被多处引用（`tokens` 里一份、步骤里按名
    再取一次），逐处深拷会把同一份内容拷两遍，而合并期只写步骤表这一层。
    """
    memo = {} if _memo is None else _memo
    key = id(value)
    if key in memo:
        return memo[key]
    if isinstance(value, dict):
        out = {}
        memo[key] = out
        out.update({k: _mutable(v, memo) for k, v in value.items()})
        return out
    if isinstance(value, list):
        out = []
        memo[key] = out
        out.extend(_mutable(v, memo) for v in value)
        return out
    return value


def _freeze(value, _memo=None):
    """把合并结果整棵换成只读结构（合并结果本就是一次性的新对象，不必再拷）。

    只读的是**每一层**容器：写 `groups[0][1] = …` 与写 `data["guards"][名] = …` 一样
    当场报错。按 `id` 记忆已处理过的容器：同一份锚点清单被多处引用时不重复包一层。
    """
    memo = {} if _memo is None else _memo
    key = id(value)
    if key in memo:
        return memo[key]
    if isinstance(value, tuple):
        return tuple(_freeze(v, memo) if isinstance(v, (dict, list)) else v for v in value)
    if isinstance(value, dict):
        out = _FrozenDict()
        memo[key] = out
        frozen = {k: _freeze(item, memo) if isinstance(item, (dict, list)) else item
                  for k, item in value.items()}
        dict.update(out, frozen)
        return out
    if isinstance(value, list):
        out = _FrozenList()
        memo[key] = out
        list.extend(out, [_freeze(item, memo) if isinstance(item, (dict, list)) else item
                          for item in value])
        return out
    return value
