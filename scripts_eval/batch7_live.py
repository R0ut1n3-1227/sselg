#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""batch7_live.py — 实时训练数据流：逐 step 打印 loss/lr/显存/ETA，自动跟随种子切换。"""
import json
import subprocess
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SFT = ROOT / "outputs" / "sft"


def gpu():
    try:
        out = subprocess.check_output(
            ["nvidia-smi", "--query-gpu=memory.used,utilization.gpu,temperature.gpu,power.draw",
             "--format=csv,noheader,nounits"], text=True).strip()
        m, u, t, w = [x.strip() for x in out.split(",")]
        return f"GPU {m}MiB {u}% {t}°C {float(w):.0f}W"
    except Exception:
        return "GPU ?"


def main():
    print("═" * 96)
    print(" Batch 7 实时训练数据流 (逐 step)   Ctrl+C 退出不影响训练")
    print("═" * 96)
    offsets = {}
    cur_seed = None
    last_gpu = 0.0
    while True:
        logs = sorted(SFT.glob("b7_seed*/trainer_log.jsonl"))
        for lg in logs:
            seed = lg.parent.name
            pos = offsets.get(str(lg), 0)
            size = lg.stat().st_size
            if size < pos:  # 文件被重建
                pos = 0
            if size == pos:
                continue
            with open(lg, encoding="utf-8") as f:
                f.seek(pos)
                lines = f.readlines()
                offsets[str(lg)] = f.tell()
            for ln in lines:
                ln = ln.strip()
                if not ln:
                    continue
                try:
                    d = json.loads(ln)
                except json.JSONDecodeError:
                    continue
                if seed != cur_seed:
                    cur_seed = seed
                    print(f"\n┌── {seed} ──────────────────────────────────────────")
                if "loss" in d:
                    bar_w = 30
                    fill = int(bar_w * d.get("percentage", 0) / 100)
                    bar = "█" * fill + "░" * (bar_w - fill)
                    print(f"│ step {d['current_steps']:>3}/{d['total_steps']} "
                          f"{bar} {d.get('percentage', 0):5.1f}% "
                          f"loss={d['loss']:.4f} lr={d.get('lr', 0):.2e} "
                          f"ep={d.get('epoch', 0):.2f} "
                          f"vram={d.get('vram_reserved', 0):.1f}G "
                          f"ETA={d.get('remaining_time', '?')}")
                elif "eval_loss" in d:
                    print(f"│ [eval] loss={d['eval_loss']:.4f}")
        now = time.time()
        if now - last_gpu > 30:
            done = sorted(SFT.glob("b7_seed*/.TRAIN_DONE"))
            print(f"│ · {time.strftime('%H:%M:%S')} {gpu()} "
                  f"| 已完成种子 {len(done)}/5", flush=True)
            last_gpu = now
        time.sleep(2)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
