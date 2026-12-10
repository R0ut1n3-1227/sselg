#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""replay_ablation.py — RQ3 固定原始预测 6 档闭环重放（Batch 8 任务 4）。

对每种子同一份条件 A 原始预测（outputs/eval_b7/b7_s{S}_raw）：
  A 原始预测（已有）  B A+SATCAT（本脚本生成，CPU）
  C B+L1（关闭末端裁剪）  D C+L2（关闭末端裁剪）  E C+末端裁剪（跳过 L2）  F D+末端裁剪（=既有 loop 目录）
C/E 纯 CPU；D 需 vLLM（L2 语义重抽）。进入 L2 的输入/响应完整留存（repair.l2_io）。

用法：
  python src/eval/replay_ablation.py --seed 42 --stages C,E --out-base outputs/eval_b8   # CPU
  python src/eval/replay_ablation.py --seed 42 --stages D --model qwen7b-s42 \
      --base-url http://127.0.0.1:8000/v1 --out-base outputs/eval_b8                # GPU
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from multiprocessing import Pool
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src" / "linking"))
sys.path.insert(0, str(ROOT / "src" / "shacl_loop"))
sys.path.insert(0, str(ROOT / "src" / "eval"))
from satcat_linker import SatcatIndex, link_extraction  # noqa: E402
from repair_pipeline import process_page  # noqa: E402

CORPUS = ROOT / "data" / "processed" / "ssee_v1_0_corpus.jsonl"

STAGE_FLAGS = {
    "C": {"l1_only": True, "no_prune": True},
    "D": {"no_prune": True},
    "E": {"l1_only": False, "no_prune": False, "l1_only_true": True},  # E: l1_only+prune
}
# E 实际 = l1_only=True（prune 默认开）
STAGE_FLAGS["E"] = {"l1_only": True, "no_prune": False}


def load_a(seed: int, raw_dir: str = "") -> dict:
    raw = Path(raw_dir) if raw_dir else ROOT / "outputs" / "eval_b7" / f"b7_s{seed}_raw"
    out = {}
    for p in sorted(raw.glob("ssee_*.json")):
        r = json.loads(p.read_text(encoding="utf-8"))
        out[r.get("text_id", p.stem)] = r["extraction"]
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, required=True)
    ap.add_argument("--stages", required=True, help="逗号分隔，C/D/E 中选取")
    ap.add_argument("--model", default="")
    ap.add_argument("--base-url", default="http://127.0.0.1:8000/v1")
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--out-base", default=str(ROOT / "outputs" / "eval_b8"))
    ap.add_argument("--raw-dir", default="")
    args = ap.parse_args()

    corpus = {json.loads(l)["ssee_id"]: json.loads(l)
              for l in open(CORPUS, encoding="utf-8")}
    a_ext = load_a(args.seed, args.raw_dir)
    # B：A + SATCAT 链接（一次性，随首个 stage 落盘复用）
    b_dir = Path(args.out_base) / f"replay_s{args.seed}_B"
    b_dir.mkdir(parents=True, exist_ok=True)
    b_path = b_dir / "_linked.json"
    if b_path.exists():
        b_ext = {k: v for k, v in json.loads(b_path.read_text(encoding="utf-8")).items()}
    else:
        idx = SatcatIndex()
        b_ext = {}
        for sid, ex in a_ext.items():
            linked, _ = link_extraction(json.loads(json.dumps(ex)), idx)
            b_ext[sid] = linked
        b_path.write_text(json.dumps(b_ext, ensure_ascii=False), encoding="utf-8")
    print(f"[B] SATCAT 链接完成 {len(b_ext)} 段", flush=True)

    summary = {"seed": args.seed, "stages": {}}
    for stage in args.stages.split(","):
        stage = stage.strip()
        flags = STAGE_FLAGS[stage]
        out_dir = Path(args.out_base) / f"replay_s{args.seed}_{stage}"
        out_dir.mkdir(parents=True, exist_ok=True)
        done = {p.stem for p in out_dir.glob("ssee_*.json")}
        jobs = []
        for sid, ex in b_ext.items():
            if sid in done:
                continue
            r = corpus.get(sid) or {"text": ""}
            job = {"text_id": sid, "text": r.get("text", ""),
                   "extraction": ex, "seed": args.seed,
                   "model": args.model, "base_url": args.base_url,
                   "_rec": r}
            job.update(flags)
            jobs.append(job)
        print(f"[{stage}] 待重放 {len(jobs)} 段 flags={flags}", flush=True)
        t0 = time.perf_counter()
        n_l2 = 0
        with Pool(args.workers) as pool:
            for i, res in enumerate(pool.imap_unordered(process_page, jobs)):
                job = next(j for j in jobs if j["text_id"] == res["text_id"])
                payload = {"text_id": res["text_id"], "split": "test",
                           "issue": job["_rec"].get("issue"),
                           "page": job["_rec"].get("page"),
                           "extract_meta": {}, "repair": res}
                (out_dir / f"{res['text_id']}.json").write_text(
                    json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
                n_l2 += len(res.get("l2_io", []))
                if (i + 1) % 50 == 0:
                    print(f"[{stage}] {i+1}/{len(jobs)} ({time.perf_counter()-t0:.0f}s)",
                          flush=True)
        dt = time.perf_counter() - t0
        summary["stages"][stage] = {"n": len(jobs), "seconds": round(dt, 1),
                                    "l2_calls": n_l2}
        print(f"[{stage}] 完成 {len(jobs)} 段 {dt:.0f}s L2调用 {n_l2}", flush=True)
    sp = Path(args.out_base) / f"replay_s{args.seed}_summary.json"
    sp.write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"-> {sp}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
