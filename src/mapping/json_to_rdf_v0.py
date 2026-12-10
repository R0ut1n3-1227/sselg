#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
json_to_rdf_v0.py — LLM 抽取 JSON → RDF 映射器（v0，刻意不做 L1/L2 修复）

论文二 Batch 2 任务 4。将 A/B 两组抽取结果映射为 TC-SSSAO 实例图：
  * 稳定 IRI（https://w3id.org/tc-sssao/inst/<text_id>/<local_id>），严禁空白节点；
  * SSAData 溯源：每个事件自动铸造一个数据个体（风险类事件→AssessmentData，
    其余→ObservationData），事件以 detectedFromData/supportedByData 连接，
    证据原文写入 rdfs:comment；
  * 刻意不做修复：缺失必需槽位留空、类型转换失败保留原始字符串字面量、
    未知类/属性跳过并计数——违规本身就是 A/B 对照的测量对象。

用法：
  python src/mapping/json_to_rdf_v0.py --extraction FILE.json --text-id ID --out FILE.ttl
  python src/mapping/json_to_rdf_v0.py --extraction-dir DIR --out-dir DIR
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path

from rdflib import Graph, Namespace, URIRef, Literal
from rdflib.namespace import RDF, RDFS, XSD
import isodate

TC = Namespace("https://w3id.org/tc-sssao#")
INST = Namespace("https://w3id.org/tc-sssao/inst/")

XSD_MAP = {
    "float": XSD.float, "double": XSD.double, "integer": XSD.integer,
    "int": XSD.integer, "string": XSD.string, "dateTime": XSD.dateTime,
    "duration": XSD.duration, "boolean": XSD.boolean,
}
RISK_CLASSES = {"CollisionRiskEvent", "DebrisRiskEvent", "ApproachEvent"}
# schema_summary 只展开了叶子类；LLM 可能输出合法的中间类，予以放行
EXTRA_KNOWN_CLASSES = {"SpaceDebris", "Spacecraft", "ArtificialSpaceObject",
                       "SpaceObject", "SpaceEvent", "CausalAssertion"}
SAFE_RE = re.compile(r"[^A-Za-z0-9_.-]+")
# SATCAT 链接个体的全局确定性 local_id（跨文档同 IRI，实体链接核心）
GLOBAL_LINKED_RE = re.compile(r"^(obj|orbit)_norad_\d+$")


def safe_id(s: str) -> str:
    s = SAFE_RE.sub("_", str(s).strip())
    return s.strip("_") or "unnamed"


class Mapper:
    def __init__(self, summary: dict):
        self.known_classes = set(summary["classes"].keys()) | EXTRA_KNOWN_CLASSES
        # 全局属性表：属性名 -> {kind, range}（取首次出现；同名属性各域定义一致）
        self.prop_table = {}
        for info in summary["classes"].values():
            for f in info["fields"]:
                self.prop_table.setdefault(f["name"], {"kind": f["kind"], "range": f["range"]})
        self.stats = Counter()

    def iri(self, text_id: str, local_id: str) -> URIRef:
        if GLOBAL_LINKED_RE.match(str(local_id)):
            return INST[safe_id(local_id)]  # 全局链接个体：不带 text_id，跨文档同 IRI
        return INST[f"{safe_id(text_id)}/{safe_id(local_id)}"]

    def map(self, extraction: dict, text_id: str) -> Graph:
        g = Graph()
        g.bind("tc", TC)
        g.bind("inst", INST)
        nodes = {}  # local_id -> URIRef

        def declare(item, category):
            cls = item.get("class") or item.get("type") or ""
            lid = item.get("local_id") or item.get("id") or item.get("name")
            if not lid:
                self.stats[f"{category}_missing_local_id"] += 1
                return None, None
            node = self.iri(text_id, lid)
            nodes[str(lid)] = node
            if cls not in self.known_classes:
                self.stats[f"{category}_unknown_class"] += 1
                self.stats[f"unknown_class:{cls}"] += 1
                return node, None  # 不修复：保留节点但不打类型
            g.add((node, RDF.type, TC[cls]))
            self.stats[f"{category}_typed:{cls}"] += 1
            return node, cls

        def fill_slots(node, cls, slots, category):
            for pname, raw in (slots or {}).items():
                if raw is None or raw == "" or raw == []:
                    continue
                meta = self.prop_table.get(pname)
                if meta is None:
                    self.stats[f"unknown_slot:{pname}"] += 1
                    continue
                values = raw if isinstance(raw, list) else [raw]
                for v in values:
                    if isinstance(v, dict):
                        v = v.get("local_id") or v.get("id") or v.get("name")
                        if v is None:
                            continue
                    if meta["kind"] == "object":
                        ref = nodes.get(str(v)) or self.iri(text_id, v)  # 未声明引用→ stub IRI（不打类型）
                        nodes.setdefault(str(v), ref)
                        g.add((node, TC[pname], ref))
                    else:
                        rng = meta["range"][0] if meta["range"] else "string"
                        xsd_t = XSD_MAP.get(rng, XSD.string)
                        try:
                            if xsd_t == XSD.float:
                                lit = Literal(float(v), datatype=XSD.float)
                            elif xsd_t == XSD.integer:
                                lit = Literal(int(v), datatype=XSD.integer)
                            elif xsd_t == XSD.boolean:
                                lit = Literal(str(v).lower() in ("true", "1", "yes"), datatype=XSD.boolean)
                            elif xsd_t == XSD.dateTime:
                                isodate.parse_datetime(str(v))  # 词法探测，非法即抛
                                lit = Literal(str(v), datatype=XSD.dateTime)
                            elif xsd_t == XSD.duration:
                                isodate.parse_duration(str(v))
                                lit = Literal(str(v), datatype=XSD.duration)
                            else:
                                lit = Literal(str(v), datatype=xsd_t)
                        except Exception:  # noqa: BLE001 — 任何词法/类型失败都不修复
                            self.stats["coercion_failure"] += 1
                            self.stats[f"coercion_failure:{pname}"] += 1
                            lit = Literal(str(v))  # 不修复：保留原始字符串
                        g.add((node, TC[pname], lit))

        # 1) 实体（先声明，供事件槽位引用）
        for ent in extraction.get("entities", []) or []:
            node, cls = declare(ent, "entity")
            if node is not None and cls:
                fill_slots(node, cls, ent.get("slots"), "entity")
        # 2) 事件
        event_nodes = {}
        for ev in extraction.get("events", []) or []:
            node, cls = declare(ev, "event")
            if node is None:
                continue
            if cls:
                fill_slots(node, cls, ev.get("slots"), "event")
                # Batch 9 Condition C：OrbitManeuverEvent 双属性兼容映射——
                # 训练口径对齐为 involvesObject 后，R3 规则输入（affectsObject）
                # 在 RDF 映射层同步补齐（与 repair_pipeline prefill 等价的兜底）
                if cls == "OrbitManeuverEvent":
                    slots = ev.get("slots") or {}
                    inv = slots.get("involvesObject")
                    aff = slots.get("affectsObject")
                    inv_vals = ([inv] if not isinstance(inv, list) else inv) if inv else []
                    aff_vals = ([aff] if not isinstance(aff, list) else aff) if aff else []
                    if inv_vals and not aff_vals:
                        for v in inv_vals:
                            if isinstance(v, dict):
                                v = v.get("local_id") or v.get("id") or v.get("name")
                            if v is None:
                                continue
                            ref = nodes.get(str(v)) or self.iri(text_id, v)
                            nodes.setdefault(str(v), ref)
                            g.add((node, TC["affectsObject"], ref))
                        self.stats["dual_map:involvesObject->affectsObject"] += 1
                event_nodes[node] = (cls, ev)
        # 3) SSAData 溯源个体（R13 要求 ObservationData 证据：所有事件铸观测数据；
        #    风险类事件额外铸 AssessmentData 评估数据经 supportedByData 挂载）
        for node, (cls, ev) in event_nodes.items():
            dnode = self.iri(text_id, f"data_{node.split('/')[-1]}")
            g.add((dnode, RDF.type, TC.ObservationData))
            g.add((dnode, TC.hasDataID, Literal(f"{text_id}/{node.split('/')[-1]}/provenance", datatype=XSD.string)))
            g.add((dnode, TC.hasDataSource, Literal(text_id, datatype=XSD.string)))
            quote = ev.get("evidence_quote") or ev.get("evidence")
            if quote:
                g.add((dnode, RDFS.comment, Literal(str(quote)[:500], datatype=XSD.string)))
            g.add((node, TC.detectedFromData, dnode))
            self.stats["provenance:ObservationData"] += 1
            if cls in RISK_CLASSES:
                anode = self.iri(text_id, f"assess_{node.split('/')[-1]}")
                g.add((anode, RDF.type, TC.AssessmentData))
                g.add((anode, TC.hasDataID, Literal(f"{text_id}/{node.split('/')[-1]}/assessment", datatype=XSD.string)))
                g.add((anode, TC.hasDataSource, Literal(text_id, datatype=XSD.string)))
                if quote:
                    g.add((anode, RDFS.comment, Literal(str(quote)[:500], datatype=XSD.string)))
                g.add((node, TC.supportedByData, anode))
                self.stats["provenance:AssessmentData"] += 1
            else:
                g.add((node, TC.supportedByData, dnode))
        # 4) 因果断言（证据：优先自身 quote 铸数据个体，其次原因事件的数据个体）
        for ca in extraction.get("causal_assertions", []) or extraction.get("causals", []) or []:
            node, cls = declare(ca, "causal")
            if node is None or cls is None:
                continue
            slots = dict(ca.get("slots") or {})
            cause = ca.get("cause") or slots.pop("hasCause", None)
            effect = ca.get("effect") or slots.pop("hasEffect", None)
            for pname, ref in (("hasCause", cause), ("hasEffect", effect)):
                if ref is None:
                    continue  # 不修复：缺失即缺失（P22-P24 会捕获）
                ref_id = ref.get("local_id") if isinstance(ref, dict) else ref
                g.add((node, TC[pname], nodes.get(str(ref_id)) or self.iri(text_id, ref_id)))
            fill_slots(node, cls, slots, "causal")
            quote = ca.get("evidence_quote") or ca.get("evidence")
            ev_ref = None
            if quote:
                dnode = self.iri(text_id, f"data_{node.split('/')[-1]}")
                g.add((dnode, RDF.type, TC.AssessmentData))
                g.add((dnode, TC.hasDataID, Literal(f"{text_id}/{node.split('/')[-1]}/evidence", datatype=XSD.string)))
                g.add((dnode, TC.hasDataSource, Literal(text_id, datatype=XSD.string)))
                g.add((dnode, RDFS.comment, Literal(str(quote)[:500], datatype=XSD.string)))
                ev_ref = dnode
            elif cause is not None:
                cid = cause.get("local_id") if isinstance(cause, dict) else cause
                cand = self.iri(text_id, f"data_{safe_id(cid)}")
                if (cand, RDF.type, None) in g:
                    ev_ref = cand
            if ev_ref is not None:
                g.add((node, TC.hasCausalEvidence, ev_ref))
            else:
                self.stats["causal_no_evidence"] += 1  # 不修复：留给 P22 捕获
        return g


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--summary", default=str(Path(__file__).resolve().parents[2] / "outputs" / "compiler" / "schema_summary.json"))
    ap.add_argument("--extraction")
    ap.add_argument("--extraction-dir")
    ap.add_argument("--text-id")
    ap.add_argument("--out")
    ap.add_argument("--out-dir")
    args = ap.parse_args()

    summary = json.load(open(args.summary))
    mapper = Mapper(summary)

    jobs = []
    if args.extraction:
        jobs.append((Path(args.extraction), args.text_id or Path(args.extraction).stem, Path(args.out) if args.out else None))
    if args.extraction_dir:
        out_dir = Path(args.out_dir or args.extraction_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        for f in sorted(Path(args.extraction_dir).glob("*.json")):
            jobs.append((f, f.stem, out_dir / f"{f.stem}.ttl"))

    all_stats = Counter()
    for path, text_id, out in jobs:
        extraction = json.load(open(path))
        g = mapper.map(extraction, text_id)
        if out:
            out.parent.mkdir(parents=True, exist_ok=True)
            g.serialize(out.as_posix(), format="turtle")
        all_stats.update(mapper.stats)
        print(f"[map] {text_id}: {len(g)} 三元组 -> {out or '(内存)'}")
        mapper.stats.clear()
    if all_stats:
        print("[map] 统计:", json.dumps(dict(all_stats.most_common(20)), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
