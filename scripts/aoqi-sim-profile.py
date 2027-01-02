"""把账号培养快照导出为模拟器输入（全部写仓库外）。

输出目录：
- panels.json     {sid: {life, pa, pd, ma, md, speed}}  实际六维面板（唯一属性来源，已含全部属性养成）
- stargods.json   {sid: [{index, defineId, name, quality, level, starGodType, ...}]}  星神槽位
- astrolabe.json  {sid: {raw, breakthrough, twinkleCount, selected: [...], chance: {...}}}  星轨（天迹星轮）选中星迹
- yuanhun.json    {sid: {slots: [{jobId, jobName, jobLevel, effectDesc, chance, ...}], chance: {...}}}  元魂等阶
- effects.json    {sid: {"mods": [...], "chance": {...}, "flags": {...}, "sources": [...]}}  面板之外已确认的战斗效果
- meta.json       来源快照时间、导出数量、各养成系统的防重复计算口径

防重复计算口径：
- 六维属性只读 ``panels.json``（实际 battleProperty 已聚合等级/天赋/星神/星轮/源兽/元魂/专精/装备）；
- 星轮选中星迹与元魂等阶里的暴击/防暴/命中/闪避/破击/格挡属于面板外概率属性，
  汇总到 ``effects.json.chance``；生命率/攻防/速度等仍跳过，不重复叠；
- 星轮/元魂等阶里的抵抗之力、强化之力按官方属性串原值汇总到 ``effects.json.flags``；
  特殊触发文本暂不硬猜，写入审计字段。

只读本地快照与官方公开配置，不连接游戏、不写账号、不写入仓库。
用法::

    python3 scripts/aoqi-sim-profile.py \
        --state ../aoqi-cultivation-state.json \
        --stargod-state ../aoqi-stargod-state.json \
        --raw-pets ../aoqi-raw-pets.json \
        --out-dir ../aoqi-sim-profile
"""

from __future__ import annotations

import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
_repo_root = REPO
if _repo_root not in sys.path:
    sys.path.insert(0, _repo_root)

from aoqi import write_utils as WRITE_UTILS  # noqa: E402
from aoqi.sim_profile import (  # noqa: E402,F401
    _FLAG_PROPS,
    ASTROLABE_CONFIG_URL,
    BADGE_CONFIG_URL,
    CHANCE_FIELDS,
    CHANCE_LABELS,
    EFFECT_RULES,
    PANEL_STAT_PROPS,
    STAT_KEYS,
    _as_bool,
    _as_int,
    _astrolabe_define_view,
    _merge_chance,
    _merge_flags,
    _normalize_config_map,
    _pet_sid,
    chance_modeled_lines,
    export_profile,
    extract_flag_points,
    load_astrolabe,
    load_config_data,
    load_effects,
    load_panels,
    load_raw_pet_meta,
    load_stargods,
    load_yuanhun_grades,
    make_sid_resolver,
    parse_astrolabe_raw,
    parse_chance_props,
    parse_nonstat_effects,
)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="导出模拟器用的账号实际面板、星神、星轨与元魂等阶（仓库外）")
    ap.add_argument("--state", required=True, help="aoqi-cultivation-state.json")
    ap.add_argument("--stargod-state", default=None, help="aoqi-stargod-state.json")
    ap.add_argument("--raw-pets", default=None, help="aoqi-raw-pets.json（补取星轮突破与可选星迹上限）")
    ap.add_argument("--astrolabe-config", default=None, help="官方 astrolabeconfig.json 本地路径（默认在线获取）")
    ap.add_argument("--badge-config", default=None, help="官方 petbadgeconfig.json 本地路径（默认在线获取）")
    ap.add_argument("--no-fetch-config", action="store_true", help="不联网获取官方配置（则星轨/元魂等阶只导出原始状态）")
    ap.add_argument("--out-dir", required=True, help="输出目录（放仓库外）")
    ap.add_argument("--eras", default="", help="只导出这些时代的精灵，逗号分隔；留空=全部")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args(argv)
    try:
        out_dir = WRITE_UTILS.assert_outside_repo(args.out_dir, label="--out-dir", repo_root=REPO)
    except ValueError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2
    eras = [x.strip() for x in args.eras.replace("，", ",").split(",") if x.strip()] or None

    astro_cfg = badge_cfg = None
    if not args.no_fetch_config or args.astrolabe_config:
        try:
            astro_cfg = load_config_data(args.astrolabe_config, ASTROLABE_CONFIG_URL, "星迹配置")
        except Exception as exc:
            raise SystemExit(f"无法读取星迹配置：{exc}；可用 --astrolabe-config 指定本地 astrolabeconfig.json")
    if not args.no_fetch_config or args.badge_config:
        try:
            badge_cfg = load_config_data(args.badge_config, BADGE_CONFIG_URL, "元魂配置")
        except Exception as exc:
            raise SystemExit(f"无法读取元魂配置：{exc}；可用 --badge-config 指定本地 petbadgeconfig.json")
    out = export_profile(args.state, args.stargod_state, out_dir, eras,
                         astrolabe_config=astro_cfg, badge_config=badge_cfg,
                         raw_pets_path=args.raw_pets)
    if not args.quiet:
        print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
