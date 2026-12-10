#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ssee_pilot50_runner.py — Batch 4 任务 4：50 段分层样本 v1.1 端到端预标注体检

流程：候选池分层抽 50 段（覆盖 7 类事件 + 困难段 + 5 负例）
  → v1.1 两阶段抽取（ThreadPool 并发）→ SATCAT 链接 → L1/L2 闭环（Pool 并行验证）
  → 汇总质量/合规/分布指标 + 10 条代表样例（全部内联打印）。
"""
from __future__ import annotations

import json
import random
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

CAND = ROOT / "data" / "processed" / "ssee_v1_candidates.jsonl"
OUT_DIR = ROOT / "outputs" / "ssee_pilot50"
EVENT_CLASSES = ["OrbitManeuverEvent", "FragmentationEvent", "DetectionEvent",
                 "TrackingEvent", "ApproachEvent", "CollisionRiskEvent", "DebrisRiskEvent"]
ALL_TAGS = EVENT_CLASSES + ["ResponseMeasure"]


def stratified_sample(cands: list[dict], n: int = 50, n_neg: int = 5, seed: int = 42) -> list[dict]:
    rng = random.Random(seed)
    used: set[str] = set()
    picked: list[dict] = []

    def take(r):
        if r["ssee_id"] not in used:
            used.add(r["ssee_id"])
            picked.append(r)

    # 1) 每个标签类保底（稀有类优先挑多标签困难段）
    global_counts = Counter(t for r in cands for t in r["tags"])
    for cls in sorted(ALL_TAGS, key=lambda c: global_counts[c]):
        pool = [r for r in cands if cls in r["tags"] and r["ssee_id"] not in used]
        pool.sort(key=lambda r: (-len(r["tags"]), -r["n_chars"]))
        for r in pool[:5]:
            take(r)
    # 2) 困难段补位：多标签（≥3）优先
    hard = [r for r in cands if len(r["tags"]) >= 3 and r["ssee_id"] not in used]
    hard.sort(key=lambda r: (-len(r["tags"]), -r["n_chars"]))
    for r in hard[: max(0, n - n_neg - len(picked))]:
        take(r)
    # 3) 随机补足正例
    rest = [r for r in cands if r["tags"] and r["ssee_id"] not in used]
    rng.shuffle(rest)
    for r in rest[: max(0, n - n_neg - len(picked))]:
        take(r)
    # 4) 负例
    negs = [r for r in cands if not r["tags"]]
    rng.shuffle(negs)
    for r in negs[:n_neg]:
        take(r)
    return picked[:n]


def run_extraction(sample: list[dict], base_url: str, model: str, seed: int) -> dict:
    client = OpenAI(base_url=base_url, api_key="EMPTY")

    def one(r):
        rec = {"text_id": r["ssee_id"], "text": r["text"]}
        try:
            ex, meta = extract_page(client, model, rec, seed)
            return r["ssee_id"], {"extraction": ex, "meta": meta}
        except Exception as e:  # noqa: BLE001
            return r["ssee_id"], {"extraction": {"events": [], "entities": [],
                                                 "causal_assertions": []},
                                  "meta": {"error": str(e), "stage1": []}}
    out = {}
    with ThreadPoolExecutor(4) as tp:
        for i, (sid, res) in enumerate(tp.map(one, sample)):
            out[sid] = res
            ex = res["extraction"]
            print(f"[extract] {i+1}/{len(sample)} {sid}: ev={len(ex['events'])} "
                  f"ent={len(ex['entities'])} ca={len(ex.get('causal_assertions', []))}",
                  flush=True)
    return out


def main() -> int:
    base_url, model, seed = "http://127.0.0.1:8000/v1", "qwen14b", 42
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    cands = [json.loads(l) for l in open(CAND)]
    sample = stratified_sample(cands)
    (OUT_DIR / "sample50.json").write_text(
        json.dumps(sample, ensure_ascii=False, indent=2), encoding="utf-8")
    tag_c = Counter(t for r in sample for t in r["tags"])
    print(f"[pilot50] 抽样 {len(sample)} 段: 标签分布 {dict(tag_c)}; "
          f"负例 {sum(1 for r in sample if not r['tags'])}")

    t_ext0 = time.perf_counter()
    extractions = run_extraction(sample, base_url, model, seed)
    t_ext = time.perf_counter() - t_ext0
    print(f"[pilot50] 抽取总耗时 {t_ext:.0f}s（{t_ext/len(sample):.1f}s/段）")

    idx = SatcatIndex()
    link_stats = Counter()
    jobs = []
    for r in sample:
        sid = r["ssee_id"]
        ex = extractions[sid]["extraction"]
        linked, details = link_extraction(json.loads(json.dumps(ex)), idx)
        for d in details:
            if d.get("method") != "prune":
                link_stats[d["method"]] += 1
        extractions[sid]["linked_extraction"] = linked
        extractions[sid]["link_details"] = details
        jobs.append({"text_id": sid, "text": r["text"], "extraction": linked,
                     "model": model, "base_url": base_url, "seed": seed})

    t_rep0 = time.perf_counter()
    results = []
    with Pool(5) as pool:
        for i, res in enumerate(pool.imap_unordered(repair_page, jobs)):
            results.append(res)
            print(f"[repair] {i+1}/{len(jobs)} {res['text_id']}: "
                  f"Bv1={res['b_v1']['n_violations']}/{res['b_v1']['formal_ran']} "
                  f"L1={res['c_l1']['n_violations']}/{res['c_l1']['formal_ran']} "
                  f"终={res['c_full']['n_violations']}/{res['c_full']['formal_ran']}",
                  flush=True)
    t_rep = time.perf_counter() - t_rep0
    print(f"[pilot50] 链接+闭环总耗时 {t_rep:.0f}s（{t_rep/len(jobs):.1f}s/段）")

    # ---------- 汇总 ----------
    agg = {
        "n": len(results), "t_extract_s": round(t_ext, 1), "t_repair_s": round(t_rep, 1),
        "t_per_para": round((t_ext + t_rep) / len(results), 1),
        "t_est_1000_min": round((t_ext + t_rep) / len(results) * 1000 / 60, 0),
        "json_valid": 0, "fabricated": 0, "coercion": 0,
        "formal": Counter(), "violations": Counter(),
        "event_dist": Counter(), "causal_dist": Counter(),
        "link": dict(link_stats), "l1_actions": Counter(), "l2_rounds": Counter(),
    }
    per_para = {}
    for res in results:
        sid = res["text_id"]
        ex_meta = extractions[sid]["meta"]
        s1_ok = all(s.get("json_valid") for s in ex_meta.get("stage1", [])) and \
            not ex_meta.get("error")
        agg["json_valid"] += bool(s1_ok)
        fab = sum(v for k, v in res["b_v1"]["map_stats"].items() if k.startswith("unknown_slot"))
        coer = sum(v for k, v in res["b_v1"]["map_stats"].items() if k.startswith("coercion_failure"))
        agg["fabricated"] += fab
        agg["coercion"] += coer
        for stage, key in (("b_v1", "B-v1"), ("c_l1", "C-L1"), ("c_full", "C-Full")):
            agg["formal"][key] += bool(res[stage]["formal_ran"])
            agg["violations"][key] += res[stage]["n_violations"]
        for e in res["final_extraction"].get("events", []):
            agg["event_dist"][e.get("class", "?")] += 1
        for c in res["final_extraction"].get("causal_assertions", []):
            agg["causal_dist"][c.get("class", "?")] += 1
        for line in res["repair_log"]:
            agg["l1_actions"][line.split(":")[0].split(" ")[0] + " " + line.split(" ")[1][:12]] += 1
        agg["l2_rounds"][sum(1 for c in res["l2_curve"] if isinstance(c["k"], int) and c["k"] >= 1)] += 1
        per_para[sid] = {
            "b_v1": [res["b_v1"]["n_violations"], res["b_v1"]["formal_ran"]],
            "c_full": [res["c_full"]["n_violations"], res["c_full"]["formal_ran"]],
            "curve": [(c["k"], c["n_violations"]) for c in res["l2_curve"]],
        }
    print("\n========== 50 段体检汇总 ==========")
    print(json.dumps({k: (dict(v) if isinstance(v, Counter) else v)
                      for k, v in agg.items()}, ensure_ascii=False, indent=1))

    json.dump({"agg": {k: (dict(v) if isinstance(v, Counter) else v) for k, v in agg.items()},
               "per_para": per_para},
              open(OUT_DIR / "pilot50_summary.json", "w"), ensure_ascii=False, indent=2)
    json.dump([{**r, "extraction": extractions[r["ssee_id"]]["linked_extraction"],
                "repair": next(x for x in results if x["text_id"] == r["ssee_id"])}
               for r in sample],
              open(OUT_DIR / "pilot50_full.json", "w"), ensure_ascii=False, indent=2)
    print(f"-> {OUT_DIR}/pilot50_summary.json, pilot50_full.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
