#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""run_stage2_gold.py — RQ2 任务 2b：真 Gold 参考事件条件下的 Stage-2 因果判别。

读取 frozen_v1/gold_test.jsonl 中审核后的事件/实体（**严格屏蔽 causal_assertions 字段**），
拼 Stage-2 提示（与 oracle_e2a 完全同构：事件 brief + 原文 + SYS2），
用已合并的 QLoRA 种子 / 外部基线模型仅跑因果判别，落盘 raw 形态供 evaluate_ie_v2 评分。

用法：
  python src/eval/run_stage2_gold.py --model qwen7b-s42 --base-url http://127.0.0.1:8000/v1 \
      --seed 42 --out-dir outputs/eval_b8/s2g_s42
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src" / "extract"))
from two_stage_extractor import SYS2, extract_json, call_llm  # noqa: E402
from openai import OpenAI  # noqa: E402

CORPUS = ROOT / "data" / "processed" / "ssee_v1_0_corpus.jsonl"
GOLD = ROOT / "outputs" / "frozen_v1" / "gold_test.jsonl"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True)
    ap.add_argument("--base-url", default="http://127.0.0.1:8000/v1")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--ext-workers", type=int, default=8)
    ap.add_argument("--out-dir", required=True)
    args = ap.parse_args()

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    corpus = {json.loads(l)["ssee_id"]: json.loads(l)
              for l in open(CORPUS, encoding="utf-8")}
    gold = {}
    for l in open(GOLD, encoding="utf-8"):
        g = json.loads(l)
        if g.get("split") == "test":
            gold[g["ssee_id"]] = g  # 严格不读 causal_assertions

    done = {p.stem for p in out_dir.glob("ssee_*.json")}
    todo = [s for s in sorted(gold) if s not in done]
    print(f"[s2g] 待跑 {len(todo)} 段（已完成 {len(done)}）", flush=True)
    if not todo:
        return 0
    client = OpenAI(base_url=args.base_url, api_key="EMPTY")
    t0 = time.perf_counter()

    def one(sid):
        g = gold[sid]
        r = corpus.get(sid) or {"text": ""}
        evs = g.get("events", [])  # Gold 参考事件（屏蔽因果）
        pred_causals = []
        meta = {"condition": "gold-reference-events", "n_gold_events": len(evs)}
        if len(evs) >= 2:
            ev_brief = [{"local_id": e.get("local_id"), "class": e.get("class"),
                         "time": (e.get("slots") or {}).get("hasOccurrenceTime"),
                         "quote": (e.get("evidence_quote") or "")[:160]}
                        for e in evs]
            user2 = ("原文：\n" + r["text"] + "\n\n已识别事件列表：\n"
                     + json.dumps(ev_brief, ensure_ascii=False, indent=1))
            content, finish, usage, dt, err = call_llm(
                client, args.model, SYS2, user2, args.seed, max_tokens=1000)
            parsed = extract_json(content)
            if parsed is None and err is None:
                content, finish, usage, dt, err = call_llm(
                    client, args.model, SYS2, user2, args.seed, max_tokens=1200)
                parsed = extract_json(content)
            pred_causals = (parsed or {}).get("causal_assertions", []) or []
            meta.update({"json_valid": parsed is not None, "err": err,
                         "n_pred": len(pred_causals)})
        extraction = {"events": evs, "entities": g.get("entities", []),
                      "causal_assertions": pred_causals}
        return sid, extraction, meta

    with ThreadPoolExecutor(args.ext_workers) as tp:
        for i, (sid, ex, meta) in enumerate(tp.map(one, todo)):
            (out_dir / f"{sid}.json").write_text(
                json.dumps({"text_id": sid, "extraction": ex, "meta": meta},
                           ensure_ascii=False, indent=2), encoding="utf-8")
            if (i + 1) % 25 == 0:
                print(f"[s2g] {i+1}/{len(todo)} ({time.perf_counter()-t0:.0f}s)", flush=True)
    print(f"[s2g] 完成 -> {out_dir}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
