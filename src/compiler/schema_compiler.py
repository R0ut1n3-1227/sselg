#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
schema_compiler.py — TC-SSSAO 本体→抽取模式编译器（v0）

论文二 OC-TCKE + SS-ELG Batch 2 / 任务 3。
只读解析 TC-SSSAO/ 的标准化制品（本体 + 规则 + 5 个辅助约束文件），生成：

  outputs/compiler/compiled_schema.py      — Dataclass 代码式 Schema（可直接嵌入 LLM Prompt）
  outputs/compiler/extraction_scope_table1.md — 论文 Table 1（抽取范围与规则绑定表）初稿
  outputs/compiler/schema_summary.json     — 结构化元信息（供 json_to_rdf 映射器读取）

设计要点：
  * 7 个 SpaceEvent 叶子子类的字段 = 沿类层级继承的 ObjectProperty/DatatypeProperty
    （按 domain 归属）+ OWL Restriction（someValuesFrom=存在性必需、allValuesFrom、
    hasValue、cardinality）+ SHACL 约束（minCount/maxCount/sh:in/datatype）；
  * 规则关键槽位：解析每条规则的 onto:inputProperties，在对应类的字段上打
    [RULE-CRITICAL: Rx/By] 标记；
  * 负向约束提示：SensorDisjointShape、ThreatRiskRelationMisuseShape、
    ObservationEventDataPropertyMisuseShape、primary!=secondary、R9 因果时序、
    R18 环境等级枚举，注入相关类 docstring。

用法：  python src/compiler/schema_compiler.py [--proj-root PATH]
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

from rdflib import Graph, Namespace, RDF, RDFS, OWL, XSD, URIRef, Literal
from rdflib.collection import Collection

TC = Namespace("https://w3id.org/tc-sssao#")
SH = Namespace("http://www.w3.org/ns/shacl#")

EVENT_LEAVES = [
    "OrbitManeuverEvent", "FragmentationEvent", "DetectionEvent", "TrackingEvent",
    "ApproachEvent", "CollisionRiskEvent", "DebrisRiskEvent",
]
CAUSAL_LEAVES = [
    "DirectCausalAssertion", "IndirectCausalAssertion", "PromotingCausalAssertion",
    "InhibitingCausalAssertion", "MultiCauseAssertion",
]
ENTITY_ROOTS = ["SpaceObject", "Orbit", "ObservationSystem", "Sensor",
                "ResponseMeasure", "SituationState", "StateTransition",
                "SSAData", "SecurityThreat", "SecurityRisk"]

RULE_ID_RE = re.compile(r"^\s*(R\d{1,2}|B\d)\s*[：:]")

XSD_TO_PY = {
    "string": "str", "float": "float", "double": "float", "integer": "int",
    "int": "int", "dateTime": "str", "duration": "str", "boolean": "bool",
}


def ln(u) -> str:
    return str(u).split("#")[-1].split("/")[-1]


class OntologyModel:
    """解析 OWL 本体：类层级、属性、Restriction。"""

    def __init__(self, path: Path):
        self.g = Graph().parse(path.as_posix(), format="xml")
        self.parents = defaultdict(set)      # child -> {parent}
        self.children = defaultdict(set)     # parent -> {child}
        for c, p in self.g.subject_objects(RDFS.subClassOf):
            if isinstance(p, URIRef) and str(p).startswith(str(TC)):
                self.parents[ln(c)].add(ln(p))
                self.children[ln(p)].add(ln(c))
        # 属性：name -> {kind, domain:set, range:set}
        self.props = {}
        for kind, typ in (("object", OWL.ObjectProperty), ("datatype", OWL.DatatypeProperty)):
            for p in set(self.g.subjects(RDF.type, typ)):
                self.props[ln(p)] = {
                    "kind": kind,
                    "domain": {ln(d) for d in self.g.objects(p, RDFS.domain) if isinstance(d, URIRef)},
                    "range": {ln(r) for r in self.g.objects(p, RDFS.range)},
                }
        # Restriction：class -> list of {prop, kind, value}
        self.restrictions = defaultdict(list)
        for cls in set(self.g.subjects(RDF.type, OWL.Class)):
            cname = ln(cls)
            for sup in self.g.objects(cls, RDFS.subClassOf):
                if (sup, RDF.type, OWL.Restriction) not in self.g:
                    continue
                prop = next(iter(self.g.objects(sup, OWL.onProperty)), None)
                if prop is None:
                    continue
                for kind in ("someValuesFrom", "allValuesFrom", "hasValue",
                             "cardinality", "minCardinality", "maxCardinality",
                             "qualifiedCardinality"):
                    v = next(iter(self.g.objects(sup, OWL[kind])), None)
                    if v is None:
                        continue
                    self.restrictions[cname].append({
                        "prop": ln(prop), "kind": kind,
                        "value": ln(v) if isinstance(v, URIRef) else (int(v) if isinstance(v, Literal) and v.datatype != XSD.string else str(v)),
                    })

    def ancestors(self, cls: str) -> list[str]:
        """全部祖先（含自身），拓扑序：自身在前。"""
        seen, order = set(), []
        def walk(c):
            if c in seen:
                return
            seen.add(c)
            order.append(c)
            for p in self.parents.get(c, ()):
                walk(p)
        walk(cls)
        return order

    def descendants(self, cls: str) -> set[str]:
        seen = set()
        def walk(c):
            for ch in self.children.get(c, ()):
                if ch not in seen:
                    seen.add(ch)
                    walk(ch)
        walk(cls)
        return seen

    def leaf_subclasses(self, root: str) -> list[str]:
        return sorted(c for c in self.descendants(root) if not self.children.get(c))

    def effective_properties(self, cls: str) -> dict[str, dict]:
        """类的全部可用属性：domain 为自身或祖先的属性 + 自身/祖先 Restriction 涉及属性。"""
        anc = set(self.ancestors(cls))
        out = {}
        for pname, meta in self.props.items():
            if meta["domain"] & anc:
                out[pname] = {**meta, "via": sorted(meta["domain"] & anc)}
        for c in self.ancestors(cls):
            for r in self.restrictions.get(c, []):
                if r["prop"] not in out:
                    out[r["prop"]] = {**self.props.get(r["prop"], {"kind": "unknown", "domain": set(), "range": set()}), "via": [c]}
        return out


class RulesModel:
    """解析规则文件：规则 ID、inputProperties、目标类、SHACL 属性约束。"""

    def __init__(self, paths: list[Path]):
        self.g = Graph()
        for p in paths:
            self.g.parse(p.as_posix(), format="turtle")
        self.rules = []           # {id, shape, target, inputs, comment, n_rule_construct}
        self.prop_shapes = defaultdict(list)   # targetClass -> [{path, minCount, maxCount, datatype, in, message, shape}]
        self.node_shapes = {}     # shape -> {target, comment}
        self._parse()

    def _parse(self):
        for shape in set(self.g.subjects(RDF.type, SH.NodeShape)):
            sname = ln(shape)
            targets = [ln(t) for t in self.g.objects(shape, SH.targetClass)]
            comment = str(next(iter(self.g.objects(shape, RDFS.comment)), ""))
            self.node_shapes[sname] = {"target": targets, "comment": comment}
            # 规则（含 onto:inputProperties 且注释以 R/B 编号开头）
            m = RULE_ID_RE.match(comment)
            inputs = set()
            for raw in self.g.objects(shape, TC.inputProperties):
                inputs |= {x.strip() for x in str(raw).split(",") if x.strip()}
            if m:
                self.rules.append({
                    "id": m.group(1), "shape": sname, "target": targets,
                    "inputs": sorted(inputs), "comment": comment,
                    "n_constructs": len(list(self.g.objects(shape, SH.rule))),
                })
            # 属性约束（sh:property 指向的 PropertyShape，含空白节点）
            for ps in self.g.objects(shape, SH.property):
                path = next(iter(self.g.objects(ps, SH.path)), None)
                if path is None:
                    continue
                in_vals = []
                for coll in self.g.objects(ps, SH["in"]):
                    try:
                        in_vals = [str(x) for x in Collection(self.g, coll)]
                    except Exception:
                        in_vals = [str(coll)]
                for t in targets or ["(无 targetClass)"]:
                    self.prop_shapes[t].append({
                        "path": ln(path),
                        "minCount": next((int(v) for v in self.g.objects(ps, SH.minCount)), None),
                        "maxCount": next((int(v) for v in self.g.objects(ps, SH.maxCount)), None),
                        "datatype": next((ln(v) for v in self.g.objects(ps, SH.datatype)), None),
                        "in": in_vals or None,
                        "message": str(next(iter(self.g.objects(ps, SH.message)), "")),
                        "shape": sname,
                    })

    def rule_tags_for(self, cls: str, ancestors: list[str]) -> dict[str, list[str]]:
        """字段 -> [规则标记]：目标类为 cls 或其祖先的规则，其 inputProperties 中的字段。"""
        tags = defaultdict(list)
        anc = set(ancestors)
        for r in self.rules:
            if set(r["target"]) & anc or not r["target"]:
                for p in r["inputs"]:
                    if p != "rdf:type":
                        tags[p].append(r["id"])
        return tags


def build_field(cls, pname, meta, onto: OntologyModel, rules: RulesModel, rule_tags):
    """组装单个字段的完整元数据。"""
    prop_meta = onto.props.get(pname, {"kind": "unknown", "domain": set(), "range": set()})
    f = {
        "name": pname,
        "kind": prop_meta["kind"],
        "range": sorted(prop_meta["range"]),
        "via": meta.get("via", []),
        "required": False,
        "required_by": [],
        "max_cardinality": None,
        "has_value": None,
        "shacl": [],
        "rule_critical": rule_tags.get(pname, []),
    }
    for c in onto.ancestors(cls):
        for r in onto.restrictions.get(c, []):
            if r["prop"] != pname:
                continue
            if r["kind"] == "someValuesFrom":
                f["required"] = True
                f["required_by"].append(f"OWL∃({c})")
            elif r["kind"] == "hasValue":
                f["has_value"] = r["value"]
                f["required"] = True
                f["required_by"].append(f"OWL hasValue({c})")
            elif r["kind"] in ("cardinality", "qualifiedCardinality"):
                f["required"] = True
                f["required_by"].append(f"OWL 基数={r['value']}({c})")
                f["max_cardinality"] = r["value"]
            elif r["kind"] in ("maxCardinality", "minCardinality"):
                if r["kind"] == "maxCardinality":
                    f["max_cardinality"] = r["value"]
                if r["kind"] == "minCardinality" and int(r["value"]) >= 1:
                    f["required"] = True
                    f["required_by"].append(f"OWL minCardinality({c})")
            elif r["kind"] == "allValuesFrom":
                f.setdefault("all_values_from", r["value"])
    for c in onto.ancestors(cls):  # 祖先类上的 SHACL 约束同样约束本类实例
        for sp in rules.prop_shapes.get(c, []):
            if sp["path"] == pname:
                f["shacl"].append(sp)
                if sp["minCount"] and sp["minCount"] >= 1:
                    f["required"] = True
                    f["required_by"].append(f"SHACL minCount({sp['shape']})")
                if sp["maxCount"]:
                    f["max_cardinality"] = sp["maxCount"]
    return f


def py_type(field) -> str:
    if field["kind"] == "object":
        return "Optional[List[str]]" if not field["max_cardinality"] == 1 else "Optional[str]"
    rng = field["range"][0] if field["range"] else "string"
    base = XSD_TO_PY.get(rng, "str")
    if field["max_cardinality"] == 1 or field["kind"] == "datatype":
        return f"Optional[{base}]"
    return f"Optional[List[{base}]]"


NEGATIVE_HINTS = {
    "Sensor": ["SensorDisjointShape：一个传感器不能同时属于两种感知机理类型（rdf:type 互斥）。"],
    "SecurityThreat": ["ThreatRiskRelationMisuseShape：SecurityThreat 不得使用风险专属关系 mitigatedBy（应使用 threatMitigatedBy）。"],
    "ObservationEvent": ["ObservationEventDataPropertyMisuseShape：ObservationEvent 不得使用数据专属属性 hasFeatureOfInterest（应使用 hasObservationResult/detectedFromData）。"],
    "SpatialRelationEvent": ["primary != secondary：hasPrimaryObject 与 hasSecondaryObject 必须为互异 IRI（P18）。"],
    "SpaceEvent": ["R9 因果时序：原因事件不得晚于结果事件（causesEvent 两端 hasOccurrenceTime 有序）。",
                   "R10/R11：因果关系不得双向、不得成环。"],
    "SpaceEnvironment": ["R18：hasEnvironmentLevel 取值限于 {正常, 异常, 严重}。"],
}


def gen_dataclass(cls, fields, onto, extra_doc, base="ExtractionBase"):
    lines = [f"@dataclass", f"class {cls}({base}):"]
    doc = [f'"""{cls} — 编译自 TC-SSSAO（继承链: {" < ".join(onto.ancestors(cls)[:4])}）']
    if extra_doc:
        doc.append("")
        doc.extend(f"  ⚠ {h}" for h in extra_doc)
    doc.append('"""')
    lines.append("\n".join(doc))
    if not fields:
        lines.append("    pass")
    for f in fields:
        t = py_type(f)
        tags = []
        if f["rule_critical"]:
            tags.append(f"[RULE-CRITICAL: {'/'.join(sorted(set(f['rule_critical']), key=lambda x: (x[0], int(x[1:]))))}]")
        if f["required"]:
            tags.append("[REQUIRED: " + ",".join(f["required_by"][:2]) + "]")
        if f["has_value"] is not None:
            tags.append(f"[FIXED={f['has_value']}]")
        if f["max_cardinality"] == 1:
            tags.append("[MAX 1]")
        for sp in f["shacl"]:
            if sp["in"]:
                tags.append(f"[ENUM: {'|'.join(sp['in'])}]")
        comment = "  # " + " ".join(tags) if tags else ""
        rng = "/".join(f["range"]) if f["range"] else ("IRI" if f["kind"] == "object" else "?")
        lines.append(f"    {f['name']}: {t} = None{comment}  # range: {rng}")
    return "\n".join(lines)


# =====================================================================
# v1：分视图紧凑编译（Batch 3 任务 1）
# =====================================================================

# 规则自动派生类：不进入抽取视图（由 R5-R8/B2/B3/B4 推理产生或系统挂载）
DERIVED_CLASSES = {
    "SituationState", "NormalSituationState", "AttentionSituationState",
    "WarningSituationState", "DangerousSituationState",
    "StateTransition", "RiskReductionTransition", "RiskEscalationTransition",
    "RecoveryTransition", "ThreatEscalationTransition",
    "SecurityThreat", "CyberThreat", "EnvironmentalThreat", "PhysicalThreat",
    "SecurityRisk", "CyberSecurityRisk", "CollisionRisk", "DebrisRisk",
    "SSAData", "ObservationData", "AssessmentData", "PredictionData", "TrackingData",
}

VIEW1_EVENT_CLASSES = EVENT_LEAVES
VIEW1_ENTITY_CLASSES = ["SpaceObject", "Satellite", "Payload", "RocketBody",
                        "RocketDebris", "SpaceDebris"]
VIEW1_ORBIT_CLASSES = ["Orbit", "EarthOrbit", "LowEarthOrbit"]  # v1.1: 子类入 summary 供 SATCAT 链接器铸造真实轨道
VIEW1_OBS_CLASSES = ["ObservationSystem", "Sensor", "GroundBasedSensor",
                     "OpticalSensor", "RadarSensor", "InfraredSensor",
                     "GroundStation", "SurveillanceSystem", "TrackingSystem"]
VIEW1_RESPONSE_CLASSES = ["ResponseMeasure", "AvoidanceMeasure",
                          "MitigationMeasure", "WarningMeasure"]
VIEW2_CLASSES = CAUSAL_LEAVES

# v1.1：规则派生关系谓词——由规则层（R1/R2 时序、R9-R12 因果物化、B3 状态链）
# 或 Stage-2 因果断言生成，Stage-1 严禁输出；从可填槽位清单彻底剔除。
RULE_DERIVED_PROPS = {"causesEvent", "precedesEvent", "followsEvent",
                      "overlapsWithEvent", "leadsToState", "indicatesThreat"}

ENTITY_SLOT_WHITELIST = {  # 实体/轨道/传感器/措施视图保留的槽位
    "hasObjectName", "hasObjectID", "hasOperatorName", "hasLaunchCountry",
    "hasMass", "hasSize", "hasOrbit", "hasMissionType",
    "hasOrbitType",  # 轨道根数(haveRAAN/hasMeanAnomaly 等)散文中不可得，不进 prompt 视图
    "hasSensorType", "hasObservationCapability", "generatesData",
    "respondsToEvent", "hasMeasureType", "hasResponseTime",
    "hasSystemType", "hasLocation",
}


# v1.2：类级互斥判定指引（渲染在类名后，解决 Detection/Tracking 边界混淆）
CLASS_HINTS_V1 = {
    "DetectionEvent": "首次发现/初次探测/新目标或碎片编目入库：discovered/detected/"
                      "identified/cataloged/added to catalog",
    "TrackingEvent": "持续跟踪/轨道监视/多弧段连续观测：tracked/monitored/"
                     "continuous tracking/regularly observed（与 DetectionEvent 互斥："
                     "首次入库用 Detection，持续监视用 Tracking）",
}


def render_view_v1(summary_classes: dict, rule_tags_fn, onto, rules,
                   event_classes, entity_groups: dict, title: str) -> str:
    """渲染单个视图为紧凑 prompt 文本。entity_groups: {组名: [类]}"""
    lines = [f"# {title}",
             "标记：[RC:Rx/By]=规则推理关键输入(缺失则规则不触发)；[REQ]=必需；IRI 槽位填对应个体的 local_id。",
             "派生关系 causesEvent/precedesEvent/followsEvent/overlapsWithEvent/leadsToState/indicatesThreat "
             "由规则层或 Stage-2 生成，Stage-1 严禁输出。"]
    # 事件公共槽位提取（所有事件类共有的同名同标记槽位只写一次）
    per_class = {}
    for cls in event_classes:
        info = summary_classes[cls]
        slots = [f for f in info["fields"]
                 if (f["rule_critical"] or (f["required"] and f["name"] in PROMPT_REQUIRED_WHITELIST_V1))
                 and f["name"] not in AUTO_MOUNTED_SLOTS
                 and f["name"] not in RULE_DERIVED_PROPS]  # v1.1 剔除派生谓词
        per_class[cls] = {f["name"]: f for f in slots}
    common_names = set.intersection(*[set(v) for v in per_class.values()]) if per_class else set()
    common = [per_class[event_classes[0]][n] for n in sorted(common_names)]
    lines.append("## 事件公共槽位（每个事件都应填写）：")
    lines.append("; ".join(_fmt_slot_v1(f) for f in common))
    lines.append("## 各事件类专属槽位：")
    for cls in event_classes:
        delta = [f for n, f in sorted(per_class[cls].items()) if n not in common_names]
        hint = f"（{CLASS_HINTS_V1[cls]}）" if cls in CLASS_HINTS_V1 else ""
        lines.append(f"■ {cls}{hint}: " + ("; ".join(_fmt_slot_v1(f) for f in delta) if delta else "（仅公共槽位）"))
    for group, classes in entity_groups.items():
        lines.append(f"## {group}：")
        # 按槽位签名合并：签名相同的类合并为一行（继承导致大多数类槽位一致）
        by_sig: dict[str, list[str]] = {}
        for cls in classes:
            info = summary_classes.get(cls)
            if not info:
                continue
            slots = [f for f in info["fields"] if f["name"] in ENTITY_SLOT_WHITELIST]
            sig = "; ".join(_fmt_slot_v1(f) for f in slots) or "(仅类型声明)"
            by_sig.setdefault(sig, []).append(cls)
        for sig, cls_list in by_sig.items():
            lines.append(f"■ {'|'.join(cls_list)}: {sig}")
    return "\n".join(lines)


def _fmt_slot_v1(f) -> str:
    typ = "IRI" if f["kind"] == "object" else (f["range"][0] if f["range"] else "?")
    tag = ""
    if f["rule_critical"]:
        tag += "[RC:" + "/".join(sorted(set(f["rule_critical"]), key=lambda x: (x[0], int(x[1:])))) + "]"
    if f["required"]:
        # 数值三元组：需求以原文出处为前提，不印 [REQ]（避免逼迫 LLM 编造）
        tag += ("[原文有值才填]" if f["name"] in NUMERIC_SOURCE_GATED else "[REQ]")
    return f"{f['name']}:{typ}{tag}"


NUMERIC_SOURCE_GATED = {"hasCollisionProbability", "hasPredictedMissDistance",
                        "hasCombinedHardBodyRadius"}


PROMPT_REQUIRED_WHITELIST_V1 = {
    "hasEventID", "hasOccurrenceTime", "hasStartTime", "hasEndTime",
    "affectsObject", "involvesObject", "occursInOrbit",
    "hasPrimaryObject", "hasSecondaryObject", "hasSpatialRelationship",
    "hasCollisionProbability", "hasPredictedMissDistance",
    "hasCombinedHardBodyRadius", "hasEncounterID",
    "changesOrbit", "hasManeuverType",
}
AUTO_MOUNTED_SLOTS = {"detectedFromData", "supportedByData", "hasCausalEvidence"}


def estimate_tokens(text: str, base_url: str | None = "http://127.0.0.1:8000/v1") -> int:
    """优先用 vLLM /tokenize 精确计数；服务不可达时按 chars/2.2 粗估（中英混合）。"""
    if base_url:
        try:
            import urllib.request, json as _json
            req = urllib.request.Request(
                base_url + "/tokenize",
                data=_json.dumps({"model": "qwen14b", "prompt": text}).encode(),
                headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=10) as r:
                return len(_json.load(r)["tokens"])
        except Exception:
            pass
    return int(len(text) / 2.2) + 1


def main_v1(root: Path, summary: dict, onto, rules) -> dict:
    """v1 分视图编译：View-1（事件+参与实体+响应）、View-2（因果断言）。"""
    out_dir = root / "outputs" / "compiler"
    classes = summary["classes"]

    view1 = render_view_v1(
        classes, None, onto, rules, VIEW1_EVENT_CLASSES,
        {"参与实体类（仅抽取参与了已识别事件的目标；hasOrbit 指向 Orbit 个体）":
             VIEW1_ENTITY_CLASSES,
         "轨道类": VIEW1_ORBIT_CLASSES,
         "观测系统类（一个传感器只能属于一种感知机理类型）": VIEW1_OBS_CLASSES,
         "响应措施类（respondsToEvent 指向其响应的事件）": VIEW1_RESPONSE_CLASSES},
        "View-1：事件+参与实体+响应 抽取视图")
    view1 += ("\n硬约束：primary≠secondary；CollisionRiskEvent 的 hasCollisionProbability(0-1)/"
              "hasPredictedMissDistance(≥0)/hasCombinedHardBodyRadius(>0) 仅在原文明确写出数值时填写，"
              "无原文出处必须省略（省略优先于 [REQ]，编造数值为严重错误）；"
              "环境等级 hasEnvironmentLevel 限 {正常,异常,严重}；"
              "OrbitManeuverEvent 的 affectsObject 必须与机动作用目标一致；"
              "时间一律 ISO 8601。")

    ca_common = [f for f in classes["DirectCausalAssertion"]["fields"]
                 if f["name"] not in {"detectedFromData", "supportedByData"}]
    view2_lines = ["# View-2：细粒度因果断言 抽取视图",
                   "标记同 View-1。因果断言类（5 选 1）："]
    for cls in VIEW2_CLASSES:
        sem = {"DirectCausalAssertion": "直接致因（A 直接导致 B）",
               "IndirectCausalAssertion": "间接致因（经中间环节）",
               "PromotingCausalAssertion": "促进/加剧",
               "InhibitingCausalAssertion": "抑制/规避（如机动降低了风险）",
               "MultiCauseAssertion": "多因共同作用"}[cls]
        view2_lines.append(f"■ {cls}: {sem}")
    view2_lines.append("公共槽位: " + "; ".join(_fmt_slot_v1(f) for f in ca_common))
    view2_lines.append("硬约束：hasCause/hasEffect 引用 View-1 事件 local_id 且不得相同；"
                       "原因事件时间不得晚于结果事件（R9）；不得双向（R10）、不得成环（R11）；"
                       "每条断言必须给 evidence_quote 原文证据句（系统据此自动挂载 SSAData 证据）。")
    view2 = "\n".join(view2_lines)

    tok1 = estimate_tokens(view1)
    tok2 = estimate_tokens(view2)
    (out_dir / "view1_schema.txt").write_text(view1, encoding="utf-8")
    (out_dir / "view2_schema.txt").write_text(view2, encoding="utf-8")

    # compiled_schema_v1.py：仅视图类的 dataclass（供程序化消费/论文附录）
    blocks = []
    for cls in (VIEW1_EVENT_CLASSES + VIEW1_ENTITY_CLASSES + VIEW1_ORBIT_CLASSES
                + VIEW1_OBS_CLASSES + VIEW1_RESPONSE_CLASSES + VIEW2_CLASSES):
        info = classes.get(cls)
        if info:
            blocks.append(gen_dataclass(cls, [f for f in info["fields"]
                                              if f["name"] not in DERIVED_CLASSES],
                                        onto, []))
    header = ('#!/usr/bin/env python3\n# -*- coding: utf-8 -*-\n'
              '"""compiled_schema_v1.py — 分视图编译（v1，自动生成勿手改）。\n'
              'View-1: 事件+参与实体+响应；View-2: 因果断言。\n'
              f'规则派生类（{len(DERIVED_CLASSES)} 个）不进入抽取视图。"""\n'
              'from dataclasses import dataclass\nfrom typing import Optional, List\n\n\n'
              '@dataclass\nclass ExtractionBase:\n'
              '    iri: Optional[str] = None\n    source_doc: Optional[str] = None\n'
              '    source_quote: Optional[str] = None\n\n\n')
    (out_dir / "compiled_schema_v1.py").write_text(header + "\n\n".join(blocks) + "\n",
                                                   encoding="utf-8")

    meta = {
        "compiler_version": "v1.1",
        "derived_classes_excluded": sorted(DERIVED_CLASSES),
        "rule_derived_props_excluded": sorted(RULE_DERIVED_PROPS),
        "view1": {
            "n_classes": (len(VIEW1_EVENT_CLASSES) + len(VIEW1_ENTITY_CLASSES)
                          + len(VIEW1_ORBIT_CLASSES) + len(VIEW1_OBS_CLASSES)
                          + len(VIEW1_RESPONSE_CLASSES)),
            "classes": (VIEW1_EVENT_CLASSES + VIEW1_ENTITY_CLASSES + VIEW1_ORBIT_CLASSES
                        + VIEW1_OBS_CLASSES + VIEW1_RESPONSE_CLASSES),
            "prompt_tokens": tok1, "chars": len(view1),
        },
        "view2": {"n_classes": len(VIEW2_CLASSES), "classes": VIEW2_CLASSES,
                  "prompt_tokens": tok2, "chars": len(view2)},
    }
    (out_dir / "schema_summary_v1.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[compiler v1.1] View-1: {meta['view1']['n_classes']} 类, {tok1} tokens | "
          f"View-2: {meta['view2']['n_classes']} 类, {tok2} tokens | "
          f"派生谓词剔除: {sorted(RULE_DERIVED_PROPS)}")
    return meta


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--proj-root", default=str(Path(__file__).resolve().parents[2]))
    args = ap.parse_args()
    root = Path(args.proj_root).resolve()
    repo = root / "TC-SSSAO"
    out_dir = root / "outputs" / "compiler"
    out_dir.mkdir(parents=True, exist_ok=True)

    onto = OntologyModel(repo / "ontology" / "tc_sssao.owl")
    rules = RulesModel([
        repo / "rules" / "tc_sssao_rules.ttl",
        repo / "rules" / "tc_sssao_spatial_pair_shape.ttl",
        repo / "rules" / "tc_sssao_causal_assertion_integrity.ttl",
        repo / "rules" / "tc_sssao_state_transition_integrity.ttl",
        repo / "rules" / "tc_sssao_stable_iri_shape.ttl",
        repo / "rules" / "tc_sssao_severity_rank_shape.ttl",
    ])
    print(f"[compiler] 本体 {len(onto.g)} 三元组；规则+约束 {len(rules.g)} 三元组；规则 {len(rules.rules)} 条；NodeShape {len(rules.node_shapes)} 个")

    # ---------- 汇总每个目标类的字段 ----------
    targets = EVENT_LEAVES + CAUSAL_LEAVES + ENTITY_ROOTS
    # SpaceObject 叶子子类也展开
    so_leaves = onto.leaf_subclasses("SpaceObject")
    rm_leaves = onto.leaf_subclasses("ResponseMeasure")
    ss_leaves = onto.leaf_subclasses("SituationState")
    ssa_children = sorted(onto.children.get("SSAData", []))
    all_classes = targets + so_leaves + rm_leaves + ss_leaves + ssa_children
    # v1 视图类全部展开（传感器/观测系统/响应措施子类等）
    all_classes += (VIEW1_ENTITY_CLASSES + VIEW1_ORBIT_CLASSES + VIEW1_OBS_CLASSES
                    + VIEW1_RESPONSE_CLASSES + VIEW2_CLASSES)
    all_classes = list(dict.fromkeys(all_classes))

    summary = {"classes": {}, "rules": rules.rules, "shapes": rules.node_shapes,
               "checks": {}, "negative_hints": NEGATIVE_HINTS}
    code_blocks = []
    for cls in all_classes:
        eff = onto.effective_properties(cls)
        tags = rules.rule_tags_for(cls, onto.ancestors(cls))
        fields = [build_field(cls, p, m, onto, rules, tags) for p, m in sorted(eff.items())]
        # 负向约束：自身 + 祖先链上的提示
        hints = []
        for c in onto.ancestors(cls):
            hints += NEGATIVE_HINTS.get(c, [])
        summary["classes"][cls] = {
            "ancestors": onto.ancestors(cls),
            "fields": fields,
            "n_fields": len(fields),
            "n_required": sum(1 for f in fields if f["required"]),
            "n_rule_critical": sum(1 for f in fields if f["rule_critical"]),
        }
        if cls in EVENT_LEAVES or cls in CAUSAL_LEAVES or cls in ("SpaceObject", "Orbit", "ObservationSystem", "Sensor", "ResponseMeasure", "SituationState", "StateTransition", "SSAData", "SecurityThreat", "SecurityRisk"):
            code_blocks.append(gen_dataclass(cls, fields, onto, hints))

    # ---------- 任务书专项核查 ----------
    checks = {}
    def has_field(cls, name):
        return any(f["name"] == name for f in summary["classes"][cls]["fields"])
    checks["OrbitManeuverEvent.affectsObject"] = has_field("OrbitManeuverEvent", "affectsObject")
    checks["ApproachEvent.hasPrimaryObject"] = has_field("ApproachEvent", "hasPrimaryObject")
    checks["ApproachEvent.hasSecondaryObject"] = has_field("ApproachEvent", "hasSecondaryObject")
    checks["CollisionRiskEvent.hasPrimaryObject"] = has_field("CollisionRiskEvent", "hasPrimaryObject")
    checks["CollisionRiskEvent.hasSecondaryObject"] = has_field("CollisionRiskEvent", "hasSecondaryObject")
    for f in ("hasEncounterID", "hasCollisionProbability", "hasPredictedMissDistance", "hasCombinedHardBodyRadius"):
        checks[f"CollisionRiskEvent.{f}"] = has_field("CollisionRiskEvent", f)
    # 规则标记落位核查
    def tags_of(cls, name):
        return next((f["rule_critical"] for f in summary["classes"][cls]["fields"] if f["name"] == name), [])
    checks["affectsObject 标记含 R3"] = "R3" in tags_of("OrbitManeuverEvent", "affectsObject")
    checks["hasCollisionProbability 标记含 R5-R8"] = all(r in tags_of("CollisionRiskEvent", "hasCollisionProbability") for r in ("R5", "R6", "R7", "R8"))
    checks["hasEncounterID 标记含 B3"] = "B3" in tags_of("CollisionRiskEvent", "hasEncounterID")
    summary["checks"] = checks
    print("[compiler] 专项核查:", json.dumps(checks, ensure_ascii=False))

    # ---------- 写 compiled_schema.py ----------
    header = '''#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
compiled_schema.py — 由 schema_compiler.py 自动编译生成（v0），请勿手改。
来源：TC-SSSAO ontology + rules + 5 辅助约束文件（只读解析）。
用法：将本文件内容嵌入 LLM 抽取 Prompt（B 组 Compiled-Schema）。
标记说明：[RULE-CRITICAL: Rx/By]=规则推理关键槽位；[REQUIRED]=OWL 存在性/SHACL minCount 必需；
[MAX 1]=基数上限 1；[FIXED=v]=OWL hasValue 固定值；[ENUM]=SHACL sh:in 枚举。
"""
from dataclasses import dataclass, field
from typing import Optional, List


@dataclass
class ExtractionBase:
    """所有抽取个体的公共溯源字段。"""
    iri: Optional[str] = None            # 全局稳定 IRI（严禁空白节点，P28-P29）
    source_doc: Optional[str] = None     # 来源文档 id
    source_quote: Optional[str] = None   # 原文证据片段


'''
    (out_dir / "compiled_schema.py").write_text(header + "\n\n".join(code_blocks) + "\n", encoding="utf-8")

    # ---------- 写 schema_summary.json ----------
    (out_dir / "schema_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2, default=str), encoding="utf-8")

    # ---------- 写 extraction_scope_table1.md ----------
    lines = ["# Table 1. TC-SSSAO 抽取范围与规则绑定表（自动生成初稿）", "",
             "| 抽取类 | 继承链 | 字段数(必需) | 规则关键槽位 [RULE-CRITICAL] | 绑定规则 | 负向约束 |",
             "|---|---|---|---|---|---|"]
    for cls in EVENT_LEAVES + CAUSAL_LEAVES:
        info = summary["classes"][cls]
        crit = sorted({t for f in info["fields"] for t in f["rule_critical"]},
                      key=lambda x: (x[0], int(x[1:])))
        crit_fields = sorted({f["name"] for f in info["fields"] if f["rule_critical"]})
        bound = sorted({r["id"] for r in rules.rules if set(r["target"]) & set(info["ancestors"])},
                       key=lambda x: (x[0], int(x[1:])))
        hints = []
        for c in info["ancestors"]:
            hints += [h.split("：")[0] for h in NEGATIVE_HINTS.get(c, [])]
        lines.append(f"| `{cls}` | {' < '.join(info['ancestors'][:3])} | {info['n_fields']}({info['n_required']}) "
                     f"| {', '.join(f'`{f}`' for f in crit_fields[:8])} | {', '.join(bound)} | {', '.join(sorted(set(hints)))} |")
    lines += ["", "## 规则清单（onto:inputProperties 解析）", "",
              "| 规则 | Shape | 目标类 | 输入属性 | 说明 |", "|---|---|---|---|---|"]
    for r in sorted(rules.rules, key=lambda r: (r["id"][0], int(r["id"][1:]))):
        lines.append(f"| {r['id']} | {r['shape']} | {', '.join(r['target'])} | {', '.join(r['inputs'])} | {r['comment'][:80]} |")
    (out_dir / "extraction_scope_table1.md").write_text("\n".join(lines) + "\n", encoding="utf-8")

    print(f"[compiler] 输出: {out_dir}/compiled_schema.py, extraction_scope_table1.md, schema_summary.json")
    print(f"[compiler] 类统计: {len(summary['classes'])} 个类；事件类字段数: "
          + ", ".join(f"{c}={summary['classes'][c]['n_fields']}" for c in EVENT_LEAVES))
    # ---- v1 分视图编译（Batch 3）----
    main_v1(root, summary, onto, rules)
    return 0 if all(checks.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
