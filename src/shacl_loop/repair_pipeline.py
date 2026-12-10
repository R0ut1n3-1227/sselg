#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
repair_pipeline.py — Batch 3 任务 2.2：L1 确定性纠偏 + L2 LLM 语义修复闭环

流程（每页）：
  B-v1 原始抽取 → 映射+验证（记录）
  → L1 确定性符号纠偏（零 LLM）→ 映射+验证（C-L1）
  → L2 循环 k=1..3：违规诊断→自然语言修复指令→14B 局部重抽（冻结合规节点）
    → 映射+验证（记录 k 曲线）
  → k=3 后仍有不可修复违规 → 确定性裁剪 → 终验（保证 100% 过 preflight + 0 违规）

L1 修复项（任务书口径）：
  * 属性误用：mitigatedBy→threatMitigatedBy、hasFeatureOfInterest→involvesObject；
  * R18 环境等级英文→{正常,异常,严重}；
  * OrbitManeuverEvent 缺 affectsObject 时用 involvesObject[0] 同步补齐；
  * 稳定 IRI：映射器本身只产命名 IRI（P28/P29 不可能触发）；
  * R16：SpaceObject 族实体缺 hasOrbit → 链接同页 Orbit 或造占位轨道；
  * R13：事件证据由映射器自动挂载（ObservationData/AssessmentData 双层）；
  * P8/P11/P13 数值多值 → 取唯一合法值（恰一合法）或首值；
  * P16/P17 主次目标多值 → 取首值；P18 primary==secondary → 用 involvesObject
    中另一互异对象替换 secondary；
  * P23 多 effect → 取首值。
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from collections import Counter
from multiprocessing import Pool
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src" / "mapping"))
sys.path.insert(0, str(ROOT / "src" / "shacl_loop"))

from json_to_rdf_v0 import Mapper  # noqa: E402
from validate_instances import validate_one  # noqa: E402

SUMMARY = json.load(open(ROOT / "outputs" / "compiler" / "schema_summary.json"))
TEXTS = {json.loads(l)["text_id"]: json.loads(l)
         for l in open(ROOT / "data" / "processed" / "pilot_30_texts.jsonl")}
INST_PREFIX = "https://w3id.org/tc-sssao/inst/"
# 属性类别表（object 槽位的值必须是已声明个体，否则 RDFS range 推理会造出幽灵实例）
PROP_KIND = {}
for _info in SUMMARY["classes"].values():
    for _f in _info["fields"]:
        PROP_KIND.setdefault(_f["name"], _f["kind"])

ENV_LEVEL_MAP = {"normal": "正常", "abnormal": "异常", "anomalous": "异常",
                 "severe": "严重", "critical": "严重", "warning": "严重"}

# 本体事件类（ancestors 含 SpaceEvent）：须在 events[] 集合，映射层只为 events[]
# 铸数据证据；放在 entities[] 的事件类节点必然触发 EventDataEvidenceShape。
EVENT_CLASSES_ONT = {n for n, i in SUMMARY["classes"].items()
                     if "SpaceEvent" in i.get("ancestors", [])}
# 域为 SpaceEvent 的对象属性：出现在实体上是属性误用（RDFS 域推理会把实体
# 幽灵类型化为 SpaceEvent）
EVENT_ONLY_OBJECT_PROPS = {"occursInOrbit", "changesOrbit", "detectedFromData",
                           "supportedByData", "hasSpatialRelationship",
                           "causesEvent", "precedesEvent", "followsEvent",
                           "overlapsWithEvent"}
NUMERIC_SLOTS = {"hasCollisionProbability": (0.0, 1.0, True),
                 "hasPredictedMissDistance": (0.0, None, True),
                 "hasCombinedHardBodyRadius": (0.0, None, False)}  # (min, max, min_inclusive)

# L1 因果证据词汇锚定：evidence_quote 必须含因果/机制标记词，否则断言无原文依据
# （并列盘点/对比说明被 LLM 误判为因果的典型特征：证据句只有事件提及，无机制词）。
CAUSAL_MARKER_RE = re.compile(
    r"cause[ds]?\b|due to|led to|leads? to|result(?:ed|s|ing)? (?:in|from)|as a result|"
    r"creat(?:e[ds]?|ing)|generat(?:e[ds]?|ing)|produc(?:e[ds]?|ing)|trigger(?:ed|s|ing)?|"
    r"induc(?:e[ds]?|ing)|spark(?:ed|s|ing)?|originat(?:e[ds]?|ing)|contribut(?:e[ds]?|ing) to|"
    r"driv(?:e|es|en|ing)|prevent(?:ed|s|ing)?|avoid(?:ed|s|ing|ance)?|"
    r"mitigat(?:e[ds]?|ing|ion)|reduc(?:e[ds]?|ing|tion)|eliminat(?:e[ds]?|ing)|"
    r"lower(?:ed|s|ing)?|decreas(?:e[ds]?|ing)|rais(?:e[ds]?|ing)|heighten(?:ed|s|ing)?|"
    r"exacerbat(?:e[ds]?|ing)|aggravat(?:e[ds]?|ing)|threaten(?:ed|s|ing)?|"
    r"limit(?:ed|s|ing)?|constrain(?:ed|s|ing)?|bound(?:ed|s)?|"
    r"increas(?:e[ds]?|ing)|elevat(?:e[ds]?|ing)|pos(?:e[ds]?|ing) (?:a |an )?(?:risk|threat|hazard)|"
    r"give rise to|stem(?:s|med|ming)? from|arise|arose|arisen|"
    r"导致|引起|造成|由于|因此|避免|缓解|降低|加剧|促进|引发|限制", re.I)

# 槽位值域分组（类型错配检查用）
SPACEOBJECT_RANGED_SLOTS = {"involvesObject", "affectsObject",
                            "hasPrimaryObject", "hasSecondaryObject"}
SPACEOBJECT_FAMILY = {"SpaceObject", "Satellite", "Payload", "RocketBody",
                      "RocketDebris", "SpaceDebris", "Spacecraft"}
OBS_FAMILY = {"ObservationSystem", "Sensor", "GroundBasedSensor", "OpticalSensor",
              "RadarSensor", "InfraredSensor", "GroundStation", "SurveillanceSystem",
              "TrackingSystem"}
ORBIT_FAMILY = {"Orbit", "EarthOrbit", "LowEarthOrbit"}


def local(focus: str | None) -> str | None:
    if not focus or INST_PREFIX not in focus:
        return None
    return focus.split("/")[-1]


# ---------------- L1 ----------------

def _numeric_source_candidates(v: float) -> list[str]:
    """数值的原文可能书写形式（含百分数），用于出处核查。"""
    cands = {str(v), f"{v:g}", f"{v:.1f}", f"{v:.2f}"}
    if 0 < v <= 1:
        pct = v * 100
        cands |= {f"{pct:g}%", f"{pct:.1f}%", f"{pct:.2f}%"}
    return sorted(cands)


def _numeric_in_text(v: float, text: str) -> bool:
    for cand in _numeric_source_candidates(v):
        if re.search(r"(?<![\d.])" + re.escape(cand) + r"(?![\d.])", text):
            return True
    return False


# 参考文献条目段（"3. Gates, D., and Anz-Meador, P. "标题." 会议. (2019)."）：
# 引用标题会被误抽为事件（如 "…Cloud Revealed by Radar"→DetectionEvent）。
# 高精度模式：编号+姓氏首字母起头、年份括号收尾、短段。
CITATION_PARA_RE = re.compile(
    r"^\s*\d+\.\s+[A-Z][A-Za-z''-]+,\s+[A-Z]\..*\((?:19|20)\d{2}[a-z]?\)\.?\s*♦?\s*$",
    re.S)


def l1_repair(ex: dict, log: list, text: str | None = None,
              hard_causal_filter: bool = False) -> dict:
    events = ex.get("events", []) or []
    entities = ex.get("entities", []) or []
    causals = ex.get("causal_assertions", []) or []

    # 0.01) 参考文献条目段整体清空：引用条目不是事件报道
    if text and len(text) < 700 and CITATION_PARA_RE.match(text.strip()):
        if events or entities or causals:
            log.append(f"L1 参考文献条目段清空: 事件{len(events)} 实体{len(entities)} "
                       f"因果{len(causals)}")
        ex["events"], ex["entities"], ex["causal_assertions"] = [], [], []
        return ex

    ev_by_id = {str(e.get("local_id")): e for e in events}

    # 0.04) 类-集合归位：事件类节点（ancestors 含 SpaceEvent）必须在 events[]
    #       （映射层仅为 events[] 铸数据证据，实体位的事件类节点必触发
    #       EventDataEvidenceShape）；实体类节点移出 events[]。
    for n in list(entities):
        if (n.get("class") or "") in EVENT_CLASSES_ONT:
            entities.remove(n)
            events.append(n)
            log.append(f"L1 类-集合归位: {n.get('local_id')}({n.get('class')}) entities→events")
    for n in list(events):
        cls = n.get("class") or ""
        if cls and cls in SUMMARY["classes"] and cls not in EVENT_CLASSES_ONT:
            events.remove(n)
            entities.append(n)
            log.append(f"L1 类-集合归位: {n.get('local_id')}({cls}) events→entities")

    # 0.05) 顶层属性归位：LLM 偶尔把槽位写到节点顶层（如 ResponseMeasure 的
    #       respondsToEvent 与 slots 平级），映射层只读 slots，不归位会丢属性。
    for node in events + entities + causals:
        slots = node.setdefault("slots", {})
        for k in list(node.keys()):
            if k in PROP_KIND and k not in ("local_id", "class"):
                if k not in slots or slots[k] in (None, "", []):
                    slots[k] = node[k]
                del node[k]
                log.append(f"L1 顶层属性归位: {node.get('local_id')}.{k}")

    # 0.06) 重复 local_id 消解：LLM 复用同一 id 声明不同个体（如 Satellite c1_o1 与
    #       Orbit c1_o1），RDF 合并为单节点后类型混乱并触发域推理幽灵类型。
    #       保留首现，其余重命名为 {id}_x{n}，引用按槽位值域族定向重映射。
    all_nodes = [("event", e) for e in events] + [("entity", e) for e in entities]
    id_seen: dict[str, list] = {}
    for kind, n in all_nodes:
        lid = str(n.get("local_id"))
        id_seen.setdefault(lid, []).append((kind, n))
    rename_map: dict[str, list[tuple[str, str]]] = {}  # 原id -> [(新id, 类)]
    for lid, nodes in id_seen.items():
        if len(nodes) < 2:
            continue
        for i, (kind, n) in enumerate(nodes[1:], start=1):
            new_id = f"{lid}_x{i}"
            rename_map.setdefault(lid, []).append((new_id, n.get("class") or ""))
            log.append(f"L1 重复ID重命名: {lid}({n.get('class')}) → {new_id}")
            n["local_id"] = new_id

    def _family_of(cls: str) -> str:
        if cls in ORBIT_FAMILY:
            return "orbit"
        if cls in SPACEOBJECT_FAMILY:
            return "spaceobject"
        if cls in OBS_FAMILY:
            return "obs"
        return "other"

    if rename_map:
        ev_ids = {str(e.get("local_id")) for e in events}
        for node in events + entities + causals:
            slots = node.get("slots") or {}
            for slot, val in list(slots.items()):
                if PROP_KIND.get(slot) != "object":
                    continue
                vals = val if isinstance(val, list) else [val]
                new_vals = []
                for v in vals:
                    sv = str(v)
                    if sv in rename_map:
                        want = ("orbit" if slot == "hasOrbit"
                                else "spaceobject" if slot in SPACEOBJECT_RANGED_SLOTS
                                else None)
                        pick = None
                        for new_id, cls in rename_map[sv]:
                            if want and _family_of(cls) == want:
                                pick = new_id
                                break
                        # 事件端点槽（cause/effect/respondsToEvent 等）指向事件节点
                        if pick is None and slot in ("cause", "effect", "respondsToEvent",
                                                     "hasCause", "hasEffect") and sv in ev_ids:
                            pick = sv  # 首现保留者若为事件则维持原引用
                        new_vals.append(pick if pick else sv)
                    else:
                        new_vals.append(v)
                slots[slot] = new_vals if isinstance(val, list) else new_vals[0]
        # 事件端点（顶层 cause/effect）无需在此处理：步骤 0 会校验端点必须落在
        # 事件节点上（重复 id 首现若为实体，端点校验将判为类型错配并删除断言）

    ev_by_id = {str(e.get("local_id")): e for e in events}

    # 0) 悬空引用修复（分块前缀/LLM 错引）：因果端点与 object 槽位引用必须落在
    #    已声明个体上——否则映射层造 stub IRI，RDFS range 推理将其类型化为
    #    SpaceEvent/SpaceObject 幽灵实例，触发 EventDataEvidence/Orbit 等违规。
    declared = {str(e.get("local_id")) for e in events} | \
               {str(e.get("local_id")) for e in entities}

    def resolve_ref(ref) -> str | None:
        """精确命中 → 唯一后缀命中（e2→c0_e2）→ None（不可解析/歧义）。"""
        s = str(ref)
        if s in declared:
            return s
        if s.lower() in ("none", "null", ""):
            return None
        cand = [d for d in declared if d.endswith("_" + s) or d.split("_", 1)[-1] == s]
        return cand[0] if len(cand) == 1 else None

    kept = []
    ev_id_set = {str(e.get("local_id")) for e in events}
    for c in causals:
        bad = False
        for k in ("cause", "effect"):
            v = c.get(k)
            if v is None:
                continue
            r = resolve_ref(v)
            if r is None:
                log.append(f"L1 悬空因果端点不可解析: {c.get('local_id')}.{k}={v!r}")
                bad = True
            elif r not in ev_id_set:
                log.append(f"L1 因果端点非事件类型错配删除: "
                           f"{c.get('local_id')}.{k}={r}(非事件个体)")
                bad = True
            elif r != str(v):
                log.append(f"L1 因果端点重映射: {c.get('local_id')}.{k} {v}→{r}")
                c[k] = r
        if bad:
            log.append(f"L1 删除悬空因果: {c.get('local_id')}")
        else:
            kept.append(c)
    causals = kept
    ex["causal_assertions"] = causals

    # 0.6) 因果证据词汇锚定：证据句（原文摘录）不含任何因果/机制标记词的断言，
    #      其"因果"缺乏原文依据（并列盘点/对比说明的误判特征），确定性删除。
    #      v1.2.1 放宽：断言证据句无标记词时，回退检查 cause/effect 两端事件自身的
    #      证据句——机制词落在端点证据中同样构成原文锚定（模型常把因果链拆引）。
    ev_quote = {str(e.get("local_id")): str(e.get("evidence_quote") or "")
                for e in events}
    grounded = []
    for c in causals:
        quote = str(c.get("evidence_quote") or c.get("evidence") or "")
        if quote and not CAUSAL_MARKER_RE.search(quote):
            anchor = (CAUSAL_MARKER_RE.search(ev_quote.get(str(c.get("cause")), ""))
                      or CAUSAL_MARKER_RE.search(ev_quote.get(str(c.get("effect")), "")))
            if anchor:
                log.append(f"L1 因果证据锚定放宽(端点证据含机制词): {c.get('local_id')}")
                grounded.append(c)
            elif hard_causal_filter:
                # 消融开关（Batch 6.5 起默认关闭）：硬删无机制词证据的因果
                log.append(f"L1 因果证据无机制词支撑删除(硬删模式): {c.get('local_id')} "
                           f"quote={quote[:60]!r}")
            else:
                # 默认软标记：保留断言，合法性交给微调模型语义 + 证据非空 + R9-R11 SHACL
                c["_soft_flag"] = "l1_0.6_no_mechanism"
                log.append(f"L1 因果证据无机制词软标记保留: {c.get('local_id')} "
                           f"quote={quote[:60]!r}")
                grounded.append(c)
        else:
            grounded.append(c)
    causals = grounded
    ex["causal_assertions"] = causals

    # 0.7) MultiCause 单因降级：MultiCauseAssertion 须 ≥2 个不同因（MultiCauseMinShape），
    #      LLM 常把单因断言错标为 MultiCause（共因写在 mechanism 文本里）——
    #      确定性降级为 DirectCausalAssertion（机制说明保留）。
    for c in causals:
        if c.get("class") == "MultiCauseAssertion":
            causes = c.get("causes") or ([c.get("cause")] if c.get("cause") else [])
            distinct = {str(x) for x in causes if x}
            if len(distinct) < 2:
                c["class"] = "DirectCausalAssertion"
                log.append(f"L1 MultiCause单因降级Direct: {c.get('local_id')}")

    for node in events + entities:
        slots = node.get("slots") or {}
        for slot, val in list(slots.items()):
            if PROP_KIND.get(slot) != "object":
                continue
            if slot == "generatesData":
                continue  # 观测系统数据引用由步骤 6.5 专项处理（指向映射层铸造的数据节点）
            vals = val if isinstance(val, list) else [val]
            resolved, dropped = [], []
            for v in vals:
                r = resolve_ref(v)
                (dropped if r is None else resolved).append(v if r is None else r)
            if dropped:
                log.append(f"L1 悬空对象引用删除: {node.get('local_id')}.{slot} {dropped}")
            if not resolved:
                slots.pop(slot, None)
            elif isinstance(val, list):
                slots[slot] = resolved
            else:
                slots[slot] = resolved[0]

    # 0.2) 类型错配引用：SpaceObject 值域槽位（involvesObject/affectsObject/主/次目标）
    #      不得引用观测系统/轨道/措施类个体——RDFS range 推理会把被引个体双重类型化
    #      为 SpaceObject 并触发 SpaceObjectOrbitShape。
    ent_cls = {str(e.get("local_id")): (e.get("class") or "") for e in entities}
    for e in events:
        slots = e.get("slots") or {}
        for slot in SPACEOBJECT_RANGED_SLOTS:
            if slot not in slots:
                continue
            vals = slots[slot] if isinstance(slots[slot], list) else [slots[slot]]
            kept_vals = []
            for v in vals:
                c = ent_cls.get(str(v))
                if c and c not in SPACEOBJECT_FAMILY:
                    log.append(f"L1 类型错配引用移除: {e.get('local_id')}.{slot} "
                               f"{v}({c} 非 SpaceObject 族)")
                else:
                    kept_vals.append(v)
            if not kept_vals:
                slots.pop(slot, None)
            elif isinstance(slots[slot], list):
                slots[slot] = kept_vals
            else:
                slots[slot] = kept_vals[0]

    # 0.3) 实体剥离事件专属槽位：hasOccurrenceTime/hasEventID 等域为 SpaceEvent，
    #      写在实体上会被 RDFS 域推理把实体类型化为 SpaceEvent，触发
    #      EventDataEvidenceShape 等幽灵违规。
    EVENT_ONLY_SLOTS = {"hasOccurrenceTime", "hasStartTime", "hasEndTime",
                        "hasEventID", "hasEventDescription"}
    for ent in entities:
        slots = ent.get("slots") or {}
        for p in EVENT_ONLY_SLOTS & set(slots):
            log.append(f"L1 实体剥离事件槽位: {ent.get('local_id')}.{p}={slots.pop(p)}")

    # 0.32) 实体剥离事件域对象属性与自环引用：occursInOrbit/changesOrbit 等域为
    #       SpaceEvent 的对象属性写在实体上同样造成幽灵类型化；实体槽位指向自身
    #       （如 Satellite.hasOrbit→自身）为无效自环。
    for ent in entities:
        slots = ent.get("slots") or {}
        lid = str(ent.get("local_id"))
        for p in list(slots):
            v = slots[p]
            if p in EVENT_ONLY_OBJECT_PROPS:
                log.append(f"L1 实体剥离事件域属性: {lid}.{p}={slots.pop(p)}")
            elif isinstance(v, str) and v == lid:
                log.append(f"L1 实体自环引用删除: {lid}.{p}")
                slots.pop(p)
            elif isinstance(v, list) and lid in [str(x) for x in v]:
                nv = [x for x in v if str(x) != lid]
                log.append(f"L1 实体自环引用删除: {lid}.{p}")
                if nv:
                    slots[p] = nv
                else:
                    slots.pop(p)

    # 0.5) 规则派生谓词不得由 LLM 直接断言：precedesEvent/followsEvent 由 R1/R2
    #      从时间派生，causesEvent 由 R9-R12 从因果断言派生。直接断言绕过断言
    #      完整性检查，会制造幻影因果环/双向边（因果逻辑 shape 无法经断言修复）。
    for e in events:
        slots = e.get("slots") or {}
        for p in ("causesEvent", "precedesEvent", "followsEvent"):
            if p in slots:
                log.append(f"L1 剥离规则派生谓词直接断言: "
                           f"{e.get('local_id')}.{p}={slots.pop(p)}")

    # 1) 属性误用纠偏（事件与实体槽位）
    for node in events + entities:
        slots = node.get("slots") or {}
        for wrong, right in (("mitigatedBy", "threatMitigatedBy"),
                             ("hasFeatureOfInterest", "involvesObject")):
            if wrong in slots:
                slots.setdefault(right, slots.pop(wrong))
                log.append(f"L1 属性误用: {node.get('local_id')} {wrong}→{right}")
        # R18 环境等级
        if "hasEnvironmentLevel" in slots:
            v = str(slots["hasEnvironmentLevel"]).strip().lower()
            if v in ENV_LEVEL_MAP:
                slots["hasEnvironmentLevel"] = ENV_LEVEL_MAP[v]
                log.append(f"L1 R18 等级映射: {node.get('local_id')} {v}→{ENV_LEVEL_MAP[v]}")
        node["slots"] = slots

    # 2) OrbitManeuverEvent 补 affectsObject
    for e in events:
        if e.get("class") == "OrbitManeuverEvent":
            slots = e.get("slots") or {}
            if not slots.get("affectsObject") and slots.get("involvesObject"):
                inv = slots["involvesObject"]
                slots["affectsObject"] = inv[0] if isinstance(inv, list) else inv
                log.append(f"L1 补齐 affectsObject: {e.get('local_id')}")

    # 3) 数值多值/越界（P8-P15）
    for e in events:
        slots = e.get("slots") or {}
        for slot, (lo, hi, lo_inc) in NUMERIC_SLOTS.items():
            if slot not in slots:
                continue
            vals = slots[slot] if isinstance(slots[slot], list) else [slots[slot]]
            def ok(v):
                try:
                    f = float(v)
                except (TypeError, ValueError):
                    return False
                if lo is not None and (f < lo if lo_inc else f <= lo):
                    return False
                if hi is not None and f > hi:
                    return False
                return True
            valid = [v for v in vals if ok(v)]
            if len(vals) > 1:
                keep = valid[0] if valid else vals[0]
                slots[slot] = keep
                log.append(f"L1 数值多值裁剪: {e.get('local_id')}.{slot} {vals}→{keep}")
            elif not valid:
                del slots[slot]  # 唯一值非法→删除（留给 L2/裁剪处理；避免 preflight 直接拒）
                log.append(f"L1 非法数值移除: {e.get('local_id')}.{slot}={vals[0]}")

    # 3.5) 数值出处核查：三个风险数值槽位的值必须能在原文中找到对应书写形式
    #      （含百分数），否则视为脑补删除（文本说"相撞"≠pc=1.0/miss=0）。
    if text:
        for e in events:
            slots = e.get("slots") or {}
            for slot in NUMERIC_SLOTS:
                if slot not in slots:
                    continue
                vals = slots[slot] if isinstance(slots[slot], list) else [slots[slot]]
                kept_vals = []
                for v in vals:
                    try:
                        f = float(v)
                    except (TypeError, ValueError):
                        kept_vals.append(v)  # 非数值留给词法失败路径
                        continue
                    if _numeric_in_text(f, text):
                        kept_vals.append(v)
                    else:
                        log.append(f"L1 数值无原文出处删除: {e.get('local_id')}.{slot}={v}")
                if not kept_vals:
                    slots.pop(slot, None)
                elif len(kept_vals) == 1 and not isinstance(slots[slot], list):
                    slots[slot] = kept_vals[0]
                else:
                    slots[slot] = kept_vals

    # 4) 主次目标（P16-P18）
    for e in events:
        if e.get("class") not in ("ApproachEvent", "CollisionRiskEvent"):
            continue
        slots = e.get("slots") or {}
        for slot in ("hasPrimaryObject", "hasSecondaryObject"):
            if isinstance(slots.get(slot), list):
                log.append(f"L1 目标多值裁剪: {e.get('local_id')}.{slot} {slots[slot]}→{slots[slot][0]}")
                slots[slot] = slots[slot][0]
        p, s = slots.get("hasPrimaryObject"), slots.get("hasSecondaryObject")
        if p and p == s:
            inv = slots.get("involvesObject") or []
            inv = inv if isinstance(inv, list) else [inv]
            alt = next((x for x in inv if x != p), None)
            if alt:
                slots["hasSecondaryObject"] = alt
                log.append(f"L1 primary==secondary 修复: {e.get('local_id')} secondary→{alt}")
            else:
                # 本体强制 primary/secondary 基数恰为 1 且互异（P16-P18），
                # 无互异替代时该事件无法满足空间对约束 → 整事件降级删除
                e["_drop"] = "primary==secondary 且无互异替代对象"
                log.append(f"L1 primary==secondary 无互异替代，删除事件: {e.get('local_id')}")
    events = [e for e in events if not e.get("_drop")]
    ex["events"] = events
    # 事件删除后标记悬空因果端点（统一由第 5 节 _drop 过滤器移除，供 P22-P24）
    ev_ids = {str(e.get("local_id")) for e in events}
    for c in ex.get("causal_assertions", []):
        if str(c.get("cause")) not in ev_ids or str(c.get("effect")) not in ev_ids:
            c["_drop"] = "悬空因果端点"
            log.append(f"L1 悬空因果端点标记删除: {c.get('local_id')} ({c.get('cause')}→{c.get('effect')})")

    # 5) 因果多 effect（P23）与自环
    for c in causals:
        if isinstance(c.get("effect"), list):
            log.append(f"L1 多 effect 裁剪: {c.get('local_id')} {c['effect']}→{c['effect'][0]}")
            c["effect"] = c["effect"][0]
        if c.get("cause") and c.get("cause") == c.get("effect"):
            c["_drop"] = "自环因果"
            log.append(f"L1 自环因果标记删除: {c.get('local_id')}")
    ex["causal_assertions"] = [c for c in causals if not c.get("_drop")]

    # 6) R16 轨道补全
    orbit_ids = [str(o.get("local_id")) for o in entities if o.get("class") in ORBIT_FAMILY]
    for ent in entities:
        if ent.get("class") in ORBIT_FAMILY or ent.get("class") in OBS_FAMILY or \
                ent.get("class") in ("ResponseMeasure", "AvoidanceMeasure",
                                     "MitigationMeasure", "WarningMeasure"):
            continue
        slots = ent.setdefault("slots", {})
        if not slots.get("hasOrbit"):
            if orbit_ids:
                slots["hasOrbit"] = orbit_ids[0]
                log.append(f"L1 R16 补轨道链接: {ent.get('local_id')}→{orbit_ids[0]}")
            else:
                oid = f"orbit_{ent.get('local_id')}"
                entities.append({"local_id": oid, "class": "Orbit", "slots": {}})
                orbit_ids.append(oid)
                slots["hasOrbit"] = oid
                log.append(f"L1 R16 造占位轨道: {ent.get('local_id')}→{oid}")

    # 6.5) 观测系统 generatesData 修复：必须指向映射层为事件铸造的 ObservationData
    #      节点（data_<event_id>）；页面无事件时观测系统违反事件中心原则，删除。
    first_ev = str(events[0].get("local_id")) if events else None
    kept_entities = []
    for ent in entities:
        if ent.get("class") in OBS_FAMILY:
            slots = ent.setdefault("slots", {})
            gd = slots.get("generatesData")
            gd_vals = gd if isinstance(gd, list) else ([gd] if gd else [])
            ok_vals = [v for v in gd_vals if str(v).startswith("data_")]
            if not ok_vals:
                if first_ev:
                    slots["generatesData"] = f"data_{first_ev}"
                    log.append(f"L1 观测系统数据挂载: {ent.get('local_id')}.generatesData"
                               f"→data_{first_ev}（原值 {gd_vals or '缺失'}）")
                else:
                    log.append(f"L1 删除无数据观测系统: {ent.get('local_id')}（页面无事件）")
                    continue
            else:
                slots["generatesData"] = ok_vals[0] if len(ok_vals) == 1 else ok_vals
        kept_entities.append(ent)
    entities[:] = kept_entities
    ex["entities"] = entities
    return ex


# ---------------- 验证封装 ----------------

def map_and_validate(ex: dict, text_id: str) -> dict:
    mapper = Mapper(SUMMARY)
    g = mapper.map(ex, text_id)
    res = validate_one(g, max_iter=6, prefer_formal_only=False)
    return {
        "triples": res["triples_in"],
        "formal_ran": res["formal"].get("ran", False),
        "p_codes": res["formal"].get("p_codes", []),
        "formal_error": res["formal"].get("error", "")[:400] if not res["formal"].get("ran") else None,
        "n_violations": res["n_validation_results"],
        "violations_by_shape": res["violations_by_shape"],
        "violation_details": res.get("violation_details", []),
        "rule_tracked": {k: v for k, v in res.get("rule_tracked_predicates_final", {}).items() if v},
        "map_stats": dict(mapper.stats),
    }


# ---------------- L2 ----------------

def build_l2_instructions(vres: dict, ex: dict) -> list[dict]:
    """把 preflight 拒绝与 shape 违规翻译成逐节点修复指令。"""
    instrs = []
    ev_by_id = {str(e.get("local_id")): e for e in ex.get("events", [])}
    ca_by_id = {str(c.get("local_id")): c for c in ex.get("causal_assertions", [])}
    seen = set()

    # preflight 拒绝：从错误文本解析 P 码与涉及 IRI
    if not vres["formal_ran"]:
        err = vres.get("formal_error") or ""
        for m in re.finditer(r"(P\d{1,2})[^\n]*", err):
            code, line = m.group(1), m.group(0)[:220]
            ids = [i for i in re.findall(r"inst/[^\s,/>\]]+/([A-Za-z0-9_.-]+)", line)
                   if i.lower() not in ("none", "null")]
            key = (code, tuple(ids))
            if key in seen:
                continue
            seen.add(key)
            hint = {
                "P8": "hasCollisionProbability 出现多个值，请依原文给出唯一概率值(0-1 小数)",
                "P9": "hasCollisionProbability 超出[0,1]，请依原文核对（注意百分数换算）",
                "P11": "hasPredictedMissDistance 多值，请给出唯一值(km)",
                "P12": "hasPredictedMissDistance 为负，请给出唯一非负值(km)",
                "P13": "hasCombinedHardBodyRadius 多值，请给出唯一值(km)",
                "P14": "hasCombinedHardBodyRadius ≤0，请给出正值(km)",
                "P15": "hasCombinedHardBodyRadius 非法，请给出正值(km)",
                "P16": "事件缺少唯一 hasPrimaryObject，请从原文确定主目标",
                "P17": "事件缺少唯一 hasSecondaryObject，请从原文确定伴目标",
                "P18": "hasPrimaryObject 与 hasSecondaryObject 相同，请给出两个不同目标",
                "P22": "因果断言缺少证据，请摘录原文证据句",
                "P23": "因果断言有多个 effect，请保留唯一结果事件",
                "P24": "因果断言 cause/effect/证据 不齐，请补全",
            }.get(code, "请修正该违规")
            instrs.append({"code": code, "targets": list(ids), "instruction": line + " → " + hint})
    # shape 违规
    CAUSAL_LOGIC_SHAPES = {"CausalCycleShape", "CauseBeforeEffectShape",
                           "CausalDirectionShape", "EventPrecedenceRuleShape"}
    for d in vres.get("violation_details", []):
        lid = local(d.get("focus"))
        shape = d["shape"]
        key = (shape, lid)
        if key in seen:
            continue
        seen.add(key)
        if shape in CAUSAL_LOGIC_SHAPES and lid in ev_by_id:
            # 因果逻辑违规的 focus 是事件节点，但真正要修的是触及该事件的因果断言
            touching = [cid for cid, c in ca_by_id.items()
                        if str(c.get("cause")) == lid or str(c.get("effect")) == lid]
            hint = (f"事件 {lid} 涉及因果逻辑违规（{d.get('message') or shape}）。"
                    f"请审查断言 {touching}：修正因果方向/时间，或确认不成立则删除"
                    "（修复后仍成立的断言输出完整节点；不成立的不要输出，视为删除）。")
            instrs.append({"code": shape, "targets": touching, "instruction": hint})
            continue
        hint = {
            "SpaceObjectOrbitShape": "该空间目标缺少 hasOrbit，请给出其轨道个体",
            "EventDataEvidenceShape": "该事件缺少数据证据（系统通常自动挂载，若反复出现请检查事件是否有效）",
            "CausalAssertionIntegrityShape": "该因果断言缺少 cause/effect/证据句，请补全",
            "StateTransitionIntegrityShape": "该状态转移缺少 source/target/trigger",
            "EventStartEndTimeShape": "开始时间晚于结束时间，请修正",
        }.get(shape, f"请修复 {shape}: {d.get('message') or ''}")
        instrs.append({"code": shape, "targets": [lid] if lid else [],
                       "instruction": f"[{shape}] focus={lid}: {d.get('message') or ''} → {hint}"})
    return instrs


def l2_round(client, model, ex: dict, instrs: list[dict], text: str, seed: int,
             log: list, io_log: list | None = None) -> dict:
    """局部重抽：只让 LLM 重写违规节点，冻结其余。io_log 非 None 时留存 prompt/response。"""
    targets = sorted({t for i in instrs for t in i["targets"]
                      if t and str(t).lower() not in ("none", "null")})
    ev_by_id = {str(e.get("local_id")): e for e in ex.get("events", [])}
    ca_by_id = {str(c.get("local_id")): c for c in ex.get("causal_assertions", [])}
    nodes = {t: (ev_by_id.get(t) or ca_by_id.get(t)) for t in targets}
    nodes = {t: n for t, n in nodes.items() if n}
    if not nodes and not instrs:
        return ex
    all_events_brief = [{"local_id": e.get("local_id"), "class": e.get("class"),
                         "time": (e.get("slots") or {}).get("hasOccurrenceTime")}
                        for e in ex.get("events", [])]
    prompt = (
        "以下知识图谱节点未通过 SHACL 约束校验。请仅修复这些节点，输出修复后的完整节点 JSON。\n\n"
        "违规诊断与修复指令：\n" + "\n".join(f"- {i['instruction']}" for i in instrs) + "\n\n"
        "待修复节点当前内容：\n" + json.dumps(nodes, ensure_ascii=False, indent=1) + "\n\n"
        "页面全部事件（供引用）：\n" + json.dumps(all_events_brief, ensure_ascii=False) + "\n\n"
        "原文：\n" + text[:6000] + "\n\n"
        '只输出 JSON：{"events":[修复后的事件节点...],"causal_assertions":[修复后的因果节点...]}。'
        "未列出的节点不要输出；数值必须合法（概率∈[0,1]，距离≥0，HBR>0）；"
        "因果不得成环、不得双向、原因不得晚于结果；证据句从原文摘录。")
    t0 = time.perf_counter()
    try:
        resp = client.chat.completions.create(
            model=model, temperature=0.0, seed=seed, max_tokens=1500,
            messages=[{"role": "system", "content": "你是知识图谱修复助手，只输出 JSON。"},
                      {"role": "user", "content": prompt}])
        content = resp.choices[0].message.content or ""
        finish = resp.choices[0].finish_reason
    except Exception as e:  # noqa: BLE001
        log.append(f"L2 调用失败: {e}")
        return ex
    dt = time.perf_counter() - t0
    if io_log is not None:
        io_log.append({"targets": targets, "n_instructions": len(instrs),
                       "prompt": prompt, "response": content,
                       "finish": finish, "seconds": round(dt, 2)})
    m = content.find("{")
    patched = None
    if m >= 0:
        try:
            patched = json.loads(content[m:content.rfind("}") + 1])
        except json.JSONDecodeError:
            patched = None
    log.append(f"L2 轮次: targets={targets} finish={finish} {dt:.1f}s patched={'OK' if patched else 'FAIL'}")
    if not patched:
        return ex
    # 冻结拼接：仅替换被点名的节点；被点名但未返回的因果断言 = 按指令删除；事件不静默删除
    rep_events = {str(e.get("local_id")): e for e in patched.get("events", []) or []}
    rep_causals = {str(c.get("local_id")): c for c in patched.get("causal_assertions", []) or []}
    ex["events"] = [rep_events.get(str(e.get("local_id")), e) if str(e.get("local_id")) in targets
                    else e for e in ex.get("events", [])]
    kept = []
    for c in ex.get("causal_assertions", []):
        cid = str(c.get("local_id"))
        if cid in targets:
            if cid in rep_causals:
                kept.append(rep_causals[cid])
            else:
                log.append(f"L2 删除不成立因果: {cid}")
        else:
            kept.append(c)
    ex["causal_assertions"] = kept
    return ex


def prune_unrepairable(ex: dict, vres: dict, log: list) -> dict:
    """k=3 后确定性裁剪：因果逻辑违规优先删断言（保事件）；事件级 preflight
    违规（P8-P18 等）最后手段才删事件。"""
    CAUSAL_LOGIC = {"CausalCycleShape", "CauseBeforeEffectShape", "CausalDirectionShape"}
    bad_focus = {local(d.get("focus")) for d in vres.get("violation_details", [])}
    bad_focus.discard(None)
    causal_logic_events = {local(d.get("focus")) for d in vres.get("violation_details", [])
                           if d["shape"] in CAUSAL_LOGIC}
    causal_logic_events.discard(None)
    integrity_bad = {local(d.get("focus")) for d in vres.get("violation_details", [])
                     if d["shape"] == "CausalAssertionIntegrityShape"}
    integrity_bad.discard(None)
    preflight_bad = set()
    if not vres["formal_ran"]:
        err = vres.get("formal_error") or ""
        preflight_bad = set(re.findall(r"inst/[^\s,/>\]]+/([A-Za-z0-9_.-]+)", err))

    ev_ids_all = {str(e.get("local_id")) for e in ex.get("events", [])}
    ca_ids_all = {str(c.get("local_id")) for c in ex.get("causal_assertions", [])}
    n0 = (len(ex.get("events", [])), len(ex.get("causal_assertions", [])))

    # 1) 因果逻辑违规：删除两端都在违规事件集合中的断言（保守：仅当断言两端都涉环）
    drop_causals = set(integrity_bad) & ca_ids_all
    for c in ex.get("causal_assertions", []):
        cid = str(c.get("local_id"))
        if (str(c.get("cause")) in causal_logic_events
                and str(c.get("effect")) in causal_logic_events):
            drop_causals.add(cid)
    # 1b) 时间倒置因果（CauseBeforeEffect）：任一端被点名即不可救药（L2 已试 3 轮），
    #     删除触及该端点的断言；MultiCauseMinShape 直接点名断言本身。
    time_inverted = {local(d.get("focus")) for d in vres.get("violation_details", [])
                     if d["shape"] == "CauseBeforeEffectShape"}
    time_inverted.discard(None)
    for c in ex.get("causal_assertions", []):
        if str(c.get("cause")) in time_inverted or str(c.get("effect")) in time_inverted:
            drop_causals.add(str(c.get("local_id")))
    mc_bad = {local(d.get("focus")) for d in vres.get("violation_details", [])
              if d["shape"] == "MultiCauseMinShape"}
    mc_bad.discard(None)
    drop_causals |= mc_bad & ca_ids_all
    # 1c) 无响应对象的 ResponseMeasure（respondsToEvent 缺失且无法补）→ 删该措施节点
    #     （0.04 已把措施类归位 events，这里同时兜底实体位残留）
    rm_bad = {local(d.get("focus")) for d in vres.get("violation_details", [])
              if d["shape"] == "ResponseMeasureEventShape"}
    rm_bad.discard(None)
    # 2) preflight 拒绝点名节点：因果删断言，事件最后手段删事件
    ent_ids_pre = {str(e.get("local_id")) for e in ex.get("entities", [])}
    drop_events = set(rm_bad & ev_ids_all)
    rm_bad_ents = rm_bad & ent_ids_pre
    if rm_bad_ents:
        ex["entities"] = [e for e in ex["entities"]
                          if str(e.get("local_id")) not in rm_bad_ents]
        log.append(f"确定性裁剪: 删无响应措施实体 {sorted(rm_bad_ents)}")
    for b in preflight_bad:
        if b in ca_ids_all:
            drop_causals.add(b)
        elif b in ev_ids_all:
            # 若是因果逻辑连带的事件，不删事件
            if b not in causal_logic_events:
                drop_events.add(b)
    ex["causal_assertions"] = [c for c in ex.get("causal_assertions", [])
                               if str(c.get("local_id")) not in drop_causals]
    ex["events"] = [e for e in ex.get("events", []) if str(e.get("local_id")) not in drop_events]
    # 3) 实体级最后手段：残留实体类违规（轨道缺失/观测系统无数据）→ 删实体并级联清引用
    ENTITY_SHAPES = {"SpaceObjectOrbitShape", "ObservationSystemDataShape",
                     "SensorDisjointShape"}
    drop_ents = {local(d.get("focus")) for d in vres.get("violation_details", [])
                 if d["shape"] in ENTITY_SHAPES}
    drop_ents.discard(None)
    ent_ids_all = {str(e.get("local_id")) for e in ex.get("entities", [])}
    drop_ents &= ent_ids_all
    if drop_ents:
        ex["entities"] = [e for e in ex["entities"]
                          if str(e.get("local_id")) not in drop_ents]
        for e in ex["events"] + ex["entities"]:
            slots = e.get("slots") or {}
            for slot, val in list(slots.items()):
                if PROP_KIND.get(slot) != "object":
                    continue
                vals = val if isinstance(val, list) else [val]
                kept = [v for v in vals if str(v) not in drop_ents]
                if not kept:
                    slots.pop(slot, None)
                elif isinstance(val, list):
                    slots[slot] = kept
                else:
                    slots[slot] = kept[0]
        log.append(f"确定性裁剪: 删实体 {sorted(drop_ents)}（级联清引用）")
    # 级联：引用被删事件的因果一并删除
    ev_ids = {str(e.get("local_id")) for e in ex["events"]}
    ex["causal_assertions"] = [c for c in ex["causal_assertions"]
                               if str(c.get("cause")) in ev_ids and str(c.get("effect")) in ev_ids]
    log.append(f"确定性裁剪: 删因果 {sorted(drop_causals)} 删事件 {sorted(drop_events)}; "
               f"事件 {n0[0]}→{len(ex['events'])}, 因果 {n0[1]}→{len(ex['causal_assertions'])}")
    return ex


# ---------------- 每页驱动 ----------------

def process_page(job: dict) -> dict:
    text_id = job["text_id"]
    text = job.get("text") or TEXTS[text_id]["text"]
    ex = json.loads(json.dumps(job["extraction"]))  # deep copy
    log: list[str] = []
    out = {"text_id": text_id}

    v0 = map_and_validate(ex, text_id)
    out["b_v1"] = v0

    hard = bool(job.get("l1_hard_causal_filter", False))
    ex = l1_repair(ex, log, text=text, hard_causal_filter=hard)
    v1 = map_and_validate(ex, text_id)
    out["c_l1"] = v1

    from openai import OpenAI
    client = OpenAI(base_url=job["base_url"], api_key="EMPTY")
    curve = [{"k": 0, "n_violations": v1["n_violations"],
              "formal_ran": v1["formal_ran"], "p_codes": v1["p_codes"]}]
    k = 0
    cur = v1
    l1_only = bool(job.get("l1_only", False))  # 消融：仅 L1 符号修复，禁用 L2 语义重抽
    no_prune = bool(job.get("no_prune", False))  # 消融：禁用末端确定性裁剪（Batch 8 重放）
    l2_io: list = []
    while k < (0 if l1_only else 3) and (cur["n_violations"] > 0 or not cur["formal_ran"]):
        k += 1
        instrs = build_l2_instructions(cur, ex)
        if not instrs:
            break
        ex = l2_round(client, job["model"], ex, instrs, text, job["seed"], log, io_log=l2_io)
        ex = l1_repair(ex, log, text=text, hard_causal_filter=hard)  # L2 重写后再过 L1
        cur = map_and_validate(ex, text_id)
        curve.append({"k": k, "n_violations": cur["n_violations"],
                      "formal_ran": cur["formal_ran"], "p_codes": cur["p_codes"],
                      "n_instructions": len(instrs)})
    # 最终保证
    if not no_prune and (cur["n_violations"] > 0 or not cur["formal_ran"]):
        ex = prune_unrepairable(ex, cur, log)
        cur = map_and_validate(ex, text_id)
        curve.append({"k": "prune", "n_violations": cur["n_violations"],
                      "formal_ran": cur["formal_ran"], "p_codes": cur["p_codes"]})
    out["c_full"] = cur
    out["l2_curve"] = curve
    out["repair_log"] = log
    out["l2_io"] = l2_io
    out["final_extraction"] = ex
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--extractions", default=str(ROOT / "outputs" / "pilot_exp_v1" / "extractions"))
    ap.add_argument("--out-dir", default=str(ROOT / "outputs" / "pilot_exp_v1" / "repair"))
    ap.add_argument("--model", default="qwen14b")
    ap.add_argument("--base-url", default="http://127.0.0.1:8000/v1")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--workers", type=int, default=5)
    ap.add_argument("--limit", type=int, default=0)
    args = ap.parse_args()

    jobs = []
    for f in sorted(Path(args.extractions).glob("*.json")):
        d = json.load(open(f))
        jobs.append({"text_id": d["text_id"], "extraction": d["extraction"],
                     "model": args.model, "base_url": args.base_url, "seed": args.seed})
    if args.limit:
        jobs = jobs[:args.limit]
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    results = []
    with Pool(args.workers) as pool:
        for k, r in enumerate(pool.imap_unordered(process_page, jobs)):
            results.append(r)
            (out_dir / f"{r['text_id']}.json").write_text(
                json.dumps(r, ensure_ascii=False, indent=2), encoding="utf-8")
            print(f"[repair] {k+1}/{len(jobs)} {r['text_id']}: "
                  f"Bv1 违规={r['b_v1']['n_violations']} formal={r['b_v1']['formal_ran']} | "
                  f"L1 后={r['c_l1']['n_violations']}/{r['c_l1']['formal_ran']} | "
                  f"终={r['c_full']['n_violations']}/{r['c_full']['formal_ran']} "
                  f"curve={[c['n_violations'] for c in r['l2_curve']]}", flush=True)
    (out_dir / "_all_results.json").write_text(
        json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[repair] 全部完成 {len(results)} 页 -> {out_dir}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
