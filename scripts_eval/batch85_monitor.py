#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""batch85_monitor.py — Batch 8.5 实时进度面板（ASCII 定屏重绘，3s 刷新）。"""
import json
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
B85 = ROOT / "outputs" / "b8_5"

C = {"r": "\033[0m", "b": "\033[1m", "cyan": "\033[36m", "green": "\033[32m",
     "yellow": "\033[33m", "red": "\033[31m", "gray": "\033[90m"}

CHECKS = [
    ("T1 v2 评测器缺段校验+1-to-1 修复", ["outputs/b8_5/T1_PATCHED", "outputs/b8_5/T1_VERIFY_OK"]),
    ("T1 7组 s2g 复核重算", ["outputs/b8_5/T1_VERIFY_OK"]),
    ("T2 同输入 A-F 重放(A/B实算违规)", ["outputs/b8_5/T2_AB_VALIDATION_DONE"]),
    ("T2 F同输入重生成(D+裁剪)", ["outputs/b8_5/T2_F_DONE"]),
    ("T2 双口径 A-F 总表+损益", ["outputs/b8_5/T2_TABLE.json"]),
    ("T3 占位日期正则修复重审计", ["outputs/b8_5/T3_PLACEHOLDER.json"]),
    ("T3 E-Time/F-Time 接入重放", ["outputs/b8_5/T3_TIME_REPLAY.json"]),
    ("T4 分母修正+引文可定位率", ["outputs/b8_5/T4_PROVENANCE.json"]),
    ("T4 边级精确溯源+audit更新", ["outputs/b8_5/T4_EDGES_DONE"]),
]


def flag(p):
    return (B85 / p).exists() or (ROOT / p).exists()


def cpu():
    try:
        return subprocess.check_output(["bash", "-c", "top -bn1 | head -4 | tail -1"],
                                       text=True).strip()
    except Exception:
        return "cpu ?"


def latest_logs():
    out = []
    for pat in ("outputs/b8_5/*.log", "outputs/b8_5/**/*.log"):
        out.extend(ROOT.glob(pat))
    out = sorted(out, key=lambda p: p.stat().st_mtime, reverse=True)[:2]
    lines = []
    for p in out:
        try:
            lines.append(f"-- {p.relative_to(ROOT)} (mtime {time.strftime('%H:%M:%S', time.localtime(p.stat().st_mtime))})")
            lines += p.read_text(errors="replace").splitlines()[-3:]
        except Exception:
            pass
    return lines


def render():
    L = [f"{C['b']}{C['cyan']} Batch 8.5 实时进度（纯CPU 漏洞修复）   {time.strftime('%H:%M:%S')}{C['r']}"
         f"   {C['gray']}Ctrl+C 退出不影响执行{C['r']}",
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
