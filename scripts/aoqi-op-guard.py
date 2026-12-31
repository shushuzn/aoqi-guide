#!/usr/bin/env python3
"""账号操作任务契约、养成状态核验与方案确认门禁。

用途：任何账号 GUI / computer use 操作前，先按用户点名的目标写任务契约，
并用本脚本检查入口是否符合项目硬约束；每进入一个新页面前再做一次 surface 检查。
任选自选奖励（kind=select）还必须先核验账号实际养成状态、记录方案，并在用户
明确确认后才能点击带具体选项名的「选TA」「确定」等最终按钮。

脚本只做本地校验，不连接游戏、不读写账号数据。

用法::

    python3 scripts/aoqi-op-guard.py check --task /tmp/aoqi-task.json
    python3 scripts/aoqi-op-guard.py step --task /tmp/aoqi-task.json --surface "精灵图鉴"
    python3 scripts/aoqi-op-guard.py propose --task /tmp/aoqi-task.json \
        --slot "奖励槽位" --choice "候选名称" --basis "账号实际状态依据"
    python3 scripts/aoqi-op-guard.py approve --task /tmp/aoqi-task.json \
        --user-said "用户明确确认方案的原话"
    python3 scripts/aoqi-op-guard.py check-exchange --task /tmp/aoqi-task.json \
        --user-said "用户明确确认兑换方案的原话"
    python3 scripts/aoqi-op-guard.py step --task /tmp/aoqi-task.json \
        --surface "选TA：候选名称"

普通任务契约示例::

    {
      "request": "领取截图中的进化资格",
      "kind": "evolve",
      "targets": ["目标精灵"],
      "entry": ["精灵图鉴", "获得方式", "挑战"],
      "user_named_pages": []
    }

自选奖励契约示例（账号数据与最终选项不写入仓库）::

    {
      "request": "从当前自选奖励中按账号选择",
      "kind": "select",
      "targets": ["任选奖励槽位"],
      "entry": ["用户点名的活动页"],
      "user_named_pages": ["用户点名的活动页"],
      "subpages": ["奖励任选1"],
      "state_check": {
        "verified": true,
        "source": "游戏内精灵实际面板",
        "fields": ["源兽等级", "源兽阶数", "已装备源兽", "槽位缺口"]
      },
      "proposal": {
        "status": "pending",
        "choices": [
          {"slot": "奖励槽位", "choice": "候选名称", "basis": "账号实际状态依据"}
        ],
        "user_confirmation": ""
      }
    }
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import sys
from typing import Any

HERE = os.path.dirname(os.path.abspath(__file__))


def _load_write_utils():
    path = os.path.join(HERE, "aoqi-write-utils.py")
    spec = importlib.util.spec_from_file_location("aoqi_write_utils_for_op_guard", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


WRITE_UTILS = _load_write_utils()

KINDS = ("evolve", "challenge", "nurture", "claim", "select")
EVOLVE_ENTRY = ["精灵图鉴", "获得方式", "挑战"]

# 自选奖励的最终点击动作：必须已经过状态核验、方案记录与用户确认。
FINAL_ACTION_WORDS = ("选TA", "确定", "确认领取", "兑换", "提交")

# 兑换确认：必须是明确肯定原话，不能用“继续/可以/好”等泛泛回复代替用户确认。
EXPLICIT_CONFIRM_WORDS = ("确认", "确定", "同意", "批准", "选择", "选", "换", "兑换", "买")
NEGATIVE_CONFIRM_WORDS = (
    "不要", "不用", "不换", "不兑", "不确定", "不同意", "不批准", "不执行",
    "别换", "别兑", "禁止", "取消", "算了", "暂不", "先不", "拒绝",
)
GENERIC_CONFIRM_TEXTS = {
    "继续", "继续吧", "继续做", "继续推进", "继续完成", "继续完成s4", "继续挑战",
    "可以", "好的", "好", "行", "嗯", "是", "对", "全部", "全部改进", "都行",
    "随便", "你看着办", "按你说的办", "开始", "执行", "完成", "领取",
}

# 状态核验必须写清实际查过的养成维度，不能用“已查”“状态”搪塞。
STATE_FIELD_HINTS = (
    "等级",
    "阶数",
    "装备",
    "元魂",
    "星神",
    "星轮",
    "天赋",
    "槽位",
    "缺口",
    "已有",
    "余额",
    "限购",
    "库存",
    "代币",
    "持有",
    "兑换次数",
    "价格",
    "数量",
)

# 拥有精灵缓存/攻略推荐不含当前养成等级，不能冒充实际核验来源。
INVALID_STATE_SOURCES = ("aoqi-owned", "aoqi-own", "aoqi-actual", "攻略推荐", "推荐配置")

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

# 同一自选槽位只能给出一个具体推荐选项；占位词或把选择推回用户的写法直接拦截。
PLACEHOLDER_CHOICE_VALUES = (
    "待定", "待选择", "待确认", "未选择", "任意", "均可", "都行",
    "由用户选择", "让用户选择", "请用户选择", "用户自行选择",
)
PLACEHOLDER_BASIS_WORDS = ("由用户选择", "让用户选择", "请用户选择", "用户自行选择", "待定")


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


def validate_state_check(task: dict[str, Any]) -> dict[str, Any]:
    """校验自选奖励前的账号实际养成状态核验记录。"""
    state = task.get("state_check")
    if not isinstance(state, dict):
        raise GuardError("select 任务必须填写 state_check：先记录账号实际养成状态核验")
    if state.get("verified") is not True:
        raise GuardError("state_check.verified 必须为 true：未核验账号当前实际养成状态，不得提出或确认方案")
    source = str(state.get("source") or "").strip()
    if not source:
        raise GuardError("state_check.source 不能为空：必须写明实际核验来源（如游戏内精灵面板）")
    source_c = compact(source).lower()
    for bad_source in INVALID_STATE_SOURCES:
        if compact(bad_source).lower() in source_c:
            raise GuardError(
                "state_check.source 不能使用拥有精灵缓存或攻略推荐冒充实际核验来源："
                "aoqi-owned.json / aoqi-actual-panels.json 不含源兽、元魂、星神等级"
            )
    fields = _string_list(state.get("fields"), "state_check.fields")
    if not any(_contains_any(field, STATE_FIELD_HINTS) for field in fields):
        raise GuardError(
            "state_check.fields 必须记录实际查过的养成维度（如源兽等级、源兽阶数、已装备源兽、元魂、星神、槽位缺口）"
        )
    return state


def _validate_choice_list(value: Any) -> list[dict[str, str]]:
    if not isinstance(value, list):
        raise GuardError("proposal.choices 必须是数组")
    choices: list[dict[str, str]] = []
    seen_slots: set[str] = set()
    for item in value:
        if not isinstance(item, dict):
            raise GuardError("proposal.choices 的每一项必须是对象")
        slot = str(item.get("slot") or "").strip()
        choice = str(item.get("choice") or "").strip()
        basis = str(item.get("basis") or "").strip()
        if not slot or not choice or not basis:
            raise GuardError("proposal.choices 每项必须写全 slot、choice、basis（账号实际状态依据）")
        slot_key = compact(slot)
        if slot_key in seen_slots:
            raise GuardError("同一自选槽位只能给出一个具体推荐选项，不得并列多个候选把选择推回用户")
        seen_slots.add(slot_key)
        choice_key = compact(choice)
        if (choice_key in {compact(x) for x in PLACEHOLDER_CHOICE_VALUES}
                or "用户选择" in choice_key or "用户自行选择" in choice_key):
            raise GuardError("proposal.choices 必须写入具体推荐选项，不能写占位词或把选择推回用户")
        if any(word in basis for word in PLACEHOLDER_BASIS_WORDS):
            raise GuardError("proposal.choices 的 basis 必须写明账号实际推荐依据，不能把选择推回用户")
        choices.append({"slot": slot, "choice": choice, "basis": basis})
    return choices


def validate_confirmation_quote(quote: Any) -> str:
    """校验用户确认原话：必须明确肯定兑换/选择，拒绝泛泛回复与否定句。"""
    text = str(quote or "").strip()
    if not text:
        raise GuardError("用户确认原话不能为空：必须先取得用户明确确认")
    c = compact(text)
    if c.lower() in {compact(x).lower() for x in GENERIC_CONFIRM_TEXTS}:
        raise GuardError(f"「{text}」不是明确确认：必须由用户明确确认具体方案（如“确认兑换…”），禁止用“继续/可以/好”等代替")
    if any(compact(w) in c for w in NEGATIVE_CONFIRM_WORDS):
        raise GuardError(f"「{text}」包含否定/取消表达，不能作为兑换确认")
    if not any(compact(w) in c for w in EXPLICIT_CONFIRM_WORDS):
        raise GuardError(f"「{text}」缺少明确确认表达：必须由用户明确确认具体方案（如“确认兑换…”）")
    return text


def validate_proposal(task: dict[str, Any], require_approved: bool = False) -> list[dict[str, str]]:
    """校验方案记录；最终点击前要求 status=approved 且含用户确认原话。"""
    proposal = task.get("proposal")
    if proposal is None:
        if require_approved:
            raise GuardError("最终点击前必须先记录 proposal，并取得用户明确确认")
        return []
    if not isinstance(proposal, dict):
        raise GuardError("proposal 必须是 JSON 对象")
    status = str(proposal.get("status") or "pending").strip()
    if status not in ("pending", "approved"):
        raise GuardError("proposal.status 必须是 pending 或 approved")
    choices = _validate_choice_list(proposal.get("choices") or [])
    quote = str(proposal.get("user_confirmation") or "").strip()
    if require_approved:
        if status != "approved":
            raise GuardError(
                "proposal.status 仍为 pending：先向用户展示方案与账号依据，"
                "未获明确确认前不得点击选TA/确定/领取"
            )
        if not choices:
            raise GuardError("proposal.choices 为空：没有可执行的已确认方案")
        if not quote:
            raise GuardError("proposal.user_confirmation 不能为空：必须保留用户明确确认方案的原话")
        validate_confirmation_quote(quote)
    if status == "approved" and (not choices or not quote):
        raise GuardError("approved 方案必须有 choices 与 user_confirmation")
    return choices


def validate_exchange_confirmation(task: dict[str, Any], user_said: Any = None) -> list[dict[str, str]]:
    """兑换写操作硬门禁：契约必须 approved 且本次 --user-said 与用户确认原话一致。"""
    validate_task(task)
    if str(task.get("kind") or "").strip() != "select":
        raise GuardError("兑换必须使用 kind=select 方案契约，禁止用 claim/nurture 等类型绕过用户确认")
    validate_state_check(task)
    choices = validate_proposal(task, require_approved=True)
    proposal = task.get("proposal") if isinstance(task.get("proposal"), dict) else {}
    quote = validate_confirmation_quote(proposal.get("user_confirmation"))
    if user_said is not None:
        said = str(user_said or "").strip()
        if not said:
            raise GuardError("未提供用户确认原话：任何兑换都必须先取得用户明确确认")
        validate_confirmation_quote(said)
        if compact(said) != compact(quote):
            raise GuardError(
                "本次 --user-said 与任务契约中用户确认原话不一致："
                "必须使用用户确认该兑换方案时的原话，不得用“继续”等替代"
            )
    return choices


def _validate_select(task: dict[str, Any], named: list[str], entry: list[str]) -> list[str]:
    if not named:
        raise GuardError(
            "自选奖励必须写明用户点名的具体活动页（user_named_pages）；"
            "未点名入口时先停下询问，禁止自行探索"
        )
    bad = []
    named_c = {compact(page) for page in named}
    for item in entry:
        if _is_generic_surface(item):
            bad.append(f"泛称「{item}」")
        elif compact(item) not in named_c:
            bad.append(f"未点名页面「{item}」")
    if bad:
        raise GuardError("select 入口不符合要求：" + "、".join(bad) + "；必须使用用户点名的具体活动页")

    subpages = _optional_string_list(task.get("subpages"), "subpages")
    for item in subpages:
        if _is_generic_surface(item):
            raise GuardError(f"select 子页面不能使用泛称「{item}」")
    for item in _unknown_shortcuts(subpages, named):
        raise GuardError(f"select 子页面「{item}」是未授权活动快捷入口")

    state = task.get("state_check")
    if not isinstance(state, dict) or not isinstance(state.get("verified"), bool):
        raise GuardError(
            "select 任务必须填写 state_check（含 verified、source、fields）；"
            "未核对账号实际养成状态前只能查看，不得提出或确认方案"
        )
    if state["verified"]:
        validate_state_check(task)
    choices = validate_proposal(task, require_approved=False)
    if choices and state["verified"] is not True:
        raise GuardError("state_check.verified 必须为 true：未核验账号当前实际养成状态，不得提出方案")

    allowed: list[str] = []
    for item in named + entry + subpages:
        if item not in allowed:
            allowed.append(item)
    return allowed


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
    if kind in ("claim", "nurture") and any(_contains_any(target, ("任选", "自选")) for target in targets):
        raise GuardError(
            "任选/自选奖励必须使用 kind=select，不得用 claim/nurture 绕过账号状态核验与方案确认"
        )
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
                "账号养成无需逐项点名，但禁止进入年费福利或其它活动入口：" + "、".join(bad)
            )
        return list(entry)

    if kind == "select":
        return _validate_select(task, named, entry)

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

    kind = str(task.get("kind") or "").strip()
    is_final = kind == "select" and _contains_any(surface, FINAL_ACTION_WORDS)
    matched_choice = False
    if is_final:
        validate_state_check(task)
        choices = validate_proposal(task, require_approved=True)
        matched_choice = any(compact(choice["choice"]) in text for choice in choices)
        if not matched_choice:
            names = " / ".join(choice["choice"] for choice in choices)
            raise GuardError(
                "最终点击的 surface 必须写明已确认方案中的具体选项名且匹配方案"
                f"（例如“选TA：{choices[0]['choice']}”）：当前「{surface}」，已确认选项：{names}"
            )

    if not matched_choice and not any(compact(item) in text for item in allowed):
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


def save_task(path: str, task: dict[str, Any]) -> None:
    try:
        WRITE_UTILS.atomic_write_json(path, task, indent=2)
    except Exception as exc:  # noqa: BLE001 - 统一转成门禁错误
        raise GuardError(f"任务契约写入失败：{path}：{exc}") from exc


def cmd_check(args: argparse.Namespace) -> int:
    task = load_task(args.task)
    allowed = validate_task(task)
    print(
        json.dumps(
            {"ok": True, "kind": task["kind"], "targets": task["targets"], "allowed": allowed},
            ensure_ascii=False,
        )
    )
    return 0


def cmd_step(args: argparse.Namespace) -> int:
    task = load_task(args.task)
    check_surface(task, args.surface)
    print(json.dumps({"ok": True, "surface": args.surface}, ensure_ascii=False))
    return 0


def cmd_propose(args: argparse.Namespace) -> int:
    task = load_task(args.task)
    if task.get("kind") != "select":
        raise GuardError("propose 只用于 kind=select 的自选奖励任务")
    validate_task(task)
    validate_state_check(task)
    proposal = task.get("proposal") if isinstance(task.get("proposal"), dict) else {}
    choices = _validate_choice_list(proposal.get("choices") or [])
    slot = args.slot.strip()
    choice = args.choice.strip()
    basis = args.basis.strip()
    if not slot or not choice or not basis:
        raise GuardError("propose 的 --slot / --choice / --basis 都不能为空")
    merged = [item for item in choices if compact(item["slot"]) != compact(slot)]
    merged.append({"slot": slot, "choice": choice, "basis": basis})
    task["proposal"] = {"status": "pending", "choices": merged, "user_confirmation": ""}
    validate_task(task)
    save_task(args.task, task)
    print(json.dumps({"ok": True, "status": "pending", "choices": merged}, ensure_ascii=False))
    return 0


def cmd_approve(args: argparse.Namespace) -> int:
    task = load_task(args.task)
    if task.get("kind") != "select":
        raise GuardError("approve 只用于 kind=select 的自选奖励任务")
    validate_task(task)
    validate_state_check(task)
    proposal = task.get("proposal")
    if not isinstance(proposal, dict):
        raise GuardError("approve 前必须先用 propose 记录方案")
    choices = _validate_choice_list(proposal.get("choices") or [])
    if not choices:
        raise GuardError("approve 前必须先用 propose 记录具体选项")
    quote = args.user_said.strip()
    if not quote:
        raise GuardError("--user-said 不能为空：必须记录用户明确确认方案的原话")
    validate_confirmation_quote(quote)
    task["proposal"] = {"status": "approved", "choices": choices, "user_confirmation": quote}
    validate_task(task)
    save_task(args.task, task)
    print(json.dumps({"ok": True, "status": "approved", "choices": choices}, ensure_ascii=False))
    return 0


def cmd_check_exchange(args: argparse.Namespace) -> int:
    task = load_task(args.task)
    choices = validate_exchange_confirmation(task, args.user_said)
    proposal = task.get("proposal") if isinstance(task.get("proposal"), dict) else {}
    print(
        json.dumps(
            {
                "ok": True, "kind": task["kind"], "exchangeConfirmed": True,
                "userConfirmation": proposal.get("user_confirmation"),
                "choices": choices,
            },
            ensure_ascii=False,
        )
    )
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="账号操作任务契约、状态核验与方案确认门禁")
    sub = parser.add_subparsers(dest="command", required=True)

    p_check = sub.add_parser("check", help="校验任务契约")
    p_check.add_argument("--task", required=True, help="任务契约 JSON 路径（仓库外）")
    p_check.set_defaults(func=cmd_check)

    p_step = sub.add_parser("step", help="校验当前页面/入口或最终点击是否仍在契约允许范围")
    p_step.add_argument("--task", required=True, help="任务契约 JSON 路径（仓库外）")
    p_step.add_argument("--surface", required=True, help="当前页面或准备点击的入口文字")
    p_step.set_defaults(func=cmd_step)

    p_propose = sub.add_parser("propose", help="为 kind=select 记录待确认方案（须先通过状态核验）")
    p_propose.add_argument("--task", required=True, help="任务契约 JSON 路径（仓库外）")
    p_propose.add_argument("--slot", required=True, help="奖励槽位，如某个任选奖励")
    p_propose.add_argument("--choice", required=True, help="选中的具体奖励名称")
    p_propose.add_argument("--basis", required=True, help="基于账号实际养成状态的依据")
    p_propose.set_defaults(func=cmd_propose)

    p_approve = sub.add_parser("approve", help="用户明确确认方案后标记 proposal 为 approved")
    p_approve.add_argument("--task", required=True, help="任务契约 JSON 路径（仓库外）")
    p_approve.add_argument("--user-said", required=True, help="用户明确确认方案的原话")
    p_approve.set_defaults(func=cmd_approve)

    p_exchange = sub.add_parser("check-exchange", help="兑换写操作硬门禁：校验已确认方案与本次用户确认原话")
    p_exchange.add_argument("--task", required=True, help="kind:select 已批准任务契约 JSON 路径（仓库外）")
    p_exchange.add_argument("--user-said", required=True, help="本次用户明确确认兑换方案的原话")
    p_exchange.set_defaults(func=cmd_check_exchange)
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