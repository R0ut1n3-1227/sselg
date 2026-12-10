#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
build_sselg.py — Batch 6 任务 5：跨文档共指融合 + 双层太空安全事理图谱 SS-ELG v0

流程：
  1. 全量 1,164 段 C-Full 洁净产出 → 全局实例层：SATCAT 确定性 IRI（norad:xxx）
     自动合并跨文档同一目标；事件挂全局 id（text_id:local_id）。
  2. 事件共指消解：同类 ∧ 目标交集非空 ∧ |Δt|≤3d（或同事件簇同日）→ 候选对，
     bge-m3 证据句相似度 ≥0.80 → 并查集合并；保留全部文档来源为证据。
  3. 事理层 φ(e)=⟨LeafClass, RoleClasses, Mod⟩ 抽象节点；聚合四类加权边：
     E_seq（段内时间顺承，等价 R1/R2 的 precedes/overlaps 投影）、
     E_pos（Direct/Indirect/Promoting/MultiCause → causesEvent 投影）、
     E_inh（Inhibiting + ResponseMeasure respondsToEvent）、
     E_state（Batch 3 全量 Kelvins 13,154 交会 4×4 B3 经验转移矩阵）。
  4. 导出 outputs/elg/ss_elg_v0.graphml + ss_elg_v0_stats.json；
     CZ-6A(54236/60397)/Cosmos1408(13552)/ISS(25544) 案例子图回溯打印。
"""
import json
import sys
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

import networkx as nx
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src" / "eval"))
from evaluate_ie import obj_key, event_time, norm_name  # noqa: E402

PRE = ROOT / "outputs" / "ssee_v1_0_preannotated"
CORPUS = ROOT / "data" / "processed" / "ssee_v1_0_corpus.jsonl"
KELVINS = ROOT / "outputs" / "kelvins_full" / "kelvins_full_b3_stats.json"
OUT_DIR = ROOT / "outputs" / "elg"
SIM_THRESHOLD = 0.80
DT_DAYS = 3
POS_CLASSES = {"DirectCausalAssertion", "IndirectCausalAssertion",
               "PromotingCausalAssertion", "MultiCauseAssertion"}
ARG_SLOTS = ["involvesObject", "affectsObject", "hasPrimaryObject", "hasSecondaryObject"]


def load_multisource():
    """Batch 6.8 任务 5：TLE 检出机动 + R3/R4 场景（真实多源）→ 文本层同构记录。

    返回 (objects_extra, events_extra, causals_extra)；causals_extra 只含
    正式入口已物化的 R3/R4 因果（r3r4_scenario_report.json 的 fired 标记）。
    """
    objects_extra, events_extra, causals_extra = {}, [], []
    det = json.loads((ROOT / "outputs" / "tle" / "tle_detected_events.json")
                     .read_text(encoding="utf-8"))["0.25"]
    for norad, key, name in (("25544", "iss", "iss (zarya)"),
                             ("48274", "tiangong", "tiangong")):
        k = f"norad:{norad}"
        objects_extra[k] = {"class": "SpaceObject", "names": {name}, "norad": norad}
        for j, e in enumerate(det[key]):
            events_extra.append({
                "gid_raw": f"tle_{norad}:m{j}", "text_id": f"tle_{norad}",
                "split": "multisource", "issue": "TLE-gp_history", "cluster": None,
                "class": "OrbitManeuverEvent", "time": e["date"],
                "objs": {k},
                "quote": f"TLE semi-major axis jump +{e['delta_a_km']} km on {e['date']}",
                "slots": {"hasManeuverType": "orbit raise (TLE-detected)"}})
    rep_path = ROOT / "outputs" / "multisource" / "r3r4_scenario_report.json"
    if rep_path.exists():
        for row in json.loads(rep_path.read_text(encoding="utf-8")):
            sid, deb = row["scenario"], row["debris"]
            kd = f"norad:{deb}"
            objects_extra.setdefault(kd, {"class": "SpaceObject",
                                          "names": {deb.lower()}, "norad": deb})
            pair = {"norad:25544", kd}
            if row.get("maneuver"):
                events_extra.append({
                    "gid_raw": f"{sid}:e_mnv", "text_id": sid, "split": "multisource",
                    "issue": "TLE-gp_history", "cluster": None,
                    "class": "OrbitManeuverEvent", "time": row["maneuver"][:10],
                    "objs": {"norad:25544"},
                    "quote": f"TLE semi-major axis jump +{row['mnv_delta_a_km']} km "
                             f"on {row['maneuver'][:10]}",
                    "slots": {"hasManeuverType": "orbit raise (TLE-detected)"}})
            events_extra.append({
                "gid_raw": f"{sid}:e_app", "text_id": sid, "split": "multisource",
                "issue": "SGP4-screening", "cluster": None,
                "class": "ApproachEvent", "time": row["tca"][:10], "objs": pair,
                "quote": f"SGP4 real-TLE propagation: ISS vs {deb} min distance "
                         f"{row['min_dist_km']} km at {row['tca']}",
                "slots": {}})
            events_extra.append({
                "gid_raw": f"{sid}:e_risk", "text_id": sid, "split": "multisource",
                "issue": "ODQN-report", "cluster": None,
                "class": "CollisionRiskEvent", "time": row["risk_time"][:10],
                "objs": pair,
                "quote": f"ODQN reported avoidance/risk on {row['risk_time'][:10]}",
                "slots": {}})
            if row.get("r3_fired"):
                causals_extra.append({
                    "text_id": sid, "cause_raw": f"{sid}:e_mnv",
                    "effect_raw": f"{sid}:e_app", "class": "DirectCausalAssertion",
                    "quote": f"R3 materialized (formal fixed-point): maneuver "
                             f"{row['maneuver'][:10]} → approach {row['tca'][:10]}"})
            if row.get("r4_fired"):
                causals_extra.append({
                    "text_id": sid, "cause_raw": f"{sid}:e_app",
                    "effect_raw": f"{sid}:e_risk", "class": "DirectCausalAssertion",
                    "quote": f"R4 materialized (formal fixed-point): approach "
                             f"{row['tca'][:10]} → collision risk {row['risk_time'][:10]}"})
    return objects_extra, events_extra, causals_extra


def parse_day(t):
    if not t:
        return None
    try:
        return date.fromisoformat(t)
    except ValueError:
        return None


# ---------------- 1. 加载全局实例层 ----------------

def load_global():
    corpus = {json.loads(l)["ssee_id"]: json.loads(l) for l in open(CORPUS, encoding="utf-8")}
    objects = {}          # obj_key -> {class, names, norad}
    events = []           # 全局事件记录
    causals = []          # (text_id, cause_gid_raw, effect_gid_raw, class, quote)
    measures = []
    for p in sorted(PRE.glob("ssee_*.json")):
        r = json.loads(p.read_text(encoding="utf-8"))
        sid = r["text_id"]
        fx = r["repair"]["final_extraction"]
        ent_by_id = {str(e.get("local_id")): e for e in fx.get("entities", [])}
        for e in fx.get("entities", []):
            k = obj_key(e)
            slots = e.get("slots") or {}
            rec = objects.setdefault(k, {"class": e.get("class"), "names": set(),
                                         "norad": None})
            nm = norm_name(str(slots.get("hasObjectName") or ""))
            if nm:
                rec["names"].add(nm)
            if k.startswith("norad:"):
                rec["norad"] = k.split(":", 1)[1]
                rec["class"] = e.get("class")  # 链接器修正后的类优先
        for e in fx.get("events", []):
            slots = e.get("slots") or {}
            objs = set()
            for k in ARG_SLOTS:
                v = slots.get(k)
                for x in (v if isinstance(v, list) else [v] if v else []):
                    if str(x) in ent_by_id:
                        objs.add(obj_key(ent_by_id[str(x)]))
            ev = {"gid_raw": f"{sid}:{e.get('local_id')}", "text_id": sid,
                  "split": r["split"], "issue": r["issue"],
                  "cluster": corpus[sid].get("event_cluster"),
                  "class": e.get("class"), "time": event_time(e),
                  "objs": objs, "quote": e.get("evidence_quote") or "",
                  "slots": {k: v for k, v in slots.items()
                            if k not in ARG_SLOTS and v not in (None, "", [])}}
            if "Measure" in str(e.get("class")):
                measures.append({**ev, "responds": [str(x) for x in
                                 (slots.get("respondsToEvent")
                                  if isinstance(slots.get("respondsToEvent"), list)
                                  else [slots.get("respondsToEvent")] if slots.get("respondsToEvent") else [])]})
            else:
                events.append(ev)
        for c in fx.get("causal_assertions", []):
            causals.append({"text_id": sid,
                            "cause_raw": f"{sid}:{c.get('cause')}",
                            "effect_raw": f"{sid}:{c.get('effect')}",
                            "class": c.get("class"),
                            "quote": c.get("evidence_quote") or ""})
    return objects, events, causals, measures


# ---------------- 2. 事件共指消解 ----------------

class UF:
    def __init__(self, n):
        self.p = list(range(n))

    def find(self, x):
        while self.p[x] != x:
            self.p[x] = self.p[self.p[x]]
            x = self.p[x]
        return x

    def union(self, a, b):
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.p[ra] = rb


def coref_merge(events: list, threshold: float = SIM_THRESHOLD) -> tuple[list, list]:
    """返回 (合并后事件列表, 合并组样例)。"""
    n = len(events)
    uf = UF(n)
    by_class = defaultdict(list)
    for i, e in enumerate(events):
        by_class[e["class"]].append(i)
    cand_pairs = []
    for cls, idxs in by_class.items():
        for a_pos in range(len(idxs)):
            for b_pos in range(a_pos + 1, len(idxs)):
                i, j = idxs[a_pos], idxs[b_pos]
                ei, ej = events[i], events[j]
                if ei["text_id"] == ej["text_id"]:
                    continue  # 段内事件不共指（同段同类多事件是不同事件）
                shared = ei["objs"] & ej["objs"]
                di, dj = parse_day(ei["time"]), parse_day(ej["time"])
                dt_ok = di and dj and abs((di - dj).days) <= DT_DAYS
                cluster_ok = (ei["cluster"] and ei["cluster"] == ej["cluster"]
                              and di and dj and di == dj)
                if shared and dt_ok or cluster_ok:
                    cand_pairs.append((i, j))
    # bge-m3 证据句相似度
    sims = {}
    if cand_pairs:
        from sentence_transformers import SentenceTransformer
        model = SentenceTransformer(str(ROOT / "models" / "bge-m3"), device="cpu")
        need = sorted({i for pr in cand_pairs for i in pr})
        emb = model.encode([events[i]["quote"][:512] or events[i]["class"] for i in need],
                           normalize_embeddings=True, batch_size=16)
        pos = {ev_i: k for k, ev_i in enumerate(need)}
        for i, j in cand_pairs:
            s = float(emb[pos[i]] @ emb[pos[j]])
            sims[(i, j)] = s
            if s >= threshold:
                uf.union(i, j)
    groups = defaultdict(list)
    for i in range(n):
        groups[uf.find(i)].append(i)
    # raw gid -> merged gid + 合并事件记录
    merged = []
    raw2gid = {}
    for root, members in groups.items():
        ms = [events[i] for i in members]
        gid = f"ev_{len(merged):05d}"
        for i in members:
            raw2gid[events[i]["gid_raw"]] = gid
        objs = set().union(*(m["objs"] for m in ms))
        times = [m["time"] for m in ms if m["time"]]
        merged.append({
            "gid": gid, "class": ms[0]["class"], "objs": objs,
            "time_min": min(times) if times else None,
            "time_max": max(times) if times else None,
            "n_sources": len({m["text_id"] for m in ms}),
            "members": [(m["text_id"], m["issue"], m["split"]) for m in ms],
            "quotes": [q for q in (m["quote"] for m in ms) if q][:3],
            "slots": ms[0]["slots"],
        })
    multi = [g for g in merged if len(g["members"]) > 1]
    return merged, raw2gid, multi, sims


# ---------------- 3. 事理层抽象 ----------------

def role_classes(ev: dict, objects: dict) -> tuple:
    cls = []
    for k in ev["objs"]:
        c = (objects.get(k) or {}).get("class") or "SpaceObject"
        cls.append(c)
    return tuple(sorted(set(cls))) or ("SpaceObject",)


def mod_of(ev: dict) -> str | None:
    slots = ev.get("slots") or {}
    mt = str(slots.get("hasManeuverType") or "").lower()
    if ev["class"] == "OrbitManeuverEvent":
        if any(w in mt for w in ("avoid", "规避", "collision")):
            return "Avoidance"
        if any(w in mt for w in ("deorbit", "离轨")):
            return "Deorbit"
        if any(w in mt for w in ("raise", "reboost", "抬轨")):
            return "Reboost"
    if ev["class"] == "CollisionRiskEvent":
        return "Warning"
    return None


def phi(ev: dict, objects: dict) -> tuple:
    return (ev["class"], role_classes(ev, objects), mod_of(ev))


def elg_id(sig: tuple) -> str:
    cls, roles, mod = sig
    base = f"{cls}⟨{'×'.join(roles)}⟩"
    return base + (f"[{mod}]" if mod else "")



def run_ablation(objects, events) -> None:
    """共指阈值消融：0.75/0.80/0.85 三档 + 0.75 vs 0.80 边界样例。"""
    print("\n[消融] 共指相似度阈值：")
    rows = {}
    for th in (0.75, 0.80, 0.85):
        merged, raw2gid, multi, sims = coref_merge(events, threshold=th)
        rows[th] = {"pairs_merged": sum(1 for s in sims.values() if s >= th),
                    "events_after": len(merged), "groups_multi": len(multi)}
        print(f"  th={th:.2f}: 合并对 {rows[th]['pairs_merged']} | "
              f"合并后事件 {len(merged)} | 多源组 {len(multi)}")
    # 边界对：0.75 ≤ sim < 0.80
    merged80, _, _, sims80 = coref_merge(events, threshold=0.80)
    band = sorted(((s, ij) for ij, s in sims80.items() if 0.75 <= s < 0.80),
                  reverse=True)
    print(f"\n[消融] 0.75–0.80 边界对 {len(band)} 例，抽样 3：")
    for s, (i, j) in band[:3]:
        print(f"  sim={s:.3f}")
        print(f"    A[{events[i]['class']}] {events[i]['quote'][:90]}")
        print(f"    B[{events[j]['class']}] {events[j]['quote'][:90]}")
    (OUT_DIR / "coref_ablation.json").write_text(
        json.dumps({"thresholds": {str(k): v for k, v in rows.items()},
                    "band_075_080_pairs": len(band)},
                   ensure_ascii=False, indent=2), encoding="utf-8")



# ---------------- 主流程 ----------------

def main() -> int:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--sim-threshold", type=float, default=SIM_THRESHOLD)
    ap.add_argument("--ablation", action="store_true",
                    help="跑 0.75/0.80/0.85 共指阈值消融后退出")
    ap.add_argument("--with-tle", action="store_true",
                    help="并入 TLE 检出机动 + R3/R4 多源子图，输出 SS-ELG v1")
    cli = ap.parse_args()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    objects, events, causals, measures = load_global()
    if cli.ablation:
        run_ablation(objects, events)
        return 0
    ver = "v0"
    if cli.with_tle:
        ver = "v1"
        xo, xe, xc = load_multisource()
        for k, rec in xo.items():
            if k in objects:
                objects[k]["names"] |= rec["names"]
            else:
                objects[k] = rec
        events += xe
        causals += xc
        print(f"[多源] 并入 TLE/场景事件 {len(xe)}、物化因果 {len(xc)}、"
              f"目标 {len(xo)}", flush=True)
    print(f"[实例层] 目标 {len(objects)}（norad 锚定 "
          f"{sum(1 for o in objects.values() if o['norad'])}）| "
          f"事件 {len(events)} | 因果 {len(causals)} | 措施 {len(measures)}", flush=True)

    merged, raw2gid, multi, sims = coref_merge(events, threshold=cli.sim_threshold)
    print(f"[共指] 合并前事件 {len(events)} → 合并后 {len(merged)}"
          f"（多源合并组 {len(multi)}）", flush=True)

    # 事理节点
    gid2ev = {g["gid"]: g for g in merged}
    node_events = defaultdict(list)
    for g in merged:
        node_events[elg_id(phi(g, objects))].append(g)
    # 措施节点
    for m in measures:
        node_events[elg_id((m["class"], ("ResponseMeasure",), None))].append(m)

    G = nx.MultiDiGraph()
    for nid, evs in node_events.items():
        sig_cls = nid.split("⟨")[0]
        G.add_node(nid, layer="event_schema", leaf_class=sig_cls,
                   n_instances=len(evs),
                   n_documents=len({m[0] for e in evs for m in e.get("members", [(e.get("text_id"),)] )}))

    edge_stats = Counter()
    edge_examples = defaultdict(list)

    def add_edge(u, v, etype, w=1, evidence=""):
        if u == v:
            return
        # MultiDiGraph：同端点不同类型边以 key=etype 共存，互不覆盖
        if G.has_edge(u, v, key=etype):
            G[u][v][etype]["weight"] += w
        else:
            G.add_edge(u, v, key=etype, type=etype, weight=w)
        edge_stats[etype] += w
        if evidence and len(edge_examples[etype]) < 200:
            edge_examples[etype].append((u, v, evidence[:120]))

    # E_pos / E_inh（因果投影）
    n_causal_dropped = 0
    for c in causals:
        gc, ge = raw2gid.get(c["cause_raw"]), raw2gid.get(c["effect_raw"])
        if not gc or not ge:
            n_causal_dropped += 1
            continue
        u = elg_id(phi(gid2ev[gc], objects))
        v = elg_id(phi(gid2ev[ge], objects))
        etype = "E_inh" if c["class"] == "InhibitingCausalAssertion" else "E_pos"
        add_edge(u, v, etype, evidence=c["quote"])
    # E_inh（措施响应）
    for m in measures:
        mu = elg_id((m["class"], ("ResponseMeasure",), None))
        for resp in m.get("responds", []):
            ge = raw2gid.get(f"{m['text_id']}:{resp}")
            if ge:
                add_edge(mu, elg_id(phi(gid2ev[ge], objects)), "E_inh",
                         evidence=m["quote"])
    # E_seq（段内时间顺承：同段事件按时间排序的相邻对）
    by_doc = defaultdict(list)
    for g in merged:
        for (tid, issue, split) in g["members"]:
            by_doc[tid].append(g)
    for tid, evs in by_doc.items():
        timed = sorted((e for e in evs if e["time_min"]), key=lambda e: e["time_min"])
        for a, b in zip(timed, timed[1:]):
            add_edge(elg_id(phi(a, objects)), elg_id(phi(b, objects)), "E_seq",
                     evidence=f"{tid}: {a['time_min']}→{b['time_min']}")
    # E_state（Kelvins 4×4）
    kel = json.loads(KELVINS.read_text())["baseline"]
    order = kel["transition_count_matrix"]["states_order"]
    cnt = kel["transition_count_matrix"]["matrix"]
    prob = kel["transition_prob_matrix"]["matrix"]
    for s in order:
        G.add_node(f"State:{s}", layer="situation_state", n_instances=0)
    for i, si in enumerate(order):
        for j, sj in enumerate(order):
            if cnt[i][j] > 0 and i != j:
                G.add_edge(f"State:{si}", f"State:{sj}", key="E_state",
                           type="E_state", weight=cnt[i][j], prob=prob[i][j])
                edge_stats["E_state"] += cnt[i][j]

    nx.write_graphml(G, (OUT_DIR / f"ss_elg_{ver}.graphml").as_posix())

    # Top-10 事理模式
    top_nodes = sorted(node_events.items(), key=lambda kv: -len(kv[1]))[:10]
    n_typed = sum(1 for _, _, d in G.edges(data=True))
    stats = {
        "graph_class": "MultiDiGraph",
        "graph_edges_lossless": n_typed,
        "objects_total": len(objects),
        "objects_norad": sum(1 for o in objects.values() if o["norad"]),
        "events_before_coref": len(events),
        "events_after_coref": len(merged),
        "coref_groups_multi": len(multi),
        "causal_total": len(causals),
        "causal_dropped_noendpoint": n_causal_dropped,
        "measures": len(measures),
        "elg_nodes": G.number_of_nodes(),
        "elg_edges": G.number_of_edges(),
        "edge_weight_by_type": dict(edge_stats),
        "top10_patterns": [{"pattern": nid, "n_instances": len(evs)}
                           for nid, evs in top_nodes],
    }
    (OUT_DIR / f"ss_elg_{ver}_stats.json").write_text(
        json.dumps(stats, ensure_ascii=False, indent=2), encoding="utf-8")

    # 合并样例（多源、按规模）
    samples = sorted(multi, key=lambda g: -len(g["members"]))[:5]
    sample_out = []
    for g in samples:
        sample_out.append({
            "gid": g["gid"], "class": g["class"],
            "time": f"{g['time_min']}~{g['time_max']}",
            "objects": sorted(o for o in g["objs"])[:4],
            "n_sources": g["n_sources"],
            "sources": [f"{t}({i},{s})" for t, i, s in g["members"][:6]],
            "quote0": (g["quotes"][0] if g["quotes"] else "")[:110]})
    (OUT_DIR / "coref_samples.json").write_text(
        json.dumps(sample_out, ensure_ascii=False, indent=2), encoding="utf-8")

    # 案例回溯
    case_report = {}
    for label, norads in (("CZ-6A上面级解体", {"54236", "60397"}),
                          ("Cosmos1408_ASAT", {"13552"}),
                          ("ISS碎片规避", {"25544"})):
        keys = {f"norad:{n}" for n in norads}
        hit = [g for g in merged if g["objs"] & keys]
        hit_gids = {g["gid"] for g in hit}
        rel_causals = [c for c in causals
                       if raw2gid.get(c["cause_raw"]) in hit_gids
                       or raw2gid.get(c["effect_raw"]) in hit_gids]
        chain = []
        for g in sorted(hit, key=lambda x: x["time_min"] or "9999"):
            chain.append({"gid": g["gid"], "class": g["class"],
                          "time": f"{g['time_min']}~{g['time_max']}",
                          "n_sources": g["n_sources"],
                          "sources": [t for t, _, _ in g["members"]][:5],
                          "quote": (g["quotes"][0] if g["quotes"] else "")[:110]})
        case_report[label] = {
            "norads": sorted(norads), "n_events": len(hit),
            "events": chain,
            "causals": [{"class": c["class"],
                         "cause": raw2gid.get(c["cause_raw"]),
                         "effect": raw2gid.get(c["effect_raw"]),
                         "quote": c["quote"][:110]} for c in rel_causals]}
    (OUT_DIR / "case_traces.json").write_text(
        json.dumps(case_report, ensure_ascii=False, indent=2), encoding="utf-8")

    print(json.dumps(stats, ensure_ascii=False, indent=1))
    print(f"-> {OUT_DIR}/ss_elg_{ver}.graphml, ss_elg_{ver}_stats.json, "
          f"coref_samples.json, case_traces.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
