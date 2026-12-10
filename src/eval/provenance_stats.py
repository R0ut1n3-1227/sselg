#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""provenance_stats.py — Batch 8 任务 6.1：双层溯源分离统计与标记导出。

text_extracted = 原文抽取层（事件证据句可在段落原文中定位）
rule_completed = 规则/编目补全层（SATCAT 链接实体、L1 造占位轨道、TLE/场景补全事件）
Batch 8.5 修正：
  * 分母改为 冻结 Gold Test-233 非空未删除段（旧版混入 dev，与 test-only loop 输出口径不一致）
  * 「文本支持率」更名「引文可定位率 Quote Grounding Rate」——仅判定 evidence_quote 是否能在
    段落原文中逐字定位，不含语义蕴含判断；honest 口径，勿过度解读。
输出：
  1) outputs/b8_5/provenance_stats.json —— Gold 非空段 × 5 种子 loop 输出逐事件分层统计
     （引文可定位率 / 形式合规率，按层分列；附精确分母）
  2) outputs/elg/ss_elg_v1_provenance.graphml —— schema 节点带 source_layer 属性
     （Batch 8.5 起边级精确溯源见 src/elg/elg_edge_provenance.py，本文件不再重写 graphml）
"""
from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

import networkx as nx

ROOT = Path(__file__).resolve().parents[2]
CORPUS = ROOT / "data" / "processed" / "ssee_v1_0_corpus.jsonl"


def gold_nonempty_ids():
    """Batch 8.5 修正：分母 = 冻结 Gold Test-233 中非空且未删除的段落。
    （旧版混入 dev，但 loop 输出只有 test，分母口径不一致。）"""
    ids = set()
    n_total = 0
    for l in open(ROOT / "outputs/frozen_v1/gold_test.jsonl", encoding="utf-8"):
        g = json.loads(l)
        n_total += 1
        if g.get("events") and not g.get("deleted"):
            ids.add(g["ssee_id"])
    print(f"[分母] frozen gold_test 共 {n_total} 段，非空未删除 {len(ids)} 段")
    return ids


def seed_loop_layer_stats(seed: int, corpus: dict, ids: set):
    d = ROOT / f"outputs/eval_b7/b7_s{seed}_loop"
    ev_total = ev_text = 0
    para_stats = []  # (sid, n_ev, n_text, zero_viol)
    for p in sorted(d.glob("ssee_*.json")):
        r = json.loads(p.read_text(encoding="utf-8"))
        sid = r.get("text_id", p.stem)
        if sid not in ids:
            continue
        text = (corpus.get(sid) or {}).get("text", "")
        rep = r.get("repair") or {}
        ex = rep.get("final_extraction") or {}
        n_ev = n_text = 0
        for e in ex.get("events", []):
            n_ev += 1
            q = (e.get("evidence_quote") or "").strip()
            if q and q in text:
                n_text += 1
        zero_viol = (rep.get("c_full") or {}).get("n_violations", -1) == 0
        ev_total += n_ev; ev_text += n_text
        para_stats.append((sid, n_ev, n_text, zero_viol))
    # 段落级：全文本支持段 vs 含规则补全段的合规率
    full_text = [p for p in para_stats if p[1] > 0 and p[2] == p[1]]
    has_rule = [p for p in para_stats if p[1] > 0 and p[2] < p[1]]
    def rate(rows):
        return round(sum(1 for r in rows if r[3]) / len(rows), 4) if rows else None
    return {
        "n_events": ev_total,
        "quote_grounded": ev_text,
        "quote_grounding_rate": round(ev_text / ev_total, 4) if ev_total else None,
        "para_all_text": len(full_text),
        "para_with_rule": len(has_rule),
        "formal_pass_rate_all_text_para": rate(full_text),
        "formal_pass_rate_rule_para": rate(has_rule),
    }


def mark_elg():
    ms_dir = ROOT / "outputs/multisource"
    rule_classes = Counter()
    n_rule_events = 0
    for f in sorted(ms_dir.glob("ms_*.json")):
        r = json.loads(f.read_text(encoding="utf-8"))
        for ev in r.get("events", []):
            n_rule_events += 1
            rule_classes[ev.get("class", "?")] += 1
    g = nx.read_graphml(ROOT / "outputs/elg/ss_elg_v1.graphml")
    n_marked = Counter()
    for n, d in g.nodes(data=True):
        leaf = d.get("leaf_class", "")
        layer = "rule_completed" if leaf in rule_classes else "text_extracted"
        d["source_layer"] = layer
        n_marked[layer] += 1
    out = ROOT / "outputs/elg/ss_elg_v1_provenance.graphml"
    nx.write_graphml(g, out)
    return {
        "graphml": str(out),
        "nodes_by_layer": dict(n_marked),
        "rule_completed_event_classes_from_scenarios": dict(rule_classes),
        "n_scenario_events": n_rule_events,
        "scenario_events_zero_violation": "195/195（Batch 6.8 逐事件 SHACL 验证）",
    }


def main():
    corpus = {json.loads(l)["ssee_id"]: json.loads(l)
              for l in open(CORPUS, encoding="utf-8")}
    ids = gold_nonempty_ids()
    print(f"Gold 非空段（test+dev）: {len(ids)}")
    out = {"denominator_frozen_gold_test_nonempty": len(ids),
           "rate_definition": "引文可定位率 = evidence_quote 在段落原文逐字命中的事件比例"
                              "（Quote Grounding Rate；仅字面定位，非语义蕴含）",
           "seeds": {}}
    for s in (42, 43, 44, 45, 46):
        out["seeds"][s] = seed_loop_layer_stats(s, corpus, ids)
        v = out["seeds"][s]
        print(f"seed{s}: 引文可定位 {v['quote_grounded']}/{v['n_events']} "
              f"({v['quote_grounding_rate']})  全文本段合规 {v['formal_pass_rate_all_text_para']} "
              f"含规则段合规 {v['formal_pass_rate_rule_para']}")
    out["elg_nodes_by_layer_only"] = (
        "边级精确溯源已由 src/elg/elg_edge_provenance.py 单独产出"
        "（ss_elg_v1_provenance.graphml / ss_elg_v1_edge_provenance.json），"
        "本脚本不再重写 graphml，避免覆盖边级属性")
    p = ROOT / "outputs/b8_5/provenance_stats.json"
    p.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"-> {p}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
