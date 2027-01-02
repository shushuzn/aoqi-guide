#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""aoqi 公共包与架构边界回归测试。"""
from __future__ import annotations

import ast
import contextlib
import os
import re
import stat
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SCRIPTS = os.path.join(ROOT, "scripts")
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from aoqi.core.paths import (  # noqa: E402
    DEFAULT_CDP_URL,
    default_data_dir,
    default_login_dir,
    normalize_cdp_url,
    parse_cdp_host_port,
    resolve_data_dir,
    resolve_login_paths,
)
from aoqi.core.state import StateError, atomic_write_json, read_json  # noqa: E402
from aoqi.domain.daily import (  # noqa: E402
    is_nonfatal_dollar,
    make_claim_plan,
    make_sign_plan,
    normalize_daily_state,
    normalize_sign_state,
)
from aoqi.domain.daily_select import build_sign_select_options, sign_option_aliases  # noqa: E402
from aoqi.domain.daily_verify import (  # noqa: E402
    item_still_claimable,
    validate_live_strengthen_target,
    verify_claim_item,
    verify_live_pet_owned,
    verify_select_claim_opened,
    verify_sign_write,
)


@contextlib.contextmanager
def env_override(updates: dict[str, str | None]):
    saved = {key: os.environ.get(key) for key in updates}
    try:
        for key, value in updates.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        yield
    finally:
        for key, value in saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


def load_session_module():
    from aoqi.core import session
    return session


def test_paths_and_env_overrides():
    with tempfile.TemporaryDirectory() as td:
        repo = os.path.join(td, "repo")
        os.makedirs(repo)
        with env_override({
            "AOQI_LOGIN_DIR": None,
            "AQ_LOGIN_DIR": None,
            "AOQI_DATA_DIR": None,
            "AQ_DATA_DIR": None,
        }):
            assert str(default_login_dir(repo)) == os.path.join(td, ".aoqi-login")
            assert str(default_data_dir(repo)) == os.path.join(td, ".aoqi-tmp")
            assert str(resolve_login_paths(repo_root=repo).session_file) == os.path.join(
                td, ".aoqi-login", "session.json")
            assert str(resolve_data_dir(repo_root=repo)) == os.path.join(td, ".aoqi-tmp")

            env_login = os.path.join(td, "env-login")
            env_data = os.path.join(td, "env-data")
            with env_override({"AOQI_LOGIN_DIR": env_login, "AOQI_DATA_DIR": env_data}):
                assert str(resolve_login_paths(repo_root=repo).login_dir) == env_login
                assert str(resolve_data_dir(repo_root=repo)) == env_data
            with env_override({"AQ_LOGIN_DIR": env_login, "AQ_DATA_DIR": env_data}):
                assert str(resolve_login_paths(repo_root=repo).login_dir) == env_login
                assert str(resolve_data_dir(repo_root=repo)) == env_data
            explicit = os.path.join(td, "explicit-login")
            assert str(resolve_login_paths(explicit, repo_root=repo).login_dir) == explicit
    print("  ok  路径默认值、显式参数与环境变量别名")


def test_cdp_url_configuration():
    with env_override({
        "AOQI_CDP": None, "AQ_CDP": None, "AOQI_CDP_PORT": None, "AQ_CDP_PORT": None,
    }):
        assert normalize_cdp_url(None) == DEFAULT_CDP_URL
        assert normalize_cdp_url("127.0.0.1:9444/") == "http://127.0.0.1:9444"
        assert parse_cdp_host_port("http://[::1]:9555") == ("::1", 9555)
    with env_override({"AOQI_CDP_PORT": "9666"}):
        assert normalize_cdp_url(None) == "http://127.0.0.1:9666"
    with env_override({"AQ_CDP_PORT": "9777"}):
        assert parse_cdp_host_port(None) == ("127.0.0.1", 9777)
    with env_override({"AOQI_CDP": "https://example.com:9444", "AOQI_CDP_PORT": "9666"}):
        assert normalize_cdp_url(None) == "https://example.com:9444"
    with env_override({"AOQI_CDP": None, "AQ_CDP": None, "AOQI_CDP_PORT": "70000"}):
        try:
            normalize_cdp_url(None)
        except ValueError as exc:
            assert "无效" in str(exc)
        else:
            raise AssertionError("非法端口必须拒绝")
    print("  ok  CDP 地址、端口环境变量与非法端口校验")


def test_atomic_json_state():
    with tempfile.TemporaryDirectory() as td:
        path = os.path.join(td, "nested", "state.json")
        atomic_write_json(path, {"schema": "demo/1", "ok": True}, mode=0o600)
        assert stat.S_IMODE(os.stat(path).st_mode) == 0o600
        assert read_json(path, expected_schema="demo/1")["ok"] is True
        try:
            read_json(path, expected_schema="demo/2")
        except StateError as exc:
            assert "schema" in str(exc)
        else:
            raise AssertionError("schema 不匹配必须失败")

        before = open(path, "rb").read()
        try:
            atomic_write_json(path, {"bad": object()})
        except TypeError:
            pass
        else:
            raise AssertionError("不可序列化对象必须失败")
        assert open(path, "rb").read() == before
        assert os.listdir(os.path.dirname(path)) == ["state.json"]
    print("  ok  JSON 原子写入、权限、失败保留原文件与 schema 校验")


def test_session_uses_shared_package():
    mod = load_session_module()
    with tempfile.TemporaryDirectory() as td:
        expected = resolve_login_paths(td, repo_root=ROOT).as_dict()
        assert mod._paths(td) == expected
    assert mod.DEFAULT_CDP == DEFAULT_CDP_URL
    assert mod._normalize_cdp("127.0.0.1:9444") == "http://127.0.0.1:9444"
    source = open(os.path.join(ROOT, "aoqi", "core", "session.py"), encoding="utf-8").read()
    assert "from .paths import" in source and "from .state import" in source
    wrapper = open(os.path.join(SCRIPTS, "aoqi-session.py"), encoding="utf-8").read()
    assert "def ensure_session" not in wrapper and "from aoqi.core.session import" in wrapper
    write_utils = open(os.path.join(ROOT, "aoqi", "core", "write_utils.py"), encoding="utf-8").read()
    assert "from .state import" in write_utils
    print("  ok  会话脚本与公共写工具复用 aoqi 包")


def test_daily_select_domain_is_pure():
    day3 = build_sign_select_options(
        3,
        {"6909": "[灵初]夜影狼主·修尔"},
        sign_state={"petOpen": [False] * 80, "petGet": [False] * 80},
        evo_config={
            "6909": {
                "evoType": 3, "evoTypeLabel": "新获得或进化", "cmdEvoId": 754,
                "requiredRaces": [], "requiredNames": [],
            },
        },
        owned_races=set(),
    )
    assert len(day3) == 81
    hit = day3[8]
    assert hit["label"] == "[灵初]夜影狼主·修尔(PetOpen:6909)"
    assert hit["available"] is True and hit["state"] == "available"
    assert "PetOpen:6909" in sign_option_aliases(hit)
    assert "微灵星元×20000" in day3[80]["label"] and "金豆×10000" in day3[80]["label"]
    domain_dir = os.path.join(ROOT, "aoqi", "domain")
    for name in sorted(os.listdir(domain_dir)):
        if not name.endswith(".py"):
            continue
        source = open(os.path.join(domain_dir, name), encoding="utf-8").read()
        for forbidden in ("import os", "import json", "import subprocess", "import requests",
                          "importlib", "open("):
            assert forbidden not in source, (name, forbidden)
    print("  ok  每日签到自选纯规则层：选项标注、别名与无 I/O 边界")


def test_daily_state_and_plans_domain():
    sign = normalize_sign_state({
        "t": 3, "hs": True,
        "b1": {"oo": True}, "b2": {"oo": False}, "b3": {"oo": False},
        "po": [False] * 80, "pg": [False] * 80,
    })
    assert sign["signDays"] == 3 and sign["todaySigned"] is True
    assert [p["day"] for p in sign["needsSelect"]] == [2, 3]
    assert sign["claimableFixed"] == []
    sign_plan = make_sign_plan(sign)
    assert sign_plan["allowed"] is False and sign_plan["request"] is None
    assert any("今日已签到" in x for x in sign_plan["blockedReasons"])
    daily = normalize_daily_state({
        "av": 140, "wav": 519,
        "bi": [True, True, True, True, False],
        "wbi": [True, True, True, False, False],
    })
    assert daily["dayActiveValue"] == 140 and daily["weekActiveValue"] == 519
    assert daily["claimableDay"] and daily["claimableWeek"] == []
    claim_plan = make_claim_plan(sign, daily)
    assert claim_plan["needsWrite"] is True and claim_plan["allowed"] is True
    assert any(item["kind"] == "dailyDay" for item in claim_plan["items"])
    assert is_nonfatal_dollar("3--117#3--106") is True
    assert is_nonfatal_dollar("1-1000") is False
    print("  ok  每日签到状态归一化与签到/领取计划纯规则层")


def test_daily_verify_domain():
    sign_state = {"sign": {
        "todaySigned": True, "signDays": 4,
        "prizes": [{"serverIndex": 2, "claimed": True, "claimableFixed": False,
                    "needsSelect": False, "kind": "fixed", "day": 2,
                    "eligible": True, "desc": "第2天奖励"}],
        "petOpen": [False, True], "petGet": [False, True], "bagPets": [],
    }}
    before = {"sign": {"signDays": 3}}
    ok, err = verify_sign_write(sign_state, "sign", before)
    assert ok is True and err is None
    assert verify_sign_write({"sign": {"todaySigned": False}}, "sign", before)[0] is False
    item = {"kind": "signFixed", "index": 2}
    assert verify_claim_item(sign_state, item) == (True, None)
    assert item_still_claimable(sign_state, item) is False
    sel_item = {"kind": "signSelect", "index": 2, "selectKind": "PetOpen", "petIndex": 1}
    assert verify_select_claim_opened(sign_state, sel_item) == (True, None)
    assert verify_claim_item(sign_state, sel_item) == (True, None)
    assert verify_live_pet_owned([{"raceId": 6909}], {"raceId": 6909}) == (True, None)
    assert verify_live_pet_owned([], {"raceId": 6909})[0] is False
    assert validate_live_strengthen_target(sign_state, {"selectKind": "PetOpen"}) is None
    print("  ok  每日签到/活跃回读校验纯规则层")


def test_key_scripts_use_shared_paths():
    cases = {
        "aoqi-scan.py": "default_login_dir",
        "aoqi-gui.py": "default_login_dir",
        "aoqi-qualifying-shop.py": "default_data_dir",
        "aoqi-lingchu-challenge.py": "default_data_dir",
        "aoqi-activity-live.py": "default_data_dir",
    }
    for name, helper in cases.items():
        path = os.path.join(SCRIPTS, name)
        if name == "aoqi-lingchu-challenge.py":
            path = os.path.join(ROOT, "aoqi", "events", "lingchu_challenge.py")
        if name == "aoqi-gui.py":
            path = os.path.join(ROOT, "aoqi", "tools", "gui.py")
        source = open(path, encoding="utf-8").read()
        assert f"from aoqi.core.paths import {helper}" in source, name
        assert f"{helper}(REPO)" in source, name
    print("  ok  核心脚本默认路径统一由 aoqi.core.paths 计算")


def test_exchange_policy_package_shared():
    from aoqi.exchange import exchange_policy
    reason = exchange_policy.forbidden_reason(
        "金币*10", kind="BatchMaterial", simple_params="BatchMaterial,8:1:10,1792",
    )
    assert reason and "禁止兑换金币" in reason
    scripts = [
        "aoqi-activity.py", "aoqi-league-shop.py", "aoqi-monthly-welfare.py",
        "aoqi-eternalbattlefield-shop.py", "aoqi-reback-exchange-apply.py",
        "aoqi-s4-shop.py", "aoqi-qualifying-shop.py", "aoqi-next-step.py",
    ]
    for name in scripts:
        source = open(os.path.join(SCRIPTS, name), encoding="utf-8").read()
        if name == "aoqi-reback-exchange-apply.py":
            source = open(os.path.join(ROOT, "aoqi", "exchange", "reback_exchange_apply.py"), encoding="utf-8").read()
        if name == "aoqi-next-step.py":
            source = open(os.path.join(ROOT, "aoqi", "tools", "next_step.py"), encoding="utf-8").read()
        if name == "aoqi-eternalbattlefield-shop.py":
            source = open(os.path.join(ROOT, "aoqi", "shop", "eternalbattlefield_shop.py"), encoding="utf-8").read()
        if name == "aoqi-qualifying-shop.py":
            source = open(os.path.join(ROOT, "aoqi", "shop", "qualifying_shop.py"), encoding="utf-8").read()
        if name == "aoqi-monthly-welfare.py":
            source = open(os.path.join(ROOT, "aoqi", "events", "monthly_welfare.py"), encoding="utf-8").read()
        if name == "aoqi-league-shop.py":
            source = open(os.path.join(ROOT, "aoqi", "shop", "league_shop.py"), encoding="utf-8").read()
        if name == "aoqi-activity.py":
            source = open(os.path.join(ROOT, "aoqi", "activity", "activity_core.py"), encoding="utf-8").read()
        assert ("from aoqi.exchange import exchange_policy" in source
                or "from . import exchange_policy as EXCHANGE_POLICY" in source), name
    print("  ok  兑换禁换策略由 aoqi.exchange.exchange_policy 统一提供")


def test_spirits_index_package_shared():
    from aoqi.lineup import spirits_index
    assert spirits_index.normalize_name(" [神运] 精灵（测试） ") == "[神运]精灵(测试)"
    doc = spirits_index.load_index_document()
    assert isinstance(doc.get("rows"), list) and doc["rows"]
    scripts = [
        "fetch_h5_pet.py", "archive_spirits.py", "aoqi-stargod-scan.py", "aoqi-scan.py",
        "aoqi-spirits-weekly-sync.py", "aoqi-lineup-audit.py",
    ]
    for name in scripts:
        source = open(os.path.join(SCRIPTS, name), encoding="utf-8").read()
        if name == "archive_spirits.py":
            source = open(os.path.join(ROOT, "aoqi", "lineup", "spirits_archive.py"), encoding="utf-8").read()
        assert "from aoqi.lineup import spirits_index" in source, name
    scan_pkg = open(os.path.join(ROOT, "aoqi", "cultivation", "cultivation_scan.py"), encoding="utf-8").read()
    assert "spirits_index" in scan_pkg
    pkg = open(os.path.join(ROOT, "aoqi", "challenges", "challenge_candidates.py"), encoding="utf-8").read()
    assert "from aoqi.lineup import spirits_index as SPIRITS_INDEX" in pkg
    print("  ok  图鉴索引公共模块由 aoqi.lineup.spirits_index 统一提供")


def test_cultivation_policy_package_shared():
    from aoqi.cultivation import cultivation_policy
    assert "subsystem_gap" in cultivation_policy.OBJECTIVE_KEYS
    assert cultivation_policy.RESOURCE_WEIGHTS["sourceStage"] == 3.0
    pareto_pkg = open(os.path.join(ROOT, "aoqi", "cultivation", "cultivate_pareto.py"), encoding="utf-8").read()
    assert "from aoqi.cultivation import cultivation_policy as POLICY" in pareto_pkg
    scripts = [
        "aoqi-stargod-pareto.py",
    ]
    for name in scripts:
        source = open(os.path.join(SCRIPTS, name), encoding="utf-8").read()
        assert "from aoqi.cultivation import cultivation_policy" in source, name
    for rel, marker in (
        ("cultivation/cultivation_scan.py", "from . import cultivation_policy as POLICY"),
        ("cultivation/cultivate.py", "from . import cultivation_policy as POLICY"),
        ("cultivation/cultivate_pareto_auto.py", "from aoqi.cultivation import cultivation_policy as POLICY"),
    ):
        pkg_src = open(os.path.join(ROOT, "aoqi", rel), encoding="utf-8").read()
        assert marker in pkg_src, rel
    cand_pkg = open(os.path.join(ROOT, "aoqi", "challenges", "challenge_candidates.py"), encoding="utf-8").read()
    assert "from aoqi.cultivation import cultivation_policy as POLICY" in cand_pkg
    print("  ok  培养策略单一事实源由 aoqi.cultivation.cultivation_policy 统一提供")


def test_challenge_policy_package_shared():
    from aoqi.challenges import challenge_policy
    assert challenge_policy.validate_same_lineup_tries(10) is None
    assert "不得低于 10" in challenge_policy.validate_same_lineup_tries(9)
    assert challenge_policy.challenge_lineup_key({"pets": [{"id": 265}, {"id": 264}]}) == "264-265"
    for name in ("aoqi-seasonpves4.py", "aoqi-newbietraining-loop.py"):
        source = open(os.path.join(SCRIPTS, name), encoding="utf-8").read()
        tree = ast.parse(source)
        assert any(
            isinstance(node, ast.ImportFrom) and node.module == "aoqi.challenges"
            and any(alias.name == "challenge_policy" for alias in node.names)
            for node in ast.walk(tree)
        ), name
    nb_pkg = open(os.path.join(ROOT, "aoqi", "newbie", "newbietraining.py"), encoding="utf-8").read()
    assert "from aoqi.challenges import challenge_policy as CHALLENGE_POLICY" in nb_pkg
    print("  ok  挑战同阵刷关策略由 aoqi.challenges.challenge_policy 统一提供")


def _imports_aoqi_api_client(source: str) -> bool:
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.ImportFrom) and node.module == "aoqi.core":
            if any(alias.name == "api_client" for alias in node.names):
                return True
    return False


def test_scripts_import_api_client_statically():
    offenders = []
    for name in sorted(os.listdir(SCRIPTS)):
        if not name.endswith(".py"):
            continue
        source = open(os.path.join(SCRIPTS, name), encoding="utf-8").read()
        if re.search(r"(?:spec_from_file_location|load_module)\([^\n]*aoqi-api\.py", source):
            offenders.append(name)
    assert offenders == [], offenders
    for name in ("aoqi-activity.py", "aoqi-eternalbattlefield-shop.py", "aoqi-scan.py",
                 "aoqi-gui.py"):
        path = os.path.join(ROOT, "aoqi", "tools", "gui.py") if name == "aoqi-gui.py" else os.path.join(SCRIPTS, name)
        source = open(path, encoding="utf-8").read()
        assert _imports_aoqi_api_client(source), name
    ac_pkg = open(os.path.join(ROOT, "aoqi", "activity", "activity_config.py"), encoding="utf-8").read()
    assert "from aoqi.core import api_client" in ac_pkg
    evo_pkg = open(os.path.join(ROOT, "aoqi", "pet", "pet_evo.py"), encoding="utf-8").read()
    assert "from aoqi.core import api_client" in evo_pkg and "def load_api_module(" in evo_pkg
    print("  ok  脚本统一静态导入 aoqi.core.api_client，不再动态加载 aoqi-api.py")


def test_credentials_and_session_package_shared():
    from aoqi.core import credentials, session
    parsed = credentials.parse_callback_url(
        "https://account.100bt.com/qq/h5qqlogincallback.action?gameId=7&duoduoId=1&uuId=u&secretCode=s"
    )
    assert parsed and parsed["gameId"] == "7"
    assert credentials.callback_url(parsed).startswith(credentials.CB_URL)
    assert callable(session.ensure_session) and callable(session.acquire_use_lock)
    scan = open(os.path.join(SCRIPTS, "aoqi-scan.py"), encoding="utf-8").read()
    assert "def fetch_session_cookie(" not in scan and "def callback_url(" not in scan
    assert "credentials.fetch_session_cookie" in scan
    print("  ok  账号凭据/登录回调与共享会话核心由 aoqi.core.credentials、aoqi.core.session 统一提供")


def test_api_client_package_shared():
    from aoqi.core import api_client
    req = api_client.build_request("PetDataService", "getMyPets", [0, False])
    assert req["action"] == "call" and req["method"] == "getMyPets"
    assert api_client.AQLibClient().catalog_methods("PetDataService")
    script = open(os.path.join(SCRIPTS, "aoqi-api.py"), encoding="utf-8").read()
    assert "class AQLibClient" not in script and "def build_request(" not in script
    assert "from aoqi.core.api_client import *" in script
    assert "configure_runtime_loaders" in script
    assert "importlib" not in script and "spec_from_file_location" not in script
    print("  ok  接口客户端与页面桥接核心由 aoqi.core.api_client 统一提供，脚本仅保留 CLI 与加载器注入")


def test_pet_status_package_shared():
    from aoqi.pet import pet_status
    pack = pet_status.classify_instances([{"id": 1, "raceId": 10, "name": "甲", "bag": "pack"}])
    assert pack["availability"] == pet_status.PACK_READY
    wh = pet_status.classify_instances([{"id": 2, "raceId": 10, "name": "甲", "bag": "vip"}])
    assert wh["availability"] == pet_status.WAREHOUSE_NEEDS_RETRIEVE
    strat = open(os.path.join(ROOT, "aoqi", "challenges", "challenge_strategies.py"), encoding="utf-8").read()
    assert "from aoqi.pet import pet_status as PET_STATUS" in strat
    audit = open(os.path.join(SCRIPTS, "aoqi-lineup-audit.py"), encoding="utf-8").read()
    assert "from aoqi.pet import pet_status" in audit
    print("  ok  拥有精灵状态口径由 aoqi.pet.pet_status 统一提供")


def test_pet_acquire_package_shared():
    from aoqi.pet import pet_acquire
    assert callable(pet_acquire.load_pet_evo_config)
    assert callable(pet_acquire.resolve_pet_acquisition)
    scripts = [
        "aoqi-urc.py", "aoqi-reback-exchange-apply.py", "aoqi-daily.py", "aoqi-activity.py",
    ]
    for name in scripts:
        source = open(os.path.join(SCRIPTS, name), encoding="utf-8").read()
        if name == "aoqi-reback-exchange-apply.py":
            source = open(os.path.join(ROOT, "aoqi", "exchange", "reback_exchange_apply.py"), encoding="utf-8").read()
            assert "pet_acquire" in source, name
            continue
        if name == "aoqi-daily.py":
            source = open(os.path.join(ROOT, "aoqi", "exchange", "daily_core.py"), encoding="utf-8").read()
            assert "from aoqi.pet import pet_acquire" in source, name
            continue
        if name == "aoqi-activity.py":
            source = open(os.path.join(ROOT, "aoqi", "activity", "activity_core.py"), encoding="utf-8").read()
            assert "from aoqi.pet import pet_acquire" in source, name
            continue
        assert "from aoqi.pet import pet_acquire" in source, name
    support = open(os.path.join(ROOT, "aoqi", "shop", "shop_support.py"), encoding="utf-8").read()
    assert "from aoqi.core import op_guard" in support and "from aoqi.pet import pet_acquire" in support
    print("  ok  宠物获取与进化公共工具由 aoqi.pet.pet_acquire 统一提供")


def test_shop_support_package_shared():
    from aoqi.shop import shop_support
    assert shop_support.parse_cost("4:1359:119") == {"type": 4, "id": 1359, "num": 119}
    try:
        shop_support.parse_cost("bad")
    except shop_support.ShopConfigError as exc:
        assert "无法解析商品价格" in str(exc)
    else:
        raise AssertionError("非法价格必须拒绝")
    item = {"options": [{"ident": "petopen:1", "label": "测试精灵"}]}
    assert shop_support.resolve_option(item, "#1")[0] == item["options"][0]
    assert shop_support.resolve_option(item, "petopen:1")[0] == item["options"][0]
    assert shop_support.strict_count(None, "测试计数") == 0
    assert shop_support.strict_count("2", "测试计数") == 2
    assert shop_support._guard_path().endswith(os.path.join("scripts", "aoqi-op-guard.py"))
    moved = ("parse_cost", "resolve_option", "strict_count", "shop_pet_choice_meta",
             "shop_apply_pet_choice", "guard_check", "guard_step")
    for name in ("aoqi-eternalbattlefield-shop.py", "aoqi-league-shop.py", "aoqi-monthly-welfare.py"):
        source = open(os.path.join(SCRIPTS, name), encoding="utf-8").read()
        if name == "aoqi-monthly-welfare.py":
            source = open(os.path.join(ROOT, "aoqi", "events", "monthly_welfare.py"), encoding="utf-8").read()
        if name == "aoqi-league-shop.py":
            source = open(os.path.join(ROOT, "aoqi", "shop", "league_shop.py"), encoding="utf-8").read()
        assert "from aoqi.shop import shop_support" in source or "from aoqi.shop.shop_support import" in source, name
        assert "ConfigError = shop_support.ShopConfigError" in source, name
        for fn in moved:
            assert f"def {fn}(" not in source, (name, fn)
    print("  ok  商店共享解析/门禁/宠物串接由 aoqi.shop.shop_support 统一提供")



def test_scripts_import_write_utils_statically():
    scripts_dir = SCRIPTS
    offenders = []
    static_scripts = []
    for name in sorted(os.listdir(scripts_dir)):
        if not name.endswith(".py"):
            continue
        source = open(os.path.join(scripts_dir, name), encoding="utf-8").read()
        if ("_load_write_utils" in source or "def load_write_utils" in source
                or "aoqi-write-utils.py" in source):
            offenders.append(name)
        if "WRITE_UTILS" in source:
            static_scripts.append(name)
            assert "from aoqi.core import write_utils as WRITE_UTILS" in source, name
    assert not offenders, f"仍有脚本动态加载 write_utils：{offenders}"
    guard_core = open(os.path.join(ROOT, "aoqi", "core", "compliance_guard.py"), encoding="utf-8").read()
    assert "from . import write_utils as WRITE_UTILS" in guard_core
    assert "aoqi-inventory.py" in static_scripts
    print("  ok  脚本统一静态导入 aoqi.core.write_utils，无动态加载包装")

def test_legacy_compat_script_wrappers_removed():
    legacy = (
        "aoqi-write-utils.py", "aoqi-challenge-policy.py", "aoqi-cultivation-policy.py",
        "aoqi-exchange-policy.py", "aoqi-spirits-index.py", "aoqi-pet-acquire-utils.py",
        "aoqi-pet-status-utils.py", "aoqi-local-confirm-gate.py",
    )
    for name in legacy:
        assert not os.path.exists(os.path.join(SCRIPTS, name)), name
    for base in (SCRIPTS, os.path.join(ROOT, "sim")):
        for name in sorted(os.listdir(base)):
            if not name.endswith(".py"):
                continue
            source = open(os.path.join(base, name), encoding="utf-8").read()
            for legacy_name in legacy:
                assert legacy_name not in source, (name, legacy_name)
    print("  ok  旧公共模块脚本兼容入口已移除，脚本与模拟器不再引用")


def test_package_has_no_dynamic_loader():
    pkg_dir = os.path.join(ROOT, "aoqi")
    files = []
    for base, _dirs, names in os.walk(pkg_dir):
        for name in names:
            if name.endswith(".py"):
                files.append(os.path.relpath(os.path.join(base, name), pkg_dir))
    assert os.path.join("core", "paths.py") in files and os.path.join("core", "state.py") in files and os.path.join("domain", "daily_select.py") in files
    for rel in files:
        source = open(os.path.join(pkg_dir, rel), encoding="utf-8").read()
        assert "importlib" not in source
        assert "spec_from_file_location" not in source
    makefile = open(os.path.join(ROOT, "Makefile"), encoding="utf-8").read()
    assert "$(wildcard tests/test_*.py)" in makefile
    print("  ok  公共包无动态加载且 Makefile 自动发现测试")



def test_op_guard_package_shared():
    from aoqi.core import op_guard
    src = open(os.path.join(SCRIPTS, "aoqi-op-guard.py"), encoding="utf-8").read()
    assert "from aoqi.core.op_guard import *" in src and "def validate_task(" not in src
    challenge_pkg = open(os.path.join(ROOT, "aoqi", "challenges", "challenge.py"), encoding="utf-8").read()
    assert "from aoqi.core import api_client, op_guard" in challenge_pkg
    assert "spec_from_file_location" not in challenge_pkg
    challenge = open(os.path.join(SCRIPTS, "aoqi-challenge.py"), encoding="utf-8").read()
    assert "from aoqi.challenges.challenge import *" in challenge and "def validate_guard_task(" not in challenge
    pkg = open(os.path.join(ROOT, "aoqi", "core", "op_guard.py"), encoding="utf-8").read()
    assert "importlib" not in pkg and "spec_from_file_location" not in pkg
    assert hasattr(op_guard, "validate_task") and hasattr(op_guard, "validate_exchange_confirmation")
    print("  ok  操作门禁核心由 aoqi.core.op_guard 统一提供，CLI/挑战脚本静态复用")

def test_preclaim_and_pet_matching_package_shared():
    import re

    from aoqi.exchange import preclaim
    from aoqi.pet import pet_matching
    assert callable(pet_matching.match_pets) and callable(preclaim.refresh_owned_from_snapshot)
    pkg = open(os.path.join(ROOT, "aoqi", "exchange", "preclaim.py"), encoding="utf-8").read()
    match_pkg = open(os.path.join(ROOT, "aoqi", "pet", "pet_matching.py"), encoding="utf-8").read()
    assert "importlib" not in pkg and "spec_from_file_location" not in pkg
    assert "importlib" not in match_pkg and "spec_from_file_location" not in match_pkg
    assert "pet_matching.match_pets(pets)" in pkg
    scan = open(os.path.join(SCRIPTS, "aoqi-scan.py"), encoding="utf-8").read()
    assert "pet_matching" in scan and "from aoqi.pet import pet_matching" in scan
    consumers = [
        "aoqi-urc.py", "aoqi-vipdiamond-events.py", "aoqi-daily.py", "aoqi-activity.py",
        "aoqi-claim-apply.py", "aoqi-reback-exchange-apply.py", "aoqi-qualifying-shop.py",
        "aoqi-monthly-welfare.py",
        "aoqi-league-shop.py", "aoqi-eternalbattlefield-shop.py",
    ]
    for name in consumers:
        source = open(os.path.join(SCRIPTS, name), encoding="utf-8").read()
        if name == "aoqi-reback-exchange-apply.py":
            source = open(os.path.join(ROOT, "aoqi", "exchange", "reback_exchange_apply.py"), encoding="utf-8").read()
        assert "preclaim" in source, name
        assert not re.search(r"(?:spec_from_file_location|_load_module|load_module)\([^\n]*aoqi-preclaim-refresh", source), name
        assert not re.search(r"path\s*=\s*os\.path\.join\([^\n]*aoqi-preclaim-refresh\.py", source), name
    evo_pkg = open(os.path.join(ROOT, "aoqi", "pet", "pet_evo.py"), encoding="utf-8").read()
    assert "from aoqi.core import api_client" in evo_pkg and "from aoqi.exchange import preclaim" in evo_pkg and "importlib" not in evo_pkg
    wrapper = open(os.path.join(SCRIPTS, "aoqi-preclaim-refresh.py"), encoding="utf-8").read()
    assert "from aoqi.exchange.preclaim import *" in wrapper and "def refresh_owned_from_snapshot(" not in wrapper
    pet_move_pkg = open(os.path.join(ROOT, "aoqi", "pet", "pet_move.py"), encoding="utf-8").read()
    assert "from aoqi.core import api_client" in pet_move_pkg and "from aoqi.exchange import preclaim" in pet_move_pkg
    print("  ok  拥有精灵刷新与图鉴匹配由 aoqi.exchange.preclaim/aoqi.pet.pet_matching 统一提供，调用脚本静态导入")

def test_claim_check_package_shared():
    import re

    from aoqi.exchange import claim_check
    assert callable(claim_check.evaluate_candidate) and callable(claim_check.main)
    pkg = open(os.path.join(ROOT, "aoqi", "exchange", "claim_check.py"), encoding="utf-8").read()
    assert "importlib" not in pkg and "spec_from_file_location" not in pkg
    wrapper = open(os.path.join(SCRIPTS, "aoqi-claim-check.py"), encoding="utf-8").read()
    assert "from aoqi.exchange.claim_check import *" in wrapper and "def evaluate_candidate(" not in wrapper
    consumers = [
        "aoqi-claim-apply.py", "aoqi-reback-exchange-apply.py", "aoqi-qualifying-shop.py",
        "aoqi-pet-dict.py", "aoqi-monthly-welfare.py", "aoqi-league-shop.py",
        "aoqi-eternalbattlefield-shop.py",
    ]
    for name in consumers:
        source = open(os.path.join(SCRIPTS, name), encoding="utf-8").read()
        if name == "aoqi-reback-exchange-apply.py":
            source = open(os.path.join(ROOT, "aoqi", "exchange", "reback_exchange_apply.py"), encoding="utf-8").read()
        assert "claim_check" in source, name
        assert not re.search(r"(?:spec_from_file_location|load_module)\([^\n]*aoqi_claim_check_for", source), name
        assert not re.search(r"path\s*=\s*os\.path\.join\([^\n]*aoqi-claim-check\.py", source), name
    print("  ok  领取状态只读核验由 aoqi.exchange.claim_check 统一提供，调用脚本静态导入")

def test_challenge_strategies_package_shared():
    from aoqi.challenges import challenge_strategies
    assert callable(challenge_strategies.build_query_js)
    assert challenge_strategies.CMD_STRATEGY == "1036_1"
    pkg = open(os.path.join(ROOT, "aoqi", "challenges", "challenge_strategies.py"), encoding="utf-8").read()
    assert "importlib" not in pkg and "spec_from_file_location" not in pkg
    wrapper = open(os.path.join(SCRIPTS, "aoqi-challenge-strategies.py"), encoding="utf-8").read()
    assert "from aoqi.challenges.challenge_strategies import *" in wrapper and "def build_query_js(" not in wrapper
    nb_pkg = open(os.path.join(ROOT, "aoqi", "newbie", "newbietraining.py"), encoding="utf-8").read()
    assert "challenge_strategies" in nb_pkg
    loop_src = open(os.path.join(SCRIPTS, "aoqi-newbietraining-loop.py"), encoding="utf-8").read()
    assert "challenge_strategies" in loop_src
    assert "aoqi_challenge_strategies_for_newbie" not in nb_pkg
    assert "aoqi_challenge_strategies_loop" not in loop_src
    print("  ok  官方通用挑战攻略 1036_1 核验由 aoqi.challenges.challenge_strategies 统一提供，入口脚本静态导入")

def test_cultivate_pareto_package_shared():
    import re

    from aoqi.cultivation import cultivate_pareto
    assert callable(cultivate_pareto.analyze) and callable(cultivate_pareto.state_freshness)
    pkg = open(os.path.join(ROOT, "aoqi", "cultivation", "cultivate_pareto.py"), encoding="utf-8").read()
    assert "importlib" not in pkg and "spec_from_file_location" not in pkg
    wrapper = open(os.path.join(SCRIPTS, "aoqi-cultivate-pareto.py"), encoding="utf-8").read()
    assert "from aoqi.cultivation.cultivate_pareto import *" in wrapper and "def analyze(" not in wrapper
    consumers = {
        "aoqi-cultivate-unload.py": "aoqi_cultivate_unload_pareto",
        "aoqi-cultivate-pareto-auto.py": "aoqi_cultivate_auto_pareto",
    }
    for name, old_tok in consumers.items():
        source = open(os.path.join(SCRIPTS, name), encoding="utf-8").read()
        pkg_name = "cultivation/cultivate_unload.py" if "unload" in name else "cultivation/cultivate_pareto_auto.py"
        pkg_source = open(os.path.join(ROOT, "aoqi", pkg_name), encoding="utf-8").read()
        assert "cultivate_pareto" in pkg_source, pkg_name
        assert old_tok not in source, name
        assert not re.search(r"(?:load_mod|_load_module|spec_from_file_location)\([^\n]*aoqi-cultivate-pareto", source), name
    bridge_pkg = open(os.path.join(ROOT, "aoqi", "challenges", "challenge_bridge.py"), encoding="utf-8").read()
    assert "from ..cultivation import cultivate_pareto" in bridge_pkg and "aoqi_cultivate_pareto_for_challenge_bridge" not in bridge_pkg
    print("  ok  帕累托培养分析与进化链口径由 aoqi.cultivation.cultivate_pareto 统一提供，调用脚本静态导入")

def test_challenge_bridge_package_shared():
    from aoqi.challenges import challenge_bridge
    assert callable(challenge_bridge.build_plan) and callable(challenge_bridge.load_pareto_module)
    pkg = open(os.path.join(ROOT, "aoqi", "challenges", "challenge_bridge.py"), encoding="utf-8").read()
    assert "importlib" not in pkg and "spec_from_file_location" not in pkg
    assert "from ..cultivation import cultivate_pareto" in pkg
    wrapper = open(os.path.join(SCRIPTS, "aoqi-challenge-bridge.py"), encoding="utf-8").read()
    assert "from aoqi.challenges.challenge_bridge import *" in wrapper and "def build_plan(" not in wrapper
    loop = open(os.path.join(SCRIPTS, "aoqi-newbietraining-loop.py"), encoding="utf-8").read()
    assert "challenge_bridge" in loop and "aoqi_challenge_bridge_loop" not in loop
    print("  ok  挑战-培养只读桥接由 aoqi.challenges.challenge_bridge 统一提供，循环脚本静态导入")

def test_pet_move_package_shared():
    from aoqi.pet import pet_move
    assert callable(pet_move.build_move_js) and callable(pet_move.verify_after)
    pkg = open(os.path.join(ROOT, "aoqi", "pet", "pet_move.py"), encoding="utf-8").read()
    assert "importlib" not in pkg and "spec_from_file_location" not in pkg
    assert "from aoqi.core import api_client" in pkg and "from aoqi.exchange import preclaim" in pkg
    wrapper = open(os.path.join(SCRIPTS, "aoqi-pet-move.py"), encoding="utf-8").read()
    assert "from aoqi.pet.pet_move import *" in wrapper and "def build_move_js(" not in wrapper
    loop = open(os.path.join(SCRIPTS, "aoqi-newbietraining-loop.py"), encoding="utf-8").read()
    assert "pet_move" in loop and "aoqi_pet_move_loop" not in loop
    print("  ok  背包/仓库精灵转移由 aoqi.pet.pet_move 统一提供，循环脚本静态导入")

def test_service_content_package_shared():
    from aoqi.tools import service_content
    assert callable(service_content.load_catalog) and callable(service_content.main)
    pkg = open(os.path.join(ROOT, "aoqi", "tools", "service_content.py"), encoding="utf-8").read()
    assert "importlib" not in pkg and "spec_from_file_location" not in pkg
    assert "from aoqi.core import api_client, op_guard" in pkg
    assert "subprocess" not in pkg
    wrapper = open(os.path.join(SCRIPTS, "aoqi-service-content.py"), encoding="utf-8").read()
    assert "from aoqi.tools.service_content import *" in wrapper and "def load_catalog(" not in wrapper
    sync = open(os.path.join(SCRIPTS, "aoqi-service-policy-sync.py"), encoding="utf-8").read()
    assert "from aoqi.tools import service_content as SC" in sync and "aoqi_service_content_for_policy_sync" not in sync
    print("  ok  未引用 AQLib 服务统一包装由 aoqi.tools.service_content 统一提供，策略同步脚本静态导入")

def test_challenge_candidates_package_shared():
    from aoqi.challenges import challenge_candidates as cc
    assert callable(cc.build_candidates) and callable(cc.main)
    pkg = open(os.path.join(ROOT, "aoqi", "challenges", "challenge_candidates.py"), encoding="utf-8").read()
    assert "importlib" not in pkg and "spec_from_file_location" not in pkg
    assert "from aoqi.cultivation import cultivation_policy as POLICY" in pkg
    assert "from aoqi.lineup import spirits_index as SPIRITS_INDEX" in pkg
    wrapper = open(os.path.join(SCRIPTS, "aoqi-challenge-candidates.py"), encoding="utf-8").read()
    assert "from aoqi.challenges.challenge_candidates import *" in wrapper and "def build_candidates(" not in wrapper
    for name in ("aoqi-pet-dict.py", "export_challenge_pool.py"):
        src = open(os.path.join(SCRIPTS, name), encoding="utf-8").read()
        assert "from aoqi.challenges import challenge_candidates" in src
        assert "aoqi-challenge-candidates.py" not in re.sub(r'"""[\s\S]*?"""', "", src)
        assert "spec_from_file_location" not in src
    pet_src = open(os.path.join(SCRIPTS, "aoqi-pet-dict.py"), encoding="utf-8").read()
    assert "def load_module(" not in pet_src
    print("  ok  挑战候选收益排序由 aoqi.challenges.challenge_candidates 统一提供，调用脚本静态导入")

def test_pet_evo_package_shared():
    from aoqi.pet import pet_evo
    assert callable(pet_evo.plan_evolve) and callable(pet_evo.main)
    pkg = open(os.path.join(ROOT, "aoqi", "pet", "pet_evo.py"), encoding="utf-8").read()
    assert "importlib" not in pkg and "spec_from_file_location" not in pkg
    wrapper = open(os.path.join(SCRIPTS, "aoqi-pet-evo.py"), encoding="utf-8").read()
    assert "from aoqi.pet.pet_evo import *" in wrapper and "def plan_evolve(" not in wrapper
    daily = open(os.path.join(SCRIPTS, "aoqi-daily.py"), encoding="utf-8").read()
    daily_core = open(os.path.join(ROOT, "aoqi", "exchange", "daily_core.py"), encoding="utf-8").read()
    assert "from aoqi.pet import pet_evo" in daily_core
    assert "aoqi-pet-evo.py" not in re.sub(r'"""[\s\S]*?"""', "", daily)
    assert "spec_from_file_location" not in daily and "spec_from_file_location" not in daily_core
    print("  ok  精灵进化包装由 aoqi.pet.pet_evo 统一提供，每日脚本静态导入")

def test_no_dead_dynamic_loaders():
    import ast
    offenders = []
    for name in sorted(os.listdir(SCRIPTS)):
        if not name.endswith(".py"):
            continue
        path = os.path.join(SCRIPTS, name)
        source = open(path, encoding="utf-8").read()
        tree = ast.parse(source)
        called = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)}
        called |= {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute) and isinstance(n.ctx, ast.Load)}
        for node in tree.body:
            if not isinstance(node, ast.FunctionDef) or not re.fullmatch(r"_?load_(?:module|mod)", node.name):
                continue
            seg = ast.get_source_segment(source, node) or ""
            if "spec_from_file_location" in seg and node.name not in called:
                offenders.append(f"{name}:{node.name}")
    assert offenders == [], offenders
    print("  ok  脚本不存在零调用的动态加载器残留")

def test_affix_and_owned_contracts_package_shared():
    from aoqi.core import owned_contracts
    from aoqi.tools import affix
    assert affix.affix_info(4)["desc"].startswith("暴击率")
    assert callable(owned_contracts.load_owned_contracts)
    for pkgname in ("affix", "owned_contracts"):
        rel = os.path.join("tools", pkgname + ".py") if pkgname == "affix" else os.path.join("core", pkgname + ".py")
        mod_prefix = "aoqi.tools" if pkgname == "affix" else "aoqi.core"
        src = open(os.path.join(ROOT, "aoqi", rel), encoding="utf-8").read()
        assert "importlib" not in src and "spec_from_file_location" not in src
        wrapper = open(os.path.join(ROOT, "sim", pkgname + ".py"), encoding="utf-8").read()
        assert f"from {mod_prefix}.{pkgname} import *" in wrapper
    lcw = open(os.path.join(SCRIPTS, "aoqi-lingchuwen.py"), encoding="utf-8").read()
    assert "from aoqi.tools import affix as AFFIX" in lcw and "from aoqi.core import owned_contracts as OWNED_CONTRACTS" in lcw
    assert "aoqi_affix_lcw" not in lcw and "owned_contracts_lcw" not in lcw
    loop = open(os.path.join(SCRIPTS, "aoqi-lingchuwen-loop.py"), encoding="utf-8").read()
    assert "from aoqi.core import owned_contracts" in loop and "owned_contracts_lcw_loop" not in loop
    assert "spec_from_file_location" not in loop
    assert "from aoqi.newbie.lingchuwen_loop import (" in loop and len(loop.splitlines()) < 80
    loop_pkg = open(os.path.join(ROOT, "aoqi", "newbie", "lingchuwen_loop.py"), encoding="utf-8").read()
    assert "def run_loop(" in loop_pkg and "importlib" not in loop_pkg
    assert len(loop_pkg.splitlines()) < 640
    print("  ok  百变阵加成与拥有契约关系由 aoqi.tools.affix/aoqi.core.owned_contracts 统一提供，灵初问脚本静态导入")

def test_challenge_execution_package_shared():
    from aoqi.challenges import challenge
    assert callable(challenge.validate_plan) and callable(challenge.main)
    pkg = open(os.path.join(ROOT, "aoqi", "challenges", "challenge.py"), encoding="utf-8").read()
    assert "importlib" not in pkg and "spec_from_file_location" not in pkg
    wrapper = open(os.path.join(SCRIPTS, "aoqi-challenge.py"), encoding="utf-8").read()
    assert "from aoqi.challenges.challenge import *" in wrapper and "def validate_plan(" not in wrapper
    for name, marker in (("aoqi-qualifying.py", "challenge as CHALLENGE"),
                         ("aoqi-newbietraining-loop.py", "challenge as CHALLENGE")):
        path = os.path.join(ROOT, "aoqi", "events", "qualifying.py") if name == "aoqi-qualifying.py" else os.path.join(SCRIPTS, name)
        src = open(path, encoding="utf-8").read()
        assert marker in src, name
        assert "aoqi_challenge_for_" not in src, name
    nb_pkg = open(os.path.join(ROOT, "aoqi", "newbie", "newbietraining.py"), encoding="utf-8").read()
    assert "from ..challenges import challenge as CHALLENGE" in nb_pkg
    assert "aoqi_challenge_for_" not in nb_pkg
    print("  ok  单次挑战执行与战报解析由 aoqi.challenges.challenge 统一提供，调用脚本静态导入")

def test_scan_helpers_reused_without_dynamic_loading():
    for name in ("aoqi-sim-profile.py", "aoqi-gui.py", "fetch_h5_pet.py"):
        src = open(os.path.join(SCRIPTS, name), encoding="utf-8").read()
        assert "spec_from_file_location" not in src, name
        assert "importlib" not in src, name
    profile = open(os.path.join(ROOT, "aoqi", "tools", "sim_profile.py"), encoding="utf-8").read()
    assert "pet_matching.make_pet_sid_resolver" in profile
    gui = open(os.path.join(ROOT, "aoqi", "tools", "gui.py"), encoding="utf-8").read()
    assert "credentials.load_account_for_login_dir" in gui
    fetch = open(os.path.join(SCRIPTS, "fetch_h5_pet.py"), encoding="utf-8").read()
    assert "credentials.load_account_for_login_dir" in fetch and "api.launch_game_page" in fetch
    print("  ok  扫描辅助能力由 aoqi.pet.pet_matching/aoqi.core.credentials 静态复用，不再动态加载 scan")

def test_newbietraining_fallback_package_shared():
    from aoqi.newbie import newbietraining_fallback as fb
    assert callable(fb.run_fallback) and callable(fb.main)
    pkg = open(os.path.join(ROOT, "aoqi", "newbie", "newbietraining_fallback.py"), encoding="utf-8").read()
    infer = open(os.path.join(ROOT, "aoqi", "newbie", "newbietraining_battle_infer.py"), encoding="utf-8").read()
    assert "importlib" not in pkg and "spec_from_file_location" not in pkg
    assert "pet_matching.make_pet_sid_resolver" in pkg
    assert "from sim import replay_gate" not in infer and "import replay_gate as replay_gate_mod" in infer
    assert "from aoqi.newbie.newbietraining_fallback" not in infer
    assert "def build_model_name_map(" not in pkg and "def observe_first_actions(" not in pkg
    assert "build_model_name_map," in pkg and "observe_first_actions," in pkg
    wrapper = open(os.path.join(SCRIPTS, "aoqi-newbietraining-fallback.py"), encoding="utf-8").read()
    assert "from aoqi.newbie.newbietraining_fallback import *" in wrapper and "def run_fallback(" not in wrapper
    lcw = open(os.path.join(SCRIPTS, "aoqi-lingchuwen.py"), encoding="utf-8").read()
    assert "from aoqi.newbie import newbietraining_fallback as NEWBIE_FALLBACK" in lcw
    assert "newbietraining_fallback_lcw" not in lcw and "importlib" not in lcw
    print("  ok  逐梦失败本地回退由 aoqi.newbie.newbietraining_fallback 统一提供，战报反推无循环依赖")

def test_newbietraining_auto_package_shared():
    from aoqi.newbie import newbietraining as nb
    from aoqi.newbie import newbietraining_auto as na
    assert callable(nb.run_auto_challenge) and nb.run_auto_challenge is na.run_auto_challenge
    auto_src = open(os.path.join(ROOT, "aoqi", "newbie", "newbietraining_auto.py"), encoding="utf-8").read()
    assert "importlib" not in auto_src and "spec_from_file_location" not in auto_src
    assert "def _nb(" not in auto_src and "def build_js(" not in auto_src and "from aoqi import newbietraining" not in auto_src
    assert "from aoqi.newbie.newbietraining_js import build_action, build_formation_js, build_js" in auto_src
    assert "from aoqi.newbie.newbietraining_protocol import" in auto_src
    assert "def run_auto_challenge(" in auto_src and len(auto_src.splitlines()) < 680
    pkg = open(os.path.join(ROOT, "aoqi", "newbie", "newbietraining.py"), encoding="utf-8").read()
    assert "from aoqi.newbie.newbietraining_auto import run_auto_challenge" in pkg
    assert "def run_auto_challenge(" not in pkg and len(pkg.splitlines()) < 1500
    print("  ok  逐梦之途自动挑战循环静态依赖公共模块，入口无代理壳")

def test_reback_exchange_package_shared():
    from aoqi.exchange import reback_exchange as rx
    assert rx.REBACK_EXCHANGE_SHOP_ID == 11
    assert len(rx.REBACK_EXCHANGE_PETS_LV4) >= 30 and len(rx.REBACK_EXCHANGE_GOODS_LV4) >= 9
    day = rx.annotate_exchange_offer({
        "name": "[灵初]玄秘洞微·玄皇", "exchangeType": "PetGain", "raceId": 7011}, set())
    assert day["obtainableNow"] is True
    plan_src = open(os.path.join(SCRIPTS, "aoqi-reback-exchange-plan.py"), encoding="utf-8").read()
    assert "spec_from_file_location" not in plan_src and "importlib" not in plan_src
    assert "from aoqi.exchange.reback_exchange import" in plan_src
    cfg_src = open(os.path.join(SCRIPTS, "aoqi-activity-config.py"), encoding="utf-8").read()
    assert "spec_from_file_location" not in cfg_src and "importlib" not in cfg_src
    assert "from aoqi.activity.activity_config import *" in cfg_src
    act = open(os.path.join(SCRIPTS, "aoqi-activity.py"), encoding="utf-8").read()
    assert "from aoqi.exchange.reback_exchange import" in act
    print("  ok  回归兑换静态表与获取标注由 aoqi.exchange.reback_exchange 统一提供，规划/配置脚本静态导入")

def test_newbietraining_package_shared():
    from aoqi.newbie import newbietraining as nb
    from aoqi.newbie import newbietraining_config as cfg
    from aoqi.newbie import newbietraining_direct_failure as df
    from aoqi.newbie import newbietraining_formation as form
    from aoqi.newbie import newbietraining_js as js
    assert nb.ACTIVITY_NAME == "newbietraining" and nb.ACT_ID == 5545
    assert callable(nb.build_js) and callable(nb.build_formation_js)
    assert nb.CMD_GET_INFO == cfg.CMD_GET_INFO and nb.ConfigError is cfg.ConfigError
    assert nb.map_progress is cfg.map_progress and nb.map_node_list is cfg.map_node_list
    assert nb.build_js is js.build_js and nb.build_action is js.build_action
    assert nb.build_enemy_team_js is js.build_enemy_team_js and nb.build_set_formation_result is form.build_set_formation_result
    assert nb.validate_formation_contracts is form.validate_formation_contracts
    assert nb.MAX_FORMATION_ACTIVE_SLOTS == form.MAX_FORMATION_ACTIVE_SLOTS
    assert nb.derive_direct_failure_context is df.derive_direct_failure_context
    assert nb.run_direct_failure_fallback is df.run_direct_failure_fallback
    for mod in (cfg, df, form, js):
        src = open(mod.__file__, encoding="utf-8").read()
        assert "importlib" not in src and "spec_from_file_location" not in src, mod.__name__
    pkg = open(os.path.join(ROOT, "aoqi", "newbie", "newbietraining.py"), encoding="utf-8").read()
    assert "importlib" not in pkg and "spec_from_file_location" not in pkg
    assert "from .newbietraining_config import" in pkg and "from .newbietraining_js import" in pkg
    assert "from .newbietraining_formation import" in pkg and "from .newbietraining_direct_failure import" in pkg
    assert len(pkg.splitlines()) < 2000
    wrapper = open(os.path.join(SCRIPTS, "aoqi-newbietraining.py"), encoding="utf-8").read()
    assert "from aoqi.newbie.newbietraining import *" in wrapper and "def build_js(" not in wrapper
    loop = open(os.path.join(SCRIPTS, "aoqi-newbietraining-loop.py"), encoding="utf-8").read()
    assert "from aoqi.newbie import newbietraining as NEWBIETRAINING" in loop
    assert "aoqi_newbietraining_loop_bt" not in loop and "importlib" not in loop
    print("  ok  逐梦之途包装核心由 aoqi.newbie.newbietraining 统一提供，闭环脚本静态导入")

def test_newbietraining_loop_core_package_shared():
    from aoqi.newbie import newbietraining_loop as nbl
    assert callable(nbl.resolve_summon_pair) and callable(nbl.map_sids_to_pet_ids)
    assert callable(nbl.solve_cache_key) and callable(nbl.build_parser)
    pkg_src = open(os.path.join(ROOT, "aoqi", "newbie", "newbietraining_loop.py"), encoding="utf-8").read()
    assert "importlib" not in pkg_src and "spec_from_file_location" not in pkg_src
    assert len(pkg_src.splitlines()) < 520
    script = open(os.path.join(SCRIPTS, "aoqi-newbietraining-loop.py"), encoding="utf-8").read()
    assert "from aoqi.newbie.newbietraining_loop import (" in script and "def run_loop(" in script
    assert "def resolve_summon_pair(" not in script and "def build_parser(" not in script
    assert len(script.splitlines()) < 700
    print("  ok  逐梦之途闭环工具/候选池阵容转换/摘要与参数解析由 aoqi.newbie.newbietraining_loop 统一提供，脚本保留 loader/门禁包装/主流程")

def test_newbietraining_loop_runner_and_battle_infer_shared():
    from aoqi.newbie import newbietraining_battle_infer as bi
    from aoqi.newbie import newbietraining_errors as err
    from aoqi.newbie import newbietraining_loop_runner as runner
    assert callable(runner.run_loop) and callable(bi.infer_enemy_build_from_battle_log)
    assert callable(bi.align_enemy_panel_life_with_battle_start) and issubclass(err.FallbackError, Exception)
    loop_script = open(os.path.join(SCRIPTS, "aoqi-newbietraining-loop.py"), encoding="utf-8").read()
    assert "from aoqi.newbie.newbietraining_loop_runner import run_loop as _run_loop" in loop_script
    assert "run_cmd=run_cmd" in loop_script and len(loop_script.splitlines()) < 220
    fb = open(os.path.join(ROOT, "aoqi", "newbie", "newbietraining_fallback.py"), encoding="utf-8").read()
    infer = open(os.path.join(ROOT, "aoqi", "newbie", "newbietraining_battle_infer.py"), encoding="utf-8").read()
    assert "from aoqi.newbie.newbietraining_battle_infer import (" in fb
    assert "importlib" not in infer and "spec_from_file_location" not in infer
    assert len(fb.splitlines()) < 1400 and len(infer.splitlines()) < 820
    print("  ok  逐梦闭环主循环与战报反推分别由 newbietraining_loop_runner/battle_infer 提供，入口保留注入与再导出")

def test_scan_core_package_shared():
    from aoqi.scan import core as sc
    assert isinstance(sc.SCAN_JS, str) and "__PET_DATA_HELPERS__" in sc.SCAN_JS
    assert callable(sc.normalize_panel) and callable(sc.load_known_panels)
    assert sc.parse_needs("all") == ["owned", "pool", "panels", "cards"]
    pkg_src = open(os.path.join(ROOT, "aoqi", "scan", "core.py"), encoding="utf-8").read()
    assert "importlib" not in pkg_src and "spec_from_file_location" not in pkg_src
    assert len(pkg_src.splitlines()) < 450
    script = open(os.path.join(SCRIPTS, "aoqi-scan.py"), encoding="utf-8").read()
    assert "from aoqi.scan.core import (" in script and "def main()" in script
    assert "SCAN_JS = r\"\"\"" not in script and len(script.splitlines()) < 800
    print("  ok  账号扫描 JS 模板与缓存/面板解析由 aoqi.scan.core 统一提供，脚本保留凭据会话/索引读取与 CLI")

def test_multiform_core_package_shared():
    from aoqi.lineup import multiform as mf
    assert callable(mf.build_read_js) and callable(mf.make_switch_plan)
    assert callable(mf.parse_view_pet) and callable(mf.run_main)
    pkg_src = open(os.path.join(ROOT, "aoqi", "lineup", "multiform.py"), encoding="utf-8").read()
    assert "importlib" not in pkg_src and "spec_from_file_location" not in pkg_src
    assert len(pkg_src.splitlines()) < 600
    script = open(os.path.join(SCRIPTS, "aoqi-multiform.py"), encoding="utf-8").read()
    assert "from aoqi.lineup.multiform import (" in script and "def load_api_module(" in script
    assert "def main(" in script and "def make_switch_plan(" not in script
    assert len(script.splitlines()) < 120
    print("  ok  精灵多形态协议/状态归一/切换计划/CLI 由 aoqi.lineup.multiform 统一提供，脚本保留可注入 API 入口与薄包装")

def test_vipgift_core_package_shared():
    from aoqi.events import vipgift as vg
    assert callable(vg.gift_ids_for_level) and callable(vg.build_read_js)
    assert callable(vg.make_claim_plan) and callable(vg.run_main)
    pkg_src = open(os.path.join(ROOT, "aoqi", "events", "vipgift.py"), encoding="utf-8").read()
    assert "importlib" not in pkg_src and "spec_from_file_location" not in pkg_src
    assert len(pkg_src.splitlines()) < 600
    script = open(os.path.join(SCRIPTS, "aoqi-vipgift.py"), encoding="utf-8").read()
    assert "from aoqi.events.vipgift import (" in script and "def load_api_module(" in script
    assert "def main(" in script and "def make_claim_plan(" not in script
    assert len(script.splitlines()) < 120
    print("  ok  VIP 周/月礼包协议/状态/计划/CLI 由 aoqi.events.vipgift 统一提供，脚本保留可注入 API 入口与薄包装")

def test_formation_core_package_shared():
    from aoqi.lineup import formation as fm
    assert callable(fm.build_read_js) and callable(fm.make_switch_plan)
    assert callable(fm.verify_rename) and callable(fm.run_main)
    pkg_src = open(os.path.join(ROOT, "aoqi", "lineup", "formation.py"), encoding="utf-8").read()
    assert "importlib" not in pkg_src and "spec_from_file_location" not in pkg_src
    assert len(pkg_src.splitlines()) < 580
    script = open(os.path.join(SCRIPTS, "aoqi-formation.py"), encoding="utf-8").read()
    assert "from aoqi.lineup.formation import (" in script and "def load_api_module(" in script
    assert "def main(" in script and "def make_switch_plan(" not in script
    assert len(script.splitlines()) < 120
    print("  ok  阵型方案协议/状态/切换改名计划/CLI 由 aoqi.lineup.formation 统一提供，脚本保留可注入 API 入口与薄包装")

def test_activity_core_package_shared():
    from aoqi.activity import activity_core as ac
    assert callable(ac.summarize) and callable(ac.build_activity_js)
    assert callable(ac.build_select_config) and callable(ac.build_xnb_pass_select_config)
    pkg_src = open(os.path.join(ROOT, "aoqi", "activity", "activity_core.py"), encoding="utf-8").read()
    assert "importlib" not in pkg_src and "spec_from_file_location" not in pkg_src
    assert len(pkg_src.splitlines()) < 1600
    script = open(os.path.join(SCRIPTS, "aoqi-activity.py"), encoding="utf-8").read()
    assert "from aoqi.activity.activity_core import (" in script and "def main(" in script
    assert "def summarize(" not in script and len(script.splitlines()) < 600
    assert "def _parse_qjfk_pet_pool(" not in script and "\n_enrich_qjfk_pet_pool()" not in script
    assert "REBACK_TASK_RULES_LV4 =" not in script and "QJFK_REWARDS = [" not in script
    assert "def build_qjfk_select_config(" not in script and "def _enrich_qjfk_pet_pool(" not in script
    assert "def qjfk_pet_evo_entry(" not in script and len(script.splitlines()) < 240
    print("  ok  活动汇总/领取 JS/选择契约配置核心由 aoqi.activity.activity_core 统一提供，脚本保留静态入口与 CLI")

def test_activity_cli_package_shared():
    from aoqi.cli import activity_cli as acl
    assert callable(acl.run_main) and acl.SUPPORTED[0] == "fiveday"
    src = open(os.path.join(ROOT, "aoqi", "cli", "activity_cli.py"), encoding="utf-8").read()
    assert "importlib" not in src and "spec_from_file_location" not in src
    assert "def run_main(" in src and len(src.splitlines()) < 260
    act = open(os.path.join(SCRIPTS, "aoqi-activity.py"), encoding="utf-8").read()
    assert "from aoqi.cli.activity_cli import run_main" in act and "def build_qjfk_select_config(" not in act
    assert "build_qjfk_select_config," in act
    assert "load_api=load_api_module" in act and "build_qjfk_select_config=build_qjfk_select_config" in act
    assert "ap = argparse.ArgumentParser" not in act and len(act.splitlines()) < 400
    print("  ok  活动 CLI 主流程由 aoqi.cli.activity_cli 提供，脚本保留可注入 loader/QJFK 入口与薄包装")

def test_activity_data_package_shared():
    from aoqi.activity import activity_data as ad
    assert len(ad.FDG_TASKS) == 50 and len(ad.AQSTAR_CONFIG) >= 40
    assert len(ad.ACTIVITY_JS_TEMPLATE) > 100000
    from aoqi.activity import activity_templates as at
    assert ad.ACTIVITY_JS_TEMPLATE is at.ACTIVITY_JS_TEMPLATE
    data_src = open(os.path.join(ROOT, "aoqi", "activity", "activity_data.py"), encoding="utf-8").read()
    tpl_src = open(os.path.join(ROOT, "aoqi", "activity", "activity_templates.py"), encoding="utf-8").read()
    assert "importlib" not in data_src and "spec_from_file_location" not in data_src
    assert "importlib" not in tpl_src and "spec_from_file_location" not in tpl_src
    assert "from aoqi.activity.activity_templates import ACTIVITY_JS_TEMPLATE" in data_src
    assert len(data_src.splitlines()) < 1100 and len(tpl_src.splitlines()) < 2750
    act = open(os.path.join(SCRIPTS, "aoqi-activity.py"), encoding="utf-8").read()
    assert "from aoqi.activity.activity_data import" in act
    assert "ACTIVITY_JS_TEMPLATE = r\"\"\"" not in act
    assert "AQSTAR_CONFIG = {" not in act
    assert len(act.splitlines()) < 1800
    print("  ok  活动静态规则表与领取 JS 模板由 aoqi.activity.activity_data 统一提供，活动脚本静态导入")

def test_monthly_welfare_templates_package_shared():
    from aoqi.events import monthly_welfare_templates as mwt
    assert len(mwt.READ_JS_TEMPLATE) > 12000 and len(mwt.BUY_JS_TEMPLATE) > 20000
    tpl = open(os.path.join(ROOT, "aoqi", "events", "monthly_welfare_templates.py"), encoding="utf-8").read()
    assert "importlib" not in tpl and "spec_from_file_location" not in tpl
    script = open(os.path.join(SCRIPTS, "aoqi-monthly-welfare.py"), encoding="utf-8").read()
    pkg = open(os.path.join(ROOT, "aoqi", "events", "monthly_welfare.py"), encoding="utf-8").read()
    assert "from aoqi.events.monthly_welfare_templates import" in pkg
    assert 'READ_JS_TEMPLATE = r"""' not in script and 'BUY_JS_TEMPLATE = r"""' not in script
    assert len(script.splitlines()) < 420
    print("  ok  月福利中心商店读写 JS 模板由 aoqi.events.monthly_welfare_templates 统一提供，公共包静态导入")

def test_eternalbattlefield_shop_templates_package_shared():
    from aoqi.shop import eternalbattlefield_shop_templates as ebt
    assert len(ebt.READ_JS_TEMPLATE) > 9000 and len(ebt.BUY_JS_TEMPLATE) > 20000
    tpl = open(os.path.join(ROOT, "aoqi", "shop", "eternalbattlefield_shop_templates.py"), encoding="utf-8").read()
    assert "importlib" not in tpl and "spec_from_file_location" not in tpl
    script = open(os.path.join(SCRIPTS, "aoqi-eternalbattlefield-shop.py"), encoding="utf-8").read()
    core = open(os.path.join(ROOT, "aoqi", "shop", "eternalbattlefield_shop.py"), encoding="utf-8").read()
    assert "from aoqi.shop.eternalbattlefield_shop_templates import" in core
    assert 'READ_JS_TEMPLATE = r"""' not in script and 'BUY_JS_TEMPLATE = r"""' not in script
    assert len(script.splitlines()) < 500
    print("  ok  永恒战场商店读写 JS 模板由 aoqi.shop.eternalbattlefield_shop_templates 统一提供，公共核心静态导入")

def test_league_shop_templates_package_shared():
    from aoqi.shop import league_shop_templates as lst
    assert len(lst.READ_JS_TEMPLATE) > 8000 and len(lst.BUY_JS_TEMPLATE) > 18000
    tpl = open(os.path.join(ROOT, "aoqi", "shop", "league_shop_templates.py"), encoding="utf-8").read()
    assert "importlib" not in tpl and "spec_from_file_location" not in tpl
    script = open(os.path.join(SCRIPTS, "aoqi-league-shop.py"), encoding="utf-8").read()
    pkg = open(os.path.join(ROOT, "aoqi", "shop", "league_shop.py"), encoding="utf-8").read()
    assert "from aoqi.shop.league_shop_templates import" in pkg
    assert 'READ_JS_TEMPLATE = r"""' not in script and 'BUY_JS_TEMPLATE = r"""' not in script
    assert len(script.splitlines()) < 380
    print("  ok  联盟商店读写 JS 模板由 aoqi.shop.league_shop_templates 统一提供，公共核心静态导入")

def test_claim_apply_templates_package_shared():
    from aoqi.exchange import claim_apply_templates as cat
    assert len(cat.READ_JS_TEMPLATE) > 1500 and len(cat.APPLY_JS_TEMPLATE) > 5000
    tpl = open(os.path.join(ROOT, "aoqi", "exchange", "claim_apply_templates.py"), encoding="utf-8").read()
    assert "importlib" not in tpl and "spec_from_file_location" not in tpl
    script = open(os.path.join(SCRIPTS, "aoqi-claim-apply.py"), encoding="utf-8").read()
    core = open(os.path.join(ROOT, "aoqi", "exchange", "claim_apply_core.py"), encoding="utf-8").read()
    assert "from aoqi.exchange.claim_apply_templates import" in core
    assert 'READ_JS_TEMPLATE = r"""' not in script and 'APPLY_JS_TEMPLATE = r"""' not in script
    assert len(script.splitlines()) < 340
    print("  ok  通用精灵领取/进化读写 JS 模板由 aoqi.exchange.claim_apply_templates 统一提供，公共核心静态导入")

def test_seasonpves4_core_package_shared():
    from aoqi.events import seasonpves4 as sp
    assert sp.CMD_INFO == "1008_20261231_sp0" and sp.TOWER_COUNT == 5
    assert callable(sp.build_plan) and callable(sp.evaluate_outcome) and callable(sp.build_state_js)
    pkg_src = open(os.path.join(ROOT, "aoqi", "events", "seasonpves4.py"), encoding="utf-8").read()
    assert "importlib" not in pkg_src and "spec_from_file_location" not in pkg_src
    assert "from aoqi.challenges import challenge_policy as CHALLENGE_POLICY" in pkg_src
    assert len(pkg_src.splitlines()) < 1950
    script = open(os.path.join(SCRIPTS, "aoqi-seasonpves4.py"), encoding="utf-8").read()
    assert "from aoqi.events.seasonpves4 import (" in script
    assert "from aoqi.cli.seasonpves4_cli import run_main" in script
    assert "def load_api_module(" in script and "def main(" in script
    assert "def build_plan(" not in script and "def evaluate_outcome(" not in script
    assert len(script.splitlines()) < 150
    cli_src = open(os.path.join(ROOT, "aoqi", "cli", "seasonpves4_cli.py"), encoding="utf-8").read()
    assert "def run_main(" in cli_src and "importlib" not in cli_src
    assert len(cli_src.splitlines()) < 700
    print("  ok  神裁探秘核心解析/规划/结算/读写编排由 aoqi.events.seasonpves4 统一提供，CLI 编排在 seasonpves4_cli，脚本保留可注入入口")

def test_lingchuwen_core_package_shared():
    from aoqi.newbie import lingchuwen as lcw
    assert lcw.ACTIVITY_ID == 5955 and lcw.PET_RACE_ID == 7779
    assert callable(lcw.run_prepare) and callable(lcw.build_plan) and callable(lcw.resolve_sim_profile)
    pkg_src = open(os.path.join(ROOT, "aoqi", "newbie", "lingchuwen.py"), encoding="utf-8").read()
    assert "importlib" not in pkg_src and "spec_from_file_location" not in pkg_src
    assert "from . import newbietraining_fallback" not in pkg_src
    assert len(pkg_src.splitlines()) < 1600
    script = open(os.path.join(SCRIPTS, "aoqi-lingchuwen.py"), encoding="utf-8").read()
    assert "from aoqi.newbie.lingchuwen import (" in script
    assert "def run_prepare(" not in script and "def load_fallback_module(" in script and "def main(" in script
    assert "from aoqi.newbie import newbietraining_fallback as NEWBIE_FALLBACK" in script
    assert "from aoqi.cli.lingchuwen_cli import (" in script
    assert len(script.splitlines()) < 180
    cli_src = open(os.path.join(ROOT, "aoqi", "cli", "lingchuwen_cli.py"), encoding="utf-8").read()
    assert "def enemy_units_for_calibration(" in cli_src and "def run_calibrate(" in cli_src
    assert "def run_main(" in cli_src and "importlib" not in cli_src
    assert len(cli_src.splitlines()) < 640
    print("  ok  全民挑战·温核心解析/规划/准备求解在 lingchuwen、校准/CLI 在 lingchuwen_cli，脚本保留可注入入口与薄包装")

def test_qualifying_shop_core_package_shared():
    from aoqi.shop import qualifying_shop as qs
    assert qs.SHOP_ID == 3 and callable(qs.plan_picks) and callable(qs.build_exchange_js)
    pkg_src = open(os.path.join(ROOT, "aoqi", "shop", "qualifying_shop.py"), encoding="utf-8").read()
    assert "importlib" not in pkg_src and "spec_from_file_location" not in pkg_src
    assert len(pkg_src.splitlines()) < 770
    script = open(os.path.join(SCRIPTS, "aoqi-qualifying-shop.py"), encoding="utf-8").read()
    assert "from aoqi.shop.qualifying_shop import (" in script and "def main(" in script
    assert "def plan_picks(" not in script and "def build_exchange_js(" not in script
    assert len(script.splitlines()) < 270
    print("  ok  排位赛商店配置/快照/计划/JS 构造由 aoqi.shop.qualifying_shop 统一提供，脚本保留门禁与写入编排")

def test_s4_shop_core_package_shared():
    from aoqi.shop import s4_shop as shop
    assert shop.SHOP_ID == 10 and shop.SUPPORTED_KINDS == ("BatchMaterial",)
    assert callable(shop.load_config) and callable(shop.build_exchange_js)
    pkg_src = open(os.path.join(ROOT, "aoqi", "shop", "s4_shop.py"), encoding="utf-8").read()
    assert "importlib" not in pkg_src and "spec_from_file_location" not in pkg_src
    assert len(pkg_src.splitlines()) < 530
    script = open(os.path.join(SCRIPTS, "aoqi-s4-shop.py"), encoding="utf-8").read()
    assert "from aoqi.shop.s4_shop import (" in script and "def main(" in script
    assert "def build_plan(" not in script and "def build_exchange_js(" not in script
    assert len(script.splitlines()) < 280
    print("  ok  S4 赛季商店配置/状态/计划/协议 JS 由 aoqi.shop.s4_shop 统一提供，脚本保留门禁与 CLI")

def test_newbietraining_lineup_core_package_shared():
    from aoqi.newbie import newbietraining_lineup as lineup
    assert callable(lineup.rank_lineup_candidates) and callable(lineup.build_plan)
    assert lineup.parse_summon_pair("42:43") == (42, 43)
    pkg_src = open(os.path.join(ROOT, "aoqi", "newbie", "newbietraining_lineup.py"), encoding="utf-8").read()
    assert "importlib" not in pkg_src and "spec_from_file_location" not in pkg_src
    assert len(pkg_src.splitlines()) < 700
    script = open(os.path.join(SCRIPTS, "aoqi-newbietraining-lineup.py"), encoding="utf-8").read()
    assert "from aoqi.newbie.newbietraining_lineup import (" in script and "def main(" in script
    assert "def rank_lineup_candidates(" not in script and "def build_plan(" not in script
    assert len(script.splitlines()) < 130
    print("  ok  逐梦之途离线阵容评分/配对/候选构建由 aoqi.newbie.newbietraining_lineup 统一提供，脚本保留 CLI")

def test_exchangecenter_shop_core_package_shared():
    from aoqi.shop import exchangecenter_shop as shop
    assert shop.READ_CMD == "1008_20240301_shop_0" and shop.EXCHANGE_CMD == "1008_20240301_shop_1"
    assert callable(shop.load_catalog) and callable(shop.build_plan) and callable(shop.evaluate_apply)
    pkg_src = open(os.path.join(ROOT, "aoqi", "shop", "exchangecenter_shop.py"), encoding="utf-8").read()
    assert "importlib" not in pkg_src and "spec_from_file_location" not in pkg_src
    assert len(pkg_src.splitlines()) < 540
    script = open(os.path.join(SCRIPTS, "aoqi-exchangecenter-shop.py"), encoding="utf-8").read()
    assert "from aoqi.shop.exchangecenter_shop import (" in script and "def main(" in script
    assert "def build_plan(" not in script and "def evaluate_apply(" not in script
    assert len(script.splitlines()) < 250
    print("  ok  兑换中心 page7/8/9 商店配置/计划/应用评估/协议 JS 由 aoqi.shop.exchangecenter_shop 统一提供，脚本保留门禁与 CLI")

def test_monthly_welfare_core_package_shared():
    from aoqi.events import monthly_welfare as mw
    assert mw.SHOP_ID == -1 or isinstance(mw.SHOP_ID, int)
    assert callable(mw.build_plan) and callable(mw.shop_overview) and callable(mw.build_buy_js)
    pkg_src = open(os.path.join(ROOT, "aoqi", "events", "monthly_welfare.py"), encoding="utf-8").read()
    assert "importlib" not in pkg_src and "spec_from_file_location" not in pkg_src
    assert len(pkg_src.splitlines()) < 860
    script = open(os.path.join(SCRIPTS, "aoqi-monthly-welfare.py"), encoding="utf-8").read()
    assert "from aoqi.events.monthly_welfare import (" in script and "def main(" in script
    assert "def build_plan(" not in script and "def shop_overview(" not in script
    assert len(script.splitlines()) < 420
    print("  ok  月福利中心商店配置/快照/计划/JS/刷新状态由 aoqi.events.monthly_welfare 统一提供，脚本保留写入编排与 CLI")

def test_league_shop_core_package_shared():
    from aoqi.shop import league_shop as ls
    assert ls.SHOP_ID == 6 and callable(ls.build_plan) and callable(ls.build_buy_js)
    pkg_src = open(os.path.join(ROOT, "aoqi", "shop", "league_shop.py"), encoding="utf-8").read()
    assert "importlib" not in pkg_src and "spec_from_file_location" not in pkg_src
    assert len(pkg_src.splitlines()) < 760
    script = open(os.path.join(SCRIPTS, "aoqi-league-shop.py"), encoding="utf-8").read()
    assert "from aoqi.shop.league_shop import (" in script and "def main(" in script
    assert "def build_plan(" not in script and "def shop_overview(" not in script
    assert len(script.splitlines()) < 380
    print("  ok  联盟商店配置/快照/计划/JS/刷新状态由 aoqi.shop.league_shop 统一提供，脚本保留写入编排与 CLI")

def test_claim_apply_core_package_shared():
    from aoqi.exchange import claim_apply_core as ca
    assert ca.EVO_CMD == "1022_1" and ca.SUPPORTED
    assert callable(ca.build_plan) and callable(ca.build_apply_js) and callable(ca.verify_plan)
    pkg_src = open(os.path.join(ROOT, "aoqi", "exchange", "claim_apply_core.py"), encoding="utf-8").read()
    assert "importlib" not in pkg_src and "spec_from_file_location" not in pkg_src
    assert len(pkg_src.splitlines()) < 610
    script = open(os.path.join(SCRIPTS, "aoqi-claim-apply.py"), encoding="utf-8").read()
    assert "from aoqi.exchange.claim_apply_core import (" in script and "def main(" in script
    assert "def load_api_module(" in script and "def load_refresh_module(" in script
    assert "def build_plan(" not in script and "def verify_plan(" not in script
    assert len(script.splitlines()) < 340
    print("  ok  通用精灵领取/进化配置/计划/JS/核验由 aoqi.exchange.claim_apply_core 统一提供，脚本保留加载注入与 CLI")

def test_eternalbattlefield_core_package_shared():
    from aoqi.activity import eternalbattlefield as ebf
    assert ebf.CMD_INFO == "1008_20240705_ebf0" and callable(ebf.parse_info_response)
    assert callable(ebf.build_plan) and callable(ebf.evaluate_outcome) and callable(ebf.record_fight_attempt)
    pkg_src = open(os.path.join(ROOT, "aoqi", "activity", "eternalbattlefield.py"), encoding="utf-8").read()
    assert "importlib" not in pkg_src and "spec_from_file_location" not in pkg_src
    assert len(pkg_src.splitlines()) < 630
    script = open(os.path.join(SCRIPTS, "aoqi-eternalbattlefield.py"), encoding="utf-8").read()
    assert "from aoqi.activity.eternalbattlefield import (" in script and "def main(" in script
    assert "def load_api_module(" in script and "def build_plan(" not in script
    assert len(script.splitlines()) < 350
    print("  ok  永恒战场战役解析/计划/JS/战报判定由 aoqi.activity.eternalbattlefield 统一提供，脚本保留注入入口与 CLI")

def test_relation_core_package_shared():
    from aoqi.core import relation as rel
    assert rel.CMD_GET_INFO == "2_43_1" and rel.COMMANDS["claim-phase"] == "2_43_4"
    assert callable(rel.normalize_state) and callable(rel.plan_activate)
    pkg_src = open(os.path.join(ROOT, "aoqi", "core", "relation.py"), encoding="utf-8").read()
    assert "importlib" not in pkg_src and "spec_from_file_location" not in pkg_src
    assert len(pkg_src.splitlines()) < 570
    script = open(os.path.join(SCRIPTS, "aoqi-relation.py"), encoding="utf-8").read()
    assert "from aoqi.core.relation import (" in script and "def main(" in script
    assert "def load_api_module(" in script and "def plan_activate(" not in script
    assert len(script.splitlines()) < 270
    print("  ok  精灵羁绊状态归一/计划/JS/回读核验由 aoqi.core.relation 统一提供，脚本保留注入入口与 CLI")

def test_urc_core_package_shared():
    from aoqi.events import urc
    assert urc.CMD_INFO == "1019_0" and len(urc.TAB1_REWARDS) == 21 and len(urc.CHOICE_PET_OPTIONS) == 16
    assert callable(urc.normalize_state) and callable(urc.make_select_plan) and callable(urc.build_xt_js)
    pkg_src = open(os.path.join(ROOT, "aoqi", "events", "urc.py"), encoding="utf-8").read()
    assert "importlib" not in pkg_src and "spec_from_file_location" not in pkg_src
    assert len(pkg_src.splitlines()) < 400
    script = open(os.path.join(SCRIPTS, "aoqi-urc.py"), encoding="utf-8").read()
    assert "from aoqi.events.urc import (" in script and "def main(" in script
    assert "def make_select_plan(" not in script and "def apply_select(" in script
    assert len(script.splitlines()) < 470
    print("  ok  活跃福利奖励目录/状态归一/任选计划/JS 由 aoqi.events.urc 统一提供，脚本保留注入入口与写入编排")

def test_stargod_exchange_core_package_shared():
    from aoqi.stargod import stargod_exchange as sge
    assert sge.READ_CMD == "1008_20240301_shop_0" and sge.EXCHANGE_CMD == "1008_20240301_shop_2"
    assert callable(sge.build_plan) and callable(sge.evaluate_apply)
    pkg_src = open(os.path.join(ROOT, "aoqi", "stargod", "stargod_exchange.py"), encoding="utf-8").read()
    assert "importlib" not in pkg_src and "spec_from_file_location" not in pkg_src
    assert len(pkg_src.splitlines()) < 540
    script = open(os.path.join(SCRIPTS, "aoqi-stargod-exchange.py"), encoding="utf-8").read()
    assert "from aoqi.stargod.stargod_exchange import (" in script and "def main(" in script
    assert "def build_plan(" not in script and "def guard_check(" in script
    assert len(script.splitlines()) < 210
    print("  ok  星神魔盒目录/状态/计划/协议 JS/应用评估由 aoqi.stargod.stargod_exchange 统一提供，脚本保留门禁与 CLI")

def test_lineup_audit_core_package_shared():
    from aoqi.lineup import lineup_audit as la
    assert callable(la.build_catalog) and callable(la.build_audit) and callable(la.match_catalog_name)
    pkg_src = open(os.path.join(ROOT, "aoqi", "lineup", "lineup_audit.py"), encoding="utf-8").read()
    assert "importlib" not in pkg_src and "spec_from_file_location" not in pkg_src
    assert len(pkg_src.splitlines()) < 640
    script = open(os.path.join(SCRIPTS, "aoqi-lineup-audit.py"), encoding="utf-8").read()
    assert "from aoqi.lineup.lineup_audit import (" in script and "def main(" in script
    assert "def build_audit(" not in script and len(script.splitlines()) < 125
    print("  ok  外部阵容图鉴核对/别名消歧/拥有状态由 aoqi.lineup.lineup_audit 统一提供，脚本保留 CLI")

def test_vipdiamond_events_core_package_shared():
    from aoqi.events import vipdiamond_events as vd
    assert vd.HZZ_INFO_CMD == "1008_20200302_hzz_0" and vd.CVG_EXCHANGE_CMD == "1008_20251031_cvg_1"
    assert callable(vd.plan_hzz_personal) and callable(vd.plan_cvg_exchange) and callable(vd.build_cmd_js)
    pkg_src = open(os.path.join(ROOT, "aoqi", "events", "vipdiamond_events.py"), encoding="utf-8").read()
    assert "importlib" not in pkg_src and "spec_from_file_location" not in pkg_src
    assert len(pkg_src.splitlines()) < 360
    script = open(os.path.join(SCRIPTS, "aoqi-vipdiamond-events.py"), encoding="utf-8").read()
    assert "from aoqi.events.vipdiamond_events import (" in script and "def main(" in script
    assert "def load_api_module(" in script and "def plan_cvg_exchange(" not in script
    assert len(script.splitlines()) < 380
    print("  ok  VIP兑豪礼/组队兑钻协议常量与计划/JS 由 aoqi.events.vipdiamond_events 统一提供，脚本保留探测门禁与写入编排")

def test_spirits_archive_core_package_shared():
    from aoqi.lineup import spirits_archive as sa
    assert callable(sa.parse_list_html) and callable(sa.parse_page) and callable(sa.build_archive)
    pkg_src = open(os.path.join(ROOT, "aoqi", "lineup", "spirits_archive.py"), encoding="utf-8").read()
    assert "importlib" not in pkg_src and "spec_from_file_location" not in pkg_src
    assert len(pkg_src.splitlines()) < 660
    script = open(os.path.join(SCRIPTS, "archive_spirits.py"), encoding="utf-8").read()
    assert "from aoqi.lineup.spirits_archive import (" in script and "def main(" in script
    assert "def build_archive(" not in script and len(script.splitlines()) < 260
    print("  ok  官网精灵大全抓取/解析/头图/归档构建由 aoqi.lineup.spirits_archive 统一提供，脚本保留 CLI")

def test_eternalbattlefield_shop_core_package_shared():
    from aoqi.shop import eternalbattlefield_shop as ebs
    assert ebs.SHOP_ID == 1 and callable(ebs.build_plan) and callable(ebs.build_buy_js)
    pkg_src = open(os.path.join(ROOT, "aoqi", "shop", "eternalbattlefield_shop.py"), encoding="utf-8").read()
    assert "importlib" not in pkg_src and "spec_from_file_location" not in pkg_src
    assert len(pkg_src.splitlines()) < 900
    script = open(os.path.join(SCRIPTS, "aoqi-eternalbattlefield-shop.py"), encoding="utf-8").read()
    assert "from aoqi.shop.eternalbattlefield_shop import (" in script and "def main(" in script
    assert "def build_plan(" not in script and "def load_shop_config(" not in script
    assert len(script.splitlines()) < 430
    print("  ok  永恒战场商店配置/快照/计划/JS 构造由 aoqi.shop.eternalbattlefield_shop 统一提供，脚本保留写入门禁与 CLI")

def test_gui_core_package_shared():
    from aoqi.tools import gui as g
    assert g.H5_URL.startswith("https://") and callable(g.detect_kickout) and hasattr(g, "VisualSession")
    pkg_src = open(os.path.join(ROOT, "aoqi", "tools", "gui.py"), encoding="utf-8").read()
    assert "importlib" not in pkg_src and "spec_from_file_location" not in pkg_src
    assert len(pkg_src.splitlines()) < 780
    script = open(os.path.join(SCRIPTS, "aoqi-gui.py"), encoding="utf-8").read()
    assert "from aoqi.tools.gui import (" in script and "def main(" in script
    assert "class VisualSession" not in script and "class Handler" not in script
    assert len(script.splitlines()) < 160
    print("  ok  本地可视化会话/文本定位/HTTP 处理由 aoqi.tools.gui 统一提供，脚本保留 CLI")

def test_arena_core_package_shared():
    from aoqi.lineup import arena as ar
    assert ar.CMD_INFO == "16_24_A" and callable(ar.make_plan) and callable(ar.build_xt_js)
    pkg_src = open(os.path.join(ROOT, "aoqi", "lineup", "arena.py"), encoding="utf-8").read()
    assert "importlib" not in pkg_src and "spec_from_file_location" not in pkg_src
    assert len(pkg_src.splitlines()) < 480
    script = open(os.path.join(SCRIPTS, "aoqi-arena.py"), encoding="utf-8").read()
    assert "from aoqi.lineup.arena import (" in script
    assert "def load_api_module(" in script and "def main(" in script
    assert "def make_plan(" not in script and "def normalize_info(" not in script
    assert len(script.splitlines()) < 440
    print("  ok  竞技场状态归一/计划/挑战 JS 由 aoqi.lineup.arena 统一提供，脚本保留可注入 API 入口与 CLI")

def test_pet_basic_core_package_shared():
    from aoqi.pet import pet_basic as pb
    assert pb.PET_EXT == "PJXExtension" and callable(pb.make_plan) and callable(pb.build_read_js)
    pkg_src = open(os.path.join(ROOT, "aoqi", "pet", "pet_basic.py"), encoding="utf-8").read()
    assert "importlib" not in pkg_src and "spec_from_file_location" not in pkg_src
    assert len(pkg_src.splitlines()) < 500
    script = open(os.path.join(SCRIPTS, "aoqi-pet-basic.py"), encoding="utf-8").read()
    assert "from aoqi.pet.pet_basic import (" in script
    assert "def load_api_module(" in script and "def main(" in script
    assert "def make_plan(" not in script and "def normalize_state(" not in script
    assert len(script.splitlines()) < 420
    print("  ok  精灵基础操作状态归一/计划/JS 构造由 aoqi.pet.pet_basic 统一提供，脚本保留可注入 API 入口与 CLI")

def test_lingchu_challenge_core_package_shared():
    from aoqi.events import lingchu_challenge as lc
    assert lc.CMD_INFO == "1019_0" and callable(lc.plan_action) and callable(lc.evaluate_outcome)
    pkg_src = open(os.path.join(ROOT, "aoqi", "events", "lingchu_challenge.py"), encoding="utf-8").read()
    assert "importlib" not in pkg_src and "spec_from_file_location" not in pkg_src
    assert len(pkg_src.splitlines()) < 650
    script = open(os.path.join(SCRIPTS, "aoqi-lingchu-challenge.py"), encoding="utf-8").read()
    assert "from aoqi.events.lingchu_challenge import (" in script and "def main(" in script
    assert "def plan_action(" not in script and "def parse_state(" not in script
    assert len(script.splitlines()) < 190
    print("  ok  灵初黑金但丁/星绛状态解析/阵型/计划/写后判定由 aoqi.events.lingchu_challenge 统一提供，脚本保留 CLI")

def test_ss4_tree_core_package_shared():
    from aoqi.tools import ss4_tree as st
    assert st.CMD_INFO == "1008_20261231_sds0" and callable(st.build_plan) and callable(st.build_state_js)
    pkg_src = open(os.path.join(ROOT, "aoqi", "tools", "ss4_tree.py"), encoding="utf-8").read()
    assert "importlib" not in pkg_src and "spec_from_file_location" not in pkg_src
    assert len(pkg_src.splitlines()) < 680
    script = open(os.path.join(SCRIPTS, "aoqi-ss4-tree.py"), encoding="utf-8").read()
    assert "from aoqi.tools.ss4_tree import (" in script
    assert "def load_api_module(" in script and "def main(" in script
    assert "def build_plan(" not in script and "def parse_state(" not in script
    assert len(script.splitlines()) < 230
    print("  ok  S4 禁果圣树配置/状态解析/计划/JS 构造由 aoqi.tools.ss4_tree 统一提供，脚本保留可注入 API 入口与 CLI")

def test_sim_profile_core_package_shared():
    from aoqi.tools import sim_profile as sp
    assert callable(sp.export_profile) and sp.STAT_KEYS[0] == "life"
    pkg_src = open(os.path.join(ROOT, "aoqi", "tools", "sim_profile.py"), encoding="utf-8").read()
    assert "importlib" not in pkg_src and "spec_from_file_location" not in pkg_src
    assert len(pkg_src.splitlines()) < 750
    script = open(os.path.join(SCRIPTS, "aoqi-sim-profile.py"), encoding="utf-8").read()
    assert "from aoqi.tools.sim_profile import (" in script and "def main(" in script
    assert "def export_profile(" not in script and "def load_panels(" not in script
    assert len(script.splitlines()) < 170
    print("  ok  模拟器画像配置解析/汇总/导出由 aoqi.tools.sim_profile 统一提供，脚本保留 CLI")

def test_honor_medal_core_package_shared():
    from aoqi.events import honor_medal as hm
    assert hm.INFO_CMD == "131_1" and callable(hm.build_overview) and callable(hm.build_claim_js)
    pkg_src = open(os.path.join(ROOT, "aoqi", "events", "honor_medal.py"), encoding="utf-8").read()
    assert "importlib" not in pkg_src and "spec_from_file_location" not in pkg_src
    assert len(pkg_src.splitlines()) < 650
    script = open(os.path.join(SCRIPTS, "aoqi-honor-medal.py"), encoding="utf-8").read()
    assert "from aoqi.events.honor_medal import (" in script and "def main(" in script
    assert "def build_overview(" not in script and "def build_claim_js(" not in script
    assert len(script.splitlines()) < 260
    print("  ok  荣誉勋章配置/概览/领取计划/JS 构造由 aoqi.events.honor_medal 统一提供，脚本保留 CLI")

def test_diamond_task_core_package_shared():
    from aoqi.activity import diamond_task as dtask
    assert dtask.TASK_EXT == "TimelinessActExtension" and callable(dtask.make_action_plan)
    pkg_src = open(os.path.join(ROOT, "aoqi", "activity", "diamond_task.py"), encoding="utf-8").read()
    assert "importlib" not in pkg_src and "spec_from_file_location" not in pkg_src
    assert len(pkg_src.splitlines()) < 540
    script = open(os.path.join(SCRIPTS, "aoqi-diamond-task.py"), encoding="utf-8").read()
    assert "from aoqi.activity.diamond_task import (" in script
    assert "def load_api_module(" in script and "def main(" in script
    assert "def make_action_plan(" not in script and "def normalize_task_state(" not in script
    assert len(script.splitlines()) < 500
    print("  ok  钻石任务状态归一/动作计划/JS 构造由 aoqi.activity.diamond_task 统一提供，脚本保留门禁与写入编排")

def test_mail_core_package_shared():
    from aoqi.tools import mail as ml
    assert ml.MAIL_EXT == "MailBoxExtension" and callable(ml.make_claim_plan) and callable(ml.build_read_js)
    pkg_src = open(os.path.join(ROOT, "aoqi", "tools", "mail.py"), encoding="utf-8").read()
    assert "importlib" not in pkg_src and "spec_from_file_location" not in pkg_src
    assert len(pkg_src.splitlines()) < 550
    script = open(os.path.join(SCRIPTS, "aoqi-mail.py"), encoding="utf-8").read()
    assert "from aoqi.tools.mail import (" in script
    assert "def load_api_module(" in script and "def main(" in script
    assert "def make_claim_plan(" not in script and "def parse_gift(" not in script
    assert len(script.splitlines()) < 480
    print("  ok  邮件状态归一/计划/JS 构造由 aoqi.tools.mail 统一提供，脚本保留可注入 API 入口与 CLI")

def test_contract_core_package_shared():
    from aoqi.core import contract as ct
    assert ct.EXT_NAME == "PJXExtension" and callable(ct.make_plan) and callable(ct.build_state_js)
    pkg_src = open(os.path.join(ROOT, "aoqi", "core", "contract.py"), encoding="utf-8").read()
    assert "importlib" not in pkg_src and "spec_from_file_location" not in pkg_src
    assert len(pkg_src.splitlines()) < 700
    script = open(os.path.join(SCRIPTS, "aoqi-contract.py"), encoding="utf-8").read()
    assert "from aoqi.core.contract import (" in script
    assert "def load_api_module(" in script and "def main(" in script
    assert "def make_plan(" not in script and "def build_state_js(" not in script
    assert len(script.splitlines()) < 330
    print("  ok  契约兽状态归一/计划/JS 构造由 aoqi.core.contract 统一提供，脚本保留可注入 API 入口与 CLI")

def test_next_step_core_package_shared():
    from aoqi.tools import next_step as ns
    assert ns.DEFAULT_OUT.endswith("aoqi-next-step.json") and callable(ns.build_report)
    pkg_src = open(os.path.join(ROOT, "aoqi", "tools", "next_step.py"), encoding="utf-8").read()
    assert "importlib" not in pkg_src and "spec_from_file_location" not in pkg_src
    assert len(pkg_src.splitlines()) < 930
    script = open(os.path.join(SCRIPTS, "aoqi-next-step.py"), encoding="utf-8").read()
    assert "from aoqi.tools.next_step import (" in script and "def main(" in script
    assert "def build_report(" not in script and "def check_freshness(" not in script
    assert len(script.splitlines()) < 170
    print("  ok  下一步建议来源校验/收集/报告构建由 aoqi.tools.next_step 统一提供，脚本保留 CLI 入口")

def test_petskin_core_package_shared():
    from aoqi.pet import petskin as ps
    assert ps.CMD_INFO == "1020_0" and callable(ps.make_plan) and callable(ps.build_read_js)
    pkg_src = open(os.path.join(ROOT, "aoqi", "pet", "petskin.py"), encoding="utf-8").read()
    assert "importlib" not in pkg_src and "spec_from_file_location" not in pkg_src
    assert len(pkg_src.splitlines()) < 1020
    script = open(os.path.join(SCRIPTS, "aoqi-petskin.py"), encoding="utf-8").read()
    assert "from aoqi.pet.petskin import (" in script
    assert "def load_api_module(" in script and "def main(" in script
    assert "def make_plan(" not in script and "def normalize_state(" not in script
    assert len(script.splitlines()) < 450
    print("  ok  精灵皮肤状态归一/计划/JS 构造由 aoqi.pet.petskin 统一提供，脚本保留可注入 API 入口与 CLI")

def test_qualifying_core_package_shared():
    from aoqi.events import qualifying as q
    assert q.EXT_NAME == "ArenaExtension" and callable(q.run_flow) and callable(q.build_read_js)
    pkg_src = open(os.path.join(ROOT, "aoqi", "events", "qualifying.py"), encoding="utf-8").read()
    assert "importlib" not in pkg_src and "spec_from_file_location" not in pkg_src
    assert len(pkg_src.splitlines()) < 1250
    script = open(os.path.join(SCRIPTS, "aoqi-qualifying.py"), encoding="utf-8").read()
    assert "from aoqi.events.qualifying import (" in script
    assert "def load_api_module(" in script and "def main(" in script
    assert "def run_flow(" not in script and "def build_plan(" not in script
    assert len(script.splitlines()) < 320
    print("  ok  排位赛状态解析/计划/JS 构造/对局流程由 aoqi.events.qualifying 统一提供，脚本保留可注入 API 入口与 CLI")

def test_daily_core_package_shared():
    from aoqi.exchange import daily_core as dc
    assert dc.SIGN_ACT_ID == 5784 and dc.DEFAULT_OUT.endswith("aoqi-daily.json")
    assert dc.REPO == ROOT and callable(dc.make_select_plan) and callable(dc.build_read_js)
    pkg_src = open(os.path.join(ROOT, "aoqi", "exchange", "daily_core.py"), encoding="utf-8").read()
    assert "importlib" not in pkg_src and "spec_from_file_location" not in pkg_src
    assert len(pkg_src.splitlines()) < 860
    script = open(os.path.join(SCRIPTS, "aoqi-daily.py"), encoding="utf-8").read()
    assert "from aoqi.exchange.daily_core import (" in script
    assert "from aoqi.cli.daily_cli import run_main" in script
    assert "def load_api_module(" in script and "def main(" in script
    assert "def make_select_plan(" not in script and "def build_read_js(" not in script
    assert len(script.splitlines()) < 150
    cli_src = open(os.path.join(ROOT, "aoqi", "cli", "daily_cli.py"), encoding="utf-8").read()
    assert "def run_main(" in cli_src and "importlib" not in cli_src
    assert len(cli_src.splitlines()) < 700
    print("  ok  每日签到/活跃核心规划与 JS 构造在 daily_core、CLI 编排在 daily_cli，脚本保留可注入 API/门禁入口")

def test_longtingxunli_core_package_shared():
    from aoqi.events import longtingxunli as ltxl
    assert ltxl.CMD_INFO and ltxl.MAX_ENERGY > 0
    assert callable(ltxl.build_plan) and callable(ltxl.evaluate_outcome) and callable(ltxl.build_assist_js)
    pkg_src = open(os.path.join(ROOT, "aoqi", "events", "longtingxunli.py"), encoding="utf-8").read()
    assert "importlib" not in pkg_src and "spec_from_file_location" not in pkg_src
    assert len(pkg_src.splitlines()) < 1300
    script = open(os.path.join(SCRIPTS, "aoqi-longtingxunli.py"), encoding="utf-8").read()
    assert "from aoqi.events.longtingxunli import (" in script
    assert "def load_api_module(" in script and "def main(" in script
    assert "def build_plan(" not in script and "def evaluate_outcome(" not in script
    assert len(script.splitlines()) < 340
    print("  ok  龙庭巡礼核心解析/规划/结算/JS 构造由 aoqi.events.longtingxunli 统一提供，脚本保留 CLI 与可注入 API 入口")

def test_activity_config_package_shared():
    from aoqi.activity import activity_config as ac
    assert ac.parse_simple_params("PetOpen,7266,0") == {"kind": "PetOpen", "raceId": 7266}
    pkg = open(os.path.join(ROOT, "aoqi", "activity", "activity_config.py"), encoding="utf-8").read()
    assert "importlib" not in pkg and "spec_from_file_location" not in pkg
    wrapper = open(os.path.join(SCRIPTS, "aoqi-activity-config.py"), encoding="utf-8").read()
    assert "from aoqi.activity.activity_config import *" in wrapper and "def parse_simple_params(" not in wrapper
    apply_pkg = open(os.path.join(ROOT, "aoqi", "exchange", "reback_exchange_apply.py"), encoding="utf-8").read()
    assert "activity_config as ACTIVITY_CONFIG" in apply_pkg
    apply_src = open(os.path.join(SCRIPTS, "aoqi-reback-exchange-apply.py"), encoding="utf-8").read()
    assert "spec_from_file_location" not in apply_src and "importlib" not in apply_src
    print("  ok  官方活动配置解析/核对由 aoqi.activity.activity_config 统一提供，配置脚本转发、回归兑换脚本静态导入")

def test_reback_exchange_apply_package_shared():
    from aoqi.exchange import reback_exchange_apply as rx
    from aoqi.exchange import reback_exchange_templates as rx_tpl
    assert rx.EXCHANGE_SHOP_ID == 11 and callable(rx.execute_plan_on_snapshot)
    assert rx.READ_JS_TEMPLATE is rx_tpl.READ_JS_TEMPLATE
    assert rx.EXCHANGE_JS_TEMPLATE is rx_tpl.EXCHANGE_JS_TEMPLATE
    js11 = rx.build_read_js(8000)
    js3 = rx.build_read_js(8000, shop_id=3)
    assert '"shopId":11' in js11 and '"shopId":3' in js3
    assert rx.EXCHANGE_SHOP_ID == 11
    pkg = open(os.path.join(ROOT, "aoqi", "exchange", "reback_exchange_apply.py"), encoding="utf-8").read()
    assert "importlib" not in pkg and "spec_from_file_location" not in pkg
    assert "from .reback_exchange_templates import" in pkg
    assert len(pkg.splitlines()) < 1400
    tpl = open(os.path.join(ROOT, "aoqi", "exchange", "reback_exchange_templates.py"), encoding="utf-8").read()
    assert "importlib" not in tpl and "spec_from_file_location" not in tpl
    wrapper = open(os.path.join(SCRIPTS, "aoqi-reback-exchange-apply.py"), encoding="utf-8").read()
    assert "from aoqi.exchange.reback_exchange_apply import *" in wrapper
    qsrc = open(os.path.join(SCRIPTS, "aoqi-qualifying-shop.py"), encoding="utf-8").read()
    assert "from aoqi.exchange import reback_exchange_apply as REBACK" in qsrc
    assert "spec_from_file_location" not in qsrc and "importlib" not in qsrc
    assert "REBACK.EXCHANGE_SHOP_ID =" not in qsrc and "REBACK.EXCHANGE_JS_TEMPLATE =" not in qsrc
    print("  ok  回归兑换执行包装由 aoqi.exchange.reback_exchange_apply 统一提供，排位商店静态复用且不篡改共享配置")

def test_cultivation_core_package_shared_and_no_dynamic_scripts():
    from aoqi.cultivation import cultivate, cultivate_pareto_auto, cultivation_scan
    assert cultivate.MAX_LEVEL == 120 and callable(cultivate.run_task)
    assert cultivation_scan.parse_eras("灵初， 神运") == ["灵初", "神运"]
    assert callable(cultivate_pareto_auto.run_auto) and callable(cultivate_pareto_auto.run_rounds)
    from aoqi.cultivation import (
        cultivate_badge,
        cultivate_equipment,
        cultivate_level,
        cultivate_proficient,
        cultivate_source,
        cultivate_stargod,
        cultivate_starwheel,
        cultivate_support,
        cultivate_talent,
    )
    assert cultivate.read_pet is cultivate_support.read_pet
    assert cultivate.read_equipment_level_rows is cultivate_equipment.read_equipment_level_rows
    assert cultivate.run_equipment_task is cultivate_equipment.run_equipment_task
    assert cultivate.run_starwheel_task is cultivate_starwheel.run_starwheel_task
    assert cultivate.run_source_task is cultivate_source.run_source_task
    assert cultivate.run_badge_task is cultivate_badge.run_badge_task
    assert cultivate.run_proficient_task is cultivate_proficient.run_proficient_task
    assert cultivate.run_talent_task is cultivate_talent.run_talent_task
    assert cultivate.run_stargod_task is cultivate_stargod.run_stargod_task
    assert cultivate_support.call_xt is cultivate.call_xt
    assert cultivate_support._r_int_value is cultivate._r_int_value
    assert cultivate_talent.read_diamond is cultivate_stargod.read_diamond
    assert cultivate.run_exp_convert_task is cultivate_level.run_exp_convert_task
    assert cultivate.call_service_write is cultivate_support.call_service_write
    assert cultivate_level._LEVEL_EXP_CACHE is cultivate._LEVEL_EXP_CACHE
    assert cultivate_level.UPGRADE_TYPES == cultivate.UPGRADE_TYPES
    assert cultivate_support._MATERIAL_NAME_CACHE is cultivate._MATERIAL_NAME_CACHE
    assert cultivate_equipment._EQUIPMENT_LEVEL_ROWS_CACHE is cultivate._EQUIPMENT_LEVEL_ROWS_CACHE
    assert cultivate_starwheel._TRACE_DEFINE_CACHE is cultivate._TRACE_DEFINE_CACHE
    assert cultivate_badge._BADGE_DEFINES_CACHE is cultivate._BADGE_DEFINES_CACHE
    assert cultivate_proficient._PROFICIENT_CONFIG_CACHE is cultivate._PROFICIENT_CONFIG_CACHE
    assert cultivate_equipment.EQUIPMENT_REPLACE_COST[0][0] == 500
    for mod_name in (
        "cultivation/cultivate.py", "cultivation/cultivate_support.py", "cultivation/cultivate_equipment.py",
        "cultivation/cultivate_starwheel.py", "cultivation/cultivate_source.py", "cultivation/cultivate_badge.py",
        "cultivation/cultivate_proficient.py", "cultivation/cultivate_talent.py", "cultivation/cultivate_stargod.py",
        "cultivation/cultivate_level.py",
    ):
        mod_src = open(os.path.join(ROOT, "aoqi", mod_name), encoding="utf-8").read()
        assert "importlib" not in mod_src and "spec_from_file_location" not in mod_src, mod_name
    main_src = open(os.path.join(ROOT, "aoqi", "cultivation", "cultivate.py"), encoding="utf-8").read()
    for marker in (
        "from .cultivate_support import", "from .cultivate_equipment import",
        "from .cultivate_starwheel import", "from .cultivate_source import",
        "from .cultivate_badge import", "from .cultivate_proficient import",
        "from .cultivate_talent import", "from .cultivate_stargod import",
        "from .cultivate_level import",
    ):
        assert marker in main_src, marker
    assert len(main_src.splitlines()) < 600
    from aoqi.cultivation import cultivate_unload
    assert callable(cultivate_unload.plan_unload) and callable(cultivate_unload.run_batch)
    auto_pkg = open(os.path.join(ROOT, "aoqi", "cultivation", "cultivate_pareto_auto.py"), encoding="utf-8").read()
    assert "from . import cultivate_pareto\n" in auto_pkg
    assert "from aoqi.cultivation import cultivation_policy as POLICY" in auto_pkg
    assert "from aoqi.core import write_utils as WRITE_UTILS" in auto_pkg
    assert "importlib" not in auto_pkg and "spec_from_file_location" not in auto_pkg
    assert 'HERE = os.path.join(REPO, "scripts")' in auto_pkg
    assert not os.path.exists(os.path.join(ROOT, "scripts", "aoqi_cultivate_pareto_auto.py"))
    for name, wrapper_marker, pkg_name in (
        ("aoqi-cultivate.py", "from aoqi.cultivation.cultivate import *", "cultivation/cultivate.py"),
        ("aoqi-cultivation-scan.py", "from aoqi.cultivation.cultivation_scan import *", "cultivation/cultivation_scan.py"),
    ):
        wrapper = open(os.path.join(SCRIPTS, name), encoding="utf-8").read()
        pkg = open(os.path.join(ROOT, "aoqi", pkg_name), encoding="utf-8").read()
        assert wrapper_marker in wrapper and "def main(" not in wrapper, name
        assert "importlib" not in pkg and "spec_from_file_location" not in pkg, pkg_name
    unload_wrapper = open(os.path.join(SCRIPTS, "aoqi-cultivate-unload.py"), encoding="utf-8").read()
    assert "from aoqi.cultivation.cultivate_unload import *" in unload_wrapper
    assert "def plan_unload(" not in unload_wrapper and "spec_from_file_location" not in unload_wrapper
    unload_pkg = open(os.path.join(ROOT, "aoqi", "cultivation", "cultivate_unload.py"), encoding="utf-8").read()
    assert "from aoqi.cultivation import cultivate as CULTIVATE" in unload_pkg
    assert "from aoqi.core import write_utils as WRITE_UTILS" in unload_pkg and "importlib" not in unload_pkg
    auto_wrapper = open(os.path.join(SCRIPTS, "aoqi-cultivate-pareto-auto.py"), encoding="utf-8").read()
    assert "from aoqi.cultivation.cultivate_pareto_auto import *" in auto_wrapper
    assert "def run_auto(" not in auto_wrapper and "importlib" not in auto_wrapper
    auto_pkg = open(os.path.join(ROOT, "aoqi", "cultivation", "cultivate_pareto_auto.py"), encoding="utf-8").read()
    assert "from aoqi.cultivation import cultivate as CULTIVATE" in auto_pkg
    assert "from aoqi.cultivation import cultivation_scan as CULTIVATION_SCAN" in auto_pkg
    assert "spec_from_file_location" not in auto_pkg and "importlib" not in auto_pkg
    offenders = []
    for name in sorted(os.listdir(SCRIPTS)):
        if not name.endswith(".py"):
            continue
        src = open(os.path.join(SCRIPTS, name), encoding="utf-8").read()
        if "spec_from_file_location" in src:
            offenders.append(name)
    assert offenders == [], offenders
    print("  ok  培养/采集核心由 aoqi.cultivation.cultivate/aoqi.cultivation.cultivation_scan 统一提供，脚本全量清零动态加载")

def test_shared_protocol_parsing_xt_js_pet_common_package():
    from aoqi.core import parsing as PARSING
    from aoqi.core import xt_js as XT_JS
    from aoqi.pet import pet_common as PET_COMMON
    from aoqi.shop import shop_support as SHOP_SUPPORT
    assert PARSING.to_int("12") == 12 and PARSING.to_bool_optional("yes") is True
    assert PARSING.to_int_reject_bool(True) is None and PARSING.now_utc_iso().endswith("Z")
    assert "SocketClient" in XT_JS.build_xt_js("Ext", "cmd", {})
    assert "SocketClient" in XT_JS.build_xt_js_nullable("Ext", "cmd", None)
    assert PET_COMMON.parse_view_pet({"p": {"id": 1}})["id"] == 1
    assert SHOP_SUPPORT.material_label(8, 1) == "金币"
    assert callable(SHOP_SUPPORT.parse_limit) and callable(SHOP_SUPPORT.pick_inventory_keys)
    for module_name in ("league_shop", "eternalbattlefield_shop"):
        src = open(os.path.join(ROOT, "aoqi", "shop", f"{module_name}.py"), encoding="utf-8").read()
        assert "无法解析限购" not in src and "def option_owned(" not in src
        assert "for pick in picks" not in src and 'pv = raw.get("pv")' not in src
    for module_name in ("daily_core", "mail", "vipgift", "multiform", "pet_basic", "petskin"):
        rel = os.path.join("aoqi", "pet", f"{module_name}.py") if module_name in ("pet_basic", "petskin") else (os.path.join("aoqi", "events", f"{module_name}.py") if module_name == "vipgift" else (os.path.join("aoqi", "exchange", f"{module_name}.py") if module_name == "daily_core" else (os.path.join("aoqi", "lineup", f"{module_name}.py") if module_name in ("multiform", "arena") else (os.path.join("aoqi", "tools", f"{module_name}.py") if module_name == "mail" else os.path.join("aoqi", f"{module_name}.py")))))
        src = open(os.path.join(ROOT, rel), encoding="utf-8").read()
        assert "def build_xt_js(" not in src, module_name
    for module_name in ("arena", "daily_core", "mail", "pet_basic", "vipgift"):
        rel = os.path.join("aoqi", "pet", f"{module_name}.py") if module_name == "pet_basic" else (os.path.join("aoqi", "events", f"{module_name}.py") if module_name == "vipgift" else (os.path.join("aoqi", "exchange", f"{module_name}.py") if module_name == "daily_core" else (os.path.join("aoqi", "lineup", f"{module_name}.py") if module_name in ("multiform", "arena") else (os.path.join("aoqi", "tools", f"{module_name}.py") if module_name == "mail" else os.path.join("aoqi", f"{module_name}.py")))))
        src = open(os.path.join(ROOT, rel), encoding="utf-8").read()
        assert "def _as_int(" not in src and "def _as_bool(" not in src, module_name
    claim_src = open(os.path.join(ROOT, "aoqi", "exchange", "claim_check.py"), encoding="utf-8").read()
    assert "return _to_int(value, default)" in claim_src and "return int(value)" not in claim_src
    scan = open(os.path.join(SCRIPTS, "aoqi-scan.py"), encoding="utf-8").read()
    assert "def _load_spirits_index(" not in scan and "spirits_index" in scan
    print("  ok  公共解析/时间、发包 JS、精灵查看协议与商店 helper 单一来源，无重复定义")


def test_relocated_cli_cores_package_shared():
    pairs = [
        ("exchange/password_exchange", "aoqi-password-exchange.py"),
        ("stargod/stargod_hunt", "aoqi-stargod-hunt.py"),
        ("pet/pet_organize", "aoqi-pet-organize.py"),
        ("activity/activity_extended", "aoqi-activity-extended.py"),
    ]
    for pkg_name, script_name in pairs:
        pkg_src = open(os.path.join(ROOT, "aoqi", f"{pkg_name}.py"), encoding="utf-8").read()
        script = open(os.path.join(SCRIPTS, script_name), encoding="utf-8").read()
        assert "importlib" not in pkg_src and "spec_from_file_location" not in pkg_src, pkg_name
        import_name = pkg_name.replace("/", ".")
        assert f"from aoqi.{import_name} import" in script, script_name
        assert "def main(" in script and len(script.splitlines()) < 80, script_name
        assert "def build_" not in script and "def parse_" not in script, script_name
    assert os.path.isfile(os.path.join(ROOT, "tests", "_loader.py"))
    print("  ok  口令兑换/猎星/背包整理/扩展活动 CLI 核心已迁移公共包，脚本保持薄入口")


def main():
    tests = [value for name, value in sorted(globals().items())
             if name.startswith("test_") and callable(value)]
    for fn in tests:
        fn()
    print(f"  {len(tests)} 项测试通过")


if __name__ == "__main__":
    main()
