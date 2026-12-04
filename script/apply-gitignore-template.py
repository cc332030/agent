#!/usr/bin/env python3
"""apply-gitignore-template —— 目标项目没有 `.gitignore` 时，用公共模板自动落一份。

随规范分发（与取规范脚本同处落点根），由取规范脚本的 `--init-gitignore` 调起。
它从模板文件（`templates/gitignore-template.adoc`，随规范一起取到落点）里取出标记的
`[source,gitignore]` 块，**逐字**写进目标项目根 `.gitignore`；只认这一处取值——
不在脚本里另抄一份忽略清单（同一取值只在一处定义，见 `specs/general/coding.adoc`
「取值的唯一来源」）。

**只在 `.gitignore` 不存在时写**：已存在（哪怕内容不全）一律不动——补全既有文件是
另一件事（要合并用户已有的忽略项、保留其顺序与例外，见模板文件里的"怎么用"），
自动覆盖会毁掉用户自己的忽略规则。返回值说清是"新建"还是"已存在、未改动"。

用法：
    python3 <落点>/apply-gitignore-template.py [--repo .] [--source <落点目录>]

退出码：0 成功（含"已存在、未改动"）；1 落不出（模板缺/损坏）；2 前置条件错误。
"""

import argparse
import os
import sys

GITIGNORE_TEMPLATE_REL = os.path.join("templates", "gitignore-template.adoc")
BLOCK_MARKER = "[source,gitignore]"


def extract_block(text):
    """取模板里 `[source,gitignore]` 后第一个 `----` 围栏内的正文（逐字、含空行）。

    围栏前后可能有空白，逐 strip 会毁掉清单里的分组空行，故只去掉围栏行本身、并用
    `rstrip("\\n")` 去掉末尾换行（写盘时统一补一个），内部每一行原样保留。
    """
    lines = text.splitlines()
    try:
        start = next(i for i, ln in enumerate(lines) if ln.strip() == BLOCK_MARKER)
    except StopIteration:
        raise RuntimeError(f"模板里找不到 {BLOCK_MARKER} 标记——清单块无从提取")
    fence = next((i for i in range(start + 1, len(lines))
                  if lines[i].strip().startswith("----")), None)
    if fence is None:
        raise RuntimeError("模板标记后找不到 `----` 围栏——清单块无从提取")
    end = next((i for i in range(fence + 1, len(lines))
                if lines[i].strip().startswith("----")), None)
    if end is None:
        raise RuntimeError("模板清单块没有闭合围栏——清单不完整")
    return "\n".join(lines[fence + 1:end]).strip("\n") + "\n"


def install(repo, source=None):
    """目标项目根没有 `.gitignore` 时，把模板清单逐字写成 `.gitignore`。

    返回 `"created"`（新建）或 `"exists"`（已存在、未改动）。`source` 是落点根，
    模板在其下的 `templates/gitignore-template.adoc`；不给时取本脚本所在目录。
    """
    repo = os.path.abspath(repo)
    if not (os.path.isdir(os.path.join(repo, ".git"))
            or os.path.isfile(os.path.join(repo, ".git"))):
        raise RuntimeError(f"{repo} 不是 git 工作区（缺 .git）——无从确定项目根")
    dest = os.path.join(repo, ".gitignore")
    if os.path.exists(dest):
        return "exists"
    source = os.path.abspath(source) if source else os.path.dirname(os.path.abspath(__file__))
    template = os.path.join(source, GITIGNORE_TEMPLATE_REL)
    if not os.path.isfile(template):
        # 兼容从仓库根直接跑（模板在仓库自己的 templates/ 下，落点里也在同一相对位置）
        raise RuntimeError(f"本地副本里缺 {template}——先重跑取规范脚本补齐模板")
    with open(template, encoding="utf-8") as fh:
        block = extract_block(fh.read())
    if not block.strip():
        raise RuntimeError(f"模板 {template} 里清单块为空——不落一份空的 `.gitignore`")
    with open(dest, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(block)
    return "created"


def main(argv=None):
    ap = argparse.ArgumentParser(description="项目没有 .gitignore 时用公共模板自动落一份")
    ap.add_argument("--repo", default=".", help="目标项目根（默认当前目录）")
    ap.add_argument("--source", default=None,
                    help="本地副本目录（默认本脚本所在目录；模板从那里取）")
    args = ap.parse_args(argv)
    try:
        result = install(args.repo, args.source)
    except RuntimeError as exc:
        print(f"应用 gitignore 模板失败：{exc}", file=sys.stderr)
        return 2
    if result == "created":
        print(".gitignore 不存在，已用公共固定忽略模板创建")
    else:
        print(".gitignore 已存在，未改动（自动应用只补没有的情况）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
