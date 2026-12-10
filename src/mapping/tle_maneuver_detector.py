#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
tle_maneuver_detector.py — Batch 6.8 任务 3：TLE 半长轴脉冲机动检测器

原理：大气阻力使 a 单调缓降（ISS ~50-150 m/天），机动表现为相对滑动线性
趋势的向上残差脉冲。对每日中值半长轴 a_k，用前 W 天线性外推 â_k，
残差 Δa_k = a_k - â_k 超过阈值即候选机动日；48h 内相邻候选合并为单次事件。

用法：
  python src/mapping/tle_maneuver_detector.py            # 检测 + PDAM 召回评估
  python src/mapping/tle_maneuver_detector.py --emit-rdf # 最优阈值事件→RDF→正式验证
"""
import argparse
import csv
import json
import sys
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src" / "shacl_loop"))
sys.path.insert(0, str(ROOT / "src" / "mapping"))
sys.path.insert(0, str(ROOT / "src" / "linking"))

TLE_DIR = ROOT / "data" / "raw" / "tle"
OUT = ROOT / "outputs" / "tle"
RE = 6371.0  # km


def load_series(paths, norad: str):
    """返回 [(epoch, a, e, i), ...] 按时间排序（同历元去重取首条）。"""
    recs = {}
    for p in paths:
        for r in csv.DictReader(open(p, encoding="utf-8")):
            if r.get("NORAD_CAT_ID") != norad:
                continue
            ep = datetime.fromisoformat(r["EPOCH"].replace("Z", ""))
            if ep in recs:
                continue
            recs[ep] = (ep, float(r["SEMIMAJOR_AXIS"]),
                        float(r["ECCENTRICITY"]), float(r["INCLINATION"]))
    return sorted(recs.values())


def daily_median(series):
    """按日聚合：每日取中值 a 及该历元的 e/i（抗同日多历元噪声）。"""
    by_day = {}
    for ep, a, e, i in series:
        by_day.setdefault(ep.date(), []).append((ep, a, e, i))
    out = []
    for d in sorted(by_day):
        rs = sorted(by_day[d], key=lambda x: x[1])
        ep, a, e, i = rs[len(rs) // 2]
        out.append({"date": d, "epoch": ep, "a": a, "e": e, "i": i})
    return out


def detect_jumps(daily, window=7, thr=0.25, max_gap_days=3):
    """滑动窗口线性外推残差检测。返回 [{date, epoch, delta_a, pre, post}]."""
    cand = []
    for k in range(window, len(daily)):
        win = daily[k - window:k]
        span = (win[-1]["date"] - win[0]["date"]).days
        if span > window + max_gap_days or (daily[k]["date"] - win[-1]["date"]).days > max_gap_days:
            continue  # 数据空洞，窗口不可信
        xs = [-(len(win) - j) for j in range(len(win))]  # -7..-1
        ys = [w["a"] for w in win]
        n = len(xs)
        sx, sy = sum(xs), sum(ys)
        sxx = sum(x * x for x in xs)
        sxy = sum(x * y for x, y in zip(xs, ys))
        denom = n * sxx - sx * sx
        slope = (n * sxy - sx * sy) / denom if denom else 0.0
        intercept = (sy - slope * sx) / n
        a_hat = intercept  # x=0 即当日
        resid = daily[k]["a"] - a_hat
        if resid > thr:
            cand.append({"k": k, "date": daily[k]["date"], "epoch": daily[k]["epoch"],
                         "delta_a": round(resid, 4), "slope_m_per_day": round(slope * 1000, 1)})
    # 48h 合并
    events = []
    for c in cand:
        if events and (c["date"] - events[-1]["_last"]).days <= 2:
            ev = events[-1]
            ev["_last"] = c["date"]
            if c["delta_a"] > ev["delta_a_km"]:
                ev.update({"date": c["date"], "epoch": c["epoch"], "delta_a_km": c["delta_a"]})
            ev["merged_days"] += 1
        else:
            k = c["k"]
            pre = daily[k - 1]
            events.append({"_last": c["date"], "date": c["date"], "epoch": c["epoch"],
                           "delta_a_km": c["delta_a"], "merged_days": 1,
                           "drag_m_per_day": c["slope_m_per_day"],
                           "pre_orbit": {"a_km": round(pre["a"], 3), "e": pre["e"],
                                         "i_deg": round(pre["i"], 4),
                                         "hp_km": round(pre["a"] * (1 - pre["e"]) - RE, 1),
                                         "ha_km": round(pre["a"] * (1 + pre["e"]) - RE, 1)},
                           "post_orbit": {"a_km": round(daily[k]["a"], 3), "e": daily[k]["e"],
                                          "i_deg": round(daily[k]["i"], 4),
                                          "hp_km": round(daily[k]["a"] * (1 - daily[k]["e"]) - RE, 1),
                                          "ha_km": round(daily[k]["a"] * (1 + daily[k]["e"]) - RE, 1)}})
    for ev in events:
        ev.pop("_last", None)
    return events


def eval_pdam(events, pdam_dates, tol_days=2):
    hits, misses = [], []
    used = set()
    for d in pdam_dates:
        dt = datetime.fromisoformat(d).date()
        m = next((i for i, ev in enumerate(events)
                  if i not in used and abs((ev["date"] - dt).days) <= tol_days), None)
        if m is not None:
            used.add(m)
            hits.append({"pdam": d, "detected": str(events[m]["date"]),
                         "delta_a_km": events[m]["delta_a_km"]})
        else:
            misses.append(d)
    return hits, misses


def to_extraction(events, norad, obj_name):
    """检出事件 → 抽取 JSON 结构（供 json_to_rdf_v0 + 正式验证）。"""
    entities = [{"local_id": f"obj_norad_{norad}", "class": "SpaceObject",
                 "slots": {"hasObjectID": str(norad), "hasObjectName": obj_name}}]
    events_out = []
    for j, ev in enumerate(events):
        oid = f"orb_norad_{norad}_{j}"
        entities.append({"local_id": oid, "class": "Orbit",
                         "slots": {"hasOrbitType": "LEO",
                                   "hasSemiMajorAxis": ev["post_orbit"]["a_km"]}})
        ts = ev["epoch"].strftime("%Y-%m-%dT%H:%M:%SZ")
        events_out.append({
            "local_id": f"tle_mnv_{j}", "class": "OrbitManeuverEvent",
            "slots": {"hasOccurrenceTime": ts, "hasStartTime": ts, "hasEndTime": ts,
                      "hasManeuverType": "orbit raise (TLE-detected)",
                      "affectsObject": f"obj_norad_{norad}",
                      "involvesObject": [f"obj_norad_{norad}"],
                      "changesOrbit": oid, "occursInOrbit": oid},
            "evidence_quote": (f"TLE semi-major axis jump +{ev['delta_a_km']} km on "
                               f"{ev['date']} (drag trend {ev['drag_m_per_day']} m/day); "
                               f"a {ev['pre_orbit']['a_km']}→{ev['post_orbit']['a_km']} km")})
    return {"events": events_out, "entities": entities, "causal_assertions": []}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--emit-rdf", action="store_true")
    ap.add_argument("--best-thr", type=float, default=None)
    args = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)

    iss = daily_median(load_series([TLE_DIR / "iss_25544_2018_2021.csv",
                                    TLE_DIR / "iss_25544_2022_2025.csv"], "25544"))
    tg = daily_median(load_series([TLE_DIR / "key_targets_2020_2025.csv"], "48274"))
    print(f"ISS 日序列 {len(iss)} 天 ({iss[0]['date']}~{iss[-1]['date']}) | "
          f"天宫 {len(tg)} 天 ({tg[0]['date']}~{tg[-1]['date']})")

    pdam = [e["date"] for e in json.load(open(ROOT / "data" / "processed" /
                                              "iss_odqn_pdam_dates.json"))["exact"]]
    report = {}
    for thr in (0.15, 0.25, 0.40):
        ev_iss = detect_jumps(iss, thr=thr)
        ev_tg = detect_jumps(tg, thr=thr)
        hits, misses = eval_pdam(ev_iss, pdam)
        report[thr] = {"iss_events": ev_iss, "tiangong_events": ev_tg,
                       "pdam_hits": hits, "pdam_misses": misses}
        print(f"\n== 阈值 Δa>{thr} km ==")
        print(f"  ISS 检出 {len(ev_iss)} 次 | PDAM 召回 {len(hits)}/{len(pdam)} "
              f"({100*len(hits)/len(pdam):.1f}%) | 未中: {misses}")
        print(f"  天宫检出 {len(ev_tg)} 次")
        for h in hits:
            print(f"    命中 {h['pdam']} → 检出 {h['detected']} (+{h['delta_a_km']} km)")

    json.dump({str(k): {"iss_n": len(v["iss_events"]), "tg_n": len(v["tiangong_events"]),
                        "pdam_recall": len(v["pdam_hits"]) / len(pdam),
                        "pdam_hits": v["pdam_hits"], "pdam_misses": v["pdam_misses"]}
               for k, v in report.items()},
              open(OUT / "tle_detection_eval.json", "w", encoding="utf-8"),
              ensure_ascii=False, indent=2)
    json.dump({str(k): {"iss": [{**e, "epoch": str(e["epoch"]), "date": str(e["date"])}
                                for e in v["iss_events"]],
                        "tiangong": [{**e, "epoch": str(e["epoch"]), "date": str(e["date"])}
                                     for e in v["tiangong_events"]]}
               for k, v in report.items()},
              open(OUT / "tle_detected_events.json", "w", encoding="utf-8"),
              ensure_ascii=False, indent=2)

    if args.emit_rdf:
        from repair_pipeline import map_and_validate
        best = args.best_thr or 0.25
        for norad, name, key in (("25544", "ISS", "iss_events"),
                                 ("48274", "TIANGONG", "tiangong_events")):
            evs = report[best][key]
            fx = to_extraction(evs, norad, name)
            r = map_and_validate(json.loads(json.dumps(fx)), f"tle_{norad}")
            print(f"\n[RDF] {name}({norad}) 阈值{best}: {len(fx['events'])} 事件, "
                  f"triples={r.get('triples')}, 违规={r.get('n_violations')}, "
                  f"formal_ran={r.get('formal_ran')}")
            if r.get("violations_by_shape"):
                print("  违规分布:", r["violations_by_shape"])
            json.dump(fx, open(OUT / f"tle_maneuvers_{norad}.json", "w", encoding="utf-8"),
                      ensure_ascii=False, indent=2)
            json.dump(r, open(OUT / f"tle_maneuvers_{norad}_validation.json", "w",
                              encoding="utf-8"), ensure_ascii=False, indent=2, default=str)
    return 0


if __name__ == "__main__":
    sys.exit(main())
