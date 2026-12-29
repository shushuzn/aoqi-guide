#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""从官方 H5 静态配置生成 docs/data/pet-evo-config.json。

数据来源（公开静态资源，不需要登录）：
- https://aoqi.100bt.com/h5/config/pet/petevoconfig.json
  精灵获得/进化面板配置：raceId -> [raceId, 目标名, evoType, 需放入的前置 raceId(#分隔), ...]
  evoType: 1=仅新获得, 2=仅放入进化, 3=新获得或进化
  第 6 项为面板确认时随 `1022_1` 发送的 cmdEvoId（evi）
- https://aoqi.100bt.com/h5/config/petdictionarydata.json.aqz
  zip 内的 petdictionarydata.json：raceId -> [raceId, 名称, ...]

只归档 evoType 2/3 的进化关系，用于 `aoqi-claim-check.py` 不连接游戏判断
“需要哪只前一形态、账号是否拥有、能否进化继承还是直接领取 1 级”。
也可用 `--config` / `--dictionary` 指向本地已下载文件离线生成。
"""
from __future__ import annotations

import argparse
import datetime
import importlib.util
import io
import json
import os
import sys
import urllib.request
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))


def _load_write_utils():
    path = os.path.join(HERE, "aoqi-write-utils.py")
    spec = importlib.util.spec_from_file_location("aoqi_write_utils_for_fetch_h5_evo_config", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


WRITE_UTILS = _load_write_utils()
REPO = os.path.dirname(HERE)
DEFAULT_OUT = os.path.join(REPO, "docs", "data", "pet-evo-config.json")
EVO_CONFIG_URL = "https://aoqi.100bt.com/h5/config/pet/petevoconfig.json"
PET_DICT_URL = "https://aoqi.100bt.com/h5/config/petdictionarydata.json.aqz"
EVO_TYPE_LABELS = {1: "仅新获得", 2: "仅放入进化", 3: "新获得或进化"}


def fetch_bytes(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "aoqi-guide/1.0"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return resp.read()


def load_evo_config(path: str | None) -> dict:
    if path:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    return json.loads(fetch_bytes(EVO_CONFIG_URL).decode("utf-8"))


def load_pet_dictionary(path: str | None) -> dict:
    if path:
        raw = open(path, "rb").read()
    else:
        raw = fetch_bytes(PET_DICT_URL)
    if raw[:2] == b"PK":
        with zipfile.ZipFile(io.BytesIO(raw)) as zf:
            raw = zf.read("petdictionarydata.json")
    return json.loads(raw.decode("utf-8"))


def build_entries(evo_config: dict, pet_dict: dict) -> dict[str, dict]:
    entries: dict[str, dict] = {}
    for key, row in evo_config.items():
        if not isinstance(row, list) or len(row) < 4:
            continue
        race_id = int(row[0] or key)
        evo_type = int(row[2] or 0)
        if evo_type not in (2, 3):
            continue
        required_races: list[int] = []
        required_names: list[str] = []
        for part in str(row[3] or "").split("#"):
            part = part.strip()
            if not part.isdigit():
                continue
            rid = int(part)
            if rid == race_id:
                continue
            required_races.append(rid)
            dict_row = pet_dict.get(str(rid)) or pet_dict.get(rid) or []
            required_names.append(str(dict_row[1]) if len(dict_row) > 1 else f"raceId {rid}")
        if not required_races:
            continue
        cmd_evo_id = int(row[5]) if len(row) > 5 and str(row[5]).isdigit() else 0
        target_dict_row = pet_dict.get(str(race_id)) or pet_dict.get(race_id) or []
        target_name = str(target_dict_row[1]) if len(target_dict_row) > 1 and target_dict_row[1] else str(row[1] or "")
        entries[str(race_id)] = {
            "raceId": race_id,
            "name": target_name,
            "evoType": evo_type,
            "evoTypeLabel": EVO_TYPE_LABELS[evo_type],
            "requiredRaces": required_races,
            "requiredNames": required_names,
            "cmdEvoId": cmd_evo_id,
        }
    return entries


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="生成 docs/data/pet-evo-config.json（官方 H5 精灵进化配置快照）")
    ap.add_argument("--config", help="本地 petevoconfig.json 路径（省略则联网获取官方配置）")
    ap.add_argument("--dictionary", help="本地 petdictionarydata.json 或 .aqz 路径（省略则联网获取）")
    ap.add_argument("--out", default=DEFAULT_OUT, help=f"输出路径（默认 {DEFAULT_OUT}）")
    args = ap.parse_args(argv)

    evo_config = load_evo_config(args.config)
    pet_dict = load_pet_dictionary(args.dictionary)
    entries = build_entries(evo_config, pet_dict)
    out = {
        "schema": "aoqi-pet-evo-config/1",
        "source": EVO_CONFIG_URL + " + " + PET_DICT_URL,
        "updatedAt": datetime.date.today().isoformat(),
        "entries": entries,
    }
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    WRITE_UTILS.atomic_write_json(args.out, out, indent=None, separators=(",", ":"))
    print(f"已生成 {args.out}：{len(entries)} 条 evoType 2/3 进化配置")
    return 0


if __name__ == "__main__":
    sys.exit(main())