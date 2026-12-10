#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
run_test233_eval.py — test-233 评测驱动（Batch 6.5 升级版）

模式：
  zeroshot / qlora_raw   两阶段端到端，落盘 raw（无闭环）
  qlora_loop             端到端 + SATCAT 链接 + L1/L2 闭环（软 0.6 默认）
开关：
  --use-fewshot   bge-m3 top-3 检索示例注入 Stage-1/2（仅 train 库、排除自身）
  --nl-schema     用自然语言 Schema 提示（对照编译 Schema）
  --oracle-e2a    E2a 口径：喂参照事件列表仅跑 Stage-2 因果（端到端事件不参与）
输出：--out-base/<mode>/ssee_*.json（raw 或 final 包装，评测器直接可读）
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from multiprocessing import Pool
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src" / "extract"))
sys.path.insert(0, str(ROOT / "src" / "linking"))
sys.path.insert(0, str(ROOT / "src" / "mapping"))
sys.path.insert(0, str(ROOT / "src" / "shacl_loop"))
sys.path.insert(0, str(ROOT / "src" / "eval"))
from two_stage_extractor import process_page as extract_page  # noqa: E402
from two_stage_extractor import SYS2, extract_json, call_llm  # noqa: E402
from satcat_linker import SatcatIndex, link_extraction  # noqa: E402
from repair_pipeline import process_page as repair_page  # noqa: E402
from openai import OpenAI  # noqa: E402

CORPUS = ROOT / "data" / "processed" / "ssee_v1_0_corpus.jsonl"
PRE = ROOT / "outputs" / "ssee_v1_0_preannotated"


def build_fewshot_provider(k: int = 3):
    """返回 (shots_fn(text, sid, task)->str)；train-only、排除自身。"""
    from retrieve_fewshot import FewshotIndex, format_shots
    fi = FewshotIndex()
    fx_by_id = {}
    causal_ids = set()
    for p in sorted(PRE.glob("ssee_*.json")):
        r = json.loads(p.read_text(encoding="utf-8"))
        if r["split"] == "train":
            fx = r["repair"]["final_extraction"]
            fx_by_id[r["text_id"]] = fx
            if fx.get("causal_assertions"):
                causal_ids.add(r["text_id"])

    def shots_fn(text: str, sid: str, task: int) -> str:
        hits = fi.search(text, k=k, exclude_id=sid,
                         restrict_ids=causal_ids if task == 2 else None)
        return format_shots(hits, fx_by_id, task)

    return shots_fn


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", required=True,
                    choices=["zeroshot", "qlora_raw", "qlora_loop", "oracle_e2a"])
    ap.add_argument("--model", required=True)
    ap.add_argument("--base-url", default="http://127.0.0.1:8000/v1")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--ext-workers", type=int, default=4)
    ap.add_argument("--val-workers", type=int, default=5)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--use-fewshot", action="store_true")
    ap.add_argument("--nl-schema", action="store_true")
    ap.add_argument("--l1-hard", action="store_true", help="消融：L1-0.6 硬删 ON")
    ap.add_argument("--l1-only", action="store_true", help="消融：仅 L1，禁用 L2")
    ap.add_argument("--no-link", action="store_true", help="消融：关闭 SATCAT 链接")
    ap.add_argument("--out-base", default=str(ROOT / "outputs" / "eval_7b"))
    ap.add_argument("--tag", default="", help="输出子目录名（默认=mode）")
    ap.add_argument("--split", default="test", help="语料 split（默认 test；dev 用于 Batch 8 诊断）")
    args = ap.parse_args()

    sys1 = sys2 = None
    if args.nl_schema:
        from nl_schema_prompts import SYS1_NL, SYS2_NL
        sys1, sys2 = SYS1_NL, SYS2_NL
    shots_fn = build_fewshot_provider() if args.use_fewshot else None

    sub = args.tag or (args.mode + ("_fs" if args.use_fewshot else "")
                       + ("_nl" if args.nl_schema else ""))
    out_dir = Path(args.out_base) / sub
    out_dir.mkdir(parents=True, exist_ok=True)
    corpus = [json.loads(l) for l in open(CORPUS, encoding="utf-8")]
    todo = [r for r in corpus if r["split"] == args.split]
    if args.limit:
        todo = todo[:args.limit]
    done = {p.stem for p in out_dir.glob("ssee_*.json")}
    todo = [r for r in todo if r["ssee_id"] not in done]
    print(f"[{sub}] test 待跑 {len(todo)} 段", flush=True)
    if not todo:
        return 0

    client = OpenAI(base_url=args.base_url, api_key="EMPTY")
    t0 = time.perf_counter()

    if args.mode == "oracle_e2a":
        # E2a：参照事件列表 → 仅 Stage-2 因果判别
        gold_fx = {}
        for p in sorted(PRE.glob("ssee_*.json")):
            r = json.loads(p.read_text(encoding="utf-8"))
            if r["split"] == "test":
                gold_fx[r["text_id"]] = r["repair"]["final_extraction"]

        def oracle_one(r):
            sid = r["ssee_id"]
            fx = gold_fx.get(sid) or {"events": [], "entities": [],
                                      "causal_assertions": []}
            evs = fx.get("events", [])
            pred_causals = []
            meta = {"n_gold_events": len(evs)}
            if len(evs) >= 2:
                ev_brief = [{"local_id": e.get("local_id"), "class": e.get("class"),
                             "time": (e.get("slots") or {}).get("hasOccurrenceTime"),
                             "quote": (e.get("evidence_quote") or "")[:160]}
                            for e in evs]
                shots2 = shots_fn(r["text"], sid, 2) if shots_fn else ""
                user2 = (shots2 + "原文：\n" + r["text"] + "\n\n已识别事件列表：\n"
                         + json.dumps(ev_brief, ensure_ascii=False, indent=1))
                content, finish, usage, dt, err = call_llm(
                    client, args.model, sys2 or SYS2, user2, args.seed,
                    max_tokens=1000)
                parsed = extract_json(content)
                if parsed is None and err is None:
                    content, finish, usage, dt, err = call_llm(
                        client, args.model, sys2 or SYS2, user2, args.seed,
                        max_tokens=1200)
                    parsed = extract_json(content)
                pred_causals = (parsed or {}).get("causal_assertions", []) or []
                meta.update({"json_valid": parsed is not None, "err": err,
                             "n_pred": len(pred_causals)})
            extraction = {"events": evs, "entities": fx.get("entities", []),
                          "causal_assertions": pred_causals}
            return sid, extraction, meta

        with ThreadPoolExecutor(args.ext_workers) as tp:
            for i, (sid, ex, meta) in enumerate(tp.map(oracle_one, todo)):
                (out_dir / f"{sid}.json").write_text(
                    json.dumps({"text_id": sid, "extraction": ex, "meta": meta},
                               ensure_ascii=False, indent=2), encoding="utf-8")
                if (i + 1) % 25 == 0:
                    print(f"[e2a] {i+1}/{len(todo)} ({time.perf_counter()-t0:.0f}s)",
                          flush=True)
        print(f"[{sub}] E2a 完成 -> {out_dir}", flush=True)
        return 0

    def ext_one(r):
        rec = {"text_id": r["ssee_id"], "text": r["text"]}
        s1 = shots_fn(r["text"], r["ssee_id"], 1) if shots_fn else ""
        s2 = shots_fn(r["text"], r["ssee_id"], 2) if shots_fn else ""
        try:
            ex, meta = extract_page(client, args.model, rec, args.seed,
                                    sys1=sys1, sys2=sys2, shots1=s1, shots2=s2)
        except Exception as e:  # noqa: BLE001
            ex, meta = ({"events": [], "entities": [], "causal_assertions": []},
                        {"error": f"{type(e).__name__}: {e}", "stage1": []})
        return r["ssee_id"], ex, meta

    extractions = {}
    with ThreadPoolExecutor(args.ext_workers) as tp:
        for i, (sid, ex, meta) in enumerate(tp.map(ext_one, todo)):
            extractions[sid] = (ex, meta)
            if (i + 1) % 25 == 0:
                print(f"[extract] {i+1}/{len(todo)} ({time.perf_counter()-t0:.0f}s)",
                      flush=True)
    print(f"[{sub}] 抽取完成 {len(todo)} 段 {time.perf_counter()-t0:.0f}s", flush=True)

    if args.mode in ("zeroshot", "qlora_raw"):
        for r in todo:
            sid = r["ssee_id"]
            ex, meta = extractions[sid]
            (out_dir / f"{sid}.json").write_text(
                json.dumps({"text_id": sid, "extraction": ex, "meta": meta},
                           ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"[{sub}] 落盘 {len(todo)} -> {out_dir}（raw）", flush=True)
        return 0

    idx = None if args.no_link else SatcatIndex()
    jobs = []
    for r in todo:
        sid = r["ssee_id"]
        ex, meta = extractions[sid]
        if args.no_link:
            linked, details = json.loads(json.dumps(ex)), []
        else:
            linked, details = link_extraction(json.loads(json.dumps(ex)), idx)
        jobs.append({"text_id": sid, "text": r["text"], "extraction": linked,
                     "model": args.model, "base_url": args.base_url, "seed": args.seed,
                     "l1_hard_causal_filter": bool(args.l1_hard),
                     "l1_only": bool(args.l1_only),
                     "_meta": meta, "_link": details, "_rec": r})
    t1 = time.perf_counter()
    with Pool(args.val_workers) as pool:
        for i, res in enumerate(pool.imap_unordered(repair_page, jobs)):
            job = next(j for j in jobs if j["text_id"] == res["text_id"])
            payload = {"text_id": res["text_id"], "split": "test",
                       "issue": job["_rec"]["issue"], "page": job["_rec"]["page"],
                       "link_details": job["_link"], "extract_meta": job["_meta"],
                       "repair": res}
            (out_dir / f"{res['text_id']}.json").write_text(
                json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
            if (i + 1) % 25 == 0:
                print(f"[repair] {i+1}/{len(jobs)} ({time.perf_counter()-t1:.0f}s)",
                      flush=True)
    print(f"[{sub}] 闭环完成 -> {out_dir}（{time.perf_counter()-t1:.0f}s）", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
