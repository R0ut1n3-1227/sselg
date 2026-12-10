#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
aggregate_pilot_ab.py — Batch 2 任务 4 汇总：JSON→RDF→验证→A/B 对比报告

读取 outputs/pilot_exp/extractions/{A,B}/*.json：
  1. json_to_rdf_v0 映射为 Turtle（outputs/pilot_exp/rdf/{A,B}/）；
  2. validate_one 双入口验证（LLM 数据可能被 preflight 拒绝——拒绝本身计入指标）；
  3. 汇总：JSON 有效率、事件/因果数量、映射统计、VPT、Top-10 违规 shape、
     规则触发量、P 码分布；挑选 10 个典型案例。
输出：outputs/pilot_exp/pilot_ab_summary.json + pilot_ab_report.md
"""
from __future__ import annotations

import json
import sys
from collections import Counter
from multiprocessing import Pool
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src" / "mapping"))
sys.path.insert(0, str(ROOT / "src" / "shacl_loop"))

from json_to_rdf_v0 import Mapper  # noqa: E402
from validate_instances import validate_one  # noqa: E402
from rdflib import Graph  # noqa: E402

PILOT = ROOT / "outputs" / "pilot_exp"
SUMMARY = json.load(open(ROOT / "outputs" / "compiler" / "schema_summary.json"))


def process_one(job: dict) -> dict:
    """映射 + 验证单条抽取结果。"""
    mapper = Mapper(SUMMARY)
    extraction = job["extraction"] or {}
    g = mapper.map(extraction, job["text_id"])
    ttl_path = Path(job["ttl_path"])
    ttl_path.parent.mkdir(parents=True, exist_ok=True)
    g.serialize(ttl_path.as_posix(), format="turtle")
    res = validate_one(g, max_iter=6, prefer_formal_only=False)
    tracked = res.get("rule_tracked_predicates_final", {})
    return {
        "text_id": job["text_id"], "group": job["group"],
        "json_valid": job["json_valid"],
        "n_events": len(extraction.get("events", []) or []),
        "n_entities": len(extraction.get("entities", []) or []),
        "n_causals": len(extraction.get("causal_assertions", []) or []),
        "event_classes": sorted({(e.get("class") or "?") for e in (extraction.get("events") or [])}),
        "map_stats": dict(mapper.stats),
        "triples": res["triples_in"],
        "formal_ran": res["formal"].get("ran", False),
        "formal_p_codes": res["formal"].get("p_codes", []),
        "n_validation_results": res["n_validation_results"],
        "violations_by_shape": res["violations_by_shape"],
        "conforms": res["diagnostic"]["conforms"],
        "iterations": res["diagnostic"]["iterations"],
        "rule_tracked": {k: v for k, v in tracked.items() if v},
        "derived_states": res.get("derived_state_instances", {}),
        "latency_s": job.get("latency_s"),
        "completion_tokens": job.get("completion_tokens"),
    }


def main() -> int:
    jobs = []
    for group in ("A", "B"):
        for f in sorted((PILOT / "extractions" / group).glob("*.json")):
            d = json.load(open(f))
            jobs.append({
                "text_id": d["text_id"], "group": group,
                "extraction": d.get("extraction"),
                "json_valid": d["meta"]["json_valid"],
                "latency_s": d["meta"].get("latency_s"),
                "completion_tokens": d["meta"].get("completion_tokens"),
                "ttl_path": str(PILOT / "rdf" / group / f"{d['text_id']}.ttl"),
            })
    print(f"[agg] {len(jobs)} 条抽取结果待映射+验证")
    results = []
    with Pool(10) as pool:
        for k, r in enumerate(pool.imap_unordered(process_one, jobs)):
            results.append(r)
            if (k + 1) % 10 == 0 or k + 1 == len(jobs):
                print(f"[agg] {k+1}/{len(jobs)}", flush=True)

    # ---------- 分组汇总 ----------
    summary = {"groups": {}}
    for group in ("A", "B"):
        rs = [r for r in results if r["group"] == group]
        if not rs:
            continue
        viol_shapes = Counter()
        p_codes = Counter()
        map_stats = Counter()
        tracked = Counter()
        derived = Counter()
        for r in rs:
            viol_shapes.update(r["violations_by_shape"])
            p_codes.update(r["formal_p_codes"])
            map_stats.update(r["map_stats"])
            tracked.update(r["rule_tracked"])
            derived.update(r["derived_states"])
        n = len(rs)
        summary["groups"][group] = {
            "n_texts": n,
            "json_valid": sum(r["json_valid"] for r in rs),
            "json_valid_rate": round(sum(r["json_valid"] for r in rs) / n, 3),
            "total_events": sum(r["n_events"] for r in rs),
            "total_entities": sum(r["n_entities"] for r in rs),
            "total_causals": sum(r["n_causals"] for r in rs),
            "formal_pass": sum(r["formal_ran"] for r in rs),
            "formal_pass_rate": round(sum(r["formal_ran"] for r in rs) / n, 3),
            "p_code_dist": dict(p_codes.most_common()),
            "vpt_mean": round(sum(r["n_validation_results"] for r in rs) / n, 2),
            "vpt_total": sum(r["n_validation_results"] for r in rs),
            "top10_violation_shapes": dict(viol_shapes.most_common(10)),
            "map_stats_top": dict(map_stats.most_common(15)),
            "rule_tracked_totals": dict(tracked.most_common()),
            "derived_state_totals": dict(derived.most_common()),
            "mean_latency_s": round(sum(r["latency_s"] or 0 for r in rs) / n, 2),
            "mean_completion_tokens": round(sum(r["completion_tokens"] or 0 for r in rs) / n, 1),
        }

    # ---------- 典型案例：A/B 差异最大 + 共同困难 + 对照 ----------
    by_text = {}
    for r in results:
        by_text.setdefault(r["text_id"], {})[r["group"]] = r
    diffs = []
    for tid, pair in by_text.items():
        if "A" in pair and "B" in pair:
            a, b = pair["A"], pair["B"]
            diffs.append((abs(a["n_validation_results"] - b["n_validation_results"])
                          + 3 * abs(a["n_events"] - b["n_events"])
                          + 2 * abs(len(a["rule_tracked"]) - len(b["rule_tracked"])), tid))
    diffs.sort(reverse=True)
    case_ids = [t for _, t in diffs[:8]]
    # 补 2 个双组均零违规/零事件的对照
    for tid, pair in by_text.items():
        if len(case_ids) >= 10:
            break
        if tid not in case_ids and all(p["n_validation_results"] == 0 for p in pair.values()):
            case_ids.append(tid)
    cases = []
    for tid in case_ids[:10]:
        pair = by_text[tid]
        case = {"text_id": tid}
        for gname in ("A", "B"):
            if gname in pair:
                r = pair[gname]
                case[gname] = {
                    "events": r["n_events"], "event_classes": r["event_classes"],
                    "causals": r["n_causals"], "violations": r["n_validation_results"],
                    "top_shapes": dict(Counter(r["violations_by_shape"]).most_common(3)),
                    "formal": "PASS" if r["formal_ran"] else f"REFUSED {r['formal_p_codes']}",
                    "rule_tracked": r["rule_tracked"],
                    "unknown_slots": {k.split(":", 1)[1]: v for k, v in r["map_stats"].items()
                                      if k.startswith("unknown_slot:")},
                }
        cases.append(case)
    summary["typical_cases"] = cases
    summary["per_text"] = sorted(results, key=lambda r: (r["text_id"], r["group"]))

    (PILOT / "pilot_ab_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")

    # ---------- Markdown 报告 ----------
    ga, gb = summary["groups"].get("A", {}), summary["groups"].get("B", {})
    lines = ["# Batch 2 任务 4：A/B 对照抽取试点报告", "",
             f"文本数：{ga.get('n_texts')}（pilot ODQN，7 正例页 + 21 负例对照页）；模型 qwen14b（vLLM AWQ），temperature=0，seed=42", "",
             "## 总体对比", "",
             "| 指标 | A（NL-Schema） | B（Compiled-Schema） |", "|---|---|---|"]
    rows = [
        ("JSON 有效率", f"{ga.get('json_valid')}/{ga.get('n_texts')} ({ga.get('json_valid_rate')})", f"{gb.get('json_valid')}/{gb.get('n_texts')} ({gb.get('json_valid_rate')})"),
        ("事件总数", ga.get("total_events"), gb.get("total_events")),
        ("实体总数", ga.get("total_entities"), gb.get("total_entities")),
        ("因果断言总数", ga.get("total_causals"), gb.get("total_causals")),
        ("preflight 通过（正式入口）", f"{ga.get('formal_pass')}/{ga.get('n_texts')} ({ga.get('formal_pass_rate')})", f"{gb.get('formal_pass')}/{gb.get('n_texts')} ({gb.get('formal_pass_rate')})"),
        ("VPT（平均违规/文本）", ga.get("vpt_mean"), gb.get("vpt_mean")),
        ("违规总数", ga.get("vpt_total"), gb.get("vpt_total")),
        ("平均时延 s", ga.get("mean_latency_s"), gb.get("mean_latency_s")),
        ("平均输出 tokens", ga.get("mean_completion_tokens"), gb.get("mean_completion_tokens")),
    ]
    for name, a, b in rows:
        lines.append(f"| {name} | {a} | {b} |")
    lines += ["", "## Top-10 违规 Shape", "",
              "| Shape | A 组 | B 组 |", "|---|---|---|"]
    all_shapes = list(dict.fromkeys(list(ga.get("top10_violation_shapes", {}).keys())
                                    + list(gb.get("top10_violation_shapes", {}).keys())))[:10]
    for s in all_shapes:
        lines.append(f"| {s} | {ga.get('top10_violation_shapes', {}).get(s, 0)} | {gb.get('top10_violation_shapes', {}).get(s, 0)} |")
    lines += ["", "## 规则触发总量（派生谓词计数）", "",
              "| 谓词 | A 组 | B 组 |", "|---|---|---|"]
    all_preds = list(dict.fromkeys(list(ga.get("rule_tracked_totals", {}).keys())
                                   + list(gb.get("rule_tracked_totals", {}).keys())))
    for p in all_preds:
        lines.append(f"| {p} | {ga.get('rule_tracked_totals', {}).get(p, 0)} | {gb.get('rule_tracked_totals', {}).get(p, 0)} |")
    lines += ["", "## P 码分布（preflight 拒绝原因）", "",
              "| P 码 | A 组 | B 组 |", "|---|---|---|"]
    all_p = list(dict.fromkeys(list(ga.get("p_code_dist", {}).keys()) + list(gb.get("p_code_dist", {}).keys())))
    for p in all_p:
        lines.append(f"| {p} | {ga.get('p_code_dist', {}).get(p, 0)} | {gb.get('p_code_dist', {}).get(p, 0)} |")
    lines += ["", "## 映射层统计（unknown_slot / 未知类 / 类型转换失败）", ""]
    for gname, gdata in (("A", ga), ("B", gb)):
        lines.append(f"- **{gname} 组**：{json.dumps(gdata.get('map_stats_top', {}), ensure_ascii=False)}")
    lines += ["", "## 10 个典型案例", ""]
    for i, case in enumerate(cases, 1):
        lines.append(f"### 案例 {i}：{case['text_id']}")
        for gname in ("A", "B"):
            if gname in case:
                c = case[gname]
                lines.append(f"- **{gname}**：事件 {c['events']}（{', '.join(c['event_classes']) or '无'}），因果 {c['causals']}，"
                             f"违规 {c['violations']}，preflight {c['formal']}，"
                             f"Top shapes {json.dumps(c['top_shapes'], ensure_ascii=False)}，"
                             f"规则触发 {json.dumps(c['rule_tracked'], ensure_ascii=False)}"
                             + (f"，杜撰槽位 {json.dumps(c['unknown_slots'], ensure_ascii=False)}" if c["unknown_slots"] else ""))
        lines.append("")
    (PILOT / "pilot_ab_report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"[agg] 输出 -> {PILOT}/pilot_ab_summary.json, pilot_ab_report.md")
    return 0


if __name__ == "__main__":
    sys.exit(main())
