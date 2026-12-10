#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
kelvins_sample_to_rdf.py — Batch 2 任务 5：Kelvins 多历元交会 B3 试跑

流程：
  1. 从 esa_train_normalized.csv.gz 分层抽样 100 个多历元事件
     （≥5 快照且 state 有变化；40 降级 / 40 恢复 / 20 含 Warning，seed=42）；
  2. 每个事件映射为一张 RDF 图：每快照一个 CollisionRiskEvent
     （hasEncounterID=event_key；hasOccurrenceTime=锚点−time_to_tca 天，单调；
     pc/miss_distance_km/hbr_km 三数值；primary=SpaceObject、secondary 按
     c_object_type 定型；共享 Orbit 节点满足 R16；双证据 ObservationData
     (detectedFromData, hasErrorValue=加权RMS均值) + AssessmentData(supportedByData)）；
  3. 经 validate_instances.validate_one 走正式入口（P1-P29 preflight + 41 shapes
     固定点），记录通过/收敛/耗时/R5-R8 派生状态分布/B3 三谓词计数。

只读 data/raw/；输出到 outputs/kelvins_b3/。
"""
from __future__ import annotations

import argparse
import json
import random
import sys
import time
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd
from rdflib import Graph, Namespace, URIRef, Literal
from rdflib.namespace import RDF, XSD

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src" / "shacl_loop"))
from validate_instances import validate_one  # noqa: E402

TC = Namespace("https://w3id.org/tc-sssao#")
INST = Namespace("https://w3id.org/tc-sssao/inst/")
ANCHOR = datetime(2021, 1, 1, tzinfo=timezone.utc)  # 统一锚点：t_occ = ANCHOR − time_to_tca 天
RANK = {"Normal": 0, "Attention": 1, "Warning": 2, "Dangerous": 3}
C_TYPE_MAP = {"PAYLOAD": "Payload", "DEBRIS": "SpaceDebris", "ROCKET BODY": "RocketBody",
              "ROCKET_DEBRIS": "RocketDebris", "UNKNOWN": "SpaceObject"}


def sample_events(df: pd.DataFrame, n: int, seed: int) -> list[dict]:
    """分层抽样：40 降级 / 40 恢复 / 20 含 Warning（不足时从其他桶补齐）。"""
    rng = random.Random(seed)
    cands = []
    for ek, sub in df.groupby("event_key"):
        if len(sub) < 5:
            continue
        sub = sub.sort_values("time_to_tca", ascending=False)
        states = list(sub["state"])
        if len(set(states)) < 2:
            continue
        first, last = RANK[states[0]], RANK[states[-1]]
        has_warn = "Warning" in states or "Dangerous" in states
        direction = "degrade" if last > first else ("recover" if last < first else "mixed")
        cands.append({"event_key": int(ek), "n_snapshots": len(sub),
                      "states": states, "direction": direction, "has_warning": has_warn})
    buckets = {
        "degrade": sorted([c for c in cands if c["direction"] == "degrade" and not c["has_warning"]], key=lambda c: c["event_key"]),
        "recover": sorted([c for c in cands if c["direction"] == "recover" and not c["has_warning"]], key=lambda c: c["event_key"]),
        "warning": sorted([c for c in cands if c["has_warning"]], key=lambda c: c["event_key"]),
    }
    quota = {"degrade": int(n * 0.4), "recover": int(n * 0.4), "warning": n - int(n * 0.4) * 2}
    picked, picked_keys = [], set()
    for name, bucket in buckets.items():
        take = min(quota[name], len(bucket))
        for c in rng.sample(bucket, take):
            picked.append({**c, "stratum": name})
            picked_keys.add(c["event_key"])
    # 不足补齐：从剩余候选随机补
    if len(picked) < n:
        rest = [c for c in cands if c["event_key"] not in picked_keys]
        for c in rng.sample(rest, min(n - len(picked), len(rest))):
            picked.append({**c, "stratum": "fill"})
    picked.sort(key=lambda c: c["event_key"])
    return picked


def event_to_graph(event_key: int, sub: pd.DataFrame) -> Graph:
    g = Graph()
    g.bind("tc", TC)
    g.bind("inst", INST)
    base = INST[f"kelvins/{event_key}"]
    obj_p = INST[f"kelvins/{event_key}/primary"]
    obj_s = INST[f"kelvins/{event_key}/secondary"]
    orbit = INST[f"kelvins/{event_key}/orbit"]
    g.add((orbit, RDF.type, TC.Orbit))
    g.add((orbit, TC.hasOrbitType, Literal(f"kelvins_{event_key}_orbit", datatype=XSD.string)))
    g.add((obj_p, RDF.type, TC.SpaceObject))
    g.add((obj_p, TC.hasObjectID, Literal(f"kelvins_{event_key}_t", datatype=XSD.string)))
    g.add((obj_p, TC.hasObjectName, Literal(f"kelvins_{event_key}_target", datatype=XSD.string)))
    g.add((obj_p, TC.hasOrbit, orbit))
    c_type = str(sub.iloc[0].get("c_object_type", "UNKNOWN")).upper()
    sec_cls = C_TYPE_MAP.get(c_type, "SpaceObject")
    g.add((obj_s, RDF.type, TC[sec_cls]))
    g.add((obj_s, TC.hasObjectID, Literal(f"kelvins_{event_key}_c", datatype=XSD.string)))
    g.add((obj_s, TC.hasObjectName, Literal(f"kelvins_{event_key}_chaser_{c_type.lower().replace(' ', '_')}", datatype=XSD.string)))
    g.add((obj_s, TC.hasOrbit, orbit))

    sub = sub.sort_values("time_to_tca", ascending=False).reset_index(drop=True)
    for i, row in sub.iterrows():
        ev = INST[f"kelvins/{event_key}/cre_{i:02d}"]
        t_occ = ANCHOR - timedelta(days=float(row["time_to_tca"]))
        t_iso = t_occ.strftime("%Y-%m-%dT%H:%M:%SZ")
        g.add((ev, RDF.type, TC.CollisionRiskEvent))
        g.add((ev, TC.hasEventID, Literal(f"kelvins_{event_key}_cre_{i:02d}", datatype=XSD.string)))
        g.add((ev, TC.hasEncounterID, Literal(str(event_key), datatype=XSD.string)))
        g.add((ev, TC.hasOccurrenceTime, Literal(t_iso, datatype=XSD.dateTime)))
        g.add((ev, TC.hasStartTime, Literal(t_iso, datatype=XSD.dateTime)))
        g.add((ev, TC.hasEndTime, Literal(t_iso, datatype=XSD.dateTime)))
        g.add((ev, TC.hasCollisionProbability, Literal(float(row["pc"]), datatype=XSD.float)))
        g.add((ev, TC.hasPredictedMissDistance, Literal(float(row["miss_distance_km"]), datatype=XSD.float)))
        g.add((ev, TC.hasCombinedHardBodyRadius, Literal(float(row["hbr_km"]), datatype=XSD.float)))
        g.add((ev, TC.hasPrimaryObject, obj_p))
        g.add((ev, TC.hasSecondaryObject, obj_s))
        g.add((ev, TC.involvesObject, obj_p))
        g.add((ev, TC.involvesObject, obj_s))
        g.add((ev, TC.affectsObject, obj_p))
        g.add((ev, TC.occursInOrbit, orbit))
        # 双证据：观测数据 + 评估数据
        obs = INST[f"kelvins/{event_key}/obs_{i:02d}"]
        assess = INST[f"kelvins/{event_key}/assess_{i:02d}"]
        g.add((obs, RDF.type, TC.ObservationData))
        g.add((obs, TC.hasDataID, Literal(f"kelvins_{event_key}_obs_{i:02d}", datatype=XSD.string)))
        g.add((obs, TC.hasDataSource, Literal("esa_kelvins_cdm", datatype=XSD.string)))
        rms = [float(v) for v in (row.get("t_weighted_rms"), row.get("c_weighted_rms")) if pd.notna(v)]
        if rms:
            g.add((obs, TC.hasErrorValue, Literal(sum(rms) / len(rms), datatype=XSD.float)))
        g.add((assess, RDF.type, TC.AssessmentData))
        g.add((assess, TC.hasDataID, Literal(f"kelvins_{event_key}_assess_{i:02d}", datatype=XSD.string)))
        g.add((assess, TC.hasDataSource, Literal("esa_kelvins_cdm", datatype=XSD.string)))
        g.add((assess, TC.hasDataType, Literal("collision_risk_assessment", datatype=XSD.string)))
        g.add((ev, TC.detectedFromData, obs))
        g.add((ev, TC.supportedByData, assess))
    return g


def process_event(task: dict) -> dict:
    """单事件：建图→验证→汇总记录（供多进程调用，须顶层可 pickle）。"""
    ek = task["event_key"]
    sub = pd.DataFrame(task["rows"])
    g = event_to_graph(ek, sub)
    if task.get("ttl_dir"):
        g.serialize((Path(task["ttl_dir"]) / f"kelvins_{ek}.ttl").as_posix(), format="turtle")
    t0 = time.perf_counter()
    res = validate_one(g, max_iter=6, prefer_formal_only=True)
    dt = time.perf_counter() - t0
    tracked = res.get("rule_tracked_predicates_final", {})
    return {
        "event_key": ek, "stratum": task["stratum"], "n_snapshots": task["n_snapshots"],
        "state_sequence": task["states"],
        "triples_in": res["triples_in"],
        "formal_ran": res["formal"].get("ran", False),
        "formal_p_codes": res["formal"].get("p_codes", []),
        "formal_conforms": res["formal"].get("conforms"),
        "diagnostic_conforms": res["diagnostic"]["conforms"],
        "iterations": res["diagnostic"]["iterations"],
        "additions_per_round": res["diagnostic"]["additions_per_round"],
        "n_validation_results": res["n_validation_results"],
        "violations_by_shape": res["violations_by_shape"],
        "derived_state_instances": res.get("derived_state_instances", {}),
        "b3_transitsTo": tracked.get("transitsTo", 0),
        "b3_degradesTo": tracked.get("degradesTo", 0),
        "b3_recoversTo": tracked.get("recoversTo", 0),
        "r5r8_leadsToState": tracked.get("leadsToState", 0),
        "seconds": round(dt, 2),
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", default=str(ROOT / "data" / "raw" / "tcsssao_esa_cdm" / "processed" / "esa_train_normalized.csv.gz"))
    ap.add_argument("--n", type=int, default=100)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--out-dir", default=str(ROOT / "outputs" / "kelvins_b3"))
    ap.add_argument("--limit", type=int, default=0, help="仅验证前 K 个事件（计时校准）")
    ap.add_argument("--workers", type=int, default=10)
    ap.add_argument("--save-ttl", action="store_true", help="保存每个事件的 Turtle")
    args = ap.parse_args()

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    ttl_dir = out_dir / "ttl"
    if args.save_ttl:
        ttl_dir.mkdir(exist_ok=True)

    df = pd.read_csv(args.csv)
    picked = sample_events(df, args.n, args.seed)
    (out_dir / "sample_events.json").write_text(
        json.dumps(picked, ensure_ascii=False, indent=2), encoding="utf-8")
    strata = Counter(c["stratum"] for c in picked)
    print(f"[kelvins] 抽样 {len(picked)} 事件: {dict(strata)}")

    todo = picked[:args.limit] if args.limit else picked
    tasks = []
    for c in todo:
        sub = df[df.event_key == c["event_key"]]
        tasks.append({**c, "rows": sub.to_dict("records"),
                      "ttl_dir": str(ttl_dir) if args.save_ttl else None})
    results = []
    from multiprocessing import Pool
    with Pool(args.workers) as pool:
        for k, rec in enumerate(pool.imap_unordered(process_event, tasks)):
            results.append(rec)
            print(f"[kelvins] {k+1}/{len(tasks)} ek={rec['event_key']} ({rec['stratum']}, {rec['n_snapshots']}快照) "
                  f"formal={'PASS' if rec['formal_ran'] else 'REFUSED' + str(rec['formal_p_codes'])} "
                  f"违规={rec['n_validation_results']} iters={rec['iterations']} "
                  f"B3(t/d/r)={rec['b3_transitsTo']}/{rec['b3_degradesTo']}/{rec['b3_recoversTo']} {rec['seconds']}s",
                  flush=True)
            (out_dir / "kelvins_b3_results.json").write_text(
                json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")

    # 汇总
    n = len(results)
    summary = {
        "n_events": n,
        "formal_pass": sum(1 for r in results if r["formal_ran"]),
        "formal_refused": sum(1 for r in results if not r["formal_ran"]),
        "zero_violations": sum(1 for r in results if r["n_validation_results"] == 0),
        "converged_within_max_iter": sum(1 for r in results if r["additions_per_round"] and r["additions_per_round"][-1] == 0),
        "total_b3_transitsTo": sum(r["b3_transitsTo"] for r in results),
        "total_b3_degradesTo": sum(r["b3_degradesTo"] for r in results),
        "total_b3_recoversTo": sum(r["b3_recoversTo"] for r in results),
        "derived_state_totals": dict(Counter({k: sum(r["derived_state_instances"].get(k, 0) for r in results)
                                              for k in ("NormalSituationState", "AttentionSituationState",
                                                        "WarningSituationState", "DangerousSituationState")})),
        "mean_seconds": round(sum(r["seconds"] for r in results) / n, 2) if n else None,
        "strata": dict(strata),
    }
    (out_dir / "kelvins_b3_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print("[kelvins] 汇总:", json.dumps(summary, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
