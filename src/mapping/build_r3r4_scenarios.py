#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
build_r3r4_scenarios.py — Batch 6.8 任务 4.2：真实多源 R3/R4 场景构建与正式验证

每窗一个独立子图（避免跨窗同目标对误触发）：
  OrbitManeuverEvent(TLE 检出, 真实历元) → ApproachEvent(SGP4 真实 TCA/距离)
  → CollisionRiskEvent(ODQN 真实报道日期, 双层证据由映射器自动铸)
时间全部取真实值；R3/R4 是否物化取决于真实时序，逐窗如实报告。
"""
import json
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src" / "shacl_loop"))
sys.path.insert(0, str(ROOT / "src" / "mapping"))
from repair_pipeline import map_and_validate  # noqa: E402

OUT = ROOT / "outputs" / "multisource"

# ODQN 报道时刻（精确到分钟者用真值，日级用 T00:00:00Z）与证据句
ODQN_RISK = {
    "2021-11-10": ("2021-11-10T20:15:00Z",
                   "The International Space Station (ISS) conducted two maneuvers in 2021's fourth quarter to avoid potential collisions"),
    "2021-12-03": ("2021-12-03T00:00:00Z",
                   "The International Space Station (ISS) conducted two maneuvers in 2021's fourth quarter to avoid potential collisions"),
    "2022-03-17": ("2022-03-17T01:30:00Z",
                   "The first maneuver was implemented at 1:30 GMT on 17 March against tracked debris"),
    "2022-10-24": ("2022-10-24T19:25:00Z",
                   "The International Space Station (ISS) conducted a second collision avoidance maneuver for the year"),
    "2022-12-21": ("2022-12-21T13:42:00Z",
                   "This collision avoidance maneuver took place at 13:42 GMT on 21 December 2022, and it raised the apogee"),
    "2023-04-19": ("2023-04-19T00:00:00Z",
                   "The International Space Station (ISS) conducted two maneuvers to avoid potential collisions with large debris"),
    "2023-07-03": ("2023-07-03T00:00:00Z",
                   "The International Space Station (ISS) conducted two maneuvers to avoid potential collisions with large debris"),
    "2023-07-26": ("2023-07-26T03:48:00Z",
                   "The 0.5 m/s maneuver was executed using thrusters from the Progress 58P visiting vehicle"),
    "2023-08-06": ("2023-08-06T02:03:00Z",
                   "The International Space Station (ISS) performed a Predetermined Debris Avoidance Maneuver (PDAM)"),
}


# 碎片真实轨道半长轴（来自 key_targets CSV SEMIMAJOR_AXIS 中值历元核验）
DEB_ORBIT = {"35114": {"a": 6897.5, "type": "LEO"}, "52960": {"a": 7870.1, "type": "LEO"}}


def build_scenario(scr, mnv):
    """scr: conjunction_screen 行；mnv: 最近的前置检出机动（或 None）。"""
    deb = scr["debris"]
    risk_time, risk_quote = ODQN_RISK[scr["pdam_center"]]
    do = DEB_ORBIT.get(deb, {"a": 6900.0, "type": "LEO"})
    entities = [
        {"local_id": "obj_norad_25544", "class": "SpaceObject",
         "slots": {"hasObjectID": "25544", "hasObjectName": "ISS (ZARYA)",
                   "hasOrbit": "orb_iss"}},
        {"local_id": f"obj_norad_{deb}", "class": "SpaceObject",
         "slots": {"hasObjectID": deb, "hasObjectName": scr["debris_name"],
                   "hasOrbit": "orb_deb"}},
        {"local_id": "orb_iss", "class": "Orbit",
         "slots": {"hasOrbitType": "LEO", "hasSemiMajorAxis": 6795.9}},
        {"local_id": "orb_deb", "class": "Orbit",
         "slots": {"hasOrbitType": do["type"], "hasSemiMajorAxis": do["a"]}},
    ]
    events = []
    if mnv:
        events.append({
            "local_id": "e_mnv", "class": "OrbitManeuverEvent",
            "slots": {"hasOccurrenceTime": mnv["epoch"].replace(" ", "T") + ("Z" if "T" in mnv["epoch"].replace(" ", "T") and not mnv["epoch"].endswith("Z") else ""),
                      "hasManeuverType": "orbit raise (TLE-detected)",
                      "affectsObject": "obj_norad_25544",
                      "involvesObject": ["obj_norad_25544"],
                      "changesOrbit": "orb_iss", "occursInOrbit": "orb_iss"},
            "evidence_quote": (f"TLE semi-major axis jump +{mnv['delta_a_km']} km on {mnv['date']} "
                               f"(pre {mnv['pre_orbit']['a_km']} km → post {mnv['post_orbit']['a_km']} km, "
                               f"drag trend {mnv['drag_m_per_day']} m/day)")})
    events.append({
        "local_id": "e_app", "class": "ApproachEvent",
        "slots": {"hasOccurrenceTime": scr["tca"],
                  "hasPrimaryObject": "obj_norad_25544",
                  "hasSecondaryObject": f"obj_norad_{deb}",
                  "hasRelativeDistance": scr["min_dist_km"],
                  "hasSpatialRelationship": "conjunction",
                  "occursInOrbit": "orb_iss"},
        "evidence_quote": (f"SGP4 propagation of real TLEs: ISS vs {scr['debris_name']} "
                           f"minimum relative distance {scr['min_dist_km']} km at TCA {scr['tca']} "
                           f"(window {scr['window'][0]}~{scr['window'][1]})")})
    events.append({
        "local_id": "e_risk", "class": "CollisionRiskEvent",
        "slots": {"hasOccurrenceTime": risk_time,
                  "hasPrimaryObject": "obj_norad_25544",
                  "hasSecondaryObject": f"obj_norad_{deb}",
                  "hasSpatialRelationship": "conjunction",
                  "occursInOrbit": "orb_iss"},
        "evidence_quote": risk_quote})
    return {"events": events, "entities": entities, "causal_assertions": []}


def main():
    screen = json.load(open(OUT / "conjunction_screen.json", encoding="utf-8"))
    det = json.load(open(ROOT / "outputs" / "tle" / "tle_detected_events.json",
                         encoding="utf-8"))["0.25"]["iss"]
    for e in det:  # 规范化 epoch 为 ISO Z
        e["epoch_iso"] = e["epoch"].replace(" ", "T").split(".")[0] + "Z"

    rows = []
    for scr in screen:
        if not scr["is_approach"]:
            continue
        tca = datetime.fromisoformat(scr["tca"].replace("Z", ""))
        prior = [e for e in det
                 if datetime.fromisoformat(e["epoch_iso"].replace("Z", "")) < tca
                 and (tca - datetime.fromisoformat(e["epoch_iso"].replace("Z", ""))).days <= 20]
        mnv = max(prior, key=lambda e: e["epoch_iso"]) if prior else None
        fx = build_scenario(scr, mnv)
        sid = f"ms_{scr['debris']}_{scr['pdam_center']}"
        r = map_and_validate(json.loads(json.dumps(fx)), sid)
        rt = r.get("rule_tracked", {})
        order_ok = mnv is not None and mnv["epoch_iso"] < scr["tca"]
        risk_after = ODQN_RISK[scr["pdam_center"]][0] > scr["tca"]
        r3_expect = 1 if order_ok else 0
        r4_expect = 1 if risk_after else 0
        rows.append({
            "scenario": sid, "debris": scr["debris"], "pdam": scr["pdam_center"],
            "maneuver": mnv["epoch_iso"] if mnv else None,
            "mnv_delta_a_km": mnv["delta_a_km"] if mnv else None,
            "tca": scr["tca"], "min_dist_km": scr["min_dist_km"],
            "risk_time": ODQN_RISK[scr["pdam_center"]][0],
            "r3_expected": r3_expect, "r4_expected": r4_expect,
            "temporal_chain_ok": bool(order_ok and risk_after),
            "triples": r.get("triples"), "n_violations": r.get("n_violations"),
            "formal_ran": r.get("formal_ran"),
            "causesEvent": rt.get("causesEvent", 0),
            "r3_fired": rt.get("causesEvent", 0) >= r3_expect + r4_expect and r3_expect == 1,
            "r4_fired": rt.get("causesEvent", 0) >= r3_expect + r4_expect and r4_expect == 1,
            "precedesEvent": rt.get("precedesEvent", 0),
            "violations": r.get("violations_by_shape") or {},
        })
        print(f"{sid}: mnv={rows[-1]['maneuver']} appr={scr['tca']} risk={rows[-1]['risk_time']} "
              f"| causesEvent={rows[-1]['causesEvent']} 违规={rows[-1]['n_violations']} "
              f"{'✓全链' if rows[-1]['temporal_chain_ok'] and rows[-1]['causesEvent'] >= 2 else ''}")
        json.dump(fx, open(OUT / f"{sid}.json", "w", encoding="utf-8"),
                  ensure_ascii=False, indent=2)

    json.dump(rows, open(OUT / "r3r4_scenario_report.json", "w", encoding="utf-8"),
              ensure_ascii=False, indent=2)
    n_full = sum(1 for x in rows if x["temporal_chain_ok"] and x["causesEvent"] >= 2)
    n_r3 = sum(1 for x in rows if x["r3_fired"])
    n_r4 = sum(1 for x in rows if x["r4_fired"])
    n_zero_v = sum(1 for x in rows if x["n_violations"] == 0)
    print(f"\n合计: {len(rows)} 场景 | R3 物化 {n_r3} | R4 物化 {n_r4} | "
          f"全链(R3+R4) {n_full} | 0 违规场景 {n_zero_v}/{len(rows)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
