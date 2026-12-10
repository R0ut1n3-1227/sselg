#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""elg_edge_provenance.py — Batch 8.5 任务 4：SS-ELG v1 边级精确溯源。

对 175 条事理边逐条给出：
  source_doc_ids   支撑该 schema 边的全部实例级来源文档（text_id 集合）
  source_channel   ∈ {ODQN_text, TLE_maneuver, SGP4_approach, Kelvins_CDM}
  derived_by_rule  ∈ {R1/R2, R3, R4, B3, direct_extraction}
                   （R5–R8 / B1–B2 / B4–B5 在 v1 未触发，不出现即诚实空缺）

实现：直接 import build_sselg 的构建函数重放同一管线（load_global → load_multisource
→ coref_merge@0.80 → phi/elg_id 投影 → 四类边生成），不重写逻辑，保证逐行可复现；
拓扑与 outputs/elg/ss_elg_v1.graphml 逐边比对后挂属性，写
  outputs/elg/ss_elg_v1_provenance.graphml（覆盖 Batch 8 仅分层版本；frozen_v1 不动）
  outputs/elg/ss_elg_v1_edge_provenance.json（逐边全量）
"""
from __future__ import annotations

import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

import networkx as nx

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src" / "elg"))
sys.path.insert(0, str(ROOT / "src" / "eval"))
from build_sselg import (  # noqa: E402
    load_global, load_multisource, coref_merge, phi, elg_id, KELVINS,
)
from build_sselg import ARG_SLOTS  # noqa: E402

OUT_DIR = ROOT / "outputs" / "elg"
CHANNELS = ("ODQN_text", "TLE_maneuver", "SGP4_approach", "Kelvins_CDM")


def channels_of(ev: dict) -> set:
    """实例事件 → 来源通道集合（兼容 raw 事件与 coref 合并后事件）。"""
    tid = str(ev.get("text_id", ""))
    graw = str(ev.get("gid_raw", ""))
    cls = str(ev.get("class", ""))
    if tid.startswith("tle_"):
        return {"TLE_maneuver"}
    if tid.startswith("ms_"):
        if graw.endswith(":e_mnv") or (not graw and cls == "OrbitManeuverEvent"):
            return {"TLE_maneuver"}
        if graw.endswith(":e_app") or (not graw and cls == "ApproachEvent"):
            return {"SGP4_approach"}
        if graw.endswith(":e_risk") or (not graw and cls == "CollisionRiskEvent"):
            return {"ODQN_text"}
    if "members" in ev:  # coref 合并事件：按成员文档+类别判定（ms_ 文档每类至多 1 事件）
        chs = set()
        for (mtid, _iss, _sp) in ev["members"]:
            if str(mtid).startswith("tle_"):
                chs.add("TLE_maneuver")
            elif str(mtid).startswith("ms_"):
                chs.add({"OrbitManeuverEvent": "TLE_maneuver",
                         "ApproachEvent": "SGP4_approach",
                         "CollisionRiskEvent": "ODQN_text"}.get(cls, "ODQN_text"))
            else:
                chs.add("ODQN_text")
        return chs
    return {"ODQN_text"}


def rule_of_causal(c: dict) -> str:
    q = str(c.get("quote", ""))
    if q.startswith("R3 materialized"):
        return "R3"
    if q.startswith("R4 materialized"):
        return "R4"
    return "direct_extraction"


def main() -> int:
    print("[1/5] 重放实例层加载...", flush=True)
    objects, events, causals, measures = load_global()
    xo, xe, xc = load_multisource()
    for k, rec in xo.items():
        if k in objects:
            objects[k]["names"] |= rec["names"]
        else:
            objects[k] = rec
    events += xe
    causals += xc
    print(f"    事件 {len(events)} | 因果 {len(causals)} | 措施 {len(measures)}", flush=True)

    print("[2/5] 共指消解（bge-m3 CPU，同阈值 0.80）...", flush=True)
    merged, raw2gid, multi, _sims = coref_merge(events, threshold=0.80)
    print(f"    合并后事件 {len(merged)}（多源组 {len(multi)}）", flush=True)

    gid2ev = {g["gid"]: g for g in merged}

    # ---- 逐 schema 边聚合溯源 ----
    prov = defaultdict(lambda: {"docs": set(), "channels": set(), "rules": set(),
                                "weight": 0})

    def add(u, v, etype, doc, channel, rule, w=1):
        k = (u, v, etype)
        p = prov[k]
        p["docs"].add(doc)
        p["channels"].add(channel)
        p["rules"].add(rule)
        p["weight"] += w

    print("[3/5] 因果投影边（E_pos/E_inh）溯源...", flush=True)
    n_drop = 0
    for c in causals:
        gc, ge = raw2gid.get(c["cause_raw"]), raw2gid.get(c["effect_raw"])
        if not gc or not ge:
            n_drop += 1
            continue
        eu, ev_ = gid2ev[gc], gid2ev[ge]
        u = elg_id(phi(eu, objects))
        v = elg_id(phi(ev_, objects))
        if u == v:
            continue
        etype = "E_inh" if c["class"] == "InhibitingCausalAssertion" else "E_pos"
        rule = rule_of_causal(c)
        ch = "|".join(sorted(channels_of(eu) | channels_of(ev_)))
        add(u, v, etype, c["text_id"], ch, rule)

    print("[4/5] 措施响应边 + E_seq 顺承边溯源...", flush=True)
    for m in measures:
        mu = elg_id((m["class"], ("ResponseMeasure",), None))
        for resp in m.get("responds", []):
            ge = raw2gid.get(f"{m['text_id']}:{resp}")
            if ge:
                v = elg_id(phi(gid2ev[ge], objects))
                if mu != v:
                    ch = "|".join(sorted(channels_of(m) | channels_of(gid2ev[ge])))
                    add(mu, v, "E_inh", m["text_id"], ch, "direct_extraction")
    by_doc = defaultdict(list)
    for g in merged:
        for (tid, _iss, _sp) in g["members"]:
            by_doc[tid].append(g)
    for tid, evs in by_doc.items():
        timed = sorted((e for e in evs if e["time_min"]), key=lambda e: e["time_min"])
        for a, b in zip(timed, timed[1:]):
            u, v = elg_id(phi(a, objects)), elg_id(phi(b, objects))
            if u == v:
                continue
            ch = "|".join(sorted(channels_of(a) | channels_of(b)))
            add(u, v, "E_seq", tid, ch, "R1/R2")

    print("[5/5] E_state（Kelvins 4x4）溯源 + 挂属性导出...", flush=True)
    kel = json.loads(KELVINS.read_text())["baseline"]
    order = kel["transition_count_matrix"]["states_order"]
    cnt = kel["transition_count_matrix"]["matrix"]
    for i, si in enumerate(order):
        for j, sj in enumerate(order):
            if cnt[i][j] > 0 and i != j:
                add(f"State:{si}", f"State:{sj}", "E_state", "kelvins_full_13154",
                    "Kelvins_CDM", "B3", w=cnt[i][j])

    # ---- 与现网 graphml 逐边比对并挂属性 ----
    G = nx.read_graphml(OUT_DIR / "ss_elg_v1.graphml")
    n_match = n_mismatch = 0
    mismatch = []
    for u, v, k, d in G.edges(keys=True, data=True):
        key = (u, v, k)
        if key not in prov:
            n_mismatch += 1
            mismatch.append({"u": u, "v": v, "type": k})
            continue
        p = prov.pop(key)
        docs = sorted(p["docs"])
        d["n_source_docs"] = len(docs)
        d["source_doc_ids"] = ",".join(docs[:30]) + (f",+{len(docs)-30}" if len(docs) > 30 else "")
        d["source_channel"] = "|".join(sorted(p["channels"]))
        d["derived_by_rule"] = "|".join(sorted(p["rules"]))
        n_match += 1
    nx.write_graphml(G, (OUT_DIR / "ss_elg_v1_provenance.graphml").as_posix())

    n_computed_not_in_graph = len(prov)
    # ---- 逐边 JSON ----
    records = []
    G2 = nx.read_graphml(OUT_DIR / "ss_elg_v1_provenance.graphml")
    for u, v, k, d in G2.edges(keys=True, data=True):
        records.append({"u": u, "v": v, "type": k,
                        "weight": d.get("weight", 1),
                        "n_source_docs": d.get("n_source_docs", 0),
                        "source_doc_ids": d.get("source_doc_ids", ""),
                        "source_channel": d.get("source_channel", ""),
                        "derived_by_rule": d.get("derived_by_rule", "")})
    (OUT_DIR / "ss_elg_v1_edge_provenance.json").write_text(
        json.dumps(records, ensure_ascii=False, indent=1), encoding="utf-8")

    agg = Counter()
    for r in records:
        agg[(r["type"], r["source_channel"], r["derived_by_rule"])] += 1
    out = {
        "graph_edges": G.number_of_edges(),
        "matched_and_tagged": n_match,
        "mismatch": n_mismatch,
        "computed_not_in_graphml": n_computed_not_in_graph,
        "mismatch_detail": mismatch[:10],
        "note": "source_channel/derived_by_rule 为聚合集合（一条 schema 边可由多实例、"
                "多通道、多规则贡献）；R5–R8/B1–B2/B4–B5 在 v1 未触发故不出现。",
        "by_type_channel_rule": {f"{a}|{b}|{c}": n for (a, b, c), n in
                                 sorted(agg.items())},
    }
    (OUT_DIR / "ss_elg_v1_edge_provenance_summary.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(out, ensure_ascii=False, indent=1), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
