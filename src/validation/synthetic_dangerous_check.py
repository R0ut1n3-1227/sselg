#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
synthetic_dangerous_check.py — Batch 6 任务 5.3：R8 + B3 degradesTo 边界单元测试

Kelvins 全量 min(miss/hbr)=2.46 无 Dangerous（degradesTo 恒 0 属数据集属性）。
构造 3 个合成 Warning→Dangerous 交会（同 encounter 两快照：t1 Warning
[pc>θM, miss≥hbr]，t2 Dangerous [pc>θM, miss<hbr 物理重叠]），过正式入口验证：
  预期 3/3 preflight 通过 + 0 违规 + 派生 DangerousSituationState（R8）
  + B3 degradesTo ≥1（2→3 升级）。
结果独立保存 outputs/self_check/synthetic_dangerous_check.json（不混入真实统计）。
"""
import json
import sys
from datetime import datetime, timedelta
from pathlib import Path

from rdflib import Graph, Literal, Namespace
from rdflib.namespace import RDF, XSD

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src" / "shacl_loop"))
from validate_instances import validate_one  # noqa: E402

TC = Namespace("https://w3id.org/tc-sssao#")
INST = Namespace("https://w3id.org/tc-sssao/inst/")
OUT = ROOT / "outputs" / "self_check" / "synthetic_dangerous_check.json"

CASES = [
    # (case_id, pc_t1, miss_t1, pc_t2, miss_t2, hbr)
    ("syn_danger_1", 5e-4, 0.50, 8e-4, 0.005, 0.010),   # 典型升级
    ("syn_danger_2", 2e-4, 0.20, 5e-3, 0.002, 0.008),   # 高概率深重叠
    ("syn_danger_3", 1.5e-4, 1.00, 3e-4, 0.009, 0.010), # 边缘 hbr 临界
]
T0 = datetime(2026, 1, 10, 12, 0, 0)


def build_case(case_id: str, pc1, miss1, pc2, miss2, hbr) -> Graph:
    g = Graph()
    g.bind("tc", TC)
    g.bind("inst", INST)
    base = INST[case_id]
    obj_p, obj_s = INST[f"{case_id}/primary"], INST[f"{case_id}/secondary"]
    orbit = INST[f"{case_id}/orbit"]
    g.add((orbit, RDF.type, TC.Orbit))
    g.add((orbit, TC.hasOrbitType, Literal("LEO", datatype=XSD.string)))
    for obj, tag in ((obj_p, "t"), (obj_s, "c")):
        g.add((obj, RDF.type, TC.SpaceObject))
        g.add((obj, TC.hasObjectID, Literal(f"{case_id}_{tag}", datatype=XSD.string)))
        g.add((obj, TC.hasObjectName, Literal(f"{case_id}_{tag}", datatype=XSD.string)))
        g.add((obj, TC.hasOrbit, orbit))
    for i, (pc, miss) in enumerate(((pc1, miss1), (pc2, miss2))):
        ev = INST[f"{case_id}/cre_{i}"]
        t_iso = (T0 + timedelta(hours=6 * i)).strftime("%Y-%m-%dT%H:%M:%SZ")
        g.add((ev, RDF.type, TC.CollisionRiskEvent))
        g.add((ev, TC.hasEventID, Literal(f"{case_id}_cre_{i}", datatype=XSD.string)))
        g.add((ev, TC.hasEncounterID, Literal(case_id, datatype=XSD.string)))
        g.add((ev, TC.hasOccurrenceTime, Literal(t_iso, datatype=XSD.dateTime)))
        g.add((ev, TC.hasStartTime, Literal(t_iso, datatype=XSD.dateTime)))
        g.add((ev, TC.hasEndTime, Literal(t_iso, datatype=XSD.dateTime)))
        g.add((ev, TC.hasCollisionProbability, Literal(pc, datatype=XSD.float)))
        g.add((ev, TC.hasPredictedMissDistance, Literal(miss, datatype=XSD.float)))
        g.add((ev, TC.hasCombinedHardBodyRadius, Literal(hbr, datatype=XSD.float)))
        g.add((ev, TC.hasPrimaryObject, obj_p))
        g.add((ev, TC.hasSecondaryObject, obj_s))
        g.add((ev, TC.involvesObject, obj_p))
        g.add((ev, TC.involvesObject, obj_s))
        g.add((ev, TC.affectsObject, obj_p))
        g.add((ev, TC.occursInOrbit, orbit))
        obs, assess = INST[f"{case_id}/obs_{i}"], INST[f"{case_id}/assess_{i}"]
        g.add((obs, RDF.type, TC.ObservationData))
        g.add((obs, TC.hasDataID, Literal(f"{case_id}_obs_{i}", datatype=XSD.string)))
        g.add((obs, TC.hasDataSource, Literal("synthetic_boundary_test", datatype=XSD.string)))
        g.add((assess, RDF.type, TC.AssessmentData))
        g.add((assess, TC.hasDataID, Literal(f"{case_id}_assess_{i}", datatype=XSD.string)))
        g.add((assess, TC.hasDataSource, Literal("synthetic_boundary_test", datatype=XSD.string)))
        g.add((ev, TC.detectedFromData, obs))
        g.add((ev, TC.supportedByData, assess))
    return g


def main() -> int:
    results = []
    n_pass = 0
    for case_id, pc1, m1, pc2, m2, hbr in CASES:
        g = build_case(case_id, pc1, m1, pc2, m2, hbr)
        res = validate_one(g, max_iter=6, prefer_formal_only=True)
        tracked = res.get("rule_tracked_predicates_final", {})
        der = res.get("derived_state_instances", {})
        rec = {
            "case_id": case_id,
            "snapshots": [{"pc": pc1, "miss": m1}, {"pc": pc2, "miss": m2}],
            "hbr": hbr,
            "triples_in": res["triples_in"],
            "formal_ran": res["formal"].get("ran", False),
            "formal_conforms": res["formal"].get("conforms"),
            "formal_p_codes": res["formal"].get("p_codes", []),
            "n_violations": res["n_validation_results"],
            "violations_by_shape": res["violations_by_shape"],
            "derived_states": {k: v for k, v in der.items() if v},
            "R8_dangerous_derived": der.get("DangerousSituationState", 0) >= 1,
            "B3_degradesTo": tracked.get("degradesTo", 0),
            "B3_transitsTo": tracked.get("transitsTo", 0),
        }
        ok = (rec["formal_ran"] and rec["formal_conforms"] and rec["n_violations"] == 0
              and rec["R8_dangerous_derived"] and rec["B3_degradesTo"] >= 1)
        rec["pass"] = ok
        n_pass += ok
        results.append(rec)
        print(f"{case_id}: formal={rec['formal_conforms']} 违规={rec['n_violations']} "
              f"Dangerous派生={rec['R8_dangerous_derived']} degradesTo={rec['B3_degradesTo']} "
              f"→ {'PASS' if ok else 'FAIL'}", flush=True)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps({"n_cases": len(CASES), "n_pass": n_pass,
                               "purpose": "R8+B3 degradesTo 合成边界测试（独立于真实 SS-ELG 统计）",
                               "results": results}, ensure_ascii=False, indent=2),
                   encoding="utf-8")
    print(f"\n{n_pass}/{len(CASES)} 通过 -> {OUT}")
    return 0 if n_pass == len(CASES) else 1


if __name__ == "__main__":
    sys.exit(main())
