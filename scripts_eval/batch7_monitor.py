#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""batch7_monitor.py — 全屏实时训练监视面板：ANSI 定屏重绘，ASCII 图形 + 彩色。"""
import json
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SFT = ROOT / "outputs" / "sft"
SEEDS = [42, 43, 44, 45, 46]
TOTAL = 210

C = {"r": "\033[0m", "b": "\033[1m", "cyan": "\033[36m", "green": "\033[32m",
     "yellow": "\033[33m", "red": "\033[31m", "gray": "\033[90m"}


def gpu():
    try:
        out = subprocess.check_output(
            ["nvidia-smi", "--query-gpu=memory.used,memory.total,utilization.gpu,temperature.gpu,power.draw",
             "--format=csv,noheader,nounits"], text=True).strip()
        m, mt, u, t, w = [x.strip() for x in out.split(",")]
        return dict(used=float(m), total=float(mt), util=float(u), temp=float(t), power=float(w))
    except Exception:
        return None


def read_log(seed):
    p = SFT / f"b7_seed{seed}" / "trainer_log.jsonl"
    steps = []
    try:
        with open(p, encoding="utf-8") as f:
            for ln in f:
                ln = ln.strip()
                if not ln:
                    continue
                try:
                    d = json.loads(ln)
                except json.JSONDecodeError:
                    continue
                if "loss" in d:
                    steps.append(d)
    except FileNotFoundError:
        return None
    return steps


def hbar(pct, width=34, fill="#", empty="-"):
    n = max(0, min(width, int(round(width * pct / 100.0))))
    return fill * n + empty * (width - n)


def sparkline(vals, width=70, height=6):
    vals = vals[-width:]
    if not vals:
        return ["  (no data)"], vals
    lo, hi = min(vals), max(vals)
    rng = (hi - lo) or 1e-9
    grid = [[" "] * len(vals) for _ in range(height)]
    for x, v in enumerate(vals):
        y = int(round((v - lo) / rng * (height - 1)))
        grid[height - 1 - y][x] = "*"
    out = []
    for i, row in enumerate(grid):
        lab = f"{hi:7.4f} |" if i == 0 else (f"{lo:7.4f} |" if i == height - 1 else "       |")
        out.append(lab + "".join(row))
    out.append("       +" + "-" * len(vals))
    return out, vals


def render():
    w = C
    L = [f"{w['b']}{w['cyan']} Batch 7 · QLoRA 5-Seed 实时训练监视      {time.strftime('%Y-%m-%d %H:%M:%S')}{w['r']}"
         f"   {w['gray']}Ctrl+C 退出(不影响训练){w['r']}",
         f"{w['cyan']}" + "=" * 102 + w['r']]
    g = gpu()
    if g:
        pct = 100.0 * g["used"] / max(g["total"], 1)
        tcol = w["red"] if g["temp"] >= 80 else (w["yellow"] if g["temp"] >= 70 else w["green"])
        L.append(f" GPU  [{hbar(pct, 24, '=', '-')}] {g['used']:.0f}/{g['total']:.0f} MiB   "
                 f"util {g['util']:.0f}%   {tcol}{g['temp']:.0f}C{w['r']}   {g['power']:.0f}W")
    else:
        L.append(" GPU  (nvidia-smi unavailable)")
    L.append("")
    active = None
    for s in SEEDS:
        d = SFT / f"b7_seed{s}"
        steps = read_log(s)
        if (d / ".TRAIN_DONE").exists():
            tl = ""
            try:
                tl = f"  train_loss={json.loads(open(d / 'trainer_log.jsonl').readlines()[-1]).get('train_loss', 0):.4f}"
            except Exception:
                pass
            L.append(f"  seed{s}  {w['green']}[DONE]{w['r']}{tl}")
        elif steps:
            active = (s, steps)
            last = steps[-1]
            tot = last.get("total_steps", TOTAL)
            pct = last.get("percentage", 100.0 * last["current_steps"] / tot)
            L.append(f"  seed{s}  {w['yellow']}[RUN ]{w['r']} [{hbar(pct)}] "
                     f"{last['current_steps']}/{tot} ({pct:.1f}%)  loss={last['loss']:.4f}  "
                     f"ETA={last.get('remaining_time', '?')}")
        else:
            L.append(f"  seed{s}  {w['gray']}[WAIT] 排队中{w['r']}")
    L.append("")
    if active:
        s, steps = active
        L.append(f"{w['b']} -- seed{s} last 8 steps " + "-" * 62 + w['r'])
        L.append(f"   {'step':>9}  {'loss':>8}  {'lr':>10}  {'epoch':>6}  {'vram':>7}  {'ETA':>9}")
        for d in steps[-8:]:
            L.append(f"   {d['current_steps']:>4}/{d.get('total_steps', TOTAL):<4}  {d['loss']:>8.4f}  "
                     f"{d.get('lr', 0):>10.3e}  {d.get('epoch', 0):>6.2f}  "
                     f"{d.get('vram_reserved', 0):>5.1f}G  {d.get('remaining_time', '?'):>9}")
        L.append("")
        wind = steps[-70:]
        sp, _ = sparkline([d["loss"] for d in wind])
        L.append(f"{w['b']} -- seed{s} loss curve ({len(steps)} steps, showing last {len(wind)}) " + "-" * 30 + w['r'])
        L.extend(sp)
        L.append(f"       step {wind[0]['current_steps']} -> {steps[-1]['current_steps']}"
                 f"   min={min(d['loss'] for d in steps):.4f}"
                 f"   last={steps[-1]['loss']:.4f}")
    else:
        L.append(f"{w['gray']}  waiting for trainer_log.jsonl ...{w['r']}")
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
