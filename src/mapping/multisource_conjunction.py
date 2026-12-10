#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
multisource_conjunction.py — Batch 6.8 任务 4：真实 TLE+SGP4 多源交会筛查与 R3/R4 触发

对 ISS(25544) 与同窗碎片（35114 FY-1C DEB / 52960 FREGAT DEB / 46477 H-2A DEB）
在 ODQN 报道的 ISS 规避机动日前后 ±15 天用 sgp4 外推，60s 粗扫 + 1s 精化求
最近接近时刻(TCA)与最小相对距离；对最小距离 < 200 km 的真实接近构造
ApproachEvent，与 TLE 检出机动(任务3) + ODQN 文本风险评估串成
OrbitManeuverEvent →(R3) ApproachEvent →(R4) CollisionRiskEvent 子图，
送正式入口验证 causesEvent 物化。绝不伪造：所有距离/时刻来自真实外推，
达不到接近阈值的目标对如实报告。
"""
import csv
import json
import sys
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src" / "shacl_loop"))
sys.path.insert(0, str(ROOT / "src" / "mapping"))

from sgp4.api import Satrec, jday  # noqa: E402
import numpy as np  # noqa: E402

TLE_DIR = ROOT / "data" / "raw" / "tle"
OUT = ROOT / "outputs" / "multisource"
OUT.mkdir(parents=True, exist_ok=True)

DEBRIS = {"35114": "FENGYUN 1C DEB", "52960": "FREGAT DEB", "46477": "TBA(H-2A DEB)"}
APPROACH_KM = 200.0  # 构造 ApproachEvent 的真实距离上限（TLE+SGP4 误差公里级）


def load_tles(norad):
    """返回 [(epoch, l1, l2)]，ISS 跨两个文件。"""
    files = [TLE_DIR / "iss_25544_2018_2021.csv", TLE_DIR / "iss_25544_2022_2025.csv",
             TLE_DIR / "key_targets_2020_2025.csv"]
    out = []
    for f in files:
        for r in csv.DictReader(open(f, encoding="utf-8")):
            if r.get("NORAD_CAT_ID") == norad:
                out.append((datetime.fromisoformat(r["EPOCH"].replace("Z", "")),
                            r["TLE_LINE1"], r["TLE_LINE2"]))
    return sorted(out)


def nearest_tle(tles, when):
    return min(tles, key=lambda t: abs((t[0] - when).total_seconds()))


def screen_pair(iss_tles, deb_tles, center: datetime, half_days=15,
                coarse_s=60, fine_s=1):
    """±half_days 窗口：中心 TLE 外推，粗扫找 TCA 再精化。返回 dict 或 None(窗外)。"""
    t0, t1 = center - timedelta(days=half_days), center + timedelta(days=half_days)
    e_iss = nearest_tle(iss_tles, center)
    e_deb = nearest_tle(deb_tles, center)
    # 外推可用性：TLE 历元距窗口边缘不超过 40 天（SGP4 精度约束，如实记录）
    sat_i = Satrec.twoline2rv(e_iss[1], e_iss[2])
    sat_d = Satrec.twoline2rv(e_deb[1], e_deb[2])

    def dist_at(dt):
        jd, fr = jday(dt.year, dt.month, dt.day, dt.hour, dt.minute,
                      dt.second + dt.microsecond / 1e6)
        ei, ri, _vi = sat_i.sgp4(jd, fr)   # sgp4 返回 (error, position_km, velocity)
        ed, rd, _vd = sat_d.sgp4(jd, fr)
        if ei or ed:
            return None
        return float(np.linalg.norm(np.array(ri) - np.array(rd)))

    n = int(2 * half_days * 86400 / coarse_s)
    best = (None, float("inf"))
    t = t0
    for k in range(n + 1):
        dt = t0 + timedelta(seconds=k * coarse_s)
        d = dist_at(dt)
        if d is not None and d < best[1]:
            best = (dt, d)
        t = dt
    if best[0] is None:
        return None
    # 精化 ±coarse_s
    ft0 = best[0] - timedelta(seconds=coarse_s)
    for k in range(int(2 * coarse_s / fine_s) + 1):
        dt = ft0 + timedelta(seconds=k * fine_s)
        d = dist_at(dt)
        if d is not None and d < best[1]:
            best = (dt, d)
    return {"tca": best[0].strftime("%Y-%m-%dT%H:%M:%SZ"),
            "min_dist_km": round(best[1], 2),
            "iss_tle_epoch": e_iss[0].strftime("%Y-%m-%dT%H:%M:%SZ"),
            "deb_tle_epoch": e_deb[0].strftime("%Y-%m-%dT%H:%M:%SZ"),
            "window": [t0.strftime("%Y-%m-%d"), t1.strftime("%Y-%m-%d")]}


def main():
    pdam = json.load(open(ROOT / "data" / "processed" / "iss_odqn_pdam_dates.json"))["exact"]
    pdam_dates = [datetime.fromisoformat(p["date"]) for p in pdam]
    iss_tles = load_tles("25544")
    print(f"ISS TLE {len(iss_tles)} 条")

    results = []
    for norad, name in DEBRIS.items():
        dts = load_tles(norad)
        if not dts:
            print(f"{norad} {name}: 无 TLE"); continue
        lo, hi = dts[0][0], dts[-1][0]
        print(f"{norad} {name}: TLE {len(dts)} 条 ({lo.date()}~{hi.date()})")
        for c in pdam_dates:
            if not (lo - timedelta(days=40) <= c <= hi + timedelta(days=5)):
                continue
            r = screen_pair(iss_tles, dts, c)
            if r is None:
                print(f"  窗口 {c.date()}: 外推失败（SGP4 发散）")
                continue
            r.update({"debris": norad, "debris_name": name, "pdam_center": str(c.date()),
                      "is_approach": r["min_dist_km"] < APPROACH_KM})
            results.append(r)
            print(f"  PDAM {c.date()} 窗: TCA {r['tca']} min_dist {r['min_dist_km']} km "
                  f"{'→ ApproachEvent' if r['is_approach'] else '(未达接近阈值)'}")

    json.dump(results, open(OUT / "conjunction_screen.json", "w", encoding="utf-8"),
              ensure_ascii=False, indent=2)
    print(f"\n-> {OUT/'conjunction_screen.json'} 共 {len(results)} 窗")
    return 0


if __name__ == "__main__":
    sys.exit(main())
