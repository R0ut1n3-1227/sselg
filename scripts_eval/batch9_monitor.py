#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""batch9_monitor.py — Batch 9 实时进度面板（ASCII 定屏重绘，3s 刷新）。"""
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
B9 = ROOT / "outputs" / "b9"

C = {"r": "\033[0m", "b": "\033[1m", "cyan": "\033[36m", "green": "\033[32m",
     "yellow": "\033[33m", "red": "\033[31m", "gray": "\033[90m"}

CHECKS = [
    ("T0 复核表解析+统计", ["outputs/b9/T0_REVIEW_PARSED"]),
    ("T0 gold_v1_1 构建+changelog", ["outputs/gold_v1_1/changelog_v1_to_v1_1.json"]),
    ("T0 v1 重算基线", ["outputs/b9/T0_RESCORE_V1"]),
    ("T0 v1.1 双口径重算", ["outputs/b9/T0_RESCORE_V1_1"]),
    ("T1 E-Time+/F-Time+ 生成", ["outputs/b9/T1_EPLUS_DONE", "outputs/b9/T1_FPLUS_DONE"]),
    ("T1 pySHACL 复验", ["outputs/b9/T1_REVALIDATED"]),
    ("T1 七档对比总表", ["outputs/b9/T1_TABLE.json"]),
    ("T2 SFT v3 数据清洗", ["outputs/b9/T2_SFTV3_DATA"]),
    ("T2 seed42 QLoRA 训练", ["outputs/b9/T2_TRAIN_DONE"]),
    ("T2 推理+全维评测", ["outputs/b9/T2_EVAL_DONE"]),
]


def flag(p):
    return (B9 / p).exists() or (ROOT / p).exists()


def cpu():
    try:
        return subprocess.check_output(["bash", "-c", "top -bn1 | head -4 | tail -1"],
                                       text=True).strip()
    except Exception:
        return "cpu ?"


def gpu():
    try:
        out = subprocess.check_output(
            ["bash", "-c", "nvidia-smi --query-gpu=memory.used,memory.total,utilization.gpu "
                          "--format=csv,noheader 2>/dev/null"], text=True).strip()
        return out or "gpu none"
    except Exception:
        return "gpu ?"


def latest_logs():
    out = []
    for pat in ("outputs/b9/*.log", "outputs/b9/**/*.log"):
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
    L = [f"{C['b']}{C['cyan']} Batch 9 实时进度（T0/T1 纯CPU -> T2 GPU seed42）   "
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
