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
import hashlib
import importlib.util
import json
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))


def _load_challenge_policy():
    path = os.path.join(HERE, "aoqi-challenge-policy.py")
    spec = importlib.util.spec_from_file_location("aoqi_challenge_policy_loop", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


CHALLENGE_POLICY = _load_challenge_policy()


def _load_write_utils():
    path = os.path.join(HERE, "aoqi-write-utils.py")
    spec = importlib.util.spec_from_file_location("aoqi_write_utils_for_aoqi_newbietraining_loop", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


WRITE_UTILS = _load_write_utils()
REPO = os.path.dirname(HERE)
SIM_DIR = os.path.join(REPO, "sim")
DEFAULT_OUT_DIR = os.path.join(os.path.dirname(REPO), "aoqi-challenge-loop")
DEFAULT_POOL = os.path.join(os.path.dirname(REPO), "aoqi-own-pool-pack-maxed.json")
DEFAULT_PANELS = os.path.join(os.path.dirname(REPO), "aoqi-own-panels.json")
DEFAULT_OWNED = os.path.join(os.path.dirname(REPO), "aoqi-owned.json")
DEFAULT_STATE = os.path.join(os.path.dirname(REPO), "aoqi-cultivation-state.json")
DEFAULT_PROFILE = os.path.dirname(REPO) + "/aoqi-sim-profile"


def assert_outside_repo(path: str, label: str) -> str:
    try:
        return WRITE_UTILS.assert_outside_repo(path, label=label, repo_root=REPO)
    except ValueError as exc:
        raise SystemExit(f"{label} 必须位于仓库外：{path}") from exc


def load_bt_module():
    path = os.path.join(HERE, "aoqi-newbietraining.py")
    spec = importlib.util.spec_from_file_location("aoqi_newbietraining_loop_bt", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def load_strategy_module():
    path = os.path.join(HERE, "aoqi-challenge-strategies.py")
    spec = importlib.util.spec_from_file_location("aoqi_challenge_strategies_loop", path)
    if spec is None or spec.loader is None:
        raise SystemExit(f"无法加载官方攻略模块：{path}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def load_bridge_module():
    path = os.path.join(HERE, "aoqi-challenge-bridge.py")
    spec = importlib.util.spec_from_file_location("aoqi_challenge_bridge_loop", path)
    if spec is None or spec.loader is None:
        raise SystemExit(f"无法加载挑战-培养桥接模块：{path}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def load_pet_move_module():
    path = os.path.join(HERE, "aoqi-pet-move.py")
    spec = importlib.util.spec_from_file_location("aoqi_pet_move_loop", path)
    if spec is None or spec.loader is None:
        raise SystemExit(f"无法加载取回背包模块：{path}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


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


def write_json(path: str, data) -> None:
    WRITE_UTILS.atomic_write_json(path, data, indent=2)


def read_json(path: str):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def conn_flags(args: argparse.Namespace) -> list[str]:
    if getattr(args, "cdp", None):
        return ["--cdp", str(args.cdp)]
    if getattr(args, "headless", False):
        flags = ["--headless"]
        if getattr(args, "chromium", None):
            flags += ["--chromium", str(args.chromium)]
        return flags
    return []


def file_digest(path: str | None) -> str:
    if not path or not os.path.exists(path):
        return "missing"
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def models_digest(models_dir: str) -> str:
    h = hashlib.sha256()
    if not os.path.isdir(models_dir):
        return "missing"
    for name in sorted(os.listdir(models_dir)):
        if not name.endswith(".json"):
            continue
        p = os.path.join(models_dir, name)
        st = os.stat(p)
        h.update(name.encode())
        h.update(str(st.st_size).encode())
        h.update(str(st.st_mtime_ns).encode())
    return h.hexdigest()


def effective_slots(args: argparse.Namespace) -> int:
    """闭环上阵数：--slots 为普通位上限（默认 6）；传契约配对时额外占一个召唤位。"""
    base = int(args.slots) if getattr(args, "slots", None) else 6
    return base + (1 if getattr(args, "summon_pair", None) else 0)


def solve_cache_key(args: argparse.Namespace, stage_path: str) -> str:
    parts = {
        "stage": file_digest(stage_path),
        "pool": file_digest(args.pool_file),
        "panel": file_digest(args.panel_file),
        "stargod": file_digest(args.stargod_file),
        "astrolabe": file_digest(args.astrolabe_file),
        "yuanhun": file_digest(args.yuanhun_file),
        "effects": file_digest(args.effects_file),
        "models": models_digest(os.path.join(SIM_DIR, "models")),
        "slots": effective_slots(args), "restarts": args.restarts, "max_rounds": args.max_rounds,
        "summon_pair": getattr(args, "_summon_pair_sids", None),
        "battle_seed": args.battle_seed, "confirm_seeds": args.confirm_seeds,
        "top_k": args.top_k,
    }
    raw = json.dumps(parts, sort_keys=True, ensure_ascii=False).encode()
    return hashlib.sha256(raw).hexdigest()


def parse_summon_pair_instances(spec: str | None) -> tuple[int, int] | None:
    """解析账号契约配对：召唤师实例id:契约兽实例id（与 lineup --summon-pair 同口径）。"""
    if not spec:
        return None
    parts = [x.strip() for x in str(spec).split(":")]
    if len(parts) != 2 or not all(x.isdigit() for x in parts):
        raise ValueError("--summon-pair 格式应为 召唤师实例id:契约兽实例id（例如 OWNER_PET_ID:CONTRACT_PET_ID）")
    owner_id, contract_id = int(parts[0]), int(parts[1])
    if owner_id <= 0 or contract_id <= 0 or owner_id == contract_id:
        raise ValueError("--summon-pair 需要两个不同的正整数实例 id")
    return owner_id, contract_id


_OFFICIAL_SID_CACHE = None


def official_index_sids() -> set[str]:
    """官方图鉴索引 sid 集合：同名同属性存在敌版/玩家版模型时优先官方索引 sid。"""
    global _OFFICIAL_SID_CACHE
    if _OFFICIAL_SID_CACHE is None:
        path = os.path.join(REPO, "docs", "data", "spirits-index.json")
        try:
            rows = read_json(path).get("rows") or []
            _OFFICIAL_SID_CACHE = {str(r[0]) for r in rows if isinstance(r, list) and r}
        except (OSError, ValueError):
            _OFFICIAL_SID_CACHE = set()
    return _OFFICIAL_SID_CACHE


def model_sid_for_pet(pet: dict, models_dir: str) -> str:
    """按模型名称/属性把背包宠物匹配到唯一模型 sid；同名时优先官方索引 sid，再排除敌方版本。"""
    name = str(pet.get("name") or "")
    attr = str(pet.get("attr") or "")
    matches: list[tuple[str, dict]] = []
    for fname in sorted(os.listdir(models_dir)):
        if not fname.endswith(".json"):
            continue
        md = read_json(os.path.join(models_dir, fname))
        if str(md.get("name") or "") != name:
            continue
        if attr and str(md.get("attr") or "") and str(md.get("attr")) != attr:
            continue
        matches.append((str(md.get("sid") or fname[:-5]), md))
    if len(matches) > 1:
        official = official_index_sids()
        official_matches = [x for x in matches if x[0] in official]
        if len(official_matches) == 1:
            matches = official_matches
    if len(matches) > 1:
        player_matches = [x for x in matches
                          if not str(x[1].get("notes") or "").startswith("敌方版本")]
        if len(player_matches) == 1:
            matches = player_matches
    if len(matches) != 1:
        raise ValueError(f"背包实例 {pet.get('id')}「{name}」匹配到 {len(matches)} 个模型：{[x[0] for x in matches]}")
    return matches[0][0]


def resolve_summon_pair(pair_spec: str | None, owned_path: str, models_dir: str):
    """校验账号快照中的召唤契约关系并解析为模型 sid 配对。"""
    pair = parse_summon_pair_instances(pair_spec)
    if not pair:
        return None, None
    owner_id, contract_id = pair
    owned = read_json(owned_path)
    pets = owned.get("pets") if isinstance(owned, dict) else None
    if not isinstance(pets, list):
        raise ValueError("aoqi-owned.json 缺少 pets 列表")
    by_id = {int(p["id"]): p for p in pets
             if isinstance(p, dict) and p.get("id") is not None}
    owner = by_id.get(owner_id)
    contract = by_id.get(contract_id)
    if not owner or str(owner.get("bag")) != "pack":
        raise ValueError(f"召唤师实例 {owner_id} 不在背包（bag=pack）")
    if not contract or str(contract.get("bag")) != "pack":
        raise ValueError(f"契约兽实例 {contract_id} 不在背包（bag=pack）")
    linked = int(contract.get("summonerId") or 0)
    if linked != owner_id:
        raise ValueError(f"契约兽实例 {contract_id} 的 summonerId={linked}，与配对召唤师 {owner_id} 不一致")
    summoned = int(owner.get("summonedId") or 0)
    if summoned and summoned != contract_id:
        raise ValueError(f"召唤师实例 {owner_id} 的 summonedId={summoned}，与配对契约兽 {contract_id} 不一致")
    if int(owner.get("summonerId") or 0) > 0:
        raise ValueError(f"召唤师实例 {owner_id} 自身是契约兽，不能作为召唤师")
    owner_sid = model_sid_for_pet(owner, models_dir)
    contract_sid = model_sid_for_pet(contract, models_dir)
    audit = {
        "ownerPetId": owner_id, "contractPetId": contract_id,
        "ownerSid": owner_sid, "contractSid": contract_sid,
        "ownerName": owner.get("name"), "contractName": contract.get("name"),
        "ownerRaceId": owner.get("raceId"), "contractRaceId": contract.get("raceId"),
    }
    return (owner_sid, contract_sid), audit


def map_sids_to_pet_ids(lineup, owned_path: str, models_dir: str,
                        summon_pair=None) -> tuple[list[tuple[int, int]], dict]:
    """把求解得到的 [[cell, sid], ...] 按模型名称映射为背包实例 [[cell, petId], ...]。

    ``summon_pair`` 为模型 sid 元组 (owner_sid, contract_sid)：仅此时允许契约兽映射，
    要求双方同时在阵（站位自由）、快照 summonerId/summonedId 双向一致。
    """
    owned = read_json(owned_path)
    pets = owned.get("pets") if isinstance(owned, dict) else None
    if not isinstance(pets, list):
        raise ValueError("aoqi-owned.json 缺少 pets 列表")
    if summon_pair:
        owner_sid, contract_sid = summon_pair
        cells = {str(s): int(c) for c, s in lineup}
        if owner_sid not in cells or contract_sid not in cells:
            raise ValueError("契约配对阵容必须同时包含召唤师与契约兽")
    by_name: dict[str, list[dict]] = {}
    pack_pets: list[dict] = []
    for p in pets:
        if not isinstance(p, dict):
            continue
        if str(p.get("bag")) != "pack":
            continue
        if p.get("id") is None or not p.get("name"):
            continue
        pack_pets.append(p)
        if int(p.get("summonerId") or 0) > 0:
            continue  # 通用名称映射永远排除契约兽；配对分支单独使用 contract_pet
        by_name.setdefault(str(p["name"]), []).append(p)
    by_id = {int(p["id"]): p for p in pack_pets}
    contract_pet = None
    owner_pet = None
    if summon_pair:
        owner_sid, contract_sid = summon_pair
        contract_md = read_json(os.path.join(models_dir, f"{contract_sid}.json"))
        owner_md = read_json(os.path.join(models_dir, f"{owner_sid}.json"))
        c_cands = [p for p in pack_pets
                   if int(p.get("summonerId") or 0) > 0
                   and str(p.get("name")) == str(contract_md.get("name") or "")]
        if len(c_cands) != 1:
            raise ValueError(f"契约兽模型 {contract_sid}「{contract_md.get('name')}」在背包中匹配到 {len(c_cands)} 个契约实例")
        contract_pet = c_cands[0]
        owner_id = int(contract_pet.get("summonerId") or 0)
        owner_pet = by_id.get(owner_id)
        if not owner_pet or str(owner_pet.get("name")) != str(owner_md.get("name") or ""):
            raise ValueError(f"契约兽实例 {contract_pet.get('id')} 的召唤师实例 {owner_id} 与模型 {owner_sid} 不一致")
    out: list[tuple[int, int]] = []
    audit = []
    for cell, sid in lineup:
        model_path = os.path.join(models_dir, f"{sid}.json")
        if not os.path.exists(model_path):
            raise ValueError(f"缺少模型 {sid}.json")
        md = read_json(model_path)
        name = str(md.get("name") or "")
        if summon_pair and str(sid) == summon_pair[1]:
            pet = contract_pet
            candidates = [contract_pet]
        elif summon_pair and str(sid) == summon_pair[0]:
            pet = owner_pet
            candidates = [owner_pet]
        else:
            candidates = by_name.get(name) or []
            if len(candidates) > 1:
                candidates = sorted(candidates, key=lambda p: int(p.get("id") or 0))
            pet = candidates[0] if candidates else None
        if pet is None:
            raise ValueError(f"模型 {sid}「{name}」在背包中没有可用实例（需 bag=pack 且非契约兽；契约兽须用 --summon-pair 配对）")
        out.append((int(cell), int(pet["id"])))
        audit.append({"cell": int(cell), "sid": str(sid), "name": name,
                      "petId": int(pet["id"]), "raceId": pet.get("raceId"),
                      "candidates": len(candidates)})
    out.sort()
    meta = {"mapped": audit}
    if summon_pair:
        meta["summonPair"] = {
            "ownerSid": summon_pair[0], "contractSid": summon_pair[1],
            "ownerPetId": int(owner_pet["id"]), "contractPetId": int(contract_pet["id"]),
        }
    return out, meta


def ps_from_pet_lineup(lineup: list[tuple[int, int]]) -> str:
    slots = ["0"] * 9
    for cell, pet_id in lineup:
        if 0 <= int(cell) < 9:
            slots[int(cell)] = str(int(pet_id))
    return "#".join(slots)


def lineup_to_spec(lineup) -> str:
    return ",".join(f"{int(c)}:{s}" for c, s in sorted((int(x[0]), str(x[1])) for x in lineup))


def run_cmd(cmd: list[str], timeout: float, cwd: str | None = None) -> dict:
    started = time.time()
    try:
        proc = subprocess.run(cmd, cwd=cwd or REPO, capture_output=True, text=True, timeout=float(timeout))
        return {
            "returncode": proc.returncode, "stdout": proc.stdout or "", "stderr": proc.stderr or "",
            "elapsedSec": round(time.time() - started, 1), "timeout": False, "command": cmd,
        }
    except subprocess.TimeoutExpired as exc:
        return {
            "returncode": 124, "stdout": str(exc.stdout or ""), "stderr": str(exc.stderr or ""),
            "elapsedSec": round(time.time() - started, 1), "timeout": True, "command": cmd,
            "error": f"timeout>{timeout}s",
        }


def parse_last_json(text: str) -> dict:
    """命令输出可能带进度/日志，尝试取最后一个 JSON 对象。"""
    text = (text or "").strip()
    if not text:
        return {}
    try:
        val = json.loads(text)
        return val if isinstance(val, dict) else {}
    except json.JSONDecodeError:
        pass
    idx = text.rfind("\n{")
    while idx >= 0:
        try:
            val = json.loads(text[idx + 1:])
            if isinstance(val, dict):
                return val
        except json.JSONDecodeError:
            pass
        idx = text.rfind("\n{", 0, idx)
    return {}


def sync_profile_args(args: argparse.Namespace) -> list[str]:
    out: list[str] = []
    for opt, attr in (
        ("--stargod-file", "stargod_file"), ("--astrolabe-file", "astrolabe_file"),
        ("--yuanhun-file", "yuanhun_file"), ("--effects-file", "effects_file"),
    ):
        if getattr(args, attr, None):
            out += [opt, str(getattr(args, attr))]
    return out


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


def choose_solve_candidate(solve_doc: dict) -> list[tuple[int, str]]:
    results = solve_doc.get("results") if isinstance(solve_doc, dict) else None
    if not isinstance(results, list):
        return []
    for r in results:
        state = r.get("state") if isinstance(r, dict) else None
        if isinstance(state, list) and state:
            return sorted((int(x[0]), str(x[1])) for x in state)
    return []


def extract_lineup_sids_from_file(path: str | None) -> list[list]:
    if not path or not os.path.exists(path):
        return []
    try:
        doc = read_json(path)
    except (OSError, ValueError):
        return []
    raw = None
    if isinstance(doc, list):
        raw = doc
    elif isinstance(doc, dict):
        if isinstance(doc.get("state"), list):
            raw = doc["state"]
        else:
            for value in doc.values():
                if isinstance(value, list) and value:
                    raw = value
                    break
    if not isinstance(raw, list):
        return []
    out = []
    for item in raw:
        if isinstance(item, (list, tuple)) and len(item) >= 2:
            out.append([int(item[0]), str(item[1])])
    return sorted(out, key=lambda x: (x[0], x[1]))


def battle_report_from_br(br: dict | None) -> dict | None:
    if not isinstance(br, dict):
        return None
    try:
        path = os.path.join(HERE, "aoqi-challenge.py")
        spec = importlib.util.spec_from_file_location("aoqi_challenge_for_bridge", path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod.build_battle_report(br)
    except Exception:
        return None


def write_cultivation_plan(out_dir: str, args: argparse.Namespace, *, reason: str,
                           stage_path: str | None = None, solve_doc: dict | None = None,
                           confirm_doc: dict | None = None, lineup_sids: list | None = None,
                           battle_report: dict | None = None,
                           resolved_pair=None, state_path: str | None = None) -> tuple[str, dict]:
    """在失败/无解节点生成只读 cultivation-plan.json，不发送任何培养或挑战写请求。"""
    plan_path = os.path.join(out_dir, "cultivation-plan.json")
    state_file = state_path or getattr(args, "state_file", None) or DEFAULT_STATE
    try:
        bridge = load_bridge_module()
        state = read_json(state_file) if state_file and os.path.exists(state_file) else {
            "collectedAt": None, "pets": []}
        stage = read_json(stage_path) if stage_path and os.path.exists(stage_path) else None
        lineup_pet_ids: list[int] = []
        if lineup_sids:
            try:
                mapped, _ = map_sids_to_pet_ids(
                    [(int(c), str(s)) for c, s in lineup_sids],
                    args.owned_file, os.path.join(SIM_DIR, "models"),
                    summon_pair=resolved_pair,
                )
                lineup_pet_ids = sorted({int(pid) for _, pid in mapped if int(pid) > 0})
            except Exception:
                lineup_pet_ids = []
        plan = bridge.build_plan(
            state=state, stage=stage, stage_path=stage_path,
            stage_id=str(stage.get("id")) if isinstance(stage, dict) else None,
            solve_doc=solve_doc, confirm_doc=confirm_doc, battle_report=battle_report,
            lineup_sids=lineup_sids, goal_pet_ids=lineup_pet_ids,
            state_path=state_file if state_file and os.path.exists(state_file) else None,
            panel_file=getattr(args, "panel_file", None),
            pool_file=getattr(args, "pool_file", None),
            source_reason=reason,
        )
        plan["ok"] = True
        plan["trigger"] = reason
    except Exception as exc:
        plan = {
            "schema": "aoqi-challenge-bridge/1",
            "ok": False,
            "readOnly": True,
            "trigger": reason,
            "error": f"{type(exc).__name__}: {exc}",
        }
    write_json(plan_path, plan)
    return plan_path, plan


def run_loop(args: argparse.Namespace) -> tuple[int, dict]:
    max_same_lineup_tries = CHALLENGE_POLICY.require_same_lineup_tries(
        getattr(args, "same_lineup_tries", CHALLENGE_POLICY.SAME_LINEUP_DEFAULT_TRIES),
        flag="--same-lineup-tries",
    )
    started = time.time()
    out_dir = assert_outside_repo(args.out_dir, "--out-dir")
    os.makedirs(out_dir, exist_ok=True)
    state_path = os.path.join(out_dir, "loop-state.json")
    state: dict = {
        "schema": "aoqi-challenge-loop/1",
        "ok": False,
        "stopReason": None,
        "attempt": 0,
        "steps": [],
        "sameLineupTries": max_same_lineup_tries,
        "startedAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }

    def step(event: str, message: str, **fields) -> None:
        rec = {"elapsedSec": round(time.time() - started, 1), "event": event,
               "message": message, **fields}
        state["steps"].append(rec)
        state["elapsedSec"] = rec["elapsedSec"]
        write_json(state_path, state)
        print(f"[progress +{rec['elapsedSec']}s] {message}", file=sys.stderr, flush=True)

    def finish(code: int, reason: str | None, message: str, **fields) -> tuple[int, dict]:
        state["ok"] = (code == 0)
        state["stopReason"] = reason
        state["message"] = message
        state["updatedAt"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        state["elapsedSec"] = round(time.time() - started, 1)
        state.update(fields)
        write_json(state_path, state)
        step("finish", message, stopReason=reason)
        return code, state

    stage_path = os.path.abspath(args.stage_file) if args.stage_file else None
    lineup_path = os.path.abspath(args.lineup_file) if args.lineup_file else None
    if args.hero_skill is None or args.psychics_skill is None or args.affix is None:
        return finish(1, "missing-formation-config",
                      "闭环写阵需要 --hero-skill、--psychics-skill、--affix，避免换阵清空配置")
    if not os.path.exists(args.pool_file):
        return finish(1, "missing-pool", f"找不到候选池 {args.pool_file}")
    if not os.path.exists(args.panel_file):
        plan_sids = extract_lineup_sids_from_file(lineup_path)
        plan_path, plan = write_cultivation_plan(
            out_dir, args, reason="missing-panel", stage_path=stage_path,
            lineup_sids=plan_sids)
        step("cultivation-plan", f"已生成只读培养计划（缺面板）：{plan_path}")
        return finish(1, "missing-panel", f"找不到面板文件 {args.panel_file}",
                      cultivationPlanPath=plan_path,
                      cultivationPlanStatus=plan.get("confirmStatus") if plan.get("ok") else "error")
    if not os.path.exists(args.owned_file):
        return finish(1, "missing-owned", f"找不到拥有快照 {args.owned_file}")

    models_dir = os.path.join(SIM_DIR, "models")
    resolved_pair = None
    pair_audit = None
    if getattr(args, "summon_pair", None):
        try:
            resolved_pair, pair_audit = resolve_summon_pair(
                args.summon_pair, args.owned_file, models_dir)
        except ValueError as exc:
            return finish(2, "invalid-summon-pair", str(exc))
        args._summon_pair_sids = [resolved_pair[0], resolved_pair[1]]
        state["summonPair"] = pair_audit
    else:
        args._summon_pair_sids = None
    slots = effective_slots(args)
    bt = load_bt_module()
    api = bt.load_api_module()
    client = api.AQLibClient(
        cdp=args.cdp, headless=bool(args.headless),
        chromium=args.chromium or os.environ.get("AOQI_CHROMIUM"), startup_timeout=60,
    )
    stages = bt.load_stage_config()
    challenge_seq = 0
    need_write_formation = False
    same_lineup_losses = 0
    same_lineup_key = None
    strategy_checked_stage = None
    last_battle_report = None
    current_confirm_file = str(args.confirm_file or "")
    current_confirm_stage = str(args.confirm_stage or "")

    try:
        with client:
            step("session", "已连接游戏会话，浏览器会话将在整个闭环中复用")
            while True:
                state["attempt"] += 1
                attempt = int(state["attempt"])
                if args.max_attempts and attempt > args.max_attempts:
                    return finish(2, "max-attempts", f"达到最大尝试次数 {args.max_attempts}")
                if args.max_duration_sec and time.time() - started > args.max_duration_sec:
                    return finish(2, "duration-limit", f"达到单批时长上限 {args.max_duration_sec}s")

                if need_write_formation:
                    if not args._pending_ps:
                        return finish(2, "missing-formation", "缺少待写入阵型")
                    if hasattr(bt, "validate_formation_contracts"):
                        pets = read_json(args.owned_file).get("pets")
                        try:
                            bt.validate_formation_contracts(args._pending_ps, pets if isinstance(pets, list) else [])
                        except Exception as exc:
                            return finish(2, "formation-contract-invalid",
                                          f"阵型校验失败：{exc}",
                                          ps=args._pending_ps)
                    res = client.eval(bt.build_formation_js(
                        args._pending_ps, args.wait_ms,
                        hero_skill=args.hero_skill, psychics_skill=args.psychics_skill,
                        affix_attribute_id=args.affix,
                    ))
                    form = bt.build_set_formation_result(
                        args._pending_ps, res, hero_skill=args.hero_skill,
                        psychics_skill=args.psychics_skill, affix_attribute_id=args.affix,
                    )
                    write_json(os.path.join(out_dir, f"formation-attempt{attempt}.json"), form)
                    if not form.get("ok"):
                        return finish(2, "formation-write-failed", "写阵/回读失败",
                                      formation=form)
                    step("formation", f"已写入新阵并回读校验（战力 {res.get('svc_power')}）")
                    need_write_formation = False
                    same_lineup_losses = 0
                    same_lineup_key = None

                # --- 发起一次实战挑战：所有挑战前强制本地确认门禁 ---
                if not current_confirm_file:
                    return finish(2, "local-confirm-required",
                                  "缺少本地确认文件 --confirm-file，已阻断挑战（禁止直接实战试探）")
                want_stages = [current_confirm_stage] if current_confirm_stage else None
                ok_conf, conf_issues, _conf_sum = WRITE_UTILS.validate_local_confirm_file(
                    current_confirm_file, want_stages)
                if not ok_conf:
                    return finish(2, "local-confirm-gate-failed",
                                  "本地模拟确认门禁未通过，已阻断挑战：" + "；".join(conf_issues),
                                  confirmFile=current_confirm_file)
                challenge_seq += 1
                action = bt.build_action("challenge")
                val = client.eval(bt.build_js(action, True, args.wait_ms))
                result_path = os.path.join(out_dir, f"challenge-attempt{attempt}.json")
                resp = val.get("response") if isinstance(val, dict) else None
                br = bt.battle_result(resp)
                result_doc = {
                    "ok": val.get("ok") if isinstance(val, dict) else False,
                    "applied": val.get("applied") if isinstance(val, dict) else False,
                    "op": "challenge", "attempt": attempt,
                    "response": resp, "before": val.get("before") if isinstance(val, dict) else None,
                    "after": val.get("after") if isinstance(val, dict) else None,
                    "errors": (val.get("errors") if isinstance(val, dict) else []) or [],
                    "payload": val.get("payload") if isinstance(val, dict) else None,
                    "elapsedSec": val.get("elapsedSec") if isinstance(val, dict) else None,
                }
                if br is None:
                    write_json(result_path, result_doc)
                    return finish(2, "challenge-no-result", "挑战回包没有 br 战斗结果",
                                  resultPath=result_path)
                try:
                    win = int(br.get("win"))
                except (TypeError, ValueError):
                    win = None
                result_doc["battleWin"] = win
                write_json(result_path, result_doc)
                if win == 0:
                    step("cleared", f"第 {attempt} 次挑战获胜（battleId={br.get('bi')}）",
                         battleId=br.get("bi"), resultPath=result_path)
                    return finish(0, None, "挑战获胜", resultPath=result_path,
                                  battleId=br.get("bi"))
                if win is None:
                    return finish(2, "challenge-bad-win", f"无法识别挑战结果 win={br.get('win')}",
                                  resultPath=result_path)

                # --- 战败：同一关同一阵容先刷关，刷满次数后才进入本地校准换阵 ---
                try:
                    ctx = bt.derive_direct_failure_context(val.get("before"), stages)
                except Exception as exc:
                    return finish(2, "context-error", f"无法从挑战前状态定位失败关卡：{exc}",
                                  resultPath=result_path)
                stage_key = (
                    str(ctx.get("stageId") or ""), int(ctx.get("mapId") or 0),
                    int(ctx.get("nodeId") or 0), int(ctx.get("levelIndex") or 0),
                )
                if same_lineup_key == stage_key:
                    same_lineup_losses += 1
                else:
                    same_lineup_key = stage_key
                    same_lineup_losses = 1
                if same_lineup_losses < max_same_lineup_tries:
                    result_doc["sameLineupAttempt"] = same_lineup_losses
                    result_doc["sameLineupTries"] = max_same_lineup_tries
                    write_json(result_path, result_doc)
                    step("battle-retry",
                         f"第 {attempt} 次挑战失败（battleId={br.get('bi')}），同阵刷关 "
                         f"{same_lineup_losses}/{max_same_lineup_tries}，继续原阵挑战",
                         battleId=br.get("bi"), sameLineupTry=same_lineup_losses,
                         maxTries=max_same_lineup_tries, resultPath=result_path)
                    continue
                log_dir = os.path.join(out_dir, "battlelogs")
                log_path, log_summary = bt.save_server_battle_log(br, log_dir, challenge_seq)
                result_doc.update({
                    "stopReason": "battle-lost", "battleLost": True,
                    "stopContext": ctx, "battleLogPath": log_path,
                    "battleLogSummary": log_summary,
                })
                enemy_path = os.path.join(out_dir, f"challenge-attempt{attempt}-enemy.json")
                team_id = ctx.get("enemyTeamId")
                if team_id:
                    eres = client.eval(bt.build_enemy_team_js(int(team_id)))
                    if isinstance(eres, dict) and eres.get("ok"):
                        write_json(enemy_path, eres)
                    else:
                        result_doc["enemyTeamError"] = "敌方队伍查询失败"
                write_json(result_path, result_doc)
                last_battle_report = battle_report_from_br(br)
                step("battle-lost", f"第 {attempt} 次挑战失败（battleId={br.get('bi')}，耗时 {val.get('elapsedSec')}s），"
                                    f"同阵已刷 {same_lineup_losses}/{max_same_lineup_tries} 次，优先读取官方攻略")

                # --- 优先读取官方通用挑战攻略（1036_1，只读）：有完整可用阵容则直接写阵挑战；
                # 缺失精灵若可直接新获得/领取则停下提示用户确认，不当作“缺精灵阻塞”直接进回退求解。
                if team_id and strategy_checked_stage != stage_key:
                    strategy_checked_stage = stage_key
                    sdoc = query_official_strategy(client, int(team_id), args, stages, val.get("before"))
                    strategy_path = os.path.join(out_dir, f"strategy-attempt{attempt}.json")
                    write_json(strategy_path, sdoc)
                    analysis = sdoc.get("analysis") if isinstance(sdoc.get("analysis"), dict) else {}
                    state["officialStrategy"] = {
                        "ok": sdoc.get("ok"),
                        "path": strategy_path,
                        "teamId": int(team_id),
                        "summary": analysis.get("summary"),
                    }
                    if sdoc.get("ok") and analysis.get("officialAvailable"):
                        missing = analysis.get("missingPets") or []
                        direct_missing = [mp for mp in missing if mp.get("directClaimAvailable")]
                        if direct_missing:
                            names = "、".join(
                                f"{mp.get('name') or mp.get('raceId')}（raceId={mp.get('raceId')}）"
                                for mp in direct_missing
                            )
                            hints = []
                            for mp in direct_missing:
                                for src in mp.get("directClaimSources") or []:
                                    hint = src.get("applyHint") or src.get("note")
                                    if hint:
                                        hints.append(f"raceId={mp.get('raceId')}：{hint}")
                            return finish(
                                2, "strategy-missing-pet-direct-claimable",
                                f"官方攻略缺少精灵 {names}，但可直接新获得/领取；请用户确认后领取"
                                f"（{'; '.join(hints)}），本闭环不代发领取",
                                strategyPath=strategy_path, missingPets=direct_missing,
                            )
                        form = analysis.get("accountFormation") if isinstance(analysis.get("accountFormation"), dict) else {}
                        if form.get("valid") and form.get("ps"):
                            move_to_pack = form.get("moveToPack") or []
                            if move_to_pack:
                                pm = load_pet_move_module()
                                for mv in move_to_pack:
                                    pid = int(mv.get("petId") or 0)
                                    mres = client.eval(pm.build_move_js(pid, args.wait_ms))
                                    move_path = os.path.join(out_dir, f"strategy-move-attempt{attempt}-{pid}.json")
                                    write_json(move_path, mres)
                                    if not (isinstance(mres, dict) and mres.get("ok")):
                                        errs = (mres or {}).get("errors") if isinstance(mres, dict) else None
                                        return finish(
                                            2, "official-strategy-move-failed",
                                            f"官方攻略所需精灵 {mv.get('name')}（实例 {pid}）从仓库取回背包失败："
                                            f"{errs or (mres or {}).get('response') if isinstance(mres, dict) else mres}",
                                            strategyPath=strategy_path, movePath=move_path,
                                        )
                                step("move-to-pack",
                                     f"官方攻略所需仓库精灵已取回背包：{len(move_to_pack)} 只",
                                     petIds=[int(mv.get("petId") or 0) for mv in move_to_pack])
                            args._pending_ps = form["ps"]
                            need_write_formation = True
                            same_lineup_losses = 0
                            same_lineup_key = None
                            step("official-strategy",
                                 f"官方攻略 1036_1 可用：映射背包实例并写阵继续挑战（{strategy_path}）",
                                 strategyPath=strategy_path, ps=form["ps"])
                            continue
                        step("official-strategy",
                             f"官方攻略存在但账号无法直接组成完整阵型（缺 {len(analysis.get('missingPets') or [])} 只，{strategy_path}），继续本地模拟回退")
                    else:
                        step("official-strategy",
                             f"官方攻略 1036_1 查询无可用阵容（{sdoc.get('error') or 'empty'}，{strategy_path}），继续本地模拟回退")

                fb_out = os.path.join(out_dir, f"fallback-attempt{attempt}.json")
                fb_stage = os.path.join(out_dir, f"stage-attempt{attempt}.json")
                fb_cmd = [
                    sys.executable, os.path.join(HERE, "aoqi-newbietraining-fallback.py"),
                    "--result", result_path, "--out", fb_out, "--stage-out", fb_stage,
                    "--battle-log", log_path, "--own-file", args.pool_file,
                    "--panel-file", args.panel_file, "--no-solve",
                    "--timeout", str(args.solve_timeout),
                ]
                if os.path.exists(enemy_path):
                    fb_cmd += ["--enemy-team", enemy_path]
                if stage_path and os.path.exists(stage_path):
                    fb_cmd += ["--stage-file", stage_path]
                fb_cmd += sync_profile_args(args)
                fb_res = run_cmd(fb_cmd, timeout=args.fallback_timeout, cwd=REPO)
                fb_doc = read_json(fb_out) if os.path.exists(fb_out) else {}
                if fb_res["returncode"] != 0 or fb_doc.get("ok") is False:
                    return finish(2, "fallback-blocked",
                                  f"本地回退未完成（rc={fb_res['returncode']}）",
                                  fallback=fb_doc, fallbackStderr=fb_res.get("stderr", "")[-2000:])
                stage_path = str(fb_doc.get("stagePath") or fb_stage)
                step("calibrated", f"关卡已按战报校准：{stage_path}",
                     calibrationDiffs=len(fb_doc.get("calibrationDiffs") or []))

                # --- 战报回放门禁 ---
                replay_out = os.path.join(out_dir, f"replay-attempt{attempt}.json")
                gate_rc, gate_doc = run_replay_gate(
                    args, stage_path, log_path, lineup_path, replay_out, args.confirm_seeds)
                if gate_rc != 0:
                    checks = (gate_doc.get("checks") or {})
                    hp_mismatch = (checks.get("maxHp") or {}).get("mismatches") or []
                    own_hp_bad = [x for x in hp_mismatch if x.get("side") == "A"]
                    if own_hp_bad:
                        sids = [str(x.get("sid")) for x in own_hp_bad if x.get("sid")]
                        step("refresh-panels", f"回放门禁发现己方面板偏差，刷新面板：{','.join(sids)}")
                        ref = refresh_panels(args, sids, timeout=args.refresh_timeout, force=True)
                        if ref["returncode"] != 0:
                            return finish(2, "panel-refresh-failed", "刷新面板失败",
                                          refresh=ref)
                        gate_rc, gate_doc = run_replay_gate(
                            args, stage_path, log_path, lineup_path, replay_out, args.confirm_seeds)
                if gate_rc != 0:
                    return finish(2, "replay-gate-failed",
                                  "回放门禁不一致，停止盲打", replayGate=gate_doc)
                step("replay-gate", "战报回放门禁通过（初始气势/契约复生/进场生命/行动序列一致）",
                     matchedSeeds=((gate_doc.get("checks") or {}).get("outcomeReplay") or {}).get("matchedSeeds"))

                # --- 求解（相同输入命中缓存则复用） ---
                work_dir = os.path.join(out_dir, f"solve-attempt{attempt}")
                os.makedirs(work_dir, exist_ok=True)
                cache_meta_path = os.path.join(out_dir, "solve-cache.json")
                cache_meta = read_json(cache_meta_path) if os.path.exists(cache_meta_path) else {}
                key = solve_cache_key(args, stage_path)
                solve_path = os.path.join(work_dir, "solve.json")
                if cache_meta.get("key") == key and cache_meta.get("out") and os.path.exists(cache_meta["out"]):
                    solve_path = cache_meta["out"]
                    solve_doc = read_json(solve_path)
                    step("solve-cache", f"命中求解缓存：{solve_path}")
                else:
                    step("solve", "开始本地求解（多 seed 复评并行）")
                    solve_cmd = [
                        sys.executable, os.path.join(SIM_DIR, "solve.py"),
                        "--stage-file", stage_path, "--own-file", args.pool_file,
                        "--panel-file", args.panel_file, "--slots", str(slots),
                        "--restarts", str(args.restarts), "--max-rounds", str(args.max_rounds),
                        "--battle-seed", str(args.battle_seed), "--policy", "column",
                        "--battle-seeds", args.confirm_seeds, "--seed-top-k", str(args.top_k),
                        "--out", solve_path,
                    ] + sync_profile_args(args)
                    if resolved_pair:
                        solve_cmd += ["--summon-pair", f"{resolved_pair[0]}:{resolved_pair[1]}"]
                    res = run_cmd(solve_cmd, timeout=args.solve_timeout, cwd=SIM_DIR)
                    if res["returncode"] != 0 or not os.path.exists(solve_path):
                        return finish(2, "solve-failed", f"本地求解失败（rc={res['returncode']}）",
                                      solveResult=res)
                    solve_doc = read_json(solve_path)
                    if not solve_doc.get("solution_found"):
                        plan_sids = extract_lineup_sids_from_file(lineup_path) or choose_solve_candidate(solve_doc)
                        plan_path, plan = write_cultivation_plan(
                            out_dir, args, reason="no-solution-found", stage_path=stage_path,
                            solve_doc=solve_doc, lineup_sids=plan_sids,
                            battle_report=last_battle_report, resolved_pair=resolved_pair)
                        step("cultivation-plan", f"已生成只读培养计划：{plan_path}"
                             f"（confirmStatus={plan.get('confirmStatus') if plan.get('ok') else 'error'}，"
                             f"actions={plan.get('recommendedActionCount', 0) if plan.get('ok') else 0}）")
                        return finish(2, "no-solution-found",
                                      f"未找到可行解：{solve_doc.get('verdict_note') or solve_doc.get('verdict')}",
                                      solvePath=solve_path, cultivationPlanPath=plan_path,
                                      cultivationPlanStatus=plan.get("confirmStatus") if plan.get("ok") else "error")
                    write_json(cache_meta_path, {"key": key, "out": solve_path})
                    step("solve", f"求解完成：{solve_doc.get('verdict')}（{res['elapsedSec']}s，结果 {solve_path}）")
                if not solve_doc.get("solution_found"):
                    plan_sids = extract_lineup_sids_from_file(lineup_path) or choose_solve_candidate(solve_doc)
                    plan_path, plan = write_cultivation_plan(
                        out_dir, args, reason="no-solution-found", stage_path=stage_path,
                        solve_doc=solve_doc, lineup_sids=plan_sids,
                        battle_report=last_battle_report, resolved_pair=resolved_pair)
                    step("cultivation-plan", f"已生成只读培养计划：{plan_path}"
                         f"（confirmStatus={plan.get('confirmStatus') if plan.get('ok') else 'error'}，"
                         f"actions={plan.get('recommendedActionCount', 0) if plan.get('ok') else 0}）")
                    return finish(2, "no-solution-found",
                                  solve_doc.get("verdict_note") or "未找到可行解", solvePath=solve_path,
                                  cultivationPlanPath=plan_path,
                                  cultivationPlanStatus=plan.get("confirmStatus") if plan.get("ok") else "error")

                # --- 选候选阵容 → 刷新候选面板 → 多 seed 并行确认 ---
                chosen = None
                last_confirm_doc = None
                candidates = solve_doc.get("results") or []
                for idx, cand in enumerate(candidates[:max(1, int(args.top_k))]):
                    raw_lineup = sorted((int(x[0]), str(x[1])) for x in (cand.get("state") or []))
                    if not raw_lineup:
                        continue
                    try:
                        pet_lineup, map_audit = map_sids_to_pet_ids(
                            raw_lineup, args.owned_file, models_dir, summon_pair=resolved_pair)
                    except ValueError as exc:
                        step("confirm", f"候选 {idx + 1} 无法映射背包实例：{exc}")
                        continue
                    sids = [s for _, s in raw_lineup]
                    step("refresh-panels", f"刷新候选 {idx + 1} 上阵精灵面板：{','.join(sids)}")
                    ref = refresh_panels(args, sids, timeout=args.refresh_timeout)
                    if ref["returncode"] != 0:
                        return finish(2, "panel-refresh-failed", "刷新候选面板失败", refresh=ref)
                    confirm_out = os.path.join(work_dir, f"confirm-cand{idx + 1}.json")
                    conf_cmd = [
                        sys.executable, os.path.join(SIM_DIR, "confirm.py"),
                        "--stage-file", stage_path, "--own-file", args.pool_file,
                        "--panel-file", args.panel_file, "--lineup", lineup_to_spec(raw_lineup),
                        "--slots", str(slots),
                        "--battle-seeds", args.confirm_seeds, "--jobs", str(args.confirm_jobs),
                        "--policy", "column", "--threshold", "0",
                        "--max-rounds", str(args.max_rounds), "--out", confirm_out, "--quiet",
                    ] + sync_profile_args(args)
                    if resolved_pair:
                        conf_cmd += ["--summon-pair", f"{resolved_pair[0]}:{resolved_pair[1]}"]
                    cres = run_cmd(conf_cmd, timeout=args.confirm_timeout, cwd=SIM_DIR)
                    cdoc = read_json(confirm_out) if os.path.exists(confirm_out) else {}
                    last_confirm_doc = cdoc
                    step("confirm", f"候选 {idx + 1} 多 seed 确认 rc={cres['returncode']}（{cres['elapsedSec']}s），"
                                    f"verdict={cdoc.get('verdict')}")
                    if cres["returncode"] == 0 and cdoc.get("verdict") == "confirmed":
                        chosen = {
                            "rawLineup": [[c, s] for c, s in raw_lineup],
                            "petLineup": [[c, p] for c, p in pet_lineup],
                            "ps": ps_from_pet_lineup(pet_lineup),
                            "mapAudit": map_audit,
                            "confirmPath": confirm_out,
                        }
                        break
                if not chosen:
                    plan_sids = extract_lineup_sids_from_file(lineup_path) or choose_solve_candidate(solve_doc)
                    plan_path, plan = write_cultivation_plan(
                        out_dir, args, reason="confirm-failed", stage_path=stage_path,
                        solve_doc=solve_doc, confirm_doc=last_confirm_doc,
                        lineup_sids=plan_sids, battle_report=last_battle_report,
                        resolved_pair=resolved_pair)
                    step("cultivation-plan", f"已生成只读培养计划：{plan_path}"
                         f"（confirmStatus={plan.get('confirmStatus') if plan.get('ok') else 'error'}，"
                         f"actions={plan.get('recommendedActionCount', 0) if plan.get('ok') else 0}）")
                    return finish(2, "confirm-failed", "所有候选阵容均未通过多 seed 确认",
                                  cultivationPlanPath=plan_path,
                                  cultivationPlanStatus=plan.get("confirmStatus") if plan.get("ok") else "error")

                lineup_path = os.path.join(work_dir, "chosen-lineup.json")
                write_json(lineup_path, {str(ctx.get("stageId")): chosen["rawLineup"]})
                args._pending_ps = chosen["ps"]
                current_confirm_file = str(chosen.get("confirmPath") or "")
                current_confirm_stage = ""
                need_write_formation = True
                step("next", f"新阵已确认，写阵后直接继续挑战（ps={chosen['ps']}）",
                     ps=chosen["ps"])
    except KeyboardInterrupt:
        return finish(130, "user-interrupt", "用户中断，已停止闭环")
    except Exception as exc:
        return finish(2, "exception", f"{type(exc).__name__}: {exc}")
    return finish(2, "loop-ended", "循环结束")


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="逐梦之途挑战失败自动闭环（复用单浏览器会话）")
    group = ap.add_mutually_exclusive_group()
    group.add_argument("--cdp", help="已登录 H5 浏览器 CDP 地址（默认复用 127.0.0.1:9333）")
    group.add_argument("--headless", action="store_true", help="复用共享无头登录会话（首次自动启动，不重复登录）")
    ap.add_argument("--chromium", help="配合 --headless 指定 Chromium 可执行文件")
    ap.add_argument("--user-said", required=True, help="用户明确要求继续挑战的原话")
    ap.add_argument("--confirm-file", default="", help="首次挑战必填：sim/confirm.py 输出 JSON（verdict=confirmed）")
    ap.add_argument("--confirm-stage", default="", help="可选：指定本地确认结果中的目标关卡 ID；省略时要求至少一个 cleared 关卡")
    ap.add_argument("--out-dir", default=DEFAULT_OUT_DIR, help="闭环状态/日志输出目录（仓库外）")
    ap.add_argument("--stage-file", help="当前校准关卡 JSON（省略时由失败日志生成）")
    ap.add_argument("--lineup-file", help="当前布阵 JSON（省略时由失败日志解析）")
    ap.add_argument("--pool-file", default=DEFAULT_POOL, help="背包已建模候选池 JSON")
    ap.add_argument("--owned-file", default=DEFAULT_OWNED, help="账号拥有快照 JSON")
    ap.add_argument("--state-file", default=DEFAULT_STATE,
                    help="账号培养状态 JSON（用于生成只读培养计划；缺省尝试仓库外默认快照）")
    ap.add_argument("--panel-file", default=DEFAULT_PANELS, help="己方实际面板 JSON")
    ap.add_argument("--stargod-file", default=os.path.join(DEFAULT_PROFILE, "stargods.json"))
    ap.add_argument("--astrolabe-file", default=os.path.join(DEFAULT_PROFILE, "astrolabe.json"))
    ap.add_argument("--yuanhun-file", default=os.path.join(DEFAULT_PROFILE, "yuanhun.json"))
    ap.add_argument("--effects-file", default=os.path.join(DEFAULT_PROFILE, "effects.json"))
    ap.add_argument("--hero-skill", type=int, required=True, help="新阵英雄技 id")
    ap.add_argument("--psychics-skill", type=int, required=True, help="新阵通灵/战术技 id")
    ap.add_argument("--affix", type=int, required=True, help="新阵阵法属性 id")
    ap.add_argument("--slots", type=int, default=6,
                    help="普通位上阵上限（默认 6）；传 --summon-pair 时实际总上阵数为该值+1")
    ap.add_argument("--same-lineup-tries", type=int, default=CHALLENGE_POLICY.SAME_LINEUP_DEFAULT_TRIES,
                    help="同一关同一阵容连续刷关次数下限（默认 10，不得低于 10；中途获胜即停，刷满仍失败才校准换阵）")
    ap.add_argument("--summon-pair", default=None,
                    help="契约配对：召唤师实例id:契约兽实例id（如 OWNER_PET_ID:CONTRACT_PET_ID）；"
                         "启用 7 人阵并要求双方同时在阵、站位自由，solve/confirm 同步校验配对")
    ap.add_argument("--restarts", type=int, default=12)
    ap.add_argument("--top-k", type=int, default=3)
    ap.add_argument("--battle-seed", type=int, default=1)
    ap.add_argument("--confirm-seeds", default="1,2,3,4,5,6,7,8,9,10,42,60")
    ap.add_argument("--confirm-jobs", type=int, default=4)
    ap.add_argument("--max-rounds", type=int, default=30)
    ap.add_argument("--max-attempts", type=int, default=0, help="最多挑战次数（0=一直循环到过关/硬阻塞）")
    ap.add_argument("--max-duration-sec", type=float, default=0.0, help="单批时长上限（0=不限）")
    ap.add_argument("--wait-ms", type=int, default=8000)
    ap.add_argument("--fallback-timeout", type=float, default=60.0)
    ap.add_argument("--replay-timeout", type=float, default=120.0)
    ap.add_argument("--refresh-timeout", type=float, default=120.0)
    ap.add_argument("--solve-timeout", type=float, default=300.0)
    ap.add_argument("--confirm-timeout", type=float, default=180.0)
    ap.add_argument("--out", help="最终闭环摘要输出 JSON（默认 out-dir/loop-result.json）")
    return ap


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
