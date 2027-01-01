#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""统一图鉴公共模块、H5 每周同步与归档保留 H5 补充条目回归测试。"""
from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import sys
import tempfile
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SCRIPTS = os.path.join(ROOT, "scripts")
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)


def load_mod(name: str, filename: str):
    path = os.path.join(SCRIPTS, filename)
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def run_cli(mod, argv: list[str]) -> tuple[int, str, str]:
    old_argv = sys.argv
    sys.argv = [mod.__file__, *argv]
    out, err = io.StringIO(), io.StringIO()
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = mod.main()
    finally:
        sys.argv = old_argv
    return rc, out.getvalue(), err.getvalue()


def write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


def test_shared_normalize_name():
    from aoqi import spirits_index as mod
    assert mod.normalize_name(" 不灭者•巴兰（神光） ") == "不灭者·巴兰(神光)"
    assert mod.normalize_name("蓝蓝露・灵初") == "蓝蓝露·灵初"
    assert mod.strip_attr_suffix("不灭者·巴兰（神光）") == "不灭者·巴兰"


def test_weekly_sync_only_adds_valid_new_entries_and_is_idempotent():
    mod = load_mod("weekly_sync_for_test", "aoqi-spirits-weekly-sync.py")
    with tempfile.TemporaryDirectory() as td:
        repo = Path(td) / "repo"
        index = {
            "schema": "aoqi-spirits-index/1", "updatedAt": "2026-12-26", "count": 2,
            "withStats": 1, "bucketSize": 2500, "cols": [],
            "rows": [[100, "已有精灵", "灵初", "神光", "", "神攻", 1, "2026-01-01", ""],
                     [101, "[灵初]旧形态(神光)", "灵初", "神光", "", "神攻", 1, "2026-01-01", ""]],
        }
        write_json(repo / "docs" / "data" / "spirits-index.json", index)
        bucket = {"bucket": 0, "items": [
            {"id": "100", "name": "已有精灵", "source": "archive"},
            {"id": "5000", "name": "旧补充", "source": "h5-extra"},
        ]}
        write_json(repo / "docs" / "data" / "spirits" / "0.json", bucket)
        pet_dict = [
            {"raceId": 100, "name": "已有精灵", "birth": "挑战获得"},
            {"raceId": 5000, "name": "旧补充", "birth": "挑战获得"},
            {"raceId": 5001, "name": "旧于门槛", "birth": "挑战获得"},
            {"raceId": 5002, "name": "[灵初]新精灵", "birth": "挑战获得"},
            {"raceId": 5003, "name": "无效获取", "birth": "??"},
            {"raceId": 5004, "name": "[灵初]旧形态", "birth": "挑战获得"},
        ]
        dict_path = repo / ".spirits-cache" / "pet-dict.json"
        write_json(dict_path, pet_dict)

        rc, out, err = run_cli(mod, ["--repo", str(repo), "--dict", str(dict_path),
                                     "--date", "2027-01-01"])
        assert rc == 0, (out, err)
        report = json.loads(out)
        assert report["minRaceId"] == 5001
        assert report["addedIds"] == ["5002"], report
        saved_index = json.loads((repo / "docs" / "data" / "spirits-index.json").read_text(encoding="utf-8"))
        assert saved_index["count"] == 3 and saved_index["updatedAt"] == "2027-01-01"
        assert any(str(row[0]) == "5002" and row[1] == "[灵初]新精灵" for row in saved_index["rows"])
        new_bucket = json.loads((repo / "docs" / "data" / "spirits" / "2.json").read_text(encoding="utf-8"))
        item = next(it for it in new_bucket["items"] if it["id"] == "5002")
        assert item["source"] == "h5-extra" and item["release"] == "2027-01-01"
        assert item["era"] == "灵初" and item["template"] == "supplement"

        rc2, out2, err2 = run_cli(mod, ["--repo", str(repo), "--dict", str(dict_path),
                                        "--date", "2027-01-01"])
        assert rc2 == 0, (out2, err2)
        assert json.loads(out2)["added"] == 0


def test_archive_rebuild_preserves_h5_supplement_entries():
    mod = load_mod("archive_for_supplement_test", "archive_spirits.py")
    with tempfile.TemporaryDirectory() as td:
        out_dir = Path(td) / "docs" / "data"
        write_json(out_dir / "spirits" / "2.json", {"bucket": 2, "items": [
            {"id": "5000", "name": "保留补充", "era": "历代", "attr": "", "godAttr": "",
             "role": "", "power": 0, "release": "2027-01-01", "template": "supplement",
             "source": "h5-extra", "url": ""},
        ]})
        result = mod.build_archive([], [], str(out_dir), "2027-01-01")
        assert result["records"] == 0
        bucket = json.loads((out_dir / "spirits" / "2.json").read_text(encoding="utf-8"))
        assert [it["id"] for it in bucket["items"]] == ["5000"]
        index = json.loads((out_dir / "spirits-index.json").read_text(encoding="utf-8"))
        assert index["count"] == 1 and index["rows"][0][0] == 5000
