#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""仓库卫生与项目管理门禁（离线、不读取账号数据）。

检查项：
- 已跟踪文件不得包含账号/运行结果/凭据等本地文件（见 SENSITIVE_PATH_PATTERNS）；
- 已跟踪及未忽略的未跟踪文本文件不得残留冲突标记；
- 关键项目文档、CI、PR/Issue 模板与项目管理文档必须存在；
- README / SKILL 中必须能查到每个 scripts/*.py 的用途索引；
- Markdown 相对链接与标题锚点必须有效，参考文档模板、文档体积与长行按阈值体检（含未跟踪但未忽略的文件）；
- CI 必须执行 `make check`，且 Makefile 的 check 必须包含 hygiene 门禁；
- `.gitignore` 必须覆盖本地账号缓存与根目录临时结果文件。
"""
from __future__ import annotations

import argparse
import fnmatch
import os
import re
import subprocess
import sys
import urllib.parse
from typing import Iterable

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SCRIPTS_DIR = "scripts"

REQUIRED_FILES = [
    "README.md",
    "Makefile",
    "PROJECT_MANAGEMENT.md",
    "CHANGELOG.md",
    "sources.md",
    "sim/README.md",
    "sim/stages.md",
    "sim/extending.md",
    "sim/schema.md",
    "sim/schema-enums.md",
    "skills/aoqi-guide/SKILL.md",
    "skills/aoqi-guide/references/account-operations.md",
    "skills/aoqi-guide/references/cultivation-and-scan.md",
    "skills/aoqi-guide/references/cultivation-pareto.md",
    "skills/aoqi-guide/references/simulation-and-challenge.md",
    "skills/aoqi-guide/references/newbietraining-challenge.md",
    "skills/aoqi-guide/references/scripts-index.md",
    "tests/README.md",
    ".github/workflows/ci.yml",
    ".github/pull_request_template.md",
]

REQUIRED_GITIGNORE_PATTERNS = [
    ".aoqi-login/",
    ".spirits-cache/",
    ".avatars-cache/",
    "aoqi-owned.json",
    "aoqi-own-pool.json",
    "aoqi-own-panels.json",
    "aoqi-*-state.json",
    "aoqi-*-pareto.json",
    "/aoqi-*.json",
]

# 这些路径属于账号凭据、本地缓存或仓库外运行结果，禁止出现在 Git 跟踪列表。
SENSITIVE_DIRS = (
    ".aoqi-login",
    ".spirits-cache",
    ".avatars-cache",
    ".pytest_cache",
    ".ruff_cache",
    "__pycache__",
    "aoqi-sim-profile",
)
SENSITIVE_BASENAME_PATTERNS = (
    "aoqi-owned.json",
    "aoqi-own-pool.json",
    "aoqi-own-panels.json",
    "aoqi-*-state.json",
    "aoqi-*-pareto.json",
    "aoqi-activity*.json",
    "aoqi-claim-apply.json",
    "aoqi-cultivate*.json",
    "aoqi-reback-exchange*.json",
    "aoqi-challenge*.json",
    "aoqi-select-apply.json",
    "aoqi-qjfk-apply.json",
)

CONFLICT_START = "<<<<<<<"
CONFLICT_END = ">>>>>>>"

DOC_SIZE_WARN_BYTES = 20 * 1024
DOC_SIZE_FAIL_BYTES = 50 * 1024
SKILL_SIZE_FAIL_BYTES = 15 * 1024
DOC_LINE_WARN_CHARS = 180
DOC_TABLE_CELL_WARN_CHARS = 300

MD_LINK_RE = re.compile(r"!?\[[^\]]*\]\(([^)\s]+)(?:\s+[\"'][^\"']*[\"'])?\)")
LINK_IGNORE_PREFIXES = (
    "http://", "https://", "mailto:", "javascript:", "data:", "//", "#",
)


def list_tracked_files(root: str) -> list[str]:
    """返回仓库已跟踪文件（相对路径，POSIX 分隔符）。"""
    proc = subprocess.run(
        ["git", "-C", root, "ls-files", "-z"],
        capture_output=True,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError("git ls-files 失败：" + proc.stderr.decode("utf-8", "replace").strip())
    return [p for p in proc.stdout.decode("utf-8", "replace").split("\0") if p]


def list_repo_files(root: str) -> list[str]:
    """返回仓库已跟踪及未忽略的未跟踪文件（相对路径，POSIX 分隔符）。"""
    proc = subprocess.run(
        ["git", "-C", root, "ls-files", "--cached", "--others", "--exclude-standard", "-z"],
        capture_output=True,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(
            "git ls-files --cached --others --exclude-standard 失败："
            + proc.stderr.decode("utf-8", "replace").strip()
        )
    return sorted({p for p in proc.stdout.decode("utf-8", "replace").split("\0") if p})


def sensitive_tracked_violations(files: Iterable[str]) -> list[str]:
    out: list[str] = []
    for raw in files:
        path = raw.replace("\\", "/")
        while path.startswith("./"):
            path = path[2:]
        path = path.lstrip("/")
        parts = path.split("/")
        base = parts[-1]
        if any(part in SENSITIVE_DIRS for part in parts[:-1]):
            out.append(f"跟踪了本地缓存/凭据目录文件：{path}")
            continue
        if any(fnmatch.fnmatch(base, pat) for pat in SENSITIVE_BASENAME_PATTERNS):
            out.append(f"跟踪了账号/运行结果文件：{path}")
    return out


def read_text(path: str, max_bytes: int = 2_000_000) -> str:
    try:
        if os.path.getsize(path) > max_bytes:
            return ""
        with open(path, "rb") as f:
            raw = f.read()
    except OSError:
        return ""
    if b"\x00" in raw[:4096]:
        return ""
    return raw.decode("utf-8", "replace")


def conflict_marker_violations(
    root: str, files: Iterable[str], untracked: Iterable[str] = ()
) -> list[str]:
    paths = [str(rel).replace("\\", "/") for rel in files]
    if paths and os.path.isdir(os.path.join(root, ".git")):
        proc = subprocess.run(
            ["git", "-C", root, "grep", "-n", "-I", "-E",
             f"^({CONFLICT_START}|{CONFLICT_END})", "--", "."],
            capture_output=True, text=True, check=False,
        )
        if proc.returncode in (0, 1):
            allowed = set(paths)
            out: list[str] = []
            for line in proc.stdout.splitlines():
                parts = line.split(":", 2)
                if len(parts) < 3:
                    continue
                rel = parts[0].replace("\\", "/")
                while rel.startswith("./"):
                    rel = rel[2:]
                if rel not in allowed:
                    continue
                out.append(f"冲突标记：{rel}:{parts[1]}")
            for rel in sorted(set(str(x).replace("\\", "/") for x in untracked)):
                if rel not in allowed:
                    continue
                text = read_text(os.path.join(root, rel))
                for lineno, line in enumerate(text.splitlines(), 1):
                    if line.startswith(CONFLICT_START) or line.startswith(CONFLICT_END):
                        out.append(f"冲突标记：{rel}:{lineno}")
            return out
    out = []
    for rel in paths:
        text = read_text(os.path.join(root, rel))
        if not text:
            continue
        for lineno, line in enumerate(text.splitlines(), 1):
            if line.startswith(CONFLICT_START) or line.startswith(CONFLICT_END):
                out.append(f"冲突标记：{rel}:{lineno}")
    return out


def doc_inventory_violations(root: str, files: Iterable[str]) -> list[str]:
    out: list[str] = []
    for rel in REQUIRED_FILES:
        if not os.path.isfile(os.path.join(root, rel)):
            out.append(f"缺少项目管理必需文件：{rel}")
    readme = read_text(os.path.join(root, "README.md"))
    skill = read_text(os.path.join(root, "skills/aoqi-guide/SKILL.md"))
    ref_dir = os.path.join(root, "skills/aoqi-guide/references")
    ref_texts = []
    if os.path.isdir(ref_dir):
        for name in sorted(os.listdir(ref_dir)):
            if not name.endswith(".md"):
                continue
            if f"references/{name}" not in skill:
                out.append(f"参考文档未在 SKILL.md 登记：skills/aoqi-guide/references/{name}")
            ref_texts.append(read_text(os.path.join(ref_dir, name)))
    if "PROJECT_MANAGEMENT.md" not in readme:
        out.append("README.md 未链接项目管理文档 PROJECT_MANAGEMENT.md")
    if "CHANGELOG.md" not in readme:
        out.append("README.md 未链接变更记录 CHANGELOG.md")
    haystack = readme + "\n" + skill + "\n" + "\n".join(ref_texts)
    scripts_dir = os.path.join(root, SCRIPTS_DIR)
    script_files = []
    if os.path.isdir(scripts_dir):
        script_files = sorted(f"{SCRIPTS_DIR}/{n}" for n in os.listdir(scripts_dir) if n.endswith(".py"))
    for rel in script_files:
        base = os.path.basename(rel)
        if base not in haystack:
            out.append(f"脚本未在 README.md 或 SKILL.md 中登记：{rel}")
    ci = read_text(os.path.join(root, ".github/workflows/ci.yml"))
    if "make check" not in ci:
        out.append("CI 未执行 make check")
    makefile = read_text(os.path.join(root, "Makefile"))
    if not re.search(r"^check:.*\bhygiene\b", makefile, re.M):
        out.append("Makefile 的 check 目标未包含 hygiene")
    gi = read_text(os.path.join(root, ".gitignore"))
    for pat in REQUIRED_GITIGNORE_PATTERNS:
        if pat not in gi:
            out.append(f".gitignore 缺少本地账号/结果忽略规则：{pat}")
    changelog = read_text(os.path.join(root, "CHANGELOG.md"))
    if "## [Unreleased]" not in changelog:
        out.append("CHANGELOG.md 缺少 [Unreleased] 段落")
    return out



def test_inventory_violations(root: str) -> list[str]:
    """校验 tests/test_*.py 与 Makefile test 目标一致，防止测试文件漏跑或登记失效。"""
    out: list[str] = []
    tests_dir = os.path.join(root, "tests")
    if not os.path.isdir(tests_dir):
        return ["缺少 tests/ 目录"]
    actual = sorted(
        f"tests/{name}" for name in os.listdir(tests_dir)
        if name.startswith("test_") and name.endswith(".py")
    )
    makefile = read_text(os.path.join(root, "Makefile"))
    lines = makefile.splitlines()
    block_lines: list[str] = []
    in_test = False
    for line in lines:
        if re.match(r"^test:\s*$", line):
            in_test = True
            continue
        if in_test:
            if re.match(r"^[A-Za-z0-9_.-]+:", line):
                break
            if line.strip():
                block_lines.append(line)
    if not block_lines:
        out.append("Makefile 缺少 test 目标")
        return out
    block_text = "\n".join(block_lines)
    auto_discover = bool(re.search(r"wildcard\s+tests/test_\*\.py", makefile))
    listed = sorted(set(re.findall(r"tests/(test_[A-Za-z0-9_]+\.py)", block_text)))
    listed_paths = [f"tests/{name}" for name in listed]
    actual_set = set(actual)
    listed_set = set(listed_paths)
    if not auto_discover:
        for rel in sorted(actual_set - listed_set):
            out.append(f"测试文件未登记到 Makefile test 目标：{rel}")
    for rel in sorted(listed_set - actual_set):
        out.append(f"Makefile test 目标登记了不存在的测试文件：{rel}")
    return out



def index_inventory_violations(root: str) -> list[str]:
    """校验 scripts/*.py 与 tests/test_*.py 在脚本索引和测试说明中都有登记。"""
    out: list[str] = []
    idx_rel = "skills/aoqi-guide/references/scripts-index.md"
    tests_rel = "tests/README.md"
    idx_path = os.path.join(root, idx_rel)
    tests_path = os.path.join(root, tests_rel)
    if not os.path.isfile(idx_path):
        out.append("缺少脚本索引：" + idx_rel)
        return out
    if not os.path.isfile(tests_path):
        out.append("缺少测试说明：" + tests_rel)
        return out
    idx_text = read_text(idx_path)
    idx_ref_dir = os.path.dirname(idx_path)
    index_texts = [idx_text]
    if os.path.isdir(idx_ref_dir):
        for name in sorted(os.listdir(idx_ref_dir)):
            if name.startswith("index-") and name.endswith(".md"):
                index_texts.append(read_text(os.path.join(idx_ref_dir, name)))
    idx_all_text = "\n".join(index_texts)
    tests_text = read_text(tests_path)
    scripts_dir = os.path.join(root, "scripts")
    if os.path.isdir(scripts_dir):
        for name in sorted(os.listdir(scripts_dir)):
            if not name.endswith(".py"):
                continue
            rel = f"scripts/{name}"
            if f"`{rel}`" not in idx_all_text:
                out.append(f"脚本未在脚本索引文档组（{idx_rel} 等）登记：{rel}")
    for line in idx_all_text.splitlines():
        if not line.startswith("| `scripts/"):
            continue
        if ("`tests/test_" not in line and "手工" not in line
                and "make data-check" not in line and "make check" not in line):
            out.append(f"脚本索引缺少对应测试或手工/校验标记：{line.split('|')[1].strip()}")
    tests_dir = os.path.join(root, "tests")
    if os.path.isdir(tests_dir):
        for name in sorted(os.listdir(tests_dir)):
            if not (name.startswith("test_") and name.endswith(".py")):
                continue
            rel = f"tests/{name}"
            if f"`{rel}`" not in tests_text:
                out.append(f"测试未在 {tests_rel} 登记：{rel}")
    for doc_name, text in ((idx_rel, idx_text), (tests_rel, tests_text)):
        for name in sorted(set(re.findall(r"tests/(test_[A-Za-z0-9_]+\.py)", text))):
            if not os.path.isfile(os.path.join(root, "tests", name)):
                out.append(f"{doc_name} 登记了不存在的测试：tests/{name}")
    quick_anchor = "## 问题关键词快速定位"
    if quick_anchor not in idx_text:
        out.append(f"{idx_rel} 缺少问题关键词快速定位表")
    else:
        quick = idx_text.split(quick_anchor, 1)[1]
        quick = quick.split("\n## ", 1)[0]
        rows = [ln for ln in quick.splitlines() if ln.startswith("| `") or ln.startswith("| ")]
        data_rows = [ln for ln in rows if "关键词" not in ln and not set(ln.replace("|", "").strip()) <= set("-: ")]
        if not data_rows:
            out.append(f"{idx_rel} 快速定位表为空")
        for ref in sorted(set(re.findall(r"(?:scripts|sim)/[A-Za-z0-9_./-]+\.py", quick))):
            if not os.path.isfile(os.path.join(root, ref)):
                out.append(f"{idx_rel} 快速定位表引用了不存在的文件：{ref}")
        for ref in sorted(set(re.findall(r"tests/test_[A-Za-z0-9_]+\.py", quick))):
            if not os.path.isfile(os.path.join(root, ref)):
                out.append(f"{idx_rel} 快速定位表引用了不存在的测试：{ref}")
    return out



def readme_index_link_violations(root: str) -> list[str]:
    """README 只做场景入口，必须链接到唯一的脚本索引文档。"""
    readme = read_text(os.path.join(root, "README.md"))
    if "skills/aoqi-guide/references/scripts-index.md" not in readme:
        return ["README.md 未链接脚本与目录索引：skills/aoqi-guide/references/scripts-index.md"]
    return []


def markdown_files(root: str, files: Iterable[str]) -> list[str]:
    """返回存在且纳入文档检查的 Markdown 文件路径。"""
    out: list[str] = []
    for rel in files:
        rel = str(rel).replace("\\", "/")
        if not rel.endswith(".md"):
            continue
        if os.path.isfile(os.path.join(root, rel)):
            out.append(rel)
    return sorted(out)


def heading_anchors(text: str) -> set[str]:
    """按 GitHub 风格从 Markdown 标题生成锚点集合（支持同标题重复后缀）。"""
    anchors: set[str] = set()
    counts: dict[str, int] = {}
    in_fence = False
    for line in text.splitlines():
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        match = re.match(r"^#{1,6}\s+(.*?)\s*$", line)
        if not match:
            continue
        title = re.sub(r"`([^`]*)`", r"\1", match.group(1))
        title = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", title)
        slug = title.strip().lower()
        slug = re.sub(r"[^\w\s-]", "", slug)
        slug = re.sub(r"\s+", "-", slug.strip())
        index = counts.get(slug, 0)
        counts[slug] = index + 1
        anchors.add(slug if index == 0 else f"{slug}-{index}")
    return anchors


def relative_link_violations(root: str, files: Iterable[str]) -> list[str]:
    """校验 Markdown 相对链接与图片路径指向仓库内存在的文件或目录。"""
    out: list[str] = []
    for rel in markdown_files(root, files):
        text = read_text(os.path.join(root, rel))
        in_fence = False
        for lineno, line in enumerate(text.splitlines(), 1):
            if line.lstrip().startswith("```"):
                in_fence = not in_fence
                continue
            if in_fence:
                continue
            masked = re.sub(r"`[^`]*`", "", line)
            cursor = 0
            while True:
                idx = masked.find("](", cursor)
                if idx < 0:
                    break
                close = masked.find(")", idx + 2)
                if close < 0:
                    out.append(f"Markdown 链接未闭合或跨行：{rel}:{lineno}")
                    break
                cursor = close + 1
            for match in MD_LINK_RE.finditer(line):
                raw_target = match.group(1).strip().strip("<>")
                if not raw_target or raw_target.startswith(LINK_IGNORE_PREFIXES):
                    continue
                path_part, _, fragment = raw_target.partition("#")
                target = path_part.split("?", 1)[0]
                if not target:
                    continue
                if target.startswith("/"):
                    resolved = os.path.normpath(os.path.join(root, target.lstrip("/")))
                else:
                    resolved = os.path.normpath(os.path.join(root, os.path.dirname(rel), target))
                rel_resolved = os.path.relpath(resolved, root)
                if rel_resolved.startswith("..") or not os.path.exists(resolved):
                    out.append(f"Markdown 链接目标不存在：{rel}:{lineno} -> {target}")
                    continue
                if fragment and target.endswith(".md"):
                    expected = urllib.parse.unquote(fragment).strip().lower()
                    anchors = heading_anchors(read_text(resolved))
                    if expected not in anchors:
                        out.append(f"Markdown 锚点不存在：{rel}:{lineno} -> {raw_target}")
    return out


def doc_standard_violations(root: str, files: Iterable[str]) -> list[str]:
    """校验文档硬性体积上限。"""
    out: list[str] = []
    for rel in markdown_files(root, files):
        size = os.path.getsize(os.path.join(root, rel))
        if rel == "skills/aoqi-guide/SKILL.md":
            if size > SKILL_SIZE_FAIL_BYTES:
                out.append(
                    f"SKILL.md 超过 {SKILL_SIZE_FAIL_BYTES // 1024}KB：{size} 字节"
                )
        elif size > DOC_SIZE_FAIL_BYTES:
            out.append(
                f"文档超过 {DOC_SIZE_FAIL_BYTES // 1024}KB：{rel}（{size} 字节）"
            )
    return out


def doc_standard_warnings(root: str, files: Iterable[str]) -> list[str]:
    """返回文档体检提醒：>20KB、非代码块行或表格单元格 >300 字符。"""
    out: list[str] = []
    for rel in markdown_files(root, files):
        path = os.path.join(root, rel)
        size = os.path.getsize(path)
        if size > DOC_SIZE_WARN_BYTES:
            out.append(
                f"文档超过 {DOC_SIZE_WARN_BYTES // 1024}KB：{rel}（{size / 1024:.1f}KB）"
            )
        text = read_text(path)
        in_fence = False
        for lineno, line in enumerate(text.splitlines(), 1):
            if line.lstrip().startswith("```"):
                in_fence = not in_fence
                continue
            if in_fence or len(line) <= DOC_LINE_WARN_CHARS:
                continue
            stripped = line.strip()
            if stripped.startswith("|") and not set(stripped.replace("|", "").strip()) <= set("-: "):
                cells = [c.strip() for c in stripped.strip("|").split("|")]
                cell_len = max((len(c) for c in cells), default=len(line))
                if cell_len > DOC_TABLE_CELL_WARN_CHARS:
                    out.append(
                        f"超长表格单元格：{rel}:{lineno}（{cell_len} 字符）"
                    )
            else:
                out.append(f"长行：{rel}:{lineno}（{len(line)} 字符）")
    return out


def reference_template_violations(root: str, files: Iterable[str]) -> list[str]:
    """校验 reference 文档包含标题、主文档回链与二级章节。"""
    out: list[str] = []
    for rel in markdown_files(root, files):
        if not rel.startswith("skills/aoqi-guide/references/"):
            continue
        text = read_text(os.path.join(root, rel))
        if not re.search(r"(?m)^# \S", text):
            out.append(f"参考文档缺少一级标题：{rel}")
        if "返回主文档：[SKILL.md](../SKILL.md)" not in text:
            out.append(f"参考文档缺少主文档回链：{rel}")
        if not re.search(r"(?m)^## \S", text):
            out.append(f"参考文档缺少二级章节：{rel}")
    return out


def duplicate_doc_warnings(root: str, files: Iterable[str]) -> list[str]:
    """报告跨文档重复出现的长句/长段落（忽略代码块、表格和标题）。"""
    seen: dict[str, list[str]] = {}
    for rel in markdown_files(root, files):
        if rel.startswith("guides/"):
            continue
        in_fence = False
        for line in read_text(os.path.join(root, rel)).splitlines():
            if line.lstrip().startswith("```"):
                in_fence = not in_fence
                continue
            if in_fence:
                continue
            stripped = line.strip()
            if not stripped or stripped.startswith(("|", "#")):
                continue
            norm = re.sub(r"^(?:[-*+]|\d+\.)\s+", "", stripped)
            norm = re.sub(r"\s+", " ", norm)
            if len(norm) < 60 or "http://" in norm or "https://" in norm:
                continue
            seen.setdefault(norm, []).append(rel)
    out: list[str] = []
    for norm, where in seen.items():
        uniq = sorted(set(where))
        if len(uniq) > 1:
            out.append(f"跨文档重复长句：{norm[:80]}...（{', '.join(uniq)}）")
    return out


def check_repo(root: str = ROOT, files: Iterable[str] | None = None) -> list[str]:
    tracked = list_tracked_files(root)
    if files is None:
        files = list_repo_files(root)
    files = list(files)
    untracked = sorted(set(files) - set(tracked))
    violations: list[str] = []
    violations.extend(sensitive_tracked_violations(tracked))
    violations.extend(conflict_marker_violations(root, files, untracked))
    violations.extend(doc_inventory_violations(root, files))
    violations.extend(test_inventory_violations(root))
    violations.extend(index_inventory_violations(root))
    violations.extend(readme_index_link_violations(root))
    violations.extend(relative_link_violations(root, files))
    violations.extend(reference_template_violations(root, files))
    violations.extend(doc_standard_violations(root, files))
    return violations


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="仓库卫生与项目管理门禁")
    ap.add_argument("--root", default=ROOT, help="仓库根目录（默认脚本所在仓库）")
    ap.add_argument(
        "--docs-report",
        action="store_true",
        help="列出文档体积、长行、超长表格单元格与重复长句体检明细（含未跟踪但未忽略文件）",
    )
    args = ap.parse_args(argv)
    root = os.path.abspath(args.root)
    try:
        files = list_repo_files(root)
        violations = check_repo(root, files=files)
    except RuntimeError as e:
        print(f"仓库卫生检查失败：{e}", file=sys.stderr)
        return 2
    if violations:
        print("仓库卫生检查未通过：", file=sys.stderr)
        for item in violations:
            print(f"- {item}", file=sys.stderr)
        return 1
    warnings = doc_standard_warnings(root, files)
    duplicates = duplicate_doc_warnings(root, files)
    if args.docs_report:
        if warnings or duplicates:
            print("文档体检明细：")
            for item in warnings:
                print(f"- {item}")
            for item in duplicates:
                print(f"- {item}")
        else:
            print("文档体检无提醒")
        return 0
    if warnings or duplicates:
        size_count = sum(1 for item in warnings if item.startswith("文档超过"))
        line_count = len(warnings) - size_count
        parts = [
            f"{size_count} 个文件超过 {DOC_SIZE_WARN_BYTES // 1024}KB",
            f"{line_count} 处超过 {DOC_LINE_WARN_CHARS} 字符",
        ]
        if duplicates:
            parts.append(f"{len(duplicates)} 处跨文档重复长句")
        print(
            "仓库卫生检查通过（文档体检提醒："
            + "，".join(parts)
            + "；详情运行 make docs-report）"
        )
    else:
        print("仓库卫生检查通过")
    return 0


if __name__ == "__main__":
    sys.exit(main())
