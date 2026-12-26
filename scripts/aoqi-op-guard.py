#!/usr/bin/env python3
"""账号操作任务契约与入口门禁。

用途：任何账号 GUI / computer use 操作前，先按用户点名的目标写任务契约，
并用本脚本检查入口是否符合项目硬约束；每进入一个新页面前再做一次 surface 检查。
脚本只做本地校验，不连接游戏、不读写账号数据。

用法::

    python3 scripts/aoqi-op-guard.py check --task /tmp/aoqi-task.json
    python3 scripts/aoqi-op-guard.py step --task /tmp/aoqi-task.json --surface "精灵图鉴"

任务契约示例::

    {
      "request": "领取截图中的进化资格",
      "kind": "evolve",
      "targets": ["时光信使·蜜西西"],
      "entry": ["精灵图鉴", "获得方式", "挑战"],
      "user_named_pages": []
    }
"""
from __future__ import annotations

import argparse
import json
import sys
from typing import Any

KINDS = ("evolve", "challenge", "nurture", "claim")
EVOLVE_ENTRY = ["精灵图鉴", "获得方式", "挑战"]

# 项目硬约束：这些主页活动快捷入口不得作为猜测入口去点。
BANNED_SHORTCUTS = (
    "年费福利",
    "圣冕秘阁",
    "最新活动",
    "12月福利",
    "大神攻略",
    "禁忌之下",
)

# 截图里只写“活动页”等泛称时不能当成明确入口。
GENERIC_SURFACES = (
    "活动",
    "活动页",
    "福利",
    "福利中心",
    "主页",
    "最新活动",
    "全部活动",
    "所有活动",
    "游戏主页",
)

# 不允许把“全部/所有”这类泛目标当成明确点名对象。
GENERIC_TARGET_WORDS = ("全部", "所有", "任意", "随便")


class GuardError(ValueError):
    """任务契约或当前页面不符合账号操作规范。"""


def compact(text: Any) -> str:
    return "".join(str(text or "").split())


def _string_list(value: Any, field: str) -> list[str]:
    if not isinstance(value, list) or not value:
        raise GuardError(f"{field} 必须是非空字符串数组")
    out: list[str] = []
    for item in value:
        if not isinstance(item, str) or not item.strip():
            raise GuardError(f"{field} 必须是非空字符串数组")
        out.append(item.strip())
    return out


def _optional_string_list(value: Any, field: str) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise GuardError(f"{field} 必须是字符串数组")
    out: list[str] = []
    for item in value:
        if not isinstance(item, str) or not item.strip():
            raise GuardError(f"{field} 必须是字符串数组")
        out.append(item.strip())
    return out


def _contains_any(text: str, needles: tuple[str, ...]) -> bool:
    text_c = compact(text)
    return any(compact(needle) in text_c for needle in needles if compact(needle))


def _is_generic_surface(text: str) -> bool:
    return compact(text) in {compact(item) for item in GENERIC_SURFACES}


def _reject_generic_targets(targets: list[str]) -> None:
    for target in targets:
        if _contains_any(target, GENERIC_TARGET_WORDS):
            raise GuardError("targets 必须写用户明确点名的目标，不能写“全部/所有/任意/随便”")


def _unknown_shortcuts(entry: list[str], allowed_pages: list[str]) -> list[str]:
    """返回 entry 中命中活动快捷入口、且不在用户点名页面里的项。"""
    allowed_c = {compact(item) for item in allowed_pages}
    bad: list[str] = []
    for item in entry:
        if not _contains_any(item, BANNED_SHORTCUTS):
            continue
        if compact(item) in allowed_c:
            continue
        bad.append(item)
    return bad


def validate_task(task: dict[str, Any]) -> list[str]:
    """校验任务契约并返回允许出现的 surface 关键字列表。"""
    if not isinstance(task, dict):
        raise GuardError("任务契约必须是 JSON 对象")

    request = str(task.get("request") or "").strip()
    if not request:
        raise GuardError("request 不能为空：必须写明用户点名要做什么")

    kind = str(task.get("kind") or "").strip()
    if kind not in KINDS:
        raise GuardError(f"kind 必须是 {KINDS} 之一")

    targets = _string_list(task.get("targets"), "targets")
    _reject_generic_targets(targets)
    entry = _string_list(task.get("entry"), "entry")
    named = _optional_string_list(task.get("user_named_pages"), "user_named_pages")

    if kind in ("evolve", "challenge"):
        if entry != EVOLVE_ENTRY:
            raise GuardError(
                "进化/挑战类任务入口必须严格是：精灵图鉴 → 获得方式 → 挑战；"
                "禁止从最新活动、年费福利或其它活动入口进入"
            )
        if _unknown_shortcuts(entry, named):
            raise GuardError("进化/挑战任务不得使用活动快捷入口")
        return list(EVOLVE_ENTRY)

    if kind == "nurture":
        bad = [item for item in entry if _contains_any(item, BANNED_SHORTCUTS) or _is_generic_surface(item)]
        if bad:
            raise GuardError(
                "账号养成只做用户点名的项目，禁止进入年费福利或其它活动入口：" + "、".join(bad)
            )
        return list(entry)

    # claim：必须是用户点名的具体活动页/入口；截图里的“活动页”这类泛称不行。
    if not named:
        raise GuardError(
            "活动领取必须写明用户点名的具体活动页（user_named_pages）；"
            "截图只写“活动页”时先停下询问，禁止自行探索入口"
        )
    bad = []
    for item in entry:
        if _is_generic_surface(item):
            bad.append(f"泛称「{item}」")
        elif compact(item) not in {compact(page) for page in named}:
            bad.append(f"未点名页面「{item}」")
    if bad:
        raise GuardError(
            "claim 入口不符合要求：" + "、".join(bad) + "；必须使用用户点名的具体活动页"
        )
    allowed: list[str] = []
    for item in named + entry:
        if item not in allowed:
            allowed.append(item)
    return allowed


def check_surface(task: dict[str, Any], surface: str) -> None:
    """确认当前页面/入口文字仍在任务契约允许范围内。"""
    allowed = validate_task(task)
    text = compact(surface)
    if not text:
        raise GuardError("surface 不能为空")

    # 未点名的活动快捷入口一律拦截。
    allowed_c = {compact(item) for item in allowed}
    for shortcut in BANNED_SHORTCUTS:
        if compact(shortcut) in text and compact(shortcut) not in allowed_c:
            raise GuardError(
                f"当前页面「{surface}」是未授权的活动快捷入口，立即停止操作并汇报"
            )

    if not any(compact(item) in text for item in allowed):
        raise GuardError(
            f"当前页面「{surface}」不在任务契约允许范围：{allowed}；立即停止操作并汇报"
        )


def load_task(path: str) -> dict[str, Any]:
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except Exception as exc:  # noqa: BLE001 - 统一转成门禁错误
        raise GuardError(f"任务契约读取失败：{path}：{exc}") from exc
    if not isinstance(data, dict):
        raise GuardError("任务契约必须是 JSON 对象")
    return data


def cmd_check(args: argparse.Namespace) -> int:
    task = load_task(args.task)
    allowed = validate_task(task)
    print(json.dumps({"ok": True, "kind": task["kind"], "targets": task["targets"], "allowed": allowed}, ensure_ascii=False))
    return 0


def cmd_step(args: argparse.Namespace) -> int:
    task = load_task(args.task)
    check_surface(task, args.surface)
    print(json.dumps({"ok": True, "surface": args.surface}, ensure_ascii=False))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="账号操作任务契约与入口门禁")
    sub = parser.add_subparsers(dest="command", required=True)

    p_check = sub.add_parser("check", help="校验任务契约")
    p_check.add_argument("--task", required=True, help="任务契约 JSON 路径（仓库外）")
    p_check.set_defaults(func=cmd_check)

    p_step = sub.add_parser("step", help="校验当前页面/入口是否仍在契约允许范围")
    p_step.add_argument("--task", required=True, help="任务契约 JSON 路径（仓库外）")
    p_step.add_argument("--surface", required=True, help="当前页面或准备点击的入口文字")
    p_step.set_defaults(func=cmd_step)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except GuardError as exc:
        print(f"门禁拦截：{exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())