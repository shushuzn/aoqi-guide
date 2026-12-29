#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""archive_spirits.py / archive_avatars.py / fetch_h5_pet.py 离线归档回归测试。"""
from __future__ import annotations

import base64
import contextlib
import importlib.util
import io
import json
import os
import sys
import tempfile
from pathlib import Path

from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SCRIPTS = os.path.join(ROOT, "scripts")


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


def assert_no_tmp(*dirs: str) -> None:
    for directory in dirs:
        for base, _subdirs, files in os.walk(directory):
            leftovers = [f for f in files if f.endswith(".tmp")]
            assert not leftovers, (base, leftovers)


def test_archive_spirits_offline_build_and_missing_cache():
    mod = load_mod("archive_spirits_for_test", "archive_spirits.py")
    with tempfile.TemporaryDirectory() as td:
        repo = Path(td) / "repo"
        cache = Path(td) / "cache"
        (repo / "docs" / "data").mkdir(parents=True)
        (cache / "raw").mkdir(parents=True)
        (cache / "daquan_list.html").write_text(
            '<ul><li class="daquanItem"><a href="/jingling/1001.html" title="[灵初]测试精灵">'
            '<img dsrc="https://img.example/1001.png"></a></li></ul>', encoding="utf-8")
        (cache / "getAll.jsonp").write_text(
            'cb({"list":[{"elfName":"[灵初]测试精灵","skill":"平衡","normCharacter":"光",'
            '"godCharacter":"神光","sword":1234,"addTime":{"time":1764345600000},"life":100}]});',
            encoding="utf-8")
        (cache / "raw" / "1001.html").write_text(
            '<html><head><title>[灵初]测试精灵 图鉴 百田</title></head><body>'
            '<h1 class="article-title">[灵初]测试精灵</h1>'
            '<div class="article-info">时间：2025-12-01 10:00:00</div>'
            '<div class="article-content"><div class="content">测试正文内容</div></div>'
            '</body></html>', encoding="utf-8")
        rc, out, err = run_cli(mod, ["--repo", str(repo), "--cache", str(cache),
                                     "--offline", "--date", "2026-12-29"])
        assert rc == 0, (out, err)
        index = json.loads((repo / "docs" / "data" / "spirits-index.json").read_text(encoding="utf-8"))
        assert index["count"] == 1 and index["rows"][0][0] == 1001
        assert "测试精灵" in index["rows"][0][1]
        bucket = json.loads((repo / "docs" / "data" / "spirits" / "0.json").read_text(encoding="utf-8"))
        assert bucket["bucket"] == 0 and bucket["items"][0]["id"] == "1001"
        roster = json.loads((cache / "roster.json").read_text(encoding="utf-8"))
        assert roster["1001"] == "[灵初]测试精灵"
        assert_no_tmp(str(repo), str(cache))

        old_index = (repo / "docs" / "data" / "spirits-index.json").read_text(encoding="utf-8")
        orig_replace = os.replace

        def fail_index(src, dst):
            if str(dst).endswith("spirits-index.json"):
                raise OSError("disk full")
            return orig_replace(src, dst)

        os.replace = fail_index
        try:
            try:
                mod.build_archive([], [], str(repo / "docs" / "data"), "2026-12-29")
            except OSError as exc:
                assert "disk full" in str(exc)
            else:
                raise AssertionError("索引原子替换失败必须抛错")
        finally:
            os.replace = orig_replace
        assert (repo / "docs" / "data" / "spirits-index.json").read_text(encoding="utf-8") == old_index
        assert_no_tmp(str(repo))

    with tempfile.TemporaryDirectory() as td:
        repo = Path(td) / "repo"
        repo.mkdir()
        rc, _out, err = run_cli(mod, ["--repo", str(repo), "--cache", str(Path(td) / "missing"),
                                      "--offline"])
        assert rc == 1 and "离线模式缺少" in err
        assert not (repo / "docs" / "data" / "spirits-index.json").exists()
    print("  ok  archive_spirits 离线重建、缺失缓存退出码、索引原子失败保留旧文件且无临时残留")


def test_archive_avatars_offline_build_and_missing_cache():
    mod = load_mod("archive_avatars_for_test", "archive_avatars.py")
    with tempfile.TemporaryDirectory() as td:
        repo = Path(td) / "repo"
        cache = Path(td) / "cache"
        (repo / "docs" / "data").mkdir(parents=True)
        (cache / "raw").mkdir(parents=True)
        index = {"rows": [[1001, "[灵初]测试精灵", "灵初", "光", "神光", "平衡", 1000, "", "别名A"]]}
        (repo / "docs" / "data" / "spirits-index.json").write_text(
            json.dumps(index, ensure_ascii=False), encoding="utf-8")
        (cache / "titles.json").write_text(
            json.dumps(["文件:测试精灵半身.png", "文件:别名A半身.png", "文件:无关半身.png"],
                       ensure_ascii=False), encoding="utf-8")
        (cache / "thumbs.json").write_text("{}", encoding="utf-8")
        Image.new("RGB", (80, 80), (80, 120, 200)).save(cache / "raw" / "1001.bin", "PNG")
        rc, out, err = run_cli(mod, ["--repo", str(repo), "--cache", str(cache),
                                     "--offline", "--date", "2026-12-29"])
        assert rc == 0, (out, err)
        data = json.loads((repo / "docs" / "data" / "spirits-avatars.json").read_text(encoding="utf-8"))
        assert data["count"] == 1 and data["items"][0]["id"] == 1001
        assert len(base64.b64decode(data["items"][0]["fp"])) == 6 * data["vecBytes"]
        assert_no_tmp(str(repo), str(cache))

    with tempfile.TemporaryDirectory() as td:
        repo = Path(td) / "repo"
        (repo / "docs" / "data").mkdir(parents=True)
        (repo / "docs" / "data" / "spirits-index.json").write_text('{"rows":[]}', encoding="utf-8")
        rc, _out, err = run_cli(mod, ["--repo", str(repo), "--cache", str(Path(td) / "missing"),
                                      "--offline"])
        assert rc == 1 and "离线模式缺少标题缓存" in err
    print("  ok  archive_avatars 离线指纹重建与缺失缓存退出码")


def test_fetch_h5_pet_items_and_offline_cli():
    mod = load_mod("fetch_h5_pet_for_test", "fetch_h5_pet.py")
    dict_rows = [
        {"raceId": 1, "name": "测试精灵", "birth": "活动"},
        {"raceId": 2, "name": "测试精灵", "birth": "活动（已下线）"},
        {"raceId": 3, "name": "进化形态", "birth": "挑战"},
    ]
    links = {1: [1, 2, 3], 2: [1, 2, 3], 3: [1, 2, 3]}
    index_rows = [[1001, "测试精灵"], [1002, "进化形态"], [1003, "无数据"]]
    items = mod.build_items(dict_rows, links, index_rows)
    assert items["1001"]["obtain"] == ["活动"]
    assert items["1001"]["evoPath"] == ["测试精灵", "进化形态"]
    assert items["1002"]["obtain"] == ["挑战"]
    assert "1003" not in items

    with tempfile.TemporaryDirectory() as td:
        repo = Path(td) / "repo"
        cache = Path(td) / "cache"
        (repo / "docs" / "data").mkdir(parents=True)
        cache.mkdir(parents=True)
        (repo / "docs" / "data" / "spirits-index.json").write_text(
            json.dumps({"rows": index_rows}, ensure_ascii=False), encoding="utf-8")
        (cache / "pet-dict.json").write_text(json.dumps(dict_rows, ensure_ascii=False), encoding="utf-8")
        (cache / "pet-evolinks.json").write_text(
            json.dumps({str(k): v for k, v in links.items()}), encoding="utf-8")
        rc, out, err = run_cli(mod, ["--repo", str(repo), "--cache", str(cache),
                                     "--offline", "--date", "2026-12-29"])
        assert rc == 0, (out, err)
        data = json.loads((repo / "docs" / "data" / "spirits-h5.json").read_text(encoding="utf-8"))
        assert data["updatedAt"] == "2026-12-29"
        assert data["items"]["1001"] == items["1001"] and "1003" not in data["items"]
        assert_no_tmp(str(repo), str(cache))

    with tempfile.TemporaryDirectory() as td:
        repo = Path(td) / "repo"
        (repo / "docs" / "data").mkdir(parents=True)
        (repo / "docs" / "data" / "spirits-index.json").write_text('{"rows":[]}', encoding="utf-8")
        rc, _out, err = run_cli(mod, ["--repo", str(repo), "--cache", str(Path(td) / "missing"),
                                      "--offline"])
        assert rc == 1 and "离线模式缺少 H5 精灵字典缓存" in err
    print("  ok  fetch_h5_pet 获取方式/进化链合并与离线 CLI 输出及缺失缓存退出码")


def main():
    test_archive_spirits_offline_build_and_missing_cache()
    test_archive_avatars_offline_build_and_missing_cache()
    test_fetch_h5_pet_items_and_offline_cli()
    print("全部通过 ✓")


if __name__ == "__main__":
    main()
