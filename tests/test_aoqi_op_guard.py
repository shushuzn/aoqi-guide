#!/usr/bin/env python3
"""aoqi-op-guard.py 账号操作任务契约与入口门禁回归测试。"""
from __future__ import annotations

import argparse
import json
import os
import tempfile

from _loader import load_module

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SCRIPTS = os.path.join(ROOT, "scripts")


def load_guard_module():
    path = os.path.join(SCRIPTS, "aoqi-op-guard.py")
    return load_module("aoqi_op_guard_for_test", path)


def expect_error(mod, fn, *args):
    try:
        fn(*args)
    except mod.GuardError:
        return
    raise AssertionError("应当被门禁拦截但没有报错")


def task(kind, targets, entry, named=None, request="test"):
    return {
        "request": request,
        "kind": kind,
        "targets": targets,
        "entry": entry,
        "user_named_pages": named or [],
    }


def test_evolve_and_challenge(mod):
    good = task("evolve", ["时光信使·蜜西西"], ["精灵图鉴", "获得方式", "挑战"])
    assert mod.validate_task(good) == ["精灵图鉴", "获得方式", "挑战"]
    assert mod.check_surface(good, "精灵图鉴") is None
    assert mod.check_surface(good, "获得方式") is None
    assert mod.check_surface(good, "挑战") is None

    # 不允许绕过图鉴入口去点主页活动图标或其它活动页。
    for bad_entry in (
        ["最新活动"],
        ["年费福利"],
        ["精灵图鉴", "获得方式", "最新活动"],
        ["精灵图鉴", "挑战"],
    ):
        expect_error(mod, mod.validate_task, task("evolve", ["修诺"], bad_entry))
        expect_error(mod, mod.validate_task, task("challenge", ["修诺"], bad_entry))

    for stray in ("年费福利", "圣冕秘阁", "最新活动", "12月福利", "大神攻略", "禁忌之下"):
        expect_error(mod, mod.check_surface, good, stray)


def test_nurture(mod):
    good = task("nurture", ["[灵初]万灵圣冕·究"], ["精灵", "养成"])
    assert mod.validate_task(good) == ["精灵", "养成"]
    assert mod.check_surface(good, "精灵") is None
    assert mod.check_surface(good, "养成") is None

    for bad_entry in (
        ["年费福利"],
        ["精灵", "年费福利"],
        ["最新活动"],
        ["圣冕秘阁"],
    ):
        expect_error(mod, mod.validate_task, task("nurture", ["[灵初]万灵圣冕·究"], bad_entry))


def test_claim(mod):
    # 截图只写“活动页”而没有点名具体页面：必须先问，不允许直接开找。
    expect_error(
        mod,
        mod.validate_task,
        task("claim", ["时光信使·蜜西西"], ["活动页"]),
    )
    expect_error(
        mod,
        mod.validate_task,
        task("claim", ["时光信使·蜜西西"], ["活动"], named=["活动页"]),
    )

    good = task(
        "claim",
        ["时光信使·蜜西西"],
        ["12月福利", "唤灵祈愿"],
        named=["12月福利", "唤灵祈愿"],
    )
    assert mod.validate_task(good) == ["12月福利", "唤灵祈愿"]
    assert mod.check_surface(good, "12月福利") is None
    assert mod.check_surface(good, "唤灵祈愿") is None
    expect_error(mod, mod.check_surface, good, "年费福利")
    expect_error(mod, mod.check_surface, good, "大神攻略")


def select_task(verified=True, with_choice=True, status="pending"):
    item = task(
        "select",
        ["任选奖励槽位"],
        ["用户点名活动页"],
        named=["用户点名活动页"],
        request="按账号现状选择任选奖励",
    )
    item["subpages"] = ["奖励任选1"]
    item["state_check"] = {
        "verified": verified,
        "source": "游戏内精灵面板" if verified else "",
        "fields": ["源兽等级", "源兽阶数", "已装备源兽", "槽位缺口"] if verified else [],
    }
    if with_choice:
        item["proposal"] = {
            "status": status,
            "choices": [
                {
                    "slot": "任选奖励槽位",
                    "choice": "候选甲",
                    "basis": "账号主力精灵当前源兽等级与缺口",
                }
            ],
            "user_confirmation": "确认选候选甲" if status == "approved" else "",
        }
    return item


def test_select_requires_state_and_confirmation(mod):
    good = select_task()
    assert mod.validate_task(good) == ["用户点名活动页", "奖励任选1"]
    assert mod.check_surface(good, "用户点名活动页") is None
    assert mod.check_surface(good, "奖励任选1") is None

    # 未确认方案前只能查看，不能点选TA/确定/确认领取。
    expect_error(mod, mod.check_surface, good, "选TA：候选甲")
    expect_error(mod, mod.check_surface, good, "确定：候选甲")
    expect_error(mod, mod.check_surface, good, "确认领取候选甲")

    approved = select_task(status="approved")
    assert mod.check_surface(approved, "选TA：候选甲") is None
    assert mod.check_surface(approved, "确定：候选甲") is None
    assert mod.check_surface(approved, "确认领取候选甲") is None
    # 最终点击必须写具体选项名，且必须与已确认方案一致。
    expect_error(mod, mod.check_surface, approved, "选TA")
    expect_error(mod, mod.check_surface, approved, "确定")
    expect_error(mod, mod.check_surface, approved, "选TA：候选乙")

    # 没有核验账号实际养成状态、或核验字段太笼统，不能提出方案。
    missing = select_task(with_choice=False)
    missing.pop("state_check")
    expect_error(mod, mod.validate_task, missing)
    unverified = select_task(verified=False, with_choice=False)
    assert mod.check_surface(unverified, "用户点名活动页") is None
    expect_error(mod, mod.check_surface, unverified, "选TA：候选甲")
    unverified_choice = select_task(verified=False)
    expect_error(mod, mod.validate_task, unverified_choice)
    vague = select_task(with_choice=False)
    vague["state_check"]["fields"] = ["已查"]
    expect_error(mod, mod.validate_task, vague)
    no_source = select_task(with_choice=False)
    no_source["state_check"]["source"] = ""
    expect_error(mod, mod.validate_task, no_source)
    owned_source = select_task(with_choice=False)
    owned_source["state_check"]["source"] = "aoqi-owned.json 精灵池"
    expect_error(mod, mod.validate_task, owned_source)
    rec_source = select_task(with_choice=False)
    rec_source["state_check"]["source"] = "攻略推荐 rec 源兽装备"
    expect_error(mod, mod.validate_task, rec_source)

    # 任选/自选奖励不得改用 claim / nurture 绕过状态核验与方案确认。
    expect_error(
        mod,
        mod.validate_task,
        task("claim", ["68种神源兽任选1只"], ["用户点名活动页"], named=["用户点名活动页"]),
    )
    expect_error(mod, mod.validate_task, task("nurture", ["52种元魂任选1只"], ["用户点名活动页"]))

    # 自选入口也必须来自用户点名页面。
    no_named = select_task()
    no_named["user_named_pages"] = []
    expect_error(mod, mod.validate_task, no_named)
    wrong_entry = select_task()
    wrong_entry["entry"] = ["年费福利"]
    expect_error(mod, mod.validate_task, wrong_entry)
    generic_sub = select_task()
    generic_sub["subpages"] = ["活动页"]
    expect_error(mod, mod.validate_task, generic_sub)
    bad_basis = select_task()
    bad_basis["proposal"]["choices"][0]["basis"] = " "
    expect_error(mod, mod.validate_task, bad_basis)
    # 同一槽位只能给出一个具体推荐选项，不得并列候选把选择推回用户。
    duplicate_slot = select_task()
    duplicate_slot["proposal"]["choices"].append({
        "slot": "任选奖励槽位",
        "choice": "候选乙",
        "basis": "账号另一只精灵当前养成状态",
    })
    expect_error(mod, mod.validate_task, duplicate_slot)
    placeholder_choice = select_task()
    placeholder_choice["proposal"]["choices"][0]["choice"] = "由用户选择"
    expect_error(mod, mod.validate_task, placeholder_choice)
    placeholder_basis = select_task()
    placeholder_basis["proposal"]["choices"][0]["basis"] = "待定，等用户自行选择"
    expect_error(mod, mod.validate_task, placeholder_basis)


def test_select_propose_and_approve(mod):
    item = select_task(with_choice=False)
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "task.json")
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(item, fh, ensure_ascii=False)

        mod.cmd_propose(
            argparse.Namespace(
                task=path,
                slot="任选奖励槽位",
                choice="候选甲",
                basis="账号主力精灵当前源兽等级与缺口",
            )
        )
        saved = mod.load_task(path)
        assert saved["proposal"]["status"] == "pending"
        expect_error(mod, mod.check_surface, saved, "选TA：候选甲")

        mod.cmd_approve(argparse.Namespace(task=path, user_said="确认选候选甲"))
        saved = mod.load_task(path)
        assert saved["proposal"]["status"] == "approved"
        assert mod.check_surface(saved, "选TA：候选甲") is None

        unverified = select_task(verified=False, with_choice=False)
        unverified_path = os.path.join(tmp, "unverified.json")
        with open(unverified_path, "w", encoding="utf-8") as fh:
            json.dump(unverified, fh, ensure_ascii=False)
        expect_error(
            mod,
            mod.cmd_propose,
            argparse.Namespace(
                task=unverified_path,
                slot="任选奖励槽位",
                choice="候选甲",
                basis="账号主力精灵当前源兽等级与缺口",
            ),
        )


def test_contract_hygiene(mod):
    expect_error(mod, mod.validate_task, task("evolve", ["全部"], ["精灵图鉴", "获得方式", "挑战"]))
    expect_error(mod, mod.validate_task, task("evolve", ["时光信使·蜜西西"], []))
    expect_error(mod, mod.validate_task, task("unknown", ["时光信使·蜜西西"], ["精灵图鉴"]))
    bad = task("evolve", ["时光信使·蜜西西"], ["精灵图鉴", "获得方式", "挑战"])
    bad["request"] = " "
    expect_error(mod, mod.validate_task, bad)


def test_exchange_confirmation(mod):
    approved = select_task(status="approved")
    approved["request"] = "确认兑换商店商品"
    approved["state_check"]["fields"] = ["代币余额", "限购次数", "库存"]
    choices = mod.validate_exchange_confirmation(approved, "确认选候选甲")
    assert choices and choices[0]["choice"] == "候选甲"

    # 泛泛回复不能作为兑换确认，也不能写入 approved 契约。
    for generic in ("继续", "继续完成S4", "可以", "好的", "全部改进"):
        expect_error(mod, mod.validate_confirmation_quote, generic)
    for negative in ("不兑换", "先不换", "取消兑换", "不确定"):
        expect_error(mod, mod.validate_confirmation_quote, negative)
    assert mod.validate_confirmation_quote("确认兑换候选甲") == "确认兑换候选甲"

    # 本次 --user-said 必须与契约里的用户确认原话一致，不能用“继续”替代。
    expect_error(mod, mod.validate_exchange_confirmation, approved, "继续")
    expect_error(mod, mod.validate_exchange_confirmation, approved, "")
    expect_error(mod, mod.validate_exchange_confirmation, approved, "确认选候选乙")

    pending = select_task(status="pending")
    pending["state_check"]["fields"] = ["代币余额", "限购次数", "库存"]
    expect_error(mod, mod.validate_exchange_confirmation, pending, "确认选候选甲")
    # 非 select 任务不能用于兑换。
    claim = task("claim", ["商店商品"], ["用户点名活动页"], named=["用户点名活动页"])
    expect_error(mod, mod.validate_exchange_confirmation, claim, "确认兑换")

    # approve 必须收到明确肯定确认原话。
    item = select_task(with_choice=False)
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "task.json")
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(item, fh, ensure_ascii=False)
        mod.cmd_propose(argparse.Namespace(
            task=path, slot="任选奖励槽位", choice="候选甲",
            basis="账号主力精灵当前源兽等级与缺口",
        ))
        expect_error(mod, mod.cmd_approve, argparse.Namespace(task=path, user_said="继续"))
        saved = mod.load_task(path)
        assert saved["proposal"]["status"] == "pending"
        mod.cmd_approve(argparse.Namespace(task=path, user_said="确认选候选甲"))
        saved = mod.load_task(path)
        assert mod.validate_exchange_confirmation(saved, "确认选候选甲")
        assert mod.main(["check-exchange", "--task", path, "--user-said", "确认选候选甲"]) == 0
        assert mod.main(["check-exchange", "--task", path, "--user-said", "继续"]) == 1


def test_exchange_writers_require_confirmation_gate(mod):
    """所有消耗货币兑换商品的写脚本必须接入 check-exchange 并透传本次用户确认原话。"""
    writers = [
        "aoqi-s4-shop.py", "aoqi-league-shop.py", "aoqi-monthly-welfare.py",
        "aoqi-eternalbattlefield-shop.py", "aoqi-qualifying-shop.py",
        "aoqi-reback-exchange-apply.py", "aoqi-stargod-exchange.py", "aoqi-exchangecenter-shop.py",
        "aoqi-petskin.py",
    ]
    support_src = open(os.path.join(os.path.dirname(SCRIPTS), "aoqi", "shop", "shop_support.py"), encoding="utf-8").read()
    assert "op_guard.validate_exchange_confirmation" in support_src
    assert "op_guard.check_surface" in support_src
    for name in writers:
        script_src = open(os.path.join(SCRIPTS, name), encoding="utf-8").read()
        src = script_src
        if name == "aoqi-reback-exchange-apply.py":
            src = open(os.path.join(os.path.dirname(SCRIPTS), "aoqi", "exchange", "reback_exchange_apply.py"), encoding="utf-8").read()
            src += open(os.path.join(os.path.dirname(SCRIPTS), "aoqi", "exchange", "reback_exchange_apply_core.py"), encoding="utf-8").read()
        if name == "aoqi-petskin.py":
            src = open(os.path.join(os.path.dirname(SCRIPTS), "aoqi", "pet", "petskin.py"), encoding="utf-8").read()
        if name == "aoqi-qualifying-shop.py":
            src = open(os.path.join(os.path.dirname(SCRIPTS), "aoqi", "shop", "qualifying_shop.py"), encoding="utf-8").read()
        if name == "aoqi-monthly-welfare.py":
            src = open(os.path.join(os.path.dirname(SCRIPTS), "aoqi", "events", "monthly_welfare.py"), encoding="utf-8").read()
        if name == "aoqi-league-shop.py":
            src = open(os.path.join(os.path.dirname(SCRIPTS), "aoqi", "shop", "league_shop.py"), encoding="utf-8").read()
        call_src = script_src if name in ("aoqi-petskin.py", "aoqi-qualifying-shop.py", "aoqi-monthly-welfare.py", "aoqi-league-shop.py") else src
        from aoqi import shop_support as _shop_support  # noqa: F401
        uses_shop_support = ("shop_support" in src and "from aoqi import" in src and
                             "shop_support" in src.split("from aoqi import", 1)[1][:120])
        gate_src = src if ("check-exchange" in src or "validate_exchange_confirmation" in src) else (support_src if uses_shop_support else "")
        assert "check-exchange" in gate_src or "validate_exchange_confirmation" in gate_src, f"{name} 未接入兑换确认门禁"
        assert "guard_check(args.task, args.user_said)" in call_src or "guard_check_exchange(args.task, args.user_said)" in call_src, (
            f"{name} 未在写前透传 --user-said 进行兑换确认校验"
        )
        assert "guard_check(args.task)" not in call_src, f"{name} 仍存在不校验用户确认原话的旧调用"
    activity = open(os.path.join(SCRIPTS, "aoqi-activity.py"), encoding="utf-8").read()
    activity += open(os.path.join(os.path.dirname(SCRIPTS), "aoqi", "activity", "activity_core.py"), encoding="utf-8").read()
    assert 'guard_select_step(task_path, guard_choice, prefix="兑换：")' in activity


def main():
    mod = load_guard_module()
    test_evolve_and_challenge(mod)
    test_nurture(mod)
    test_claim(mod)
    test_select_requires_state_and_confirmation(mod)
    test_select_propose_and_approve(mod)
    test_contract_hygiene(mod)
    test_exchange_confirmation(mod)
    test_exchange_writers_require_confirmation_gate(mod)
    print("aoqi-op-guard tests ok")


if __name__ == "__main__":
    main()