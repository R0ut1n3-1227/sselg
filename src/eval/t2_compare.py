#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""t2_compare.py — Batch 9 任务 T2 收尾：seed42 SFT v2 vs v3 (Condition C) 全维对比。

对比对象（同机同评测器重算，保证口径一致）：
  v2 = outputs/eval_b7/b7_s42_raw（Batch 7 存档原始预测）
  v3 = outputs/b9/eval/b9_s42_raw（本次 Condition C 重训）
档位：A raw / E（常规裁剪）/ E-Time+（区间偏序+结构裁剪，outputs/b9/time_stages/E-Time+_b9s42）
 gold：frozen_v1
输出：全部表格 print + outputs/b9/t2_compare.json
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src" / "eval"))
from evaluate_ie_v2 import load_gold, evaluate_v2  # noqa: E402
from replay_same_input import causal_counts, prf  # noqa: E402
from temporal_audit import degrade, ROUND_DATE  # noqa: E402
import time_stage_lib  # noqa: E402
from t1_time_plus import time_comparability, audit_c_to_eplus  # noqa: E402

B9 = ROOT / "outputs" / "b9"
CORPUS = ROOT / "data/processed/ssee_v1_0_corpus.jsonl"


def load_pred_dir(d: Path):
    out = {}
    for p in sorted(d.glob("ssee_*.json")):
        r = json.loads(p.read_text(encoding="utf-8"))
        out[r.get("text_id", p.stem)] = r.get("extraction") or \
            (r.get("repair") or {}).get("final_extraction") or {}
    return out


def temporal_dist(preds: dict, texts: dict):
    ph = 0
    lv = {"day": 0, "month": 0, "year": 0, "unsupported": 0}
    n_time = 0
    for sid, ex in preds.items():
        text = texts.get(sid, "")
        for e in ex.get("events", []):
            v = (e.get("slots") or {}).get("hasOccurrenceTime")
            if not v:
                continue
            n_time += 1
            _iv, lvl = degrade(str(v), text)
            lv[lvl if lvl in lv else "unsupported"] += 1
            if ROUND_DATE.match(str(v).strip()):
                ph += 1
    return {"n_pred_times": n_time, "placeholder_round": ph,
            "placeholder_ratio": round(ph / max(n_time, 1), 4),
            "support_levels": lv}


def causal_row(exs: dict, golds: dict):
    pt = pf = tt = tf = ng = 0
    for sid, ex in exs.items():
        t, f, p2, pf2, t2, tf2 = causal_counts(ex, sid, golds)
        pt += p2; pf += pf2; tt += t2; tf += tf2
        ng += len(golds.get(sid, {}).get("causal_assertions", []))
    return {"pair_tp": pt, "pair_fp": pf, "pair_fn": ng - pt,
            "pair_P": prf(pt, pf, ng - pt)[0], "pair_R": prf(pt, pf, ng - pt)[1],
            "pair_F1": prf(pt, pf, ng - pt)[2],
            "typed_tp": tt, "typed_F1": prf(tt, tf, ng - tt)[2]}


def main():
    texts = {json.loads(l)["ssee_id"]: json.loads(l).get("text", "")
             for l in open(CORPUS, encoding="utf-8")}
    golds = load_gold(ROOT / "outputs/frozen_v1/gold_test.jsonl")
    out = {"gold": "frozen_v1", "v2": {}, "v3": {}}

    preds = {"v2": load_pred_dir(ROOT / "outputs/eval_b7/b7_s42_raw"),
             "v3": load_pred_dir(B9 / "eval/b9_s42_raw")}
    for tag in ("v2", "v3"):
        rep = evaluate_v2(preds[tag], golds, n_boot=200)
        e1all = rep["subsets"]["all"]["E1"]
        out[tag]["E1"] = {
            "EvF1_all": e1all["Event-Cls-event"]["F1"],
            "EvF1_in": rep["subsets"]["in_issue"]["E1"]["Event-Cls-event"]["F1"],
            "EvF1_cross": rep["subsets"]["cross_issue"]["E1"]["Event-Cls-event"]["F1"],
            "per_class_F1": {c: v["F1"] for c, v in
                             e1all["Event-Cls-per-class"].items()},
            "per_class_goldpos": {c: v["gold_positives"] for c, v in
                                  e1all["Event-Cls-per-class"].items()},
            "Arg_Matched_F1": e1all["Arg-Matched"]["F1"],
            "Arg_EndToEnd_F1": e1all["Arg-EndToEnd"]["F1"],
            "OrbitManeuver_slots": e1all["OrbitManeuver-slot-counts"],
        }
        out[tag]["temporal"] = temporal_dist(preds[tag], texts)
        out[tag]["causal_raw"] = causal_row(preds[tag], golds)
        print(f"[{tag}] E1 done", flush=True)

    # 档位：E（v3 用 b9/eval/replay_s42_E；v2 用 eval_b8/replay_s42_E）
    # E-Time+：v3 用 b9s42 物化档；v2 用 time_stages/E-Time+_s42（同口径重算）
    stages = {
        "v2": {"E": {p.stem: json.loads(p.read_text(encoding="utf-8"))["repair"]["final_extraction"]
                     for p in sorted((ROOT / "outputs/eval_b8/replay_s42_E").glob("ssee_*.json"))},
               "E-Time+": time_stage_lib.load_time_stage(42, "E-Time+")},
        "v3": {"E": {p.stem: json.loads(p.read_text(encoding="utf-8"))["repair"]["final_extraction"]
                     for p in sorted((B9 / "eval/replay_s42_E").glob("ssee_*.json"))},
               "E-Time+": {json.loads(p.read_text(encoding="utf-8"))["text_id"]:
                           json.loads(p.read_text(encoding="utf-8"))["extraction"]
                           for p in sorted((B9 / "time_stages/E-Time+_b9s42").glob("ssee_*.json"))}},
    }
    for tag in ("v2", "v3"):
        for stg in ("E", "E-Time+"):
            out[tag][f"causal_{stg}"] = causal_row(stages[tag][stg], golds)
            print(f"[{tag}] {stg} done", flush=True)

    # Stage-2 Gold 参考事件
    from evaluate_ie_v2 import eval_e2_subset
    for tag, name in (("v2", "s2g_s42"), ("v3", "s2g_b9s42")):
        d = ROOT / f"outputs/eval_b8/{name}" if tag == "v2" else B9 / f"eval/{name}"
        sp = load_pred_dir(d)
        r = eval_e2_subset(sp, golds, sorted(golds))
        cp = r["CausalPair"]
        ta = r["TypeAccuracy-when-endpoints-correct"]
        out[tag]["s2g"] = {"TP": cp["tp"], "FP": cp["fp"], "FN": cp["fn"],
                           "P": cp["P"], "R": cp["R"], "F1": cp["F1"],
                           "type_acc": ta["acc"]}
        print(f"[{tag}] s2g done", flush=True)

    (B9 / "t2_compare.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    (B9 / "T2_EVAL_DONE").touch()
    print(json.dumps(out, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
