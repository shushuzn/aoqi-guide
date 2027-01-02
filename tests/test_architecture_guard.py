#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""架构约束门禁：禁止生产代码动态加载、限制超大模块/函数并锁定已拆分边界。"""
from __future__ import annotations

import ast
import os

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

MAX_MODULE_LINES = 1240
MAX_FUNCTION_LINES = 660
MAX_TEST_MODULE_LINES = 3200
MAX_TEST_FUNCTION_LINES = 2100


def _production_files() -> list[str]:
    out = []
    for base in ("aoqi", "sim", "scripts"):
        for dirpath, dirnames, filenames in os.walk(os.path.join(ROOT, base)):
            dirnames[:] = [d for d in dirnames if d != "__pycache__"]
            for name in sorted(filenames):
                if name.endswith(".py"):
                    out.append(os.path.join(dirpath, name))
    return out


def test_no_dynamic_module_loading_in_production_code():
    offenders = []
    for path in _production_files():
        source = open(path, encoding="utf-8").read()
        if ("spec_from_file_location" in source or "importlib.util" in source
                or "importlib.import_module" in source or "__import__(" in source):
            offenders.append(os.path.relpath(path, ROOT))
    assert not offenders, "生产代码禁止动态加载模块：" + ", ".join(offenders)
    print("  ok  生产代码无动态 importlib 加载")


def test_module_and_function_size_budgets():
    oversized_modules = []
    oversized_functions = []
    for path in _production_files():
        source = open(path, encoding="utf-8").read()
        rel = os.path.relpath(path, ROOT)
        lines = len(source.splitlines())
        if lines > MAX_MODULE_LINES:
            oversized_modules.append((rel, lines))
        tree = ast.parse(source, filename=path)
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                length = node.end_lineno - node.lineno + 1
                if length > MAX_FUNCTION_LINES:
                    oversized_functions.append((rel, node.name, length))
    assert not oversized_modules, f"模块行数超过 {MAX_MODULE_LINES}：" + str(oversized_modules)
    assert not oversized_functions, f"函数行数超过 {MAX_FUNCTION_LINES}：" + str(oversized_functions)
    print(f"  ok  模块 <= {MAX_MODULE_LINES} 行、函数 <= {MAX_FUNCTION_LINES} 行")


def test_test_module_and_function_size_budgets():
    oversized_modules = []
    oversized_functions = []
    tests_dir = os.path.join(ROOT, "tests")
    for name in sorted(os.listdir(tests_dir)):
        if not name.endswith(".py"):
            continue
        path = os.path.join(tests_dir, name)
        source = open(path, encoding="utf-8").read()
        lines = len(source.splitlines())
        if lines > MAX_TEST_MODULE_LINES:
            oversized_modules.append((name, lines))
        tree = ast.parse(source, filename=path)
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                length = node.end_lineno - node.lineno + 1
                if length > MAX_TEST_FUNCTION_LINES:
                    oversized_functions.append((name, node.name, length))
    assert not oversized_modules, f"测试模块行数超过 {MAX_TEST_MODULE_LINES}：" + str(oversized_modules)
    assert not oversized_functions, f"测试函数行数超过 {MAX_TEST_FUNCTION_LINES}：" + str(oversized_functions)
    print(f"  ok  测试模块 <= {MAX_TEST_MODULE_LINES} 行、测试函数 <= {MAX_TEST_FUNCTION_LINES} 行")


def test_split_boundaries_are_locked():
    for rel in (
        "aoqi/scan/__init__.py",
        "aoqi/scan/core.py",
        "aoqi/scan/plan.py",
        "aoqi/scan/cache.py",
        "aoqi/core/calibration_audit.py",
        "aoqi/core/compliance_guard.py",
        "aoqi/activity/activity_summary.py",
        "aoqi/events/seasonpves4_eval.py",
        "aoqi/cultivation/cultivate_pareto_auto_run.py",
        "aoqi/activity/activity_templates_part1.py",
        "aoqi/activity/activity_templates_part2.py",
        "aoqi/activity/activity_templates_part3.py",
        "aoqi/cli/mail_cli.py",
        "aoqi/cli/arena_cli.py",
        "aoqi/cli/pet_basic_cli.py",
        "sim/engine_types.py",
        "sim/engine_ops.py",
        "sim/engine_turns.py",
        "sim/solve_verdict.py",
        "sim/solve_cli.py",
        "sim/__init__.py",
        "aoqi/core/spirits_index_core.py",
        "aoqi/events/longtingxunli_protocol.py",
        "aoqi/events/qualifying_protocol.py",
        "aoqi/cultivation/cultivate_pareto_lineage.py",
        "aoqi/newbie/newbietraining_report.py",
    ):
        assert os.path.isfile(os.path.join(ROOT, rel)), rel
    assert not os.path.exists(os.path.join(ROOT, "aoqi", "scan_core.py"))
    for pkg in ("core", "cli", "cultivation", "activity", "challenges", "newbie", "shop", "pet", "stargod", "events", "exchange", "lineup", "tools", "domain", "scan"):
        assert os.path.isfile(os.path.join(ROOT, "aoqi", pkg, "__init__.py")), pkg
    guard = open(os.path.join(ROOT, "scripts", "aoqi-compliance-guard.py"), encoding="utf-8").read()
    assert len(guard.splitlines()) < 80 and "def main(" not in guard
    for name in ("aoqi-mail.py", "aoqi-arena.py", "aoqi-pet-basic.py"):
        source = open(os.path.join(ROOT, "scripts", name), encoding="utf-8").read()
        assert len(source.splitlines()) < 120, name
    templates = open(os.path.join(ROOT, "aoqi", "activity", "activity_templates.py"), encoding="utf-8").read()
    assert len(templates.splitlines()) < 80 and "TEMPLATE_PART" in templates
    print("  ok  扫描子包、模拟器拆分、门禁核心与薄脚本边界已锁定")


def test_scripts_use_shared_bootstrap():
    offenders = []
    importers = 0
    for name in sorted(os.listdir(os.path.join(ROOT, "scripts"))):
        if not name.endswith(".py") or name == "_bootstrap.py":
            continue
        source = open(os.path.join(ROOT, "scripts", name), encoding="utf-8").read()
        if "sys.path.insert" in source or "sys.path.append" in source:
            offenders.append(name)
        if "import _bootstrap" in source:
            importers += 1
    assert not offenders, "脚本仍复制 sys.path 启动样板：" + ", ".join(offenders)
    assert importers >= 80, importers
    print(f"  ok  {importers} 个脚本统一使用 scripts/_bootstrap.py 启动引导")


def test_domain_subpackages_and_import_direction():
    flat = [n for n in os.listdir(os.path.join(ROOT, "aoqi")) if n.endswith(".py") and n != "__init__.py"]
    assert len(flat) == 0, flat
    assert not [n for n in flat if n.endswith("_cli.py")], "CLI 核心应位于 aoqi/cli/"
    assert not [n for n in flat if n.startswith("cultivate_")], "养成核心应位于 aoqi/cultivation/"
    assert not [n for n in flat if n.startswith("activity_")], "活动核心应位于 aoqi/activity/"
    assert not [n for n in flat if n.startswith("challenge_")], "挑战核心应位于 aoqi/challenges/"
    assert not [n for n in flat if n.startswith("newbietraining_")], "逐梦核心应位于 aoqi/newbie/"
    assert not [n for n in flat if "shop" in n], "商店核心应位于 aoqi/shop/"
    assert not [n for n in flat if n.startswith(("pet_", "petskin"))], "精灵核心应位于 aoqi/pet/"
    assert not [n for n in flat if n.startswith("stargod_")], "星神核心应位于 aoqi/stargod/"
    assert not [n for n in flat if n in {"seasonpves4.py", "seasonpves4_eval.py", "lingchu_challenge.py", "longtingxunli.py", "local_confirm_gate.py", "monthly_welfare.py", "monthly_welfare_templates.py", "qualifying.py", "urc.py", "vipgift.py", "vipdiamond_events.py", "honor_medal.py"}], "事件/福利/赛季核心应位于 aoqi/events/"
    assert not [n for n in flat if n in {"claim_apply_core.py", "claim_apply_templates.py", "claim_check.py", "exchange_policy.py", "reback_exchange.py", "reback_exchange_apply.py", "reback_exchange_templates.py", "password_exchange.py", "preclaim.py", "daily_core.py"}], "兑换/领取核心应位于 aoqi/exchange/"
    assert not [n for n in flat if n in {"arena.py", "formation.py", "lineup_audit.py", "multiform.py", "spirits_archive.py", "spirits_index.py"}], "阵容与图鉴核心应位于 aoqi/lineup/"
    assert not [n for n in flat if n in {"challenge.py", "cultivate.py", "cultivation_policy.py", "cultivation_scan.py", "lingchuwen_loop.py", "newbietraining.py"}], "挑战/培养/逐梦核心应位于对应子包"
    assert not [n for n in flat if n in {"affix.py", "mail.py", "gui.py", "sim_profile.py", "ss4_tree.py", "service_content.py"}], "通用工具核心应位于 aoqi/tools/"
    assert not [n for n in flat if n in {"lingchuwen.py", "diamond_task.py", "eternalbattlefield.py", "next_step.py"}], "活动/逐梦/流程核心应位于对应子包"
    assert not flat, "aoqi/ 顶层不应再有平铺模块，新模块必须归入既有或新子包"
    offenders = []
    for base in ("aoqi", "sim"):
        for dirpath, _, filenames in os.walk(os.path.join(ROOT, base)):
            for name in filenames:
                if not name.endswith(".py"):
                    continue
                path = os.path.join(dirpath, name)
                source = open(path, encoding="utf-8").read()
                rel = os.path.relpath(path, ROOT)
                if "from scripts" in source or "import scripts" in source:
                    offenders.append(rel + ":scripts")
                if base == "sim" and ("from aoqi.cli" in source or "import aoqi.cli" in source):
                    offenders.append(rel + ":aoqi.cli")
                if base == "aoqi" and rel != "aoqi/__init__.py" and not rel.startswith("aoqi/cli/") and ("from aoqi.cli" in source or "from ..cli" in source or "from .cli" in source):
                    offenders.append(rel + ":cli")
    assert not offenders, "违反包分层导入方向：" + ", ".join(offenders)
    print("  ok  领域子包分层与导入方向约束生效")


def test_no_sys_path_mutation_in_packages():
    offenders = []
    for base in ("aoqi", "sim"):
        for dirpath, _, filenames in os.walk(os.path.join(ROOT, base)):
            for name in filenames:
                if not name.endswith(".py"):
                    continue
                path = os.path.join(dirpath, name)
                rel = os.path.relpath(path, ROOT)
                if rel in ("sim/_sim_bootstrap.py",):
                    continue
                source = open(path, encoding="utf-8").read()
                if "sys.path.insert" in source or "sys.path.append" in source:
                    offenders.append(rel)
    assert not offenders, "包内模块禁止自行修改 sys.path：" + ", ".join(offenders)
    print("  ok  aoqi/ 与 sim/ 包内模块无 sys.path 修改，统一走 bootstrap")


def test_core_has_no_outbound_imports_ast():
    core_dir = os.path.join(ROOT, "aoqi", "core")
    offenders = []
    for name in sorted(os.listdir(core_dir)):
        if not name.endswith(".py") or name == "__init__.py":
            continue
        path = os.path.join(core_dir, name)
        rel = os.path.relpath(path, ROOT)
        tree = ast.parse(open(path, encoding="utf-8").read(), filename=path)
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top = alias.name.split(".")[0]
                    if top == "aoqi" and not (alias.name == "aoqi.core" or alias.name.startswith("aoqi.core.")):
                        offenders.append(f"{rel}:{alias.name}")
                    elif top in ("sim", "scripts"):
                        offenders.append(f"{rel}:{alias.name}")
            elif isinstance(node, ast.ImportFrom):
                if node.level >= 2:
                    offenders.append(f"{rel}:relative-level-{node.level}")
                elif node.level == 0 and node.module:
                    top = node.module.split(".")[0]
                    if top == "aoqi" and not (node.module == "aoqi.core" or node.module.startswith("aoqi.core.")):
                        offenders.append(f"{rel}:{node.module}")
                    elif top in ("sim", "scripts"):
                        offenders.append(f"{rel}:{node.module}")
    assert not offenders, "aoqi/core 禁止反向依赖上层/同级其他子包：" + ", ".join(sorted(set(offenders)))
    print("  ok  aoqi/core AST 级反向依赖门禁通过")


def test_production_code_has_no_globals_binding_sync():
    offenders = []
    for path in _production_files():
        source = open(path, encoding="utf-8").read()
        rel = os.path.relpath(path, ROOT)
        if "globals().update" in source or "globals()[" in source or "def _sync_" in source and "bindings" in source:
            offenders.append(rel)
    assert not offenders, "生产代码禁止运行时 globals() 同步绑定：" + ", ".join(offenders)
    print("  ok  生产代码无 globals() 同步绑定")


def test_sim_package_init_is_passive():
    path = os.path.join(ROOT, "sim", "__init__.py")
    assert os.path.isfile(path)
    source = open(path, encoding="utf-8").read()
    assert len(source.splitlines()) < 30
    tree = ast.parse(source)
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom, ast.FunctionDef, ast.ClassDef)):
            raise AssertionError("sim/__init__.py 必须保持被动，不得执行导入或定义逻辑")
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in ("insert", "append"):
            raise AssertionError("sim/__init__.py 不得修改 sys.path")
    print("  ok  sim/__init__.py 为被动包声明")


def test_events_package_modules_present():
    moved = ("seasonpves4", "seasonpves4_eval", "lingchu_challenge", "longtingxunli",
             "local_confirm_gate", "monthly_welfare", "monthly_welfare_templates",
             "qualifying", "urc", "vipgift", "vipdiamond_events", "honor_medal")
    for name in moved:
        assert os.path.exists(os.path.join(ROOT, "aoqi", "events", name + ".py")), name
        assert not os.path.exists(os.path.join(ROOT, "aoqi", name + ".py")), name


def test_solve_summary_module_split():
    path = os.path.join(ROOT, "sim", "solve_summary.py")
    assert os.path.exists(path)
    src = open(path, encoding="utf-8").read()
    for name in ("_seed_res_summary", "summarize_seed_sweep", "_gate_rank_prefix", "robust_search_key", "fmt", "parse_attack_mults", "search_key", "render_grid", "_profile_meta"):
        assert f"def {name}(" in src, name


def test_seasonpves4_protocol_module_split():
    path = os.path.join(ROOT, "aoqi", "events", "seasonpves4_protocol.py")
    assert os.path.exists(path)
    src = open(path, encoding="utf-8").read()
    for name in ("server_date_str", "open_floor_for_tower", "next_unlock_date", "parse_info_response"):
        assert f"def {name}(" in src, name
    core = open(os.path.join(ROOT, "aoqi", "events", "seasonpves4.py"), encoding="utf-8").read()
    assert "from .seasonpves4_protocol import" in core


def test_newbietraining_log_obs_module_split():
    path = os.path.join(ROOT, "aoqi", "newbie", "newbietraining_log_obs.py")
    assert os.path.exists(path)
    src = open(path, encoding="utf-8").read()
    for name in ("extract_raw_br", "extract_enemy_observations", "observe_initial_vigour", "build_enemy_contracts"):
        assert f"def {name}(" in src, name
    fallback = open(os.path.join(ROOT, "aoqi", "newbie", "newbietraining_fallback.py"), encoding="utf-8").read()
    assert "from .newbietraining_log_obs import" in fallback


def test_lingchuwen_protocol_module_split():
    path = os.path.join(ROOT, "aoqi", "newbie", "lingchuwen_protocol.py")
    assert os.path.exists(path)
    src = open(path, encoding="utf-8").read()
    for name in ("parse_info_response", "build_plan", "build_state_js", "build_action_js", "evaluate_outcome"):
        assert f"def {name}(" in src, name
    core = open(os.path.join(ROOT, "aoqi", "newbie", "lingchuwen.py"), encoding="utf-8").read()
    assert "from .lingchuwen_protocol import" in core


def test_challenge_catalog_module_split():
    path = os.path.join(ROOT, "aoqi", "challenges", "challenge_catalog.py")
    assert os.path.exists(path)
    src = open(path, encoding="utf-8").read()
    for name in ("parse_era", "classify_acquisition", "parse_entry"):
        assert f"def {name}(" in src, name
    core = open(os.path.join(ROOT, "aoqi", "challenges", "challenge_candidates.py"), encoding="utf-8").read()
    assert "from .challenge_catalog import" in core


def test_engine_turns_unit_mixin_split():
    units_path = os.path.join(ROOT, "sim", "engine_turns_units.py")
    assert os.path.exists(units_path)
    src = open(units_path, encoding="utf-8").read()
    assert "class BattleUnitSetupMixin:" in src
    assert "def _make_unit(" in src
    turns = open(os.path.join(ROOT, "sim", "engine_turns.py"), encoding="utf-8").read()
    assert "from engine_turns_units import BattleUnitSetupMixin" in turns
    assert "class BattleTurnsMixin(BattleRoundMixin, BattleUnitSetupMixin):" in turns


def test_engine_turns_round_mixin_split():
    path = os.path.join(ROOT, "sim", "engine_turns_round.py")
    assert os.path.exists(path)
    src = open(path, encoding="utf-8").read()
    assert "class BattleRoundMixin:" in src
    for name in ("_round_start", "_lczl_round_start", "_round_end", "_apply_stage_rule"):
        assert f"def {name}(" in src, name
    turns = open(os.path.join(ROOT, "sim", "engine_turns.py"), encoding="utf-8").read()
    assert "from engine_turns_round import BattleRoundMixin" in turns
    assert "class BattleTurnsMixin(BattleRoundMixin, BattleUnitSetupMixin):" in turns


def test_engine_ops_target_mixin_split():
    target = os.path.join(ROOT, "sim", "engine_ops_target.py")
    assert os.path.exists(target)
    src = open(target, encoding="utf-8").read()
    assert "class BattleOpsTargetMixin:" in src and "def _cond_ok(" in src and "def _resolve_who(" in src
    ops = open(os.path.join(ROOT, "sim", "engine_ops.py"), encoding="utf-8").read()
    assert "from engine_ops_target import BattleOpsTargetMixin" in ops
    assert "class BattleOpsMixin(BattleOpsTargetMixin):" in ops


def test_reback_exchange_apply_core_module_split():
    path = os.path.join(ROOT, "aoqi", "exchange", "reback_exchange_apply_core.py")
    assert os.path.exists(path)
    src = open(path, encoding="utf-8").read()
    for name in ("parse_items", "build_exchange_js", "snapshot_pets_strict", "resolve_enhance_target"):
        assert f"def {name}(" in src, name
    core = open(os.path.join(ROOT, "aoqi", "exchange", "reback_exchange_apply.py"), encoding="utf-8").read()
    assert "from .reback_exchange_apply_core import" in core
    assert "def plan_items(" in core and "def execute_plan_on_snapshot(" in core
    assert len(core.splitlines()) <= 850


def test_challenge_candidates_core_module_split():
    path = os.path.join(ROOT, "aoqi", "challenges", "challenge_candidates_core.py")
    assert os.path.exists(path)
    src = open(path, encoding="utf-8").read()
    for name in ("match_owned_to_catalog", "score_candidate", "build_prereq_chain", "load_bridge_index"):
        assert f"def {name}(" in src, name
    core = open(os.path.join(ROOT, "aoqi", "challenges", "challenge_candidates.py"), encoding="utf-8").read()
    assert "from .challenge_candidates_core import" in core
    assert "def build_candidates(" in core
    assert len(core.splitlines()) <= 800


def test_newbietraining_parser_extracted_from_main():
    core = open(os.path.join(ROOT, "aoqi", "newbie", "newbietraining.py"), encoding="utf-8").read()
    assert "def build_parser() -> argparse.ArgumentParser:" in core
    assert "args = build_parser().parse_args(argv)" in core


def test_lingchuwen_prepare_helpers_module_split():
    path = os.path.join(ROOT, "aoqi", "newbie", "lingchuwen_prepare.py")
    assert os.path.exists(path)
    src = open(path, encoding="utf-8").read()
    for name in ("build_solve_command", "build_confirm_command", "resolve_sim_profile", "_run_json_command"):
        assert f"def {name}(" in src, name
    core = open(os.path.join(ROOT, "aoqi", "newbie", "lingchuwen.py"), encoding="utf-8").read()
    assert "from .lingchuwen_prepare import" in core
    assert "def run_prepare(" in core


def test_solve_loadout_module_split():
    path = os.path.join(ROOT, "sim", "solve_loadout.py")
    assert os.path.exists(path)
    src = open(path, encoding="utf-8").read()
    for name in ("optimize_stargod_plan", "optimize_astrolabe_plan", "optimize_joint_loadout"):
        assert f"def {name}(" in src, name
    solve = open(os.path.join(ROOT, "sim", "solve.py"), encoding="utf-8").read()
    assert "from solve_loadout import optimize_astrolabe_plan, optimize_joint_loadout, optimize_stargod_plan" in solve


def test_daily_cli_result_emit_extracted():
    path = os.path.join(ROOT, "aoqi", "cli", "daily_cli.py")
    src = open(path, encoding="utf-8").read()
    assert "def _emit_daily_result(" in src
    tree = ast.parse(src, filename=path)
    fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "run_main")
    length = fn.end_lineno - fn.lineno + 1
    assert length < 540, f"daily_cli.run_main 过长：{length} 行，应继续拆出阶段辅助函数"


def test_cultivate_pareto_auto_run_auto_decomposed():
    path = os.path.join(ROOT, "aoqi", "cultivation", "cultivate_pareto_auto_run.py")
    src = open(path, encoding="utf-8").read()
    assert "def _init_run_auto_context(" in src
    tree = ast.parse(src, filename=path)
    fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "run_auto")
    length = fn.end_lineno - fn.lineno + 1
    assert length < 660, f"run_auto 过长：{length} 行，应继续拆出运行阶段辅助函数"


def test_engine_ops_transform_extracted():
    path = os.path.join(ROOT, "sim", "engine_ops.py")
    src = open(path, encoding="utf-8").read()
    assert "def _op_transform(" in src
    tree = ast.parse(src, filename=path)
    cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "BattleOpsMixin")
    methods = {n.name: n for n in cls.body if isinstance(n, ast.FunctionDef)}
    assert "_op_transform" in methods
    do_op = methods["_do_op"]
    length = do_op.end_lineno - do_op.lineno + 1
    assert length < 660, f"engine_ops._do_op 过长：{length} 行，应继续拆出操作分支"
    assert "self._op_transform(op, unit, ctx, targets)" in src


def test_solve_cli_main_decomposed():
    path = os.path.join(ROOT, "sim", "solve_cli.py")
    src = open(path, encoding="utf-8").read()
    assert "def _run_multi_seed_sweep(" in src
    tree = ast.parse(src, filename=path)
    mains = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "main"]
    assert len(mains) == 1
    main_len = mains[0].end_lineno - mains[0].lineno + 1
    assert main_len < 650, f"solve_cli.main 过长：{main_len} 行，应继续拆出阶段辅助函数"


def test_solve_config_module_split():
    path = os.path.join(ROOT, "sim", "solve_config.py")
    assert os.path.exists(path)
    src = open(path, encoding="utf-8").read()
    for name in ("validate_pool", "make_configs", "neighbours", "pool_neighbours", "parse_enemy", "load_own_file"):
        assert f"def {name}(" in src, name
    solve = open(os.path.join(ROOT, "sim", "solve.py"), encoding="utf-8").read()
    assert "from solve_config import" in solve


def test_confirm_lineup_module_split():
    path = os.path.join(ROOT, "sim", "confirm_lineup.py")
    assert os.path.exists(path)
    src = open(path, encoding="utf-8").read()
    for name in ("parse_lineup", "validate_lineup", "validate_pool_contracts", "load_lineups"):
        assert f"def {name}(" in src, name
    confirm = open(os.path.join(ROOT, "sim", "confirm.py"), encoding="utf-8").read()
    assert "from confirm_lineup import" in confirm


def test_solve_guard_module_split():
    path = os.path.join(ROOT, "sim", "solve_guard.py")
    assert os.path.exists(path)
    src = open(path, encoding="utf-8").read()
    assert "class EvalGuard:" in src and "def _guarded_battle_eval(" in src
    solve = open(os.path.join(ROOT, "sim", "solve.py"), encoding="utf-8").read()
    assert "from solve_guard import" in solve


def test_repo_hygiene_core_split():
    script = open(os.path.join(ROOT, "scripts", "check_repo_hygiene.py"), encoding="utf-8").read()
    assert len(script.splitlines()) < 120
    assert "from aoqi.tools.repo_hygiene import" in script
    core = open(os.path.join(ROOT, "aoqi", "tools", "repo_hygiene.py"), encoding="utf-8").read()
    for name in ("check_repo", "doc_standard_violations", "relative_link_violations", "sensitive_tracked_violations"):
        assert f"def {name}(" in core, name

def test_sim_import_identity_guard():
    infer = open(os.path.join(ROOT, "aoqi", "newbie", "newbietraining_battle_infer.py"), encoding="utf-8").read()
    assert "from sim import replay_gate" not in infer
    assert "import replay_gate as replay_gate_mod" in infer
    gate = open(os.path.join(ROOT, "sim", "owned_model_gate.py"), encoding="utf-8").read()
    assert "from owned_contracts import" in gate
    assert "from sim.owned_contracts" not in gate
    boot = open(os.path.join(ROOT, "sim", "_sim_bootstrap.py"), encoding="utf-8").read()
    assert 'sys.modules.setdefault("_sim_bootstrap", _SELF)' in boot
    assert 'sys.modules.setdefault("sim._sim_bootstrap", _SELF)' in boot
    script_boot = open(os.path.join(ROOT, "scripts", "_bootstrap.py"), encoding="utf-8").read()
    assert 'SIM_DIR = os.path.join(REPO_ROOT, "sim")' in script_boot
    print("  ok  sim 顶层/包导入身份统一，owned_model_gate 无双重回退")


def test_aoqi_no_legacy_flat_import_aliases():
    init_path = os.path.join(ROOT, "aoqi", "__init__.py")
    init_src = open(init_path, encoding="utf-8").read()
    assert len(init_src.splitlines()) < 90, len(init_src.splitlines())
    assert "resolve_legacy_module" not in init_src
    assert "from .compat" not in init_src
    assert not os.path.exists(os.path.join(ROOT, "aoqi", "compat"))
    assert not os.path.exists(os.path.join(ROOT, "aoqi", "_compat.py"))
    # 顶层或子包不得再通过 from aoqi / from .. 导入平铺旧模块名
    legacy_flat = {
        "api_client", "credentials", "op_guard", "owned_contracts", "session",
        "write_utils", "xt_js", "arena_cli", "mail_cli", "pet_basic_cli",
        "cultivate", "cultivation_policy", "cultivation_scan", "activity_config",
        "challenge", "challenge_bridge", "challenge_candidates", "challenge_policy",
        "challenge_strategies", "newbietraining", "newbietraining_fallback",
        "shop_support", "pet_acquire", "pet_common", "pet_evo", "pet_matching",
        "pet_move", "pet_status", "claim_check", "exchange_policy", "preclaim",
        "reback_exchange_apply", "spirits_index", "affix", "service_content",
        "local_confirm_gate",
    }
    offenders = []
    for base in ("aoqi", "sim", "scripts", "tests"):
        for dirpath, dirnames, filenames in os.walk(os.path.join(ROOT, base)):
            dirnames[:] = [d for d in dirnames if d != "__pycache__"]
            for filename in sorted(filenames):
                if not filename.endswith(".py"):
                    continue
                path = os.path.join(dirpath, filename)
                if os.path.normpath(path) == os.path.normpath(init_path):
                    continue
                try:
                    tree = ast.parse(open(path, encoding="utf-8").read(), filename=path)
                except SyntaxError:
                    continue
                rel_file = os.path.relpath(path, ROOT).replace(os.sep, "/")
                package_parts = rel_file.split("/")[:-1]
                for node in ast.walk(tree):
                    if not isinstance(node, ast.ImportFrom):
                        continue
                    if node.level == 0:
                        hits_aoqi = node.module == "aoqi"
                    else:
                        keep = len(package_parts) - (node.level - 1)
                        if keep < 0:
                            hits_aoqi = False
                        else:
                            base_parts = package_parts[:keep]
                            if node.module:
                                base_parts = base_parts + node.module.split(".")
                            hits_aoqi = base_parts == ["aoqi"]
                    if hits_aoqi:
                        for alias in node.names:
                            if alias.name in legacy_flat:
                                offenders.append(f"{rel_file}:{alias.name}")
    assert not offenders, "仍存在旧平铺兼容导入，必须改为子包静态导入：" + ", ".join(offenders)
    print("  ok  aoqi 旧平铺兼容层已移除，无遗留兼容别名导入")


def main():
    tests = [
        (name, obj)
        for name, obj in sorted(globals().items())
        if name.startswith("test_") and callable(obj)
    ]
    for name, fn in tests:
        print(f"  -> {name}")
        fn()
    print(f"架构约束门禁测试通过（{len(tests)} 项）")


if __name__ == "__main__":
    main()
