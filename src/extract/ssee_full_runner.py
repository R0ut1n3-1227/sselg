#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ssee_full_runner.py — Batch 5 任务 3：全量 SSEE-Corpus v1.0 预标注

v1.2 管线：Stage-1/2 两阶段抽取（含 JSON 失效降 max_tokens 重试）→ SATCAT 链接
→ L1/L2 闭环 → P1-P29 + 41 Shapes 终验。逐段保存 outputs/ssee_v1_0_preannotated/，
汇总统计打印（耗时/JSON 有效率/三档合规/分布/链接/规则触发）。
断点续跑：已有逐段结果的 ssee_id 自动跳过。
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from multiprocessing import Pool
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src" / "extract"))
sys.path.insert(0, str(ROOT / "src" / "shacl_loop"))
sys.path.insert(0, str(ROOT / "src" / "linking"))
sys.path.insert(0, str(ROOT / "src" / "mapping"))

from two_stage_extractor import process_page as extract_page  # noqa: E402
from satcat_linker import SatcatIndex, link_extraction  # noqa: E402
from repair_pipeline import process_page as repair_page  # noqa: E402
from openai import OpenAI  # noqa: E402

CORPUS = ROOT / "data" / "processed" / "ssee_v1_0_corpus.jsonl"
OUT_DIR = ROOT / "outputs" / "ssee_v1_0_preannotated"
EVENT_CLASSES = ["OrbitManeuverEvent", "FragmentationEvent", "DetectionEvent",
                 "TrackingEvent", "ApproachEvent", "CollisionRiskEvent", "DebrisRiskEvent"]
CAUSAL_CLASSES = ["DirectCausalAssertion", "IndirectCausalAssertion",
                  "PromotingCausalAssertion", "InhibitingCausalAssertion",
                  "MultiCauseAssertion"]
PREDS = ["precedesEvent", "followsEvent", "causesEvent", "leadsToState", "indicatesThreat"]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-url", default="http://127.0.0.1:8000/v1")
    ap.add_argument("--model", default="qwen14b")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--ext-workers", type=int, default=4)
    ap.add_argument("--val-workers", type=int, default=5)
    ap.add_argument("--limit", type=int, default=0)
    args = ap.parse_args()

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    corpus = [json.loads(l) for l in open(CORPUS)]
    if args.limit:
        corpus = corpus[:args.limit]
    done = {p.stem for p in OUT_DIR.glob("ssee_*.json")}
    todo = [r for r in corpus if r["ssee_id"] not in done]
    print(f"[full] 语料 {len(corpus)} 段，已完成 {len(done)}，待跑 {len(todo)}", flush=True)

    # ---------- 阶段 1：抽取（并发，含重试） ----------
    t0 = time.perf_counter()
    client = OpenAI(base_url=args.base_url, api_key="EMPTY")

    def ext_one(r):
        rec = {"text_id": r["ssee_id"], "text": r["text"]}
        try:
            ex, meta = extract_page(client, args.model, rec, args.seed)
        except Exception as e:  # noqa: BLE001
            ex, meta = ({"events": [], "entities": [], "causal_assertions": []},
                        {"error": str(e), "stage1": []})
        return r["ssee_id"], ex, meta

    extractions = {}
    with ThreadPoolExecutor(args.ext_workers) as tp:
        for i, (sid, ex, meta) in enumerate(tp.map(ext_one, todo)):
            extractions[sid] = (ex, meta)
            if (i + 1) % 50 == 0:
                print(f"[extract] {i+1}/{len(todo)} ({time.perf_counter()-t0:.0f}s)", flush=True)
    t_ext = time.perf_counter() - t0
    print(f"[full] 抽取完成 {len(todo)} 段，{t_ext:.0f}s（{t_ext/max(len(todo),1):.1f}s/段）", flush=True)

    # ---------- 阶段 2：链接 + 闭环验证 ----------
    idx = SatcatIndex()
    jobs = []
    link_stats = Counter()
    for r in todo:
        sid = r["ssee_id"]
        ex, meta = extractions[sid]
        linked, details = link_extraction(json.loads(json.dumps(ex)), idx)
        for d in details:
            if d.get("method") != "prune":
                link_stats[d["method"]] += 1
        jobs.append({"text_id": sid, "text": r["text"], "extraction": linked,
                     "model": args.model, "base_url": args.base_url, "seed": args.seed,
                     "_meta": meta, "_link": details, "_rec": r})

    t1 = time.perf_counter()
    results = []
    with Pool(args.val_workers) as pool:
        for i, res in enumerate(pool.imap_unordered(repair_page, jobs)):
            results.append(res)
            # 逐段保存（含原文/标签/链接/元信息）
            job = next(j for j in jobs if j["text_id"] == res["text_id"])
            payload = {"text_id": res["text_id"], "issue": job["_rec"]["issue"],
                       "page": job["_rec"]["page"], "split": job["_rec"]["split"],
                       "tags": job["_rec"]["tags"], "text": job["_rec"]["text"],
                       "link_details": job["_link"], "extract_meta": job["_meta"],
                       "repair": res}
            (OUT_DIR / f"{res['text_id']}.json").write_text(
                json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
            if (i + 1) % 50 == 0:
                print(f"[repair] {i+1}/{len(jobs)} ({time.perf_counter()-t1:.0f}s)", flush=True)
    t_rep = time.perf_counter() - t1
    t_all = t_ext + t_rep
    print(f"[full] 闭环完成，{t_rep:.0f}s；总耗时 {t_all:.0f}s（{t_all/len(todo):.1f}s/段）", flush=True)

    # ---------- 汇总（从磁盘逐段产物聚合，断点续跑亦得全量正确统计） ----------
    agg = {"n": len(results), "t_total_s": round(t_all, 1),
           "t_per_para_s": round(t_all / max(len(results), 1), 1),
           "json_valid_first": 0, "json_valid_after_retry": 0, "n_retried": 0,
           "fabricated": 0, "coercion": 0,
           "formal": Counter(), "violations": Counter(), "triples": Counter(),
           "event_dist": Counter(), "causal_dist": Counter(), "n_responses": 0,
           "link": dict(link_stats), "l1_actions": Counter(),
           "l2_kdist": Counter(), "rule_tracked": Counter()}
    all_payloads = [json.loads(p.read_text(encoding="utf-8"))
                    for p in sorted(OUT_DIR.glob("ssee_*.json"))]
    agg["n"] = len(all_payloads)
    for pl in all_payloads:
        res = pl["repair"]
        meta = pl.get("extract_meta") or {}
        for d in pl.get("link_details", []):
            if d.get("method") != "prune":
                agg["link"][d["method"]] = agg["link"].get(d["method"], 0) + 1
        s1 = meta.get("stage1", [])
        first_ok = bool(s1) and all(s.get("json_valid") or not s.get("retried") for s in s1) \
            and all(s.get("json_valid") for s in s1 if not s.get("retried"))
        after_ok = bool(s1) and all(s.get("json_valid") for s in s1)
        agg["json_valid_first"] += bool(first_ok and not any(s.get("retried") for s in s1))
        agg["json_valid_after_retry"] += after_ok
        agg["n_retried"] += sum(1 for s in s1 if s.get("retried"))
        agg["fabricated"] += sum(v for k, v in res["b_v1"]["map_stats"].items()
                                 if k.startswith("unknown_slot"))
        agg["coercion"] += sum(v for k, v in res["b_v1"]["map_stats"].items()
                               if k.startswith("coercion_failure"))
        for stage, key in (("b_v1", "B-v1.2"), ("c_l1", "C-L1"), ("c_full", "C-Full")):
            agg["formal"][key] += bool(res[stage]["formal_ran"])
            agg["violations"][key] += res[stage]["n_violations"]
            agg["triples"][key] += res[stage]["triples"]
        fx = res["final_extraction"]
        for e in fx.get("events", []):
            agg["event_dist"][e.get("class", "?")] += 1
        for c in fx.get("causal_assertions", []):
            agg["causal_dist"][c.get("class", "?")] += 1
        agg["n_responses"] += sum(1 for e in fx.get("entities", [])
                                  if "Measure" in str(e.get("class", "")))
        for line in res["repair_log"]:
            agg["l1_actions"][line.split(":")[0]] += 1
        k_max = max((c["k"] for c in res["l2_curve"] if isinstance(c["k"], int)), default=0)
        agg["l2_kdist"][k_max] += 1
        agg["rule_tracked"].update(res["c_full"]["rule_tracked"])

    out = {k: (dict(v) if isinstance(v, Counter) else v) for k, v in agg.items()}
    for key in ("B-v1.2", "C-L1", "C-Full"):
        n = agg["n"]
        v, t = agg["violations"][key], agg["triples"][key]
        out.setdefault("vpd_vpt", {})[key] = {
            "VPD": round(v / n, 3), "VPT": round(100 * v / t, 3) if t else 0}
    (OUT_DIR / "_full_summary.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print("\n========== 全量预标注汇总 ==========")
    print(json.dumps(out, ensure_ascii=False, indent=1))
    print(f"-> {OUT_DIR}/_full_summary.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
