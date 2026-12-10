#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""t95_temporal_quality.py — Batch 9.5 任务 2 新增：时间抽取质量核查。

对象：v2(3ep)=b7_s42_raw、v3(1ep)=b9_s42_raw、v3(3ep)=b95_s42_raw。
口径：冻结 gold_test 中经 match_events 匹配、且参考事件带发生时间的事件对——
  参考时间覆盖/召回率 = 模型同事件也给出时间的比例；
  粒度一致率 = 参考与预测时间精度等级（day/month/year）一致的比例；
  占位圆日期占比、总输出时间数（全预测，非仅匹配事件）。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src" / "eval"))
from evaluate_ie import match_events, event_time  # noqa: E402
from evaluate_ie_v2 import load_gold  # noqa: E402
from temporal_audit import ROUND_DATE, degrade  # noqa: E402

MODELS = {"v2_3ep": "outputs/eval_b7/b7_s42_raw",
          "v3_1ep": "outputs/b9/eval/b9_s42_raw",
          "v3_3ep": "outputs/b9_5/eval/b95_s42_raw"}


def precision(t: str):
    t = str(t)
    if len(t) >= 10 and t[4] == "-" and t[7] == "-":
        return "day"
    if len(t) >= 7 and t[4] == "-":
        return "month"
    if t[:4].isdigit():
        return "year"
    return None


def load_pred_dir(d: Path):
    out = {}
    for p in sorted(d.glob("ssee_*.json")):
        r = json.loads(p.read_text(encoding="utf-8"))
        out[r.get("text_id", p.stem)] = r.get("extraction") or {}
    return out


def main():
    golds = load_gold(ROOT / "outputs/frozen_v1/gold_test.jsonl")
    texts = {json.loads(l)["ssee_id"]: json.loads(l).get("text", "")
             for l in open(ROOT / "data/processed/ssee_v1_0_corpus.jsonl",
                           encoding="utf-8")}
    report = {}
    for tag, rel in MODELS.items():
        d = ROOT / rel
        if not d.exists():
            print(f"[skip] {tag} 未推理 {rel}")
            continue
        preds = load_pred_dir(d)
        n_matched_with_gold_time = n_covered = 0
        gran = {"same": 0, "diff": 0}
        n_time_all = n_ph = 0
        lv = {"day": 0, "month": 0, "year": 0, "unsupported": 0}
        for sid, pred in preds.items():
            text = texts.get(sid, "")
            gold = golds.get(sid) or {"events": [], "entities": []}
            p_ents = {str(e.get("local_id")): e for e in pred.get("entities", [])}
            g_ents = {str(e.get("local_id")): e for e in gold.get("entities", [])}
            p_evs, g_evs = pred.get("events", []), gold.get("events", [])
            pairs = match_events(p_evs, g_evs, p_ents, g_ents)
            for i, j in pairs:
                gt = event_time(g_evs[j])
                if not gt:
                    continue
                n_matched_with_gold_time += 1
                pt = event_time(p_evs[i])
                if pt:
                    n_covered += 1
                    if precision(pt) == precision(gt):
                        gran["same"] += 1
                    else:
                        gran["diff"] += 1
            for e in p_evs:
                v = (e.get("slots") or {}).get("hasOccurrenceTime")
                if not v:
                    continue
                n_time_all += 1
                _iv, dl = degrade(str(v), text)
                lv[dl if dl in lv else "unsupported"] += 1
                if ROUND_DATE.match(str(v).strip()):
                    n_ph += 1
        report[tag] = {
            "matched_with_ref_time": n_matched_with_gold_time,
            "covered": n_covered,
            "coverage": round(n_covered / max(n_matched_with_gold_time, 1), 4),
            "granularity_same": gran["same"], "granularity_diff": gran["diff"],
            "granularity_agree": round(gran["same"] / max(n_covered, 1), 4)
            if n_covered else None,
            "n_output_times": n_time_all,
            "placeholder_round": n_ph,
            "placeholder_ratio": round(n_ph / max(n_time_all, 1), 4),
            "output_levels": lv}
        print(f"[{tag}] {report[tag]}", flush=True)
    (ROOT / "outputs/b9_5/t95_temporal_quality.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
