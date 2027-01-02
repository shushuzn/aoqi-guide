"""逐梦之途挑战失败自动闭环的纯工具、候选池/阵容转换、摘要与参数解析核心。

从 `scripts/aoqi-newbietraining-loop.py` 迁入；脚本保留可注入 loader、run_cmd 兼容导出、回放门禁包装、闭环主流程与 CLI `main`。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import time

from aoqi.challenges import challenge as CHALLENGE
from aoqi.challenges import challenge_bridge
from aoqi.challenges import challenge_policy as CHALLENGE_POLICY
from aoqi.core import write_utils as WRITE_UTILS

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
HERE = os.path.join(REPO, "scripts")
SIM_DIR = os.path.join(REPO, "sim")
DEFAULT_OUT_DIR = os.path.join(os.path.dirname(REPO), "aoqi-challenge-loop")
DEFAULT_POOL = os.path.join(os.path.dirname(REPO), "aoqi-own-pool-pack-maxed.json")
DEFAULT_PANELS = os.path.join(os.path.dirname(REPO), "aoqi-own-panels.json")
DEFAULT_OWNED = os.path.join(os.path.dirname(REPO), "aoqi-owned.json")
DEFAULT_STATE = os.path.join(os.path.dirname(REPO), "aoqi-cultivation-state.json")
DEFAULT_PROFILE = os.path.dirname(REPO) + "/aoqi-sim-profile"
_OFFICIAL_SID_CACHE: set[str] | None = None


def assert_outside_repo(path: str, label: str) -> str:
    try:
        return WRITE_UTILS.assert_outside_repo(path, label=label, repo_root=REPO)
    except ValueError as exc:
        raise SystemExit(f"{label} 必须位于仓库外：{path}") from exc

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
        return CHALLENGE.build_battle_report(br)
    except Exception:
        return None

def load_bridge_module():
    return challenge_bridge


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
