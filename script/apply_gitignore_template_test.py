#!/usr/bin/env python3
"""apply-gitignore-template.py 的单元测试（纯 stdlib，临时目录）。"""

import importlib.util
import os
import shutil
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
_SPEC = importlib.util.spec_from_file_location(
    "apply_gitignore_template", os.path.join(HERE, "apply-gitignore-template.py"))
mod = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(mod)

TEMPLATE = """= 模板
正文。
[source,gitignore]
----
.*idea*
.vscode

keep/
tmp/
----
判定标准略。
"""


class TestExtractBlock(unittest.TestCase):
    def test_extracts_fence_verbatim(self):
        block = mod.extract_block(TEMPLATE)
        self.assertEqual(".*idea*\n.vscode\n\nkeep/\ntmp/\n", block)

    def test_no_marker_raises(self):
        with self.assertRaises(RuntimeError):
            mod.extract_block("= 无清单\n正文\n")

    def test_unclosed_fence_raises(self):
        with self.assertRaises(RuntimeError):
            mod.extract_block("[source,gitignore]\n----\n.*idea*\n")


class TestInstall(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        self.repo = os.path.join(self.root, "project")
        self.source = os.path.join(self.root, "landing")
        os.makedirs(self.repo)
        os.makedirs(os.path.join(self.source, "templates"))
        os.makedirs(os.path.join(self.repo, ".git"))
        with open(os.path.join(self.repo, ".git", "config"), "w") as f:
            f.write("")
        with open(os.path.join(self.source, "templates", "gitignore-template.adoc"),
                  "w", encoding="utf-8") as f:
            f.write(TEMPLATE)

    def test_creates_gitignore_when_absent(self):
        self.assertEqual("created", mod.install(self.repo, self.source))
        with open(os.path.join(self.repo, ".gitignore"), encoding="utf-8") as f:
            self.assertEqual(".*idea*\n.vscode\n\nkeep/\ntmp/\n", f.read())

    def test_existing_gitignore_untouched(self):
        dest = os.path.join(self.repo, ".gitignore")
        with open(dest, "w", encoding="utf-8") as f:
            f.write("# 用户自己的忽略项\nmy-secret/\n")
        self.assertEqual("exists", mod.install(self.repo, self.source))
        with open(dest, encoding="utf-8") as f:
            self.assertEqual("# 用户自己的忽略项\nmy-secret/\n", f.read())

    def test_non_git_dir_raises(self):
        other = os.path.join(self.root, "not-git")
        os.makedirs(other)
        with self.assertRaises(RuntimeError):
            mod.install(other, self.source)

    def test_missing_template_raises(self):
        os.remove(os.path.join(self.source, "templates", "gitignore-template.adoc"))
        with self.assertRaises(RuntimeError):
            mod.install(self.repo, self.source)


if __name__ == "__main__":
    unittest.main()
