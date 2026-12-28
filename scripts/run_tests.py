#!/usr/bin/env python3
"""并行运行 tests/test_*.py：每个测试仍是独立 Python 进程，按文件汇总结果与失败输出。"""
from __future__ import annotations

import argparse
import concurrent.futures
import os
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _run_one(rel: str) -> dict:
    path = os.path.join(ROOT, rel)
    started = time.monotonic()
    proc = subprocess.run(
        [sys.executable, path],
        cwd=ROOT,
        capture_output=True,
        text=True,
        errors="replace",
    )
    return {
        "file": rel,
        "returncode": proc.returncode,
        "stdout": proc.stdout,
        "stderr": proc.stderr,
        "seconds": time.monotonic() - started,
    }


def _default_jobs() -> int:
    cpu = os.cpu_count() or 4
    return min(8, max(2, cpu * 2))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("tests", nargs="*", help="要运行的 tests/test_*.py 列表（默认全部）")
    ap.add_argument("-j", "--jobs", type=int, default=0, help="并行进程数（默认按 CPU 数）")
    args = ap.parse_args(argv)
    if args.tests:
        files = [t if t.startswith("tests/") else os.path.join("tests", t) for t in args.tests]
    else:
        tests_dir = os.path.join(ROOT, "tests")
        files = sorted(
            f"tests/{name}" for name in os.listdir(tests_dir)
            if name.startswith("test_") and name.endswith(".py")
        )
    if not files:
        print("没有可运行的测试", file=sys.stderr)
        return 1
    missing = [f for f in files if not os.path.isfile(os.path.join(ROOT, f))]
    if missing:
        print("测试文件不存在：" + "、".join(missing), file=sys.stderr)
        return 1
    jobs = max(1, min(args.jobs if args.jobs > 0 else _default_jobs(), len(files)))
    # 大文件/慢测试先提交，避免排在大量快例后面启动导致整体尾部拖长
    scheduled = sorted(files, key=lambda rel: (-os.path.getsize(os.path.join(ROOT, rel)), rel))
    started = time.monotonic()
    results: list[dict] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=jobs) as pool:
        for res in pool.map(_run_one, scheduled):
            results.append(res)
            status = "ok" if res["returncode"] == 0 else f"FAIL({res['returncode']})"
            print(f"[{status}] {res['file']} ({res['seconds']:.1f}s)", flush=True)
    failed = [r for r in results if r["returncode"] != 0]
    for res in failed:
        print(f"\n===== {res['file']} 输出 =====")
        if res["stdout"]:
            print(res["stdout"].rstrip())
        if res["stderr"]:
            print(res["stderr"].rstrip(), file=sys.stderr)
    elapsed = time.monotonic() - started
    print(f"\n测试汇总：{len(results) - len(failed)}/{len(results)} 通过，"
          f"并行 {jobs}，耗时 {elapsed:.1f}s")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())