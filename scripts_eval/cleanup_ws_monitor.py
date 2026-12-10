#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""cleanup_ws_monitor.py — 工作区清理 + GitHub 准备 实时进度面板（ASCII，3s 刷新）。"""
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
M = ROOT / "outputs" / "cleanup_ws"

C = {"r": "\033[0m", "b": "\033[1m", "cyan": "\033[36m", "green": "\033[32m",
     "yellow": "\033[33m", "gray": "\033[90m"}

CHECKS = [
    ("S1 缓存/pyc/pid 清理", ["S1_CACHE_DONE"]),
    ("S1 过程日志清理(留verified)", ["S1_LOGS_DONE"]),
    ("S1 provisional + b9_seed42_merged", ["S1_DIRS_DONE"]),
    ("S1 checkpoint 冗余快照清理", ["S1_CKPT_DONE"]),
    ("S2 .gitignore  작성", ["GITIGNORE_OK"]),
    ("S2 requirements.txt", ["REQ_OK"]),
    ("S2 README.md", ["README_OK"]),
    ("S3 敏感信息+硬编码路径扫描", ["SENS_SCAN_OK"]),
    ("S4 git 暂存体积预检", ["GIT_STAGED_OK"]),
]


def flag(p):
    return (M / p).exists()


def du():
    try:
        return subprocess.check_output(
            ["bash", "-c", f"du -sh '{ROOT}' 2>/dev/null"],
            text=True).strip()
    except Exception:
        return "du ?"


def render():
    L = [f"{C['b']}{C['cyan']} 工作区清理 + GitHub 准备   "
         f"{time.strftime('%H:%M:%S')}{C['r']}   {C['gray']}Ctrl+C 退出不影响执行{C['r']}",
         C["cyan"] + "=" * 92 + C["r"]]
    done = 0
    for name, marks in CHECKS:
        ok = all(flag(m) for m in marks)
        done += ok
        st = f"{C['green']}[DONE]{C['r']}" if ok else f"{C['yellow']}[RUN ]{C['r']}"
        L.append(f" {st} {name}")
    L.append("")
    L.append(f" 进度 {done}/{len(CHECKS)}    当前总占用: {du()}")
    return "\n".join(L)


def main():
    sys.stdout.write("\033[2J\033[?25l")
    try:
        while True:
            sys.stdout.write("\033[H" + render() + "\033[J")
            sys.stdout.flush()
            time.sleep(3)
    except KeyboardInterrupt:
        pass
    finally:
        sys.stdout.write("\033[?25h\033[0m\n")
        sys.stdout.flush()


if __name__ == "__main__":
    main()
