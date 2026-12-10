#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
aggregate_five_way.py — Batch 3 任务 2.3：五档对照统一口径汇总

档位：A（Batch2 NL）、B-v0（Batch2 单轮 Compiled）、B-v1（两阶段零修复）、
      C-L1（+L1 确定性修复）、C-Full（+L2 闭环，k=0..3 曲线）。
统一指标：JSON 有效率、事件数与 7 类分布、实体数、因果数与 5 类分布、
      杜撰槽位、时间词法失败、RDF 三元组、P1-P29 通过页数、41-shape 违规总数、
      VPD（违规/文档）、VPT（100×违规/三元组）、规则触发五谓词。
输出：打印全部表格（内联汇报用）+ outputs/pilot_exp_v1/five_way_summary.json
"""
from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
P2 = ROOT / "outputs" / "pilot_exp"           # Batch 2
P3 = ROOT / "outputs" / "pilot_exp_v1"        # Batch 3
EVENT_CLASSES = ["OrbitManeuverEvent", "FragmentationEvent", "DetectionEvent",
                 "TrackingEvent", "ApproachEvent", "CollisionRiskEvent", "DebrisRiskEvent"]
CAUSAL_CLASSES = ["DirectCausalAssertion", "IndirectCausalAssertion",
                  "PromotingCausalAssertion", "InhibitingCausalAssertion", "MultiCauseAssertion"]
PREDS = ["precedesEvent", "followsEvent", "causesEvent", "leadsToState", "indicatesThreat"]


def counts_from_extraction(ex: dict) -> dict:
    ev = ex.get("events", []) or []
    ca = ex.get("causal_assertions", []) or ex.get("causals", []) or []
    return {
        "n_events": len(ev),
        "event_dist": dict(Counter(e.get("class", "?") for e in ev)),
        "n_entities": len(ex.get("entities", []) or []),
        "n_causals": len(ca),
        "causal_dist": dict(Counter(c.get("class", "?") for c in ca)),
    }


def fabricated_and_coercion(map_stats: dict) -> tuple[int, int]:
    fab = sum(v for k, v in map_stats.items() if k.startswith("unknown_slot:"))
    coer = sum(v for k, v in map_stats.items() if k.startswith("coercion_failure:"))
    return fab, coer


def agg_batch2(group: str) -> dict:
    """A / B-v0：从 Batch 2 抽取 JSON + per_text 验证结果重建统一口径。"""
    summary = json.load(open(P2 / "pilot_ab_summary.json"))
    per_text = {r["text_id"]: r for r in summary["per_text"] if r["group"] == group}
    out = {"json_valid": 0, "n_texts": 0, "n_events": 0, "event_dist": Counter(),
           "n_entities": 0, "n_causals": 0, "causal_dist": Counter(),
           "fabricated": 0, "coercion": 0, "triples": 0, "formal_pass": 0,
           "violations": 0, "rule_tracked": Counter(), "per_text": {}}
    for f in sorted((P2 / "extractions" / group).glob("*.json")):
        d = json.load(open(f))
        tid = d["text_id"]
        out["n_texts"] += 1
        out["json_valid"] += bool(d["meta"]["json_valid"])
        c = counts_from_extraction(d.get("extraction") or {})
        out["n_events"] += c["n_events"]
        out["event_dist"].update(c["event_dist"])
        out["n_entities"] += c["n_entities"]
        out["n_causals"] += c["n_causals"]
        out["causal_dist"].update(c["causal_dist"])
        pt = per_text.get(tid, {})
        fab, coer = fabricated_and_coercion(pt.get("map_stats", {}))
        out["fabricated"] += fab
        out["coercion"] += coer
        out["triples"] += pt.get("triples", 0)
        out["formal_pass"] += bool(pt.get("formal_ran"))
        out["violations"] += pt.get("n_validation_results", 0)
        out["rule_tracked"].update(pt.get("rule_tracked", {}))
        out["per_text"][tid] = {"violations": pt.get("n_validation_results", 0),
                                "triples": pt.get("triples", 0)}
    return out


def agg_v1(repair_results: list[dict], extractions_dir: Path) -> dict:
    """B-v1 / C-L1 / C-Full 三档。"""
    stages = {k: {"n_texts": 0, "json_valid": 0, "n_events": 0, "event_dist": Counter(),
                  "n_entities": 0, "n_causals": 0, "causal_dist": Counter(),
                  "fabricated": 0, "coercion": 0, "triples": 0, "formal_pass": 0,
                  "violations": 0, "rule_tracked": Counter(), "per_text": {}}
              for k in ("B-v1", "C-L1", "C-Full")}
    curve_rows = Counter()   # k -> total violations
    curve_pages = Counter()
    for r in repair_results:
        tid = r["text_id"]
        ex_file = json.load(open(extractions_dir / f"{tid}.json"))
        s1_ok = all(s.get("json_valid") for s in ex_file["meta"]["stage1"])
        base_counts = counts_from_extraction(ex_file["extraction"])
        final_counts = counts_from_extraction(r["final_extraction"])
        for stage, vres, counts, jok in (
                ("B-v1", r["b_v1"], base_counts, s1_ok),
                ("C-L1", r["c_l1"], base_counts, s1_ok),   # L1 不改事件/因果数量（除自环删除）
                ("C-Full", r["c_full"], final_counts, s1_ok)):
            s = stages[stage]
            s["n_texts"] += 1
            s["json_valid"] += bool(jok)
            s["n_events"] += counts["n_events"]
            s["event_dist"].update(counts["event_dist"])
            s["n_entities"] += counts["n_entities"]
            s["n_causals"] += counts["n_causals"]
            s["causal_dist"].update(counts["causal_dist"])
            fab, coer = fabricated_and_coercion(vres.get("map_stats", {}))
            s["fabricated"] += fab
            s["coercion"] += coer
            s["triples"] += vres.get("triples", 0)
            s["formal_pass"] += bool(vres.get("formal_ran"))
            s["violations"] += vres.get("n_violations", 0)
            s["rule_tracked"].update(vres.get("rule_tracked", {}))
            s["per_text"][tid] = {"violations": vres.get("n_violations", 0),
                                  "triples": vres.get("triples", 0)}
        for row in r["l2_curve"]:
            if isinstance(row["k"], int):
                curve_rows[row["k"]] += row["n_violations"]
                curve_pages[row["k"]] += 1
    return stages, curve_rows, curve_pages


def fmt_row(name, s):
    vpt = 100.0 * s["violations"] / s["triples"] if s["triples"] else 0
    vpd = s["violations"] / s["n_texts"] if s["n_texts"] else 0
    return (f"| {name} | {s['json_valid']}/{s['n_texts']} | {s['n_events']} | {s['n_entities']} "
            f"| {s['n_causals']} | {s['fabricated']} | {s['coercion']} | {s['triples']} "
            f"| {s['formal_pass']}/{s['n_texts']} | {s['violations']} | {vpd:.2f} | {vpt:.2f} |")


def main() -> int:
    a = agg_batch2("A")
    bv0 = agg_batch2("B")
    repair_results = json.load(open(P3 / "repair" / "_all_results.json"))
    (stages, curve_rows, curve_pages) = agg_v1(repair_results, P3 / "extractions")

    print("## 五档对照总表")
    print("| 档位 | JSON 有效 | 事件 | 实体 | 因果 | 杜撰槽位 | 时间词法失败 | 三元组 | preflight 通过 | 违规总数 | VPD | VPT |")
    print("|---|---|---|---|---|---|---|---|---|---|---|---|")
    print(fmt_row("A（NL-Schema）", a))
    print(fmt_row("B-v0（单轮 Compiled）", bv0))
    print(fmt_row("B-v1（两阶段零修复）", stages["B-v1"]))
    print(fmt_row("C-L1（+确定性修复）", stages["C-L1"]))
    print(fmt_row("C-Full（+L2 闭环）", stages["C-Full"]))

    print("\n## L2 逐轮收敛（总违规数 / 参与页数）")
    for k in sorted(curve_rows):
        print(f"k={k}: {curve_rows[k]} 违规 / {curve_pages[k]} 页")

    print("\n## 7 类事件分布")
    print("| 事件类 | A | B-v0 | B-v1 | C-Full |")
    print("|---|---|---|---|---|")
    for cls in EVENT_CLASSES:
        print(f"| {cls} | {a['event_dist'].get(cls,0)} | {bv0['event_dist'].get(cls,0)} "
              f"| {stages['B-v1']['event_dist'].get(cls,0)} | {stages['C-Full']['event_dist'].get(cls,0)} |")

    print("\n## 5 类因果分布")
    print("| 因果类 | A | B-v0 | B-v1 | C-Full |")
    print("|---|---|---|---|---|")
    for cls in CAUSAL_CLASSES:
        print(f"| {cls} | {a['causal_dist'].get(cls,0)} | {bv0['causal_dist'].get(cls,0)} "
              f"| {stages['B-v1']['causal_dist'].get(cls,0)} | {stages['C-Full']['causal_dist'].get(cls,0)} |")

    print("\n## 规则触发五谓词")
    print("| 谓词 | A | B-v0 | B-v1 | C-L1 | C-Full |")
    print("|---|---|---|---|---|---|")
    for p in PREDS:
        print(f"| {p} | {a['rule_tracked'].get(p,0)} | {bv0['rule_tracked'].get(p,0)} "
              f"| {stages['B-v1']['rule_tracked'].get(p,0)} | {stages['C-L1']['rule_tracked'].get(p,0)} "
              f"| {stages['C-Full']['rule_tracked'].get(p,0)} |")

    out = {
        "A": {k: (dict(v) if isinstance(v, Counter) else v) for k, v in a.items()},
        "B-v0": {k: (dict(v) if isinstance(v, Counter) else v) for k, v in bv0.items()},
        **{name: {k: (dict(v) if isinstance(v, Counter) else v) for k, v in s.items()}
           for name, s in stages.items()},
        "l2_curve": {str(k): {"violations": curve_rows[k], "pages": curve_pages[k]}
                     for k in sorted(curve_rows)},
    }
    (P3 / "five_way_summary.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=2, default=dict), encoding="utf-8")
    print(f"\n-> {P3}/five_way_summary.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
