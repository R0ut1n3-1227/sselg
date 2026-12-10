#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""t95_compare.py — Batch 9.5 任务 2 收尾：v2(3ep) vs v3(1ep) vs v3(3ep) 三列全维对照。

raw 目录：v2=eval_b7/b7_s42_raw；v3_1ep=b9/eval/b9_s42_raw；v3_3ep=b9_5/eval/b95_s42_raw
档位 E / E-Time+：v2=eval_b8+time_stages/E-Time+_s42；v3_1ep=b9/eval+b9/time_stages/E-Time+_b9s42；
v3_3ep=b9_5/eval+b9_5/time_stages/E-Time+_b95s42
因果双口径：frozen_v1 与 gold_v1_1。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src" / "eval"))
from evaluate_ie_v2 import load_gold, evaluate_v2, eval_e2_subset  # noqa: E402
from replay_same_input import causal_counts, prf  # noqa: E402
import time_stage_lib  # noqa: E402

B95 = ROOT / "outputs" / "b9_5"
G11 = ROOT / "outputs" / "gold_v1_1"

Raws = {"v2_3ep": ROOT / "outputs/eval_b7/b7_s42_raw",
        "v3_1ep": ROOT / "outputs/b9/eval/b9_s42_raw",
        "v3_3ep": B95 / "eval/b95_s42_raw"}
Stages = {
    "v2_3ep": {"E": ROOT / "outputs/eval_b8/replay_s42_E",
               "ET+": ROOT / "outputs/b9/time_stages/E-Time+_s42"},
    "v3_1ep": {"E": ROOT / "outputs/b9/eval/replay_s42_E",
               "ET+": ROOT / "outputs/b9/time_stages/E-Time+_b9s42"},
    "v3_3ep": {"E": B95 / "eval/replay_s42_E",
               "ET+": B95 / "time_stages/E-Time+_b95s42"}}
S2G = {"v2_3ep": ROOT / "outputs/eval_b8/s2g_s42",
       "v3_1ep": ROOT / "outputs/b9/eval/s2g_b9s42",
       "v3_3ep": B95 / "eval/s2g_b95s42"}


def load_pred_dir(d: Path, repair=False):
    out = {}
    for p in sorted(d.glob("ssee_*.json")):
        r = json.loads(p.read_text(encoding="utf-8"))
        out[r.get("text_id", p.stem)] = (r.get("repair") or {}).get("final_extraction") \
            if repair else (r.get("extraction") or {})
    return out


def causal_row(exs, golds):
    pt = pf = tt = tf = ng = 0
    for sid, ex in exs.items():
        t, f, p2, pf2, t2, tf2 = causal_counts(ex, sid, golds)
        pt += p2; pf += pf2; tt += t2; tf += tf2
        ng += len(golds.get(sid, {}).get("causal_assertions", []))
    return {"TP": pt, "FP": pf, "FN": ng - pt, "F1": prf(pt, pf, ng - pt)[2],
            "typedTP": tt, "typedF1": prf(tt, tf, ng - tt)[2]}


def main():
    golds_v1 = load_gold(ROOT / "outputs/frozen_v1/gold_test.jsonl")
    golds_v11 = load_gold(G11 / "gold_test_v1_1.jsonl")
    out = {}
    for tag in ("v2_3ep", "v3_1ep", "v3_3ep"):
        preds = load_pred_dir(Raws[tag])
        rep = evaluate_v2(preds, golds_v1, n_boot=200)
        e1 = rep["subsets"]["all"]["E1"]
        row = {"EvF1_all": e1["Event-Cls-event"]["F1"],
               "EvF1_in": rep["subsets"]["in_issue"]["E1"]["Event-Cls-event"]["F1"],
               "EvF1_cross": rep["subsets"]["cross_issue"]["E1"]["Event-Cls-event"]["F1"],
               "per_class_F1": {c: v["F1"] for c, v in e1["Event-Cls-per-class"].items()},
               "ArgM": e1["Arg-Matched"]["F1"],
               "ArgE2E": e1["Arg-EndToEnd"]["F1"],
               "orbit_slots": e1["OrbitManeuver-slot-counts"]["pred"]}
        for golds, gn in ((golds_v1, "v1"), (golds_v11, "v11")):
            row[f"raw_{gn}"] = causal_row(preds, golds)
            e_exs = load_pred_dir(Stages[tag]["E"], repair=True)
            row[f"E_{gn}"] = causal_row(e_exs, golds)
            et = {json.loads(p.read_text(encoding="utf-8"))["text_id"]:
                  json.loads(p.read_text(encoding="utf-8"))["extraction"]
                  for p in sorted(Stages[tag]["ET+"].glob("ssee_*.json"))}
            row[f"ET+_{gn}"] = causal_row(et, golds)
        r = eval_e2_subset(load_pred_dir(S2G[tag]), golds_v1, sorted(golds_v1))
        r11 = eval_e2_subset(load_pred_dir(S2G[tag]), golds_v11, sorted(golds_v11))
        cp, cp11 = r["CausalPair"], r11["CausalPair"]
        ta, ta11 = r["TypeAccuracy-when-endpoints-correct"], \
            r11["TypeAccuracy-when-endpoints-correct"]
        row["s2g_v1"] = {"TP": cp["tp"], "FP": cp["fp"], "FN": cp["fn"],
                         "F1": cp["F1"], "type": f"{ta['correct']}/{ta['total']}",
                         "type_acc": ta["acc"]}
        row["s2g_v11"] = {"TP": cp11["tp"], "FP": cp11["fp"], "FN": cp11["fn"],
                          "F1": cp11["F1"],
                          "type": f"{ta11['correct']}/{ta11['total']}",
                          "type_acc": ta11["acc"]}
        out[tag] = row
        print(f"[{tag}] done", flush=True)
    (B95 / "t95_compare.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    (B95 / "T2_EVAL_DONE").touch()
    print(json.dumps(out, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
