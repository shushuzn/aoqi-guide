#!/usr/bin/env python3
"""逐梦之途挑战失败自动闭环：解析战报 → 回放门禁 → 求解 → 多 seed 确认 → 写阵 → 继续挑战。

与单次 `aoqi-newbietraining.py` 的区别：
- 整个流程复用同一个 AQLibClient 浏览器会话（写阵后不重启浏览器直接挑战）；
- 每次战斗失败自动调用 fallback 校准（异步脚本由本闭环同步等待，便于下一步门禁）；
- 进入求解/开战前强制通过 `sim/replay_gate.py`，检查初始气势、契约复生、进场生命与主行动序列；
- 多 seed 确认在单进程内并行执行，并缓存相同输入下的求解结果；
- 每步向 stderr 输出带耗时的 `[progress +Xs]`，状态原子写入仓库外 loop-state.json；
- 仅本地无解、掉线/停服/凭据失效、回放门禁不一致、缺数据或用户打断时停止。
"""
from __future__ import annotations

import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def _load_challenge_policy():
    repo = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    import sys
    if repo not in sys.path:
        sys.path.insert(0, repo)
    from aoqi import challenge_policy
    return challenge_policy


CHALLENGE_POLICY = _load_challenge_policy()


_repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _repo_root not in sys.path:
    sys.path.insert(0, _repo_root)

from aoqi import challenge as CHALLENGE  # noqa: E402,F401
from aoqi import (
    challenge_bridge,  # noqa: E402
    challenge_strategies,  # noqa: E402
    pet_move,  # noqa: E402
)
from aoqi import newbietraining as NEWBIETRAINING  # noqa: E402
from aoqi.newbietraining_loop import (  # noqa: E402,F401
    assert_outside_repo,
    battle_report_from_br,
    build_parser,
    choose_solve_candidate,
    conn_flags,
    effective_slots,
    extract_lineup_sids_from_file,
    file_digest,
    lineup_to_spec,
    map_sids_to_pet_ids,
    model_sid_for_pet,
    models_digest,
    official_index_sids,
    parse_last_json,
    parse_summon_pair_instances,
    ps_from_pet_lineup,
    read_json,
    resolve_summon_pair,
    run_cmd,
    solve_cache_key,
    sync_profile_args,
    write_cultivation_plan,
    write_json,
)
from aoqi.newbietraining_loop_runner import run_loop as _run_loop  # noqa: E402

REPO = os.path.dirname(HERE)
SIM_DIR = os.path.join(REPO, "sim")
DEFAULT_OUT_DIR = os.path.join(os.path.dirname(REPO), "aoqi-challenge-loop")
DEFAULT_POOL = os.path.join(os.path.dirname(REPO), "aoqi-own-pool-pack-maxed.json")
DEFAULT_PANELS = os.path.join(os.path.dirname(REPO), "aoqi-own-panels.json")
DEFAULT_OWNED = os.path.join(os.path.dirname(REPO), "aoqi-owned.json")
DEFAULT_STATE = os.path.join(os.path.dirname(REPO), "aoqi-cultivation-state.json")
DEFAULT_PROFILE = os.path.dirname(REPO) + "/aoqi-sim-profile"


def load_bt_module():
    return NEWBIETRAINING


def load_strategy_module():
    return challenge_strategies


def load_bridge_module():
    return challenge_bridge


def load_pet_move_module():
    return pet_move




def query_official_strategy(client, team_id: int, args: argparse.Namespace, stages: dict,
                            state_snapshot) -> dict:
    """只读查询 1036_1 官方通用挑战攻略，并按拥有缓存/进化配置判定缺失精灵获取方式。"""
    smod = load_strategy_module()
    raw = client.eval(smod.build_query_js(int(team_id), args.wait_ms))
    owned_doc = read_json(args.owned_file)
    pets = owned_doc.get("pets") if isinstance(owned_doc, dict) else []
    return smod.build_strategy_doc(
        raw, team_id=int(team_id),
        owned_pets=[p for p in pets if isinstance(p, dict)] if isinstance(pets, list) else [],
        evo_entries=smod.load_evo_entries(os.path.join(REPO, "docs", "data", "pet-evo-config.json")),
        stages=stages, state=state_snapshot,
    )


def refresh_panels(args: argparse.Namespace, sids: list[str], timeout: float = 120.0,
                   force: bool = False) -> dict:
    cmd = [
        sys.executable, os.path.join(HERE, "aoqi-refresh.py"),
        "--need", "panels", "--panel-sids", ",".join(sorted(set(str(s) for s in sids))),
        "--json",
    ] + (["--force"] if force else []) + conn_flags(args)
    return run_cmd(cmd, timeout=timeout, cwd=REPO)

def run_replay_gate(args: argparse.Namespace, stage_path: str, log_path: str,
                    lineup_path: str | None, out_path: str, seeds: str) -> tuple[int, dict]:
    cmd = [
        sys.executable, os.path.join(SIM_DIR, "replay_gate.py"),
        "--battle-log", log_path, "--stage-file", stage_path,
        "--panel-file", args.panel_file, "--seeds", str(seeds),
        "--max-rounds", str(args.max_rounds), "--policy", "column",
        "--out", out_path, "--quiet",
    ]
    if lineup_path:
        cmd += ["--lineup-file", lineup_path]
    for opt, attr in (("--stargod-file", "stargod_file"), ("--effects-file", "effects_file")):
        if getattr(args, attr, None):
            cmd += [opt, str(getattr(args, attr))]
    res = run_cmd(cmd, timeout=args.replay_timeout, cwd=REPO)
    data = read_json(out_path) if os.path.exists(out_path) else {}
    return res["returncode"], data


def run_loop(args: argparse.Namespace) -> tuple[int, dict]:
    return _run_loop(
        args,
        run_cmd=run_cmd,
        load_bt_module=load_bt_module,
        load_pet_move_module=load_pet_move_module,
        query_official_strategy=query_official_strategy,
        refresh_panels=refresh_panels,
        run_replay_gate=run_replay_gate,
    )


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    lineup_error = CHALLENGE_POLICY.validate_same_lineup_tries(args.same_lineup_tries, flag="--same-lineup-tries")
    if lineup_error:
        print(lineup_error, file=sys.stderr)
        return 2
    if args.wait_ms < 1:
        print("错误：--wait-ms 必须为正整数", file=sys.stderr)
        return 2
    if not str(args.user_said or "").strip():
        raise SystemExit("--user-said 不能为空")
    args._pending_ps = None
    code, state = run_loop(args)
    out_path = os.path.abspath(args.out or os.path.join(args.out_dir, "loop-result.json"))
    assert_outside_repo(out_path, "--out")
    write_json(out_path, state)
    print(json.dumps({
        "ok": code == 0, "code": code, "stopReason": state.get("stopReason"),
        "message": state.get("message"), "attempt": state.get("attempt"),
        "elapsedSec": state.get("elapsedSec"), "out": out_path,
    }, ensure_ascii=False, indent=1))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
