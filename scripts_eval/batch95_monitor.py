#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""batch95_monitor.py — Batch 9.5 实时进度面板（ASCII 定屏重绘，3s 刷新）。"""
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
B95 = ROOT / "outputs" / "b9_5"

C = {"r": "\033[0m", "b": "\033[1m", "cyan": "\033[36m", "green": "\033[32m",
     "yellow": "\033[33m", "red": "\033[31m", "gray": "\033[90m"}

CHECKS = [
    ("T1 gold_v1_1 冻结+自检", ["outputs/b9_5/T1_FROZEN"]),
    ("T1 表A 7组s2g双口径", ["outputs/b9_5/T1_RESCORE_DONE"]),
    ("T2 3ep QLoRA 训练", ["outputs/b9_5/T2_TRAIN_DONE"]),
    ("T2 raw+s2g 推理", ["outputs/b9_5/eval/s2g_b95s42"]),
    ("T2 重放 C,E + E-Time+", ["outputs/b9_5/time_stages/E-Time+_b95s42"]),
    ("T2 时间抽取质量核查", ["outputs/b9_5/t95_temporal_quality.json"]),
    ("T2 三列全维对照表", ["outputs/b9_5/T2_EVAL_DONE"]),
]


def flag(p):
    return (B95 / p).exists() or (ROOT / p).exists()


def cpu():
    try:
        return subprocess.check_output(["bash", "-c", "top -bn1 | head -4 | tail -1"],
                                       text=True).strip()
    except Exception:
        return "cpu ?"


def gpu():
    try:
        return subprocess.check_output(
            ["bash", "-c", "nvidia-smi --query-gpu=memory.used,memory.total,utilization.gpu "
                          "--format=csv,noheader 2>/dev/null"], text=True).strip() or "gpu none"
    except Exception:
        return "gpu ?"


def latest_logs():
    out = []
    for pat in ("outputs/b9_5/*.log", "outputs/b9_5/**/*.log"):
        out.extend(ROOT.glob(pat))
    out = sorted(out, key=lambda p: p.stat().st_mtime, reverse=True)[:2]
    lines = []
    for p in out:
        try:
            lines.append(f"-- {p.relative_to(ROOT)} (mtime "
                         f"{time.strftime('%H:%M:%S', time.localtime(p.stat().st_mtime))})")
            lines += p.read_text(errors="replace").splitlines()[-3:]
        except Exception:
            pass
    return lines


def render():
    L = [f"{C['b']}{C['cyan']} Batch 9.5 实时进度（终版收官）   "
         f"{time.strftime('%H:%M:%S')}{C['r']}   {C['gray']}Ctrl+C 退出不影响执行{C['r']}",
         C["cyan"] + "=" * 100 + C["r"]]
    done = 0
    for name, marks in CHECKS:
        ok = all(flag(m) for m in marks)
        done += ok
        st = f"{C['green']}[DONE]{C['r']}" if ok else f"{C['yellow']}[RUN ]{C['r']}"
        L.append(f" {st} {name}")
    L.append("")
    L.append(f" 进度 {done}/{len(CHECKS)}")
    L.append("")
    L.append(f"{C['gray']} {cpu()}{C['r']}")
    L.append(f"{C['gray']} GPU {gpu()}{C['r']}")
    L.append("")
    L.append(f"{C['b']} -- 最新日志 --{C['r']}")
    for ln in latest_logs():
        L.append(f"  {C['gray']}{ln[:96]}{C['r']}")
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
