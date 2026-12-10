#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
satcat_linker.py — Batch 4 任务 2：基于 CelesTrak SATCAT 的实体链接器

数据源：data/raw/celestrak/satcat_full.csv（71,464 条，NORAD 1–101513，
发射日期 1957-10-04 → 2026-11-25；2026-11-27 断点续传补齐）。
早期部分版 satcat_partial.csv（63,124 条至 2025-02-27）保留作回退。

功能：
  1. 标准化空间目标索引：NORAD_CAT_ID / COSPAR OBJECT_ID / OBJECT_NAME 规范化
     / 高频别名映射（CZ-6A、ISS、Fengyun-1C、Iridium 33、Cosmos 系列、Resurs P1 等）；
  2. 链接成功 → 全局确定性 local_id `obj_norad_{norad}`（映射层铸
     inst/obj_norad_{norad} 全局 IRI，跨文档同个体）；按 OBJECT_TYPE 校正
     SpaceObject 子类（PAY→Payload、R/B→RocketBody、DEB→SpaceDebris）；
  3. 用 APOGEE/PERIGEE/PERIOD/INCLINATION 构造真实 Orbit 个体
     （LEO→LowEarthOrbit，其余→Orbit/EarthOrbit；hasOrbitType + hasOrbitalPeriod），
     hasOrbit 绑定到目标——以真实编目数据自然满足 R16，替代 L1 占位轨道。

轨道分型规则（APOGEE/PERIGEE km）：
  两者均 <2000 → LEO（95°≤倾角≤105° 标注 SSO）；均 ≥2000 且 |h−35786|<500 → GEO；
  均 ≥2000（非 GEO）→ MEO；近地点 <2000 ≤ 远地点 → HEO。
"""
from __future__ import annotations

import csv
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SATCAT = ROOT / "data" / "raw" / "celestrak" / "satcat_full.csv"
if not SATCAT.exists():
    SATCAT = ROOT / "data" / "raw" / "celestrak" / "satcat_partial.csv"

# SpaceObject 族（可链接类）；Orbit/传感器/措施不链接
LINKABLE_CLASSES = {"SpaceObject", "Satellite", "Payload", "RocketBody",
                    "RocketDebris", "SpaceDebris", "Spacecraft"}
OBJ_TYPE_MAP = {"PAY": "Payload", "R/B": "RocketBody", "DEB": "SpaceDebris"}

# 高频别名 → SATCAT OBJECT_NAME 规范化形（或 NORAD）
ALIASES = {
    "cz-6a": "CZ-6A R/B", "cz-6a upper stage": "CZ-6A R/B", "long march 6a": "CZ-6A R/B",
    "long march 6a upper stage": "CZ-6A R/B", "cz-6a r/b": "CZ-6A R/B",
    "iss": "ISS (ZARYA)", "international space station": "ISS (ZARYA)",
    "fengyun-1c": "FENGYUN 1C", "fy-1c": "FENGYUN 1C", "fengyun 1c": "FENGYUN 1C",
    "iridium 33": "IRIDIUM 33",
    "cosmos 1408": "COSMOS 1408", "cosmos-1408": "COSMOS 1408", "kosmos 1408": "COSMOS 1408",
    "cosmos 2251": "COSMOS 2251", "cosmos-2251": "COSMOS 2251", "kosmos 2251": "COSMOS 2251",
    "resurs p1": "RESURS-P 1", "resurs-p1": "RESURS-P 1", "resurs-p 1": "RESURS-P 1",
    "dmsp 5d-2 f8": "DMSP 5D-2 F8", "dmsp-f8": "DMSP 5D-2 F8", "dmsp f8": "DMSP 5D-2 F8",
    "dmsp 5d-2 f13": "DMSP 5D-2 F13 (USA 109)", "dmsp-f13": "DMSP 5D-2 F13 (USA 109)",
    "dmsp f13": "DMSP 5D-2 F13 (USA 109)",
    "intelsat 33e": "INTELSAT 33E", "is-33e": "INTELSAT 33E",
    "noaa-19": "NOAA 19", "noaa 19": "NOAA 19",
    "microsat-r": "MICROSAT-R", "mission shakti": "MICROSAT-R",
    "cosmos 2499": "COSMOS 2499", "cosmos 2542": "COSMOS 2542", "cosmos 2543": "COSMOS 2543",
    "vespa": "AVUM DEB [ADAPTOR]", "sl-16 r/b": "SL-16 R/B", "sl-8 r/b": "SL-8 R/B",
}

COSPAR_RE = re.compile(r"^\d{4}-\d{3}[A-Z]{0,3}$")
NORAD_RE = re.compile(r"^\d{1,6}$")
GEO_ALT, GEO_TOL = 35786.0, 500.0


def norm_name(s: str) -> str:
    s = str(s).strip().upper()
    s = re.sub(r"\s+", " ", s)
    return s


class SatcatIndex:
    def __init__(self, path: Path = SATCAT):
        self.by_norad: dict[int, dict] = {}
        self.by_cospar: dict[str, dict] = {}
        self.by_name: dict[str, dict] = {}
        self.name_count: dict[str, int] = {}
        n = 0
        with open(path, newline="", encoding="utf-8", errors="replace") as f:
            for row in csv.DictReader(f):
                try:
                    norad = int(row["NORAD_CAT_ID"])
                except (ValueError, KeyError):
                    continue
                self.by_norad[norad] = row
                cos = (row.get("OBJECT_ID") or "").strip()
                if cos:
                    self.by_cospar[cos.upper()] = row
                nm = norm_name(row.get("OBJECT_NAME") or "")
                if nm:
                    self.by_name.setdefault(nm, row)
                    self.name_count[nm] = self.name_count.get(nm, 0) + 1
                    # 括号别名注册："SHENZHOU-24 (SZ-24)" 同时登记 "shenzhou-24"
                    # 与括号内名（查询侧 mention 无括号时也能命中）
                    base = re.sub(r"\s*\([^)]*\)\s*", " ", nm).strip()
                    inner = " ".join(re.findall(r"\(([^)]*)\)", nm)).strip()
                    for alt in {base, inner} - {nm, ""}:
                        self.by_name.setdefault(alt, row)
                        self.name_count[alt] = self.name_count.get(alt, 0) + 1
                n += 1
        self.n_rows = n

    def lookup(self, mention: str) -> tuple[dict | None, str]:
        """返回 (row, method)；method ∈ norad/cospar/name/alias/miss。"""
        m = str(mention).strip()
        if not m:
            return None, "miss"
        if NORAD_RE.match(m):
            row = self.by_norad.get(int(m))
            if row:
                return row, "norad"
        mu = m.upper()
        if COSPAR_RE.match(mu):
            row = self.by_cospar.get(mu)
            if row:
                return row, "cospar"
        # 名称内嵌 COSPAR（如 "CZ-6A (2022-151B)"、碎片长描述中的 1995-015FU）
        for tok in re.findall(r"\d{4}-\d{3}[A-Z]{0,3}", mu):
            row = self.by_cospar.get(tok)
            if row:
                return row, "cospar"
        # 候选名：原名 → 去尾括号 → 括号内缩写（如 "(ISS)"）→ C 编号展开
        cands = [mu]
        stripped = re.sub(r"\s*\([^)]*\)\s*$", "", mu).strip()
        if stripped and stripped != mu:
            cands.append(stripped)
        cands += [t.strip() for t in re.findall(r"\(([^)]*)\)", mu) if t.strip()]
        for cand in list(cands):
            mm = re.match(r"^C(\d{2,5})$", cand)
            if mm:
                cands.append(f"COSMOS {mm.group(1)}")
                cands.append(f"KOSMOS {mm.group(1)}")
        for cand in cands:
            nm = norm_name(cand)
            if self.name_count.get(nm, 0) <= 1:
                row = self.by_name.get(nm)
                if row:
                    return row, "name"
            # 名称路径歧义（如 ISS 基名对应 5 个舱段）不阻断别名回退：
            # 别名表指向唯一规范名（iss → ISS (ZARYA)）
            alias = ALIASES.get(cand.lower())
            if alias:
                an = norm_name(alias)
                if self.name_count.get(an, 0) > 1:
                    continue  # 别名指向歧义名（如 CZ-6A R/B 多飞行），拒链
                row = self.by_name.get(an)
                if row:
                    return row, "alias"
        return None, "miss"


def orbit_from_row(row: dict) -> dict:
    """SATCAT 行 → 真实轨道个体描述。"""
    def f(key):
        try:
            return float(row.get(key) or "")
        except ValueError:
            return None
    apo, per, inc, period = f("APOGEE"), f("PERIGEE"), f("INCLINATION"), f("PERIOD")
    otype = None
    if apo is not None and per is not None:
        lo, hi = min(apo, per), max(apo, per)
        if hi < 2000:
            otype = "SSO" if (inc is not None and 95 <= inc <= 105) else "LEO"
        elif abs(lo - GEO_ALT) < GEO_TOL and abs(hi - GEO_ALT) < GEO_TOL:
            otype = "GEO"
        elif lo < 2000 <= hi:
            otype = "HEO"
        else:
            otype = "MEO"
    cls = "LowEarthOrbit" if otype in ("LEO", "SSO") else ("EarthOrbit" if otype else "Orbit")
    slots = {}
    if otype:
        slots["hasOrbitType"] = otype
    if period:
        slots["hasOrbitalPeriod"] = round(period, 2)
    return {"class": cls, "slots": slots}


def link_extraction(ex: dict, idx: SatcatIndex) -> tuple[dict, list[dict]]:
    """对抽取 JSON 做实体链接 + 真实轨道补全。返回 (新 extraction, 链接明细)。"""
    entities = ex.get("entities", []) or []
    details = []
    id_map: dict[str, str] = {}
    new_entities: list[dict] = []
    orbit_cache: dict[int, dict] = {}   # norad -> orbit entity
    linked_ids: set[str] = set()

    for ent in entities:
        cls = ent.get("class") or ""
        lid = str(ent.get("local_id"))
        if cls not in LINKABLE_CLASSES:
            new_entities.append(ent)
            continue
        slots = ent.get("slots") or {}
        # hasObjectID 优先（精确标识），hasObjectName 兜底
        mention = slots.get("hasObjectID") or slots.get("hasObjectName") or lid
        row, method = idx.lookup(str(mention))
        if row is None and slots.get("hasObjectName") and slots.get("hasObjectName") != mention:
            row, method = idx.lookup(str(slots["hasObjectName"]))
            mention = slots["hasObjectName"] if row else mention
        if row is None:
            details.append({"mention": mention, "old_id": lid, "method": "miss",
                            "reason": "SATCAT 索引未命中（partial 截止 NORAD 63124/名称不规范/同名歧义）"})
            new_entities.append(ent)
            continue
        norad = int(row["NORAD_CAT_ID"])
        gid = f"obj_norad_{norad}"
        oid = f"orbit_norad_{norad}"
        id_map[lid] = gid
        if gid in linked_ids:  # 同页重复提及同一目标：合并
            details.append({"mention": mention, "old_id": lid, "method": method,
                            "norad": norad, "merged_into": gid})
            continue
        linked_ids.add(gid)
        new_cls = OBJ_TYPE_MAP.get((row.get("OBJECT_TYPE") or "").strip(), cls)
        # 碎片类保护：LLM 判为碎片的实体不得被 SATCAT 母星类型改写
        if cls in ("SpaceDebris", "RocketDebris") and new_cls not in ("SpaceDebris", "RocketDebris"):
            new_cls = cls
        new_slots = dict(slots)
        new_slots["hasObjectName"] = (row.get("OBJECT_NAME") or mention).strip()
        new_slots["hasObjectID"] = (row.get("OBJECT_ID") or "").strip() or new_slots.get("hasObjectID")
        new_slots["hasOrbit"] = oid
        orb = orbit_cache.get(norad)
        if orb is None:
            od = orbit_from_row(row)
            orb = {"local_id": oid, **od}
            orbit_cache[norad] = orb
            new_entities.append(orb)
        new_entities.append({"local_id": gid, "class": new_cls, "slots": new_slots,
                             "_linked": {"norad": norad, "method": method,
                                         "satcat_name": row.get("OBJECT_NAME"),
                                         "object_type": row.get("OBJECT_TYPE"),
                                         "launch_date": row.get("LAUNCH_DATE")}})
        details.append({"mention": mention, "old_id": lid, "method": method,
                        "norad": norad, "cospar": row.get("OBJECT_ID"),
                        "class": f"{cls}→{new_cls}" if new_cls != cls else cls,
                        "orbit": f"{orb['slots'].get('hasOrbitType', '?')}"
                                 f"/{orb['class']}"
                                 f"/T={orb['slots'].get('hasOrbitalPeriod', '?')}min",
                        "global_id": gid})

    # 引用重映射（事件/实体/因果中指向旧 local_id 的值）
    def remap(v):
        if isinstance(v, str):
            return id_map.get(v, v)
        if isinstance(v, list):
            return [id_map.get(str(x), x) for x in v]
        return v

    for ev in ex.get("events", []) or []:
        ev["slots"] = {k: remap(v) for k, v in (ev.get("slots") or {}).items()}
    for ent in new_entities:
        if "_linked" not in ent:
            ent["slots"] = {k: remap(v) for k, v in (ent.get("slots") or {}).items()}
    for c in ex.get("causal_assertions", []) or []:
        pass  # 因果两端是事件 id，不受实体链接影响

    # 清理：链接后不再被任何 hasOrbit 引用的 LLM 占位轨道
    referenced = {str((e.get("slots") or {}).get("hasOrbit"))
                  for e in new_entities if (e.get("slots") or {}).get("hasOrbit")}
    referenced |= {str(v) for e in ex.get("events", []) or []
                   for v in ([(e.get("slots") or {}).get("occursInOrbit")]
                             if not isinstance((e.get("slots") or {}).get("occursInOrbit"), list)
                             else (e.get("slots") or {}).get("occursInOrbit") or []) if v}
    pruned = [e for e in new_entities
              if not (e.get("class") in ("Orbit", "EarthOrbit", "LowEarthOrbit")
                      and str(e.get("local_id")) not in referenced
                      and not str(e.get("local_id")).startswith("orbit_norad_"))]
    n_pruned = len(new_entities) - len(pruned)
    if n_pruned:
        details.append({"mention": f"(清理未引用占位轨道 ×{n_pruned})", "method": "prune"})

    out = dict(ex)
    out["entities"] = pruned
    return out, details


def main() -> int:
    """Batch 3 的 28 页 36 个实体上实测。"""
    idx = SatcatIndex()
    print(f"[linker] SATCAT 索引: {idx.n_rows} 行, norad={len(idx.by_norad)}, "
          f"cospar={len(idx.by_cospar)}, name={len(idx.by_name)}, 别名={len(ALIASES)}")
    from collections import Counter
    method_c = Counter()
    all_details = []
    n_ent = 0
    for f in sorted((ROOT / "outputs" / "pilot_exp_v1" / "extractions").glob("*.json")):
        d = json.load(open(f))
        ex = d["extraction"]
        ents = [e for e in ex.get("entities", []) if e.get("class") in LINKABLE_CLASSES]
        n_ent += len(ents)
        _linked, details = link_extraction(json.loads(json.dumps(ex)), idx)
        for det in details:
            det["page"] = d["text_id"]
            if det.get("method") != "prune":
                method_c[det["method"]] += 1
            all_details.append(det)
    print(f"[linker] 28 页可链接实体 {n_ent} 个；命中分布: {dict(method_c)}")
    n_hit = sum(v for k, v in method_c.items() if k != "miss")
    print(f"[linker] 命中率: {n_hit}/{n_ent} = {100*n_hit/max(n_ent,1):.1f}%")
    print("\n| # | 页 | 原提及名 | 方法 | NORAD | COSPAR | 类校正 | 轨道 |")
    print("|---|---|---|---|---|---|---|---|")
    for i, det in enumerate([d for d in all_details if d.get("method") != "prune"][:20]):
        print(f"| {i+1} | {det.get('page','')} | {det.get('mention','')} | {det['method']} "
              f"| {det.get('norad','—')} | {det.get('cospar','—')} | {det.get('class','—')} "
              f"| {det.get('orbit', det.get('reason','—'))} |")
    json.dump({"n_entities": n_ent, "method_counts": dict(method_c),
               "hit_rate": n_hit / max(n_ent, 1), "details": all_details},
              open(ROOT / "outputs" / "satcat_linker_pilot.json", "w"),
              ensure_ascii=False, indent=2)
    print(f"\n-> outputs/satcat_linker_pilot.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
