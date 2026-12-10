#!/usr/bin/env python3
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


@dataclass
class OrbitManeuverEvent(ExtractionBase):
"""OrbitManeuverEvent — 编译自 TC-SSSAO（继承链: OrbitManeuverEvent < OrbitalEvent < SpaceEvent < ObjectBehaviorEvent）

  ⚠ R9 因果时序：原因事件不得晚于结果事件（causesEvent 两端 hasOccurrenceTime 有序）。
  ⚠ R10/R11：因果关系不得双向、不得成环。
"""
    affectsObject: Optional[List[str]] = None  # [RULE-CRITICAL: R3] [REQUIRED: OWL∃(SpaceEvent)]  # range: SpaceObject
    affectsOrbit: Optional[List[str]] = None  # [REQUIRED: OWL∃(ObjectBehaviorEvent)]  # range: Orbit
    affectsState: Optional[List[str]] = None  # range: SituationState
    causedByEvent: Optional[List[str]] = None  # range: SpaceEvent
    causesEvent: Optional[List[str]] = None  # [RULE-CRITICAL: R9/R10/R11]  # range: SpaceEvent
    changesOrbit: Optional[List[str]] = None  # [REQUIRED: OWL∃(OrbitManeuverEvent)]  # range: Orbit
    containsEvent: Optional[List[str]] = None  # range: SpaceEvent
    detectedFromData: Optional[List[str]] = None  # [RULE-CRITICAL: R3/R13]  # range: SSAData
    followsEvent: Optional[List[str]] = None  # range: SpaceEvent
    hasDuration: Optional[str] = None  # [REQUIRED: OWL∃(SpaceEvent)]  # range: duration
    hasEncounterID: Optional[str] = None  # range: string
    hasEndTime: Optional[str] = None  # [RULE-CRITICAL: R2] [REQUIRED: OWL∃(SpaceEvent)]  # range: dateTime
    hasEventConfidence: Optional[float] = None  # [REQUIRED: OWL∃(SpaceEvent)]  # range: float
    hasEventDescription: Optional[str] = None  # [REQUIRED: OWL∃(SpaceEvent)]  # range: string
    hasEventID: Optional[str] = None  # [REQUIRED: OWL∃(SpaceEvent)]  # range: string
    hasEventLevel: Optional[str] = None  # [REQUIRED: OWL∃(SpaceEvent)]  # range: string
    hasEventType: Optional[str] = None  # [REQUIRED: OWL∃(SpaceEvent)]  # range: string
    hasManeuverType: Optional[str] = None  # [REQUIRED: OWL∃(OrbitManeuverEvent)]  # range: string
    hasOccurrenceTime: Optional[str] = None  # [RULE-CRITICAL: R1/R9] [REQUIRED: OWL∃(SpaceEvent)]  # range: dateTime
    hasStartTime: Optional[str] = None  # [RULE-CRITICAL: R2] [REQUIRED: OWL∃(SpaceEvent)]  # range: dateTime
    implementsMeasure: Optional[List[str]] = None  # range: ResponseMeasure
    increasesThreat: Optional[List[str]] = None  # range: SecurityThreat
    indicatesThreat: Optional[List[str]] = None  # range: SecurityThreat
    involvesObject: Optional[List[str]] = None  # [REQUIRED: OWL∃(OrbitManeuverEvent),OWL∃(OrbitalEvent)]  # range: SpaceObject
    leadsToState: Optional[List[str]] = None  # range: SituationState
    meetsEvent: Optional[List[str]] = None  # range: SpaceEvent
    occursAtTime: Optional[List[str]] = None  # range: TimeInstant
    occursDuringEvent: Optional[List[str]] = None  # range: SpaceEvent
    occursInOrbit: Optional[List[str]] = None  # [REQUIRED: OWL∃(OrbitalEvent),OWL∃(SpaceEvent)]  # range: Orbit
    occursInTimeInterval: Optional[List[str]] = None  # range: TimeInterval
    overlapsWithEvent: Optional[List[str]] = None  # range: SpaceEvent
    precedesEvent: Optional[List[str]] = None  # [RULE-CRITICAL: R3]  # range: SpaceEvent
    resultedFromEvent: Optional[List[str]] = None  # range: SpaceEvent
    resultsInEvent: Optional[List[str]] = None  # range: SpaceEvent
    supportedByData: Optional[List[str]] = None  # [RULE-CRITICAL: R3/R13]  # range: SSAData
    triggersEvent: Optional[List[str]] = None  # range: SpaceEvent
    triggersState: Optional[List[str]] = None  # range: SituationState
    updatesState: Optional[List[str]] = None  # range: SituationState

@dataclass
class FragmentationEvent(ExtractionBase):
"""FragmentationEvent — 编译自 TC-SSSAO（继承链: FragmentationEvent < OrbitalEvent < SpaceEvent）

  ⚠ R9 因果时序：原因事件不得晚于结果事件（causesEvent 两端 hasOccurrenceTime 有序）。
  ⚠ R10/R11：因果关系不得双向、不得成环。
"""
    affectsObject: Optional[List[str]] = None  # [REQUIRED: OWL∃(SpaceEvent)]  # range: SpaceObject
    affectsOrbit: Optional[List[str]] = None  # range: Orbit
    affectsState: Optional[List[str]] = None  # range: SituationState
    causedByEvent: Optional[List[str]] = None  # range: SpaceEvent
    causesEvent: Optional[List[str]] = None  # [RULE-CRITICAL: R9/R10/R11]  # range: SpaceEvent
    changesOrbit: Optional[List[str]] = None  # range: Orbit
    containsEvent: Optional[List[str]] = None  # range: SpaceEvent
    detectedFromData: Optional[List[str]] = None  # [RULE-CRITICAL: R13]  # range: SSAData
    followsEvent: Optional[List[str]] = None  # range: SpaceEvent
    hasDuration: Optional[str] = None  # [REQUIRED: OWL∃(SpaceEvent)]  # range: duration
    hasEncounterID: Optional[str] = None  # range: string
    hasEndTime: Optional[str] = None  # [RULE-CRITICAL: R2] [REQUIRED: OWL∃(SpaceEvent)]  # range: dateTime
    hasEventConfidence: Optional[float] = None  # [REQUIRED: OWL∃(SpaceEvent)]  # range: float
    hasEventDescription: Optional[str] = None  # [REQUIRED: OWL∃(SpaceEvent)]  # range: string
    hasEventID: Optional[str] = None  # [REQUIRED: OWL∃(SpaceEvent)]  # range: string
    hasEventLevel: Optional[str] = None  # [REQUIRED: OWL∃(SpaceEvent)]  # range: string
    hasEventType: Optional[str] = None  # [REQUIRED: OWL∃(SpaceEvent)]  # range: string
    hasOccurrenceTime: Optional[str] = None  # [RULE-CRITICAL: R1/R9] [REQUIRED: OWL∃(SpaceEvent)]  # range: dateTime
    hasStartTime: Optional[str] = None  # [RULE-CRITICAL: R2] [REQUIRED: OWL∃(SpaceEvent)]  # range: dateTime
    implementsMeasure: Optional[List[str]] = None  # range: ResponseMeasure
    increasesThreat: Optional[List[str]] = None  # range: SecurityThreat
    indicatesThreat: Optional[List[str]] = None  # range: SecurityThreat
    involvesObject: Optional[List[str]] = None  # [REQUIRED: OWL∃(FragmentationEvent),OWL∃(OrbitalEvent)]  # range: SpaceObject
    leadsToState: Optional[List[str]] = None  # range: SituationState
    meetsEvent: Optional[List[str]] = None  # range: SpaceEvent
    occursAtTime: Optional[List[str]] = None  # range: TimeInstant
    occursDuringEvent: Optional[List[str]] = None  # range: SpaceEvent
    occursInOrbit: Optional[List[str]] = None  # [REQUIRED: OWL∃(OrbitalEvent),OWL∃(SpaceEvent)]  # range: Orbit
    occursInTimeInterval: Optional[List[str]] = None  # range: TimeInterval
    overlapsWithEvent: Optional[List[str]] = None  # range: SpaceEvent
    precedesEvent: Optional[List[str]] = None  # range: SpaceEvent
    resultedFromEvent: Optional[List[str]] = None  # range: SpaceEvent
    resultsInEvent: Optional[List[str]] = None  # range: SpaceEvent
    supportedByData: Optional[List[str]] = None  # [RULE-CRITICAL: R13]  # range: SSAData
    triggersEvent: Optional[List[str]] = None  # range: SpaceEvent
    triggersState: Optional[List[str]] = None  # range: SituationState
    updatesState: Optional[List[str]] = None  # range: SituationState

@dataclass
class DetectionEvent(ExtractionBase):
"""DetectionEvent — 编译自 TC-SSSAO（继承链: DetectionEvent < ObservationEvent < SpaceEvent）

  ⚠ ObservationEventDataPropertyMisuseShape：ObservationEvent 不得使用数据专属属性 hasFeatureOfInterest（应使用 hasObservationResult/detectedFromData）。
  ⚠ R9 因果时序：原因事件不得晚于结果事件（causesEvent 两端 hasOccurrenceTime 有序）。
  ⚠ R10/R11：因果关系不得双向、不得成环。
"""
    affectsObject: Optional[List[str]] = None  # [REQUIRED: OWL∃(SpaceEvent)]  # range: SpaceObject
    affectsOrbit: Optional[List[str]] = None  # range: Orbit
    affectsState: Optional[List[str]] = None  # range: SituationState
    causedByEvent: Optional[List[str]] = None  # range: SpaceEvent
    causesEvent: Optional[List[str]] = None  # [RULE-CRITICAL: R9/R10/R11]  # range: SpaceEvent
    changesOrbit: Optional[List[str]] = None  # range: Orbit
    containsEvent: Optional[List[str]] = None  # range: SpaceEvent
    detectedFromData: Optional[List[str]] = None  # [RULE-CRITICAL: R13] [REQUIRED: OWL∃(ObservationEvent)]  # range: SSAData
    followsEvent: Optional[List[str]] = None  # range: SpaceEvent
    hasDuration: Optional[str] = None  # [REQUIRED: OWL∃(SpaceEvent)]  # range: duration
    hasEncounterID: Optional[str] = None  # range: string
    hasEndTime: Optional[str] = None  # [RULE-CRITICAL: R2] [REQUIRED: OWL∃(SpaceEvent)]  # range: dateTime
    hasEventConfidence: Optional[float] = None  # [REQUIRED: OWL∃(SpaceEvent)]  # range: float
    hasEventDescription: Optional[str] = None  # [REQUIRED: OWL∃(SpaceEvent)]  # range: string
    hasEventID: Optional[str] = None  # [REQUIRED: OWL∃(SpaceEvent)]  # range: string
    hasEventLevel: Optional[str] = None  # [REQUIRED: OWL∃(SpaceEvent)]  # range: string
    hasEventType: Optional[str] = None  # [REQUIRED: OWL∃(SpaceEvent)]  # range: string
    hasOccurrenceTime: Optional[str] = None  # [RULE-CRITICAL: R1/R9] [REQUIRED: OWL∃(SpaceEvent)]  # range: dateTime
    hasStartTime: Optional[str] = None  # [RULE-CRITICAL: R2] [REQUIRED: OWL∃(SpaceEvent)]  # range: dateTime
    implementsMeasure: Optional[List[str]] = None  # range: ResponseMeasure
    increasesThreat: Optional[List[str]] = None  # range: SecurityThreat
    indicatesThreat: Optional[List[str]] = None  # range: SecurityThreat
    involvesObject: Optional[List[str]] = None  # [REQUIRED: OWL∃(SpaceEvent)]  # range: SpaceObject
    leadsToState: Optional[List[str]] = None  # range: SituationState
    meetsEvent: Optional[List[str]] = None  # range: SpaceEvent
    observedBySensor: Optional[List[str]] = None  # [REQUIRED: OWL∃(ObservationEvent)]  # range: Sensor
    occursAtTime: Optional[List[str]] = None  # range: TimeInstant
    occursDuringEvent: Optional[List[str]] = None  # range: SpaceEvent
    occursInOrbit: Optional[List[str]] = None  # [REQUIRED: OWL∃(SpaceEvent)]  # range: Orbit
    occursInTimeInterval: Optional[List[str]] = None  # range: TimeInterval
    overlapsWithEvent: Optional[List[str]] = None  # range: SpaceEvent
    precedesEvent: Optional[List[str]] = None  # range: SpaceEvent
    resultedFromEvent: Optional[List[str]] = None  # range: SpaceEvent
    resultsInEvent: Optional[List[str]] = None  # range: SpaceEvent
    supportedByData: Optional[List[str]] = None  # [RULE-CRITICAL: R13]  # range: SSAData
    triggersEvent: Optional[List[str]] = None  # range: SpaceEvent
    triggersState: Optional[List[str]] = None  # range: SituationState
    updatesState: Optional[List[str]] = None  # range: SituationState

@dataclass
class TrackingEvent(ExtractionBase):
"""TrackingEvent — 编译自 TC-SSSAO（继承链: TrackingEvent < ObservationEvent < SpaceEvent）

  ⚠ ObservationEventDataPropertyMisuseShape：ObservationEvent 不得使用数据专属属性 hasFeatureOfInterest（应使用 hasObservationResult/detectedFromData）。
  ⚠ R9 因果时序：原因事件不得晚于结果事件（causesEvent 两端 hasOccurrenceTime 有序）。
  ⚠ R10/R11：因果关系不得双向、不得成环。
"""
    affectsObject: Optional[List[str]] = None  # [REQUIRED: OWL∃(SpaceEvent)]  # range: SpaceObject
    affectsOrbit: Optional[List[str]] = None  # range: Orbit
    affectsState: Optional[List[str]] = None  # range: SituationState
    causedByEvent: Optional[List[str]] = None  # range: SpaceEvent
    causesEvent: Optional[List[str]] = None  # [RULE-CRITICAL: R9/R10/R11]  # range: SpaceEvent
    changesOrbit: Optional[List[str]] = None  # range: Orbit
    containsEvent: Optional[List[str]] = None  # range: SpaceEvent
    detectedFromData: Optional[List[str]] = None  # [RULE-CRITICAL: R13] [REQUIRED: OWL∃(ObservationEvent)]  # range: SSAData
    followsEvent: Optional[List[str]] = None  # range: SpaceEvent
    hasDuration: Optional[str] = None  # [REQUIRED: OWL∃(SpaceEvent)]  # range: duration
    hasEncounterID: Optional[str] = None  # range: string
    hasEndTime: Optional[str] = None  # [RULE-CRITICAL: R2] [REQUIRED: OWL∃(SpaceEvent)]  # range: dateTime
    hasEventConfidence: Optional[float] = None  # [REQUIRED: OWL∃(SpaceEvent)]  # range: float
    hasEventDescription: Optional[str] = None  # [REQUIRED: OWL∃(SpaceEvent)]  # range: string
    hasEventID: Optional[str] = None  # [REQUIRED: OWL∃(SpaceEvent)]  # range: string
    hasEventLevel: Optional[str] = None  # [REQUIRED: OWL∃(SpaceEvent)]  # range: string
    hasEventType: Optional[str] = None  # [REQUIRED: OWL∃(SpaceEvent)]  # range: string
    hasOccurrenceTime: Optional[str] = None  # [RULE-CRITICAL: R1/R9] [REQUIRED: OWL∃(SpaceEvent)]  # range: dateTime
    hasStartTime: Optional[str] = None  # [RULE-CRITICAL: R2] [REQUIRED: OWL∃(SpaceEvent)]  # range: dateTime
    implementsMeasure: Optional[List[str]] = None  # range: ResponseMeasure
    increasesThreat: Optional[List[str]] = None  # range: SecurityThreat
    indicatesThreat: Optional[List[str]] = None  # range: SecurityThreat
    involvesObject: Optional[List[str]] = None  # [REQUIRED: OWL∃(SpaceEvent)]  # range: SpaceObject
    leadsToState: Optional[List[str]] = None  # range: SituationState
    meetsEvent: Optional[List[str]] = None  # range: SpaceEvent
    observedBySensor: Optional[List[str]] = None  # [REQUIRED: OWL∃(ObservationEvent)]  # range: Sensor
    occursAtTime: Optional[List[str]] = None  # range: TimeInstant
    occursDuringEvent: Optional[List[str]] = None  # range: SpaceEvent
    occursInOrbit: Optional[List[str]] = None  # [REQUIRED: OWL∃(SpaceEvent)]  # range: Orbit
    occursInTimeInterval: Optional[List[str]] = None  # range: TimeInterval
    overlapsWithEvent: Optional[List[str]] = None  # range: SpaceEvent
    precedesEvent: Optional[List[str]] = None  # range: SpaceEvent
    resultedFromEvent: Optional[List[str]] = None  # range: SpaceEvent
    resultsInEvent: Optional[List[str]] = None  # range: SpaceEvent
    supportedByData: Optional[List[str]] = None  # [RULE-CRITICAL: R13]  # range: SSAData
    triggersEvent: Optional[List[str]] = None  # range: SpaceEvent
    triggersState: Optional[List[str]] = None  # range: SituationState
    updatesState: Optional[List[str]] = None  # range: SituationState

@dataclass
class ApproachEvent(ExtractionBase):
"""ApproachEvent — 编译自 TC-SSSAO（继承链: ApproachEvent < SpatialRelationEvent < SpaceEvent）

  ⚠ primary != secondary：hasPrimaryObject 与 hasSecondaryObject 必须为互异 IRI（P18）。
  ⚠ R9 因果时序：原因事件不得晚于结果事件（causesEvent 两端 hasOccurrenceTime 有序）。
  ⚠ R10/R11：因果关系不得双向、不得成环。
"""
    affectsObject: Optional[List[str]] = None  # [REQUIRED: OWL∃(SpaceEvent)]  # range: SpaceObject
    affectsOrbit: Optional[List[str]] = None  # range: Orbit
    affectsState: Optional[List[str]] = None  # range: SituationState
    causedByEvent: Optional[List[str]] = None  # range: SpaceEvent
    causesEvent: Optional[List[str]] = None  # [RULE-CRITICAL: R9/R10/R11]  # range: SpaceEvent
    changesOrbit: Optional[List[str]] = None  # range: Orbit
    containsEvent: Optional[List[str]] = None  # range: SpaceEvent
    detectedFromData: Optional[List[str]] = None  # [RULE-CRITICAL: R4/R13]  # range: SSAData
    followsEvent: Optional[List[str]] = None  # range: SpaceEvent
    hasDuration: Optional[str] = None  # [REQUIRED: OWL∃(SpaceEvent)]  # range: duration
    hasEncounterID: Optional[str] = None  # range: string
    hasEndTime: Optional[str] = None  # [RULE-CRITICAL: R2] [REQUIRED: OWL∃(SpaceEvent)]  # range: dateTime
    hasEventConfidence: Optional[float] = None  # [REQUIRED: OWL∃(SpaceEvent)]  # range: float
    hasEventDescription: Optional[str] = None  # [REQUIRED: OWL∃(SpaceEvent)]  # range: string
    hasEventID: Optional[str] = None  # [REQUIRED: OWL∃(SpaceEvent)]  # range: string
    hasEventLevel: Optional[str] = None  # [REQUIRED: OWL∃(SpaceEvent)]  # range: string
    hasEventType: Optional[str] = None  # [REQUIRED: OWL∃(SpaceEvent)]  # range: string
    hasOccurrenceTime: Optional[str] = None  # [RULE-CRITICAL: R1/R9] [REQUIRED: OWL∃(SpaceEvent)]  # range: dateTime
    hasPrimaryObject: Optional[str] = None  # [RULE-CRITICAL: R4] [REQUIRED: OWL∃(SpatialRelationEvent),SHACL minCount(ApproachEventSpatialPairShape)] [MAX 1]  # range: SpaceObject
    hasRelativeDistance: Optional[float] = None  # range: float
    hasSecondaryObject: Optional[str] = None  # [RULE-CRITICAL: R4] [REQUIRED: OWL∃(SpatialRelationEvent),SHACL minCount(ApproachEventSpatialPairShape)] [MAX 1]  # range: SpaceObject
    hasSpatialRelationship: Optional[str] = None  # [REQUIRED: OWL∃(SpatialRelationEvent)]  # range: string
    hasStartTime: Optional[str] = None  # [RULE-CRITICAL: R2] [REQUIRED: OWL∃(SpaceEvent)]  # range: dateTime
    implementsMeasure: Optional[List[str]] = None  # range: ResponseMeasure
    increasesThreat: Optional[List[str]] = None  # range: SecurityThreat
    indicatesThreat: Optional[List[str]] = None  # range: SecurityThreat
    involvesObject: Optional[List[str]] = None  # [REQUIRED: OWL∃(SpaceEvent)]  # range: SpaceObject
    leadsToState: Optional[List[str]] = None  # range: SituationState
    meetsEvent: Optional[List[str]] = None  # range: SpaceEvent
    occursAtTime: Optional[List[str]] = None  # range: TimeInstant
    occursDuringEvent: Optional[List[str]] = None  # range: SpaceEvent
    occursInOrbit: Optional[List[str]] = None  # [REQUIRED: OWL∃(SpaceEvent)]  # range: Orbit
    occursInTimeInterval: Optional[List[str]] = None  # range: TimeInterval
    overlapsWithEvent: Optional[List[str]] = None  # range: SpaceEvent
    precedesEvent: Optional[List[str]] = None  # [RULE-CRITICAL: R4]  # range: SpaceEvent
    resultedFromEvent: Optional[List[str]] = None  # range: SpaceEvent
    resultsInEvent: Optional[List[str]] = None  # range: SpaceEvent
    supportedByData: Optional[List[str]] = None  # [RULE-CRITICAL: R4/R13]  # range: SSAData
    triggersEvent: Optional[List[str]] = None  # range: SpaceEvent
    triggersState: Optional[List[str]] = None  # range: SituationState
    updatesState: Optional[List[str]] = None  # range: SituationState

@dataclass
class CollisionRiskEvent(ExtractionBase):
"""CollisionRiskEvent — 编译自 TC-SSSAO（继承链: CollisionRiskEvent < SpatialRelationEvent < SpaceEvent < RiskEvent）

  ⚠ primary != secondary：hasPrimaryObject 与 hasSecondaryObject 必须为互异 IRI（P18）。
  ⚠ R9 因果时序：原因事件不得晚于结果事件（causesEvent 两端 hasOccurrenceTime 有序）。
  ⚠ R10/R11：因果关系不得双向、不得成环。
"""
    affectsObject: Optional[List[str]] = None  # [REQUIRED: OWL∃(SpaceEvent)]  # range: SpaceObject
    affectsOrbit: Optional[List[str]] = None  # range: Orbit
    affectsState: Optional[List[str]] = None  # range: SituationState
    causedByEvent: Optional[List[str]] = None  # range: SpaceEvent
    causesEvent: Optional[List[str]] = None  # [RULE-CRITICAL: R9/R10/R11]  # range: SpaceEvent
    changesOrbit: Optional[List[str]] = None  # range: Orbit
    containsEvent: Optional[List[str]] = None  # range: SpaceEvent
    detectedFromData: Optional[List[str]] = None  # [RULE-CRITICAL: R5/R6/R7/R8/R13]  # range: SSAData
    followsEvent: Optional[List[str]] = None  # range: SpaceEvent
    hasCollisionProbability: Optional[float] = None  # [RULE-CRITICAL: R5/R6/R7/R8] [REQUIRED: OWL∃(CollisionRiskEvent)]  # range: float
    hasCombinedHardBodyRadius: Optional[float] = None  # [RULE-CRITICAL: R5/R6/R7/R8]  # range: float
    hasDuration: Optional[str] = None  # [REQUIRED: OWL∃(SpaceEvent)]  # range: duration
    hasEncounterID: Optional[str] = None  # [RULE-CRITICAL: B3] [REQUIRED: OWL∃(CollisionRiskEvent)]  # range: string
    hasEndTime: Optional[str] = None  # [RULE-CRITICAL: R2] [REQUIRED: OWL∃(SpaceEvent)]  # range: dateTime
    hasEventConfidence: Optional[float] = None  # [REQUIRED: OWL∃(SpaceEvent)]  # range: float
    hasEventDescription: Optional[str] = None  # [REQUIRED: OWL∃(SpaceEvent)]  # range: string
    hasEventID: Optional[str] = None  # [REQUIRED: OWL∃(SpaceEvent)]  # range: string
    hasEventLevel: Optional[str] = None  # [REQUIRED: OWL∃(SpaceEvent)]  # range: string
    hasEventType: Optional[str] = None  # [REQUIRED: OWL∃(SpaceEvent)]  # range: string
    hasOccurrenceTime: Optional[str] = None  # [RULE-CRITICAL: B3/R1/R9] [REQUIRED: OWL∃(SpaceEvent)]  # range: dateTime
    hasPredictedMissDistance: Optional[float] = None  # [RULE-CRITICAL: R5/R6/R7/R8] [REQUIRED: OWL∃(CollisionRiskEvent)]  # range: float
    hasPrimaryObject: Optional[str] = None  # [RULE-CRITICAL: B3] [REQUIRED: OWL∃(SpatialRelationEvent),SHACL minCount(CollisionRiskEventSpatialPairShape)] [MAX 1]  # range: SpaceObject
    hasRelativeDistance: Optional[float] = None  # range: float
    hasRiskValue: Optional[float] = None  # range: float
    hasSecondaryObject: Optional[str] = None  # [RULE-CRITICAL: B3] [REQUIRED: OWL∃(SpatialRelationEvent),SHACL minCount(CollisionRiskEventSpatialPairShape)] [MAX 1]  # range: SpaceObject
    hasSpatialRelationship: Optional[str] = None  # [REQUIRED: OWL∃(SpatialRelationEvent)]  # range: string
    hasStartTime: Optional[str] = None  # [RULE-CRITICAL: R2] [REQUIRED: OWL∃(SpaceEvent)]  # range: dateTime
    implementsMeasure: Optional[List[str]] = None  # range: ResponseMeasure
    increasesThreat: Optional[List[str]] = None  # range: SecurityThreat
    indicatesThreat: Optional[List[str]] = None  # range: SecurityThreat
    involvesObject: Optional[List[str]] = None  # [REQUIRED: OWL∃(SpaceEvent)]  # range: SpaceObject
    leadsToState: Optional[List[str]] = None  # [RULE-CRITICAL: B3]  # range: SituationState
    meetsEvent: Optional[List[str]] = None  # range: SpaceEvent
    occursAtTime: Optional[List[str]] = None  # range: TimeInstant
    occursDuringEvent: Optional[List[str]] = None  # range: SpaceEvent
    occursInOrbit: Optional[List[str]] = None  # [REQUIRED: OWL∃(SpaceEvent)]  # range: Orbit
    occursInTimeInterval: Optional[List[str]] = None  # range: TimeInterval
    overlapsWithEvent: Optional[List[str]] = None  # range: SpaceEvent
    precedesEvent: Optional[List[str]] = None  # range: SpaceEvent
    resultedFromEvent: Optional[List[str]] = None  # range: SpaceEvent
    resultsInEvent: Optional[List[str]] = None  # range: SpaceEvent
    supportedByData: Optional[List[str]] = None  # [RULE-CRITICAL: R5/R6/R7/R8/R13]  # range: SSAData
    triggersEvent: Optional[List[str]] = None  # range: SpaceEvent
    triggersState: Optional[List[str]] = None  # range: SituationState
    updatesState: Optional[List[str]] = None  # range: SituationState

@dataclass
class DebrisRiskEvent(ExtractionBase):
"""DebrisRiskEvent — 编译自 TC-SSSAO（继承链: DebrisRiskEvent < RiskEvent < SpaceEvent）

  ⚠ R9 因果时序：原因事件不得晚于结果事件（causesEvent 两端 hasOccurrenceTime 有序）。
  ⚠ R10/R11：因果关系不得双向、不得成环。
"""
    affectsObject: Optional[List[str]] = None  # [REQUIRED: OWL∃(SpaceEvent)]  # range: SpaceObject
    affectsOrbit: Optional[List[str]] = None  # range: Orbit
    affectsState: Optional[List[str]] = None  # range: SituationState
    causedByEvent: Optional[List[str]] = None  # range: SpaceEvent
    causesEvent: Optional[List[str]] = None  # [RULE-CRITICAL: R9/R10/R11]  # range: SpaceEvent
    changesOrbit: Optional[List[str]] = None  # range: Orbit
    containsEvent: Optional[List[str]] = None  # range: SpaceEvent
    detectedFromData: Optional[List[str]] = None  # [RULE-CRITICAL: R13]  # range: SSAData
    followsEvent: Optional[List[str]] = None  # range: SpaceEvent
    hasDuration: Optional[str] = None  # [REQUIRED: OWL∃(SpaceEvent)]  # range: duration
    hasEncounterID: Optional[str] = None  # range: string
    hasEndTime: Optional[str] = None  # [RULE-CRITICAL: R2] [REQUIRED: OWL∃(SpaceEvent)]  # range: dateTime
    hasEventConfidence: Optional[float] = None  # [REQUIRED: OWL∃(SpaceEvent)]  # range: float
    hasEventDescription: Optional[str] = None  # [REQUIRED: OWL∃(SpaceEvent)]  # range: string
    hasEventID: Optional[str] = None  # [REQUIRED: OWL∃(SpaceEvent)]  # range: string
    hasEventLevel: Optional[str] = None  # [REQUIRED: OWL∃(SpaceEvent)]  # range: string
    hasEventType: Optional[str] = None  # [REQUIRED: OWL∃(SpaceEvent)]  # range: string
    hasOccurrenceTime: Optional[str] = None  # [RULE-CRITICAL: R1/R9] [REQUIRED: OWL∃(SpaceEvent)]  # range: dateTime
    hasRiskValue: Optional[float] = None  # range: float
    hasStartTime: Optional[str] = None  # [RULE-CRITICAL: R2] [REQUIRED: OWL∃(SpaceEvent)]  # range: dateTime
    implementsMeasure: Optional[List[str]] = None  # range: ResponseMeasure
    increasesThreat: Optional[List[str]] = None  # range: SecurityThreat
    indicatesThreat: Optional[List[str]] = None  # range: SecurityThreat
    involvesObject: Optional[List[str]] = None  # [REQUIRED: OWL∃(SpaceEvent)]  # range: SpaceObject
    leadsToState: Optional[List[str]] = None  # range: SituationState
    meetsEvent: Optional[List[str]] = None  # range: SpaceEvent
    occursAtTime: Optional[List[str]] = None  # range: TimeInstant
    occursDuringEvent: Optional[List[str]] = None  # range: SpaceEvent
    occursInOrbit: Optional[List[str]] = None  # [REQUIRED: OWL∃(SpaceEvent)]  # range: Orbit
    occursInTimeInterval: Optional[List[str]] = None  # range: TimeInterval
    overlapsWithEvent: Optional[List[str]] = None  # range: SpaceEvent
    precedesEvent: Optional[List[str]] = None  # range: SpaceEvent
    resultedFromEvent: Optional[List[str]] = None  # range: SpaceEvent
    resultsInEvent: Optional[List[str]] = None  # range: SpaceEvent
    supportedByData: Optional[List[str]] = None  # [RULE-CRITICAL: B4/R13]  # range: SSAData
    triggersEvent: Optional[List[str]] = None  # range: SpaceEvent
    triggersState: Optional[List[str]] = None  # range: SituationState
    updatesState: Optional[List[str]] = None  # range: SituationState

@dataclass
class DirectCausalAssertion(ExtractionBase):
"""DirectCausalAssertion — 编译自 TC-SSSAO（继承链: DirectCausalAssertion < CausalAssertion）
"""
    hasCausalConfidence: Optional[float] = None  # [MAX 1]  # range: float
    hasCausalEvidence: Optional[List[str]] = None  # [REQUIRED: SHACL minCount(CausalAssertionIntegrityShape)]  # range: SSAData
    hasCausalMechanism: Optional[str] = None  # range: string
    hasCause: Optional[List[str]] = None  # [RULE-CRITICAL: B1] [REQUIRED: SHACL minCount(CausalAssertionIntegrityShape)]  # range: SpaceEvent
    hasEffect: Optional[str] = None  # [RULE-CRITICAL: B1] [REQUIRED: OWL 基数=1(CausalAssertion),SHACL minCount(CausalAssertionIntegrityShape)] [MAX 1]  # range: SpaceEvent

@dataclass
class IndirectCausalAssertion(ExtractionBase):
"""IndirectCausalAssertion — 编译自 TC-SSSAO（继承链: IndirectCausalAssertion < CausalAssertion）
"""
    hasCausalConfidence: Optional[float] = None  # [MAX 1]  # range: float
    hasCausalEvidence: Optional[List[str]] = None  # [REQUIRED: SHACL minCount(CausalAssertionIntegrityShape)]  # range: SSAData
    hasCausalMechanism: Optional[str] = None  # range: string
    hasCause: Optional[List[str]] = None  # [RULE-CRITICAL: B1] [REQUIRED: SHACL minCount(CausalAssertionIntegrityShape)]  # range: SpaceEvent
    hasEffect: Optional[str] = None  # [RULE-CRITICAL: B1] [REQUIRED: OWL 基数=1(CausalAssertion),SHACL minCount(CausalAssertionIntegrityShape)] [MAX 1]  # range: SpaceEvent

@dataclass
class PromotingCausalAssertion(ExtractionBase):
"""PromotingCausalAssertion — 编译自 TC-SSSAO（继承链: PromotingCausalAssertion < CausalAssertion）
"""
    hasCausalConfidence: Optional[float] = None  # [MAX 1]  # range: float
    hasCausalEvidence: Optional[List[str]] = None  # [REQUIRED: SHACL minCount(CausalAssertionIntegrityShape)]  # range: SSAData
    hasCausalMechanism: Optional[str] = None  # range: string
    hasCause: Optional[List[str]] = None  # [RULE-CRITICAL: B1] [REQUIRED: SHACL minCount(CausalAssertionIntegrityShape)]  # range: SpaceEvent
    hasEffect: Optional[str] = None  # [RULE-CRITICAL: B1] [REQUIRED: OWL 基数=1(CausalAssertion),SHACL minCount(CausalAssertionIntegrityShape)] [MAX 1]  # range: SpaceEvent

@dataclass
class InhibitingCausalAssertion(ExtractionBase):
"""InhibitingCausalAssertion — 编译自 TC-SSSAO（继承链: InhibitingCausalAssertion < CausalAssertion）
"""
    hasCausalConfidence: Optional[float] = None  # [MAX 1]  # range: float
    hasCausalEvidence: Optional[List[str]] = None  # [REQUIRED: SHACL minCount(CausalAssertionIntegrityShape)]  # range: SSAData
    hasCausalMechanism: Optional[str] = None  # range: string
    hasCause: Optional[List[str]] = None  # [RULE-CRITICAL: B1] [REQUIRED: SHACL minCount(CausalAssertionIntegrityShape)]  # range: SpaceEvent
    hasEffect: Optional[str] = None  # [RULE-CRITICAL: B1] [REQUIRED: OWL 基数=1(CausalAssertion),SHACL minCount(CausalAssertionIntegrityShape)] [MAX 1]  # range: SpaceEvent

@dataclass
class MultiCauseAssertion(ExtractionBase):
"""MultiCauseAssertion — 编译自 TC-SSSAO（继承链: MultiCauseAssertion < CausalAssertion）
"""
    hasCausalConfidence: Optional[float] = None  # [MAX 1]  # range: float
    hasCausalEvidence: Optional[List[str]] = None  # [REQUIRED: SHACL minCount(CausalAssertionIntegrityShape)]  # range: SSAData
    hasCausalMechanism: Optional[str] = None  # range: string
    hasCause: Optional[List[str]] = None  # [RULE-CRITICAL: B1] [REQUIRED: SHACL minCount(MultiCauseMinShape),SHACL minCount(CausalAssertionIntegrityShape)]  # range: SpaceEvent
    hasEffect: Optional[str] = None  # [RULE-CRITICAL: B1] [REQUIRED: OWL 基数=1(CausalAssertion),SHACL minCount(CausalAssertionIntegrityShape)] [MAX 1]  # range: SpaceEvent

@dataclass
class SpaceObject(ExtractionBase):
"""SpaceObject — 编译自 TC-SSSAO（继承链: SpaceObject）
"""
    hasLaunchCountry: Optional[str] = None  # range: string
    hasLaunchDate: Optional[str] = None  # range: dateTime
    hasMass: Optional[float] = None  # [REQUIRED: OWL∃(SpaceObject)]  # range: float
    hasObjectID: Optional[str] = None  # range: string
    hasObjectName: Optional[str] = None  # range: string
    hasOperatorName: Optional[str] = None  # range: string
    hasOrbit: Optional[List[str]] = None  # [RULE-CRITICAL: R16] [REQUIRED: OWL∃(SpaceObject),SHACL minCount(SpaceObjectOrbitShape)]  # range: Orbit
    hasSize: Optional[float] = None  # [REQUIRED: OWL∃(SpaceObject)]  # range: float
    isInvolvedInEvent: Optional[List[str]] = None  # range: SpaceEvent

@dataclass
class Orbit(ExtractionBase):
"""Orbit — 编译自 TC-SSSAO（继承链: Orbit）
"""
    hasArgumentOfPerigee: Optional[float] = None  # [REQUIRED: OWL∃(Orbit)]  # range: float
    hasMeanAnomaly: Optional[float] = None  # [REQUIRED: OWL∃(Orbit)]  # range: float
    hasOrbitType: Optional[str] = None  # range: string
    hasOrbitalPeriod: Optional[float] = None  # [REQUIRED: OWL∃(Orbit)]  # range: float
    hasRAAN: Optional[float] = None  # [REQUIRED: OWL∃(Orbit)]  # range: float
    hasSemiMajorAxis: Optional[float] = None  # [REQUIRED: OWL∃(Orbit)]  # range: float
    isOrbitOf: Optional[List[str]] = None  # range: SpaceObject

@dataclass
class ObservationSystem(ExtractionBase):
"""ObservationSystem — 编译自 TC-SSSAO（继承链: ObservationSystem）
"""
    generatesData: Optional[List[str]] = None  # [RULE-CRITICAL: R17] [REQUIRED: OWL∃(ObservationSystem)]  # range: ObservationData
    hasLocation: Optional[str] = None  # range: string

@dataclass
class Sensor(ExtractionBase):
"""Sensor — 编译自 TC-SSSAO（继承链: Sensor < ObservationSystem）

  ⚠ SensorDisjointShape：一个传感器不能同时属于两种感知机理类型（rdf:type 互斥）。
"""
    generatesData: Optional[List[str]] = None  # [RULE-CRITICAL: R17] [REQUIRED: OWL∃(ObservationSystem)]  # range: ObservationData
    hasLocation: Optional[str] = None  # range: string
    hasResolution: Optional[float] = None  # [REQUIRED: OWL∃(Sensor)]  # range: float
    hasSensorID: Optional[str] = None  # range: string

@dataclass
class ResponseMeasure(ExtractionBase):
"""ResponseMeasure — 编译自 TC-SSSAO（继承链: ResponseMeasure）
"""
    hasMeasureDescription: Optional[str] = None  # [REQUIRED: OWL∃(ResponseMeasure)]  # range: string
    hasMeasureID: Optional[str] = None  # [REQUIRED: OWL∃(ResponseMeasure)]  # range: string
    hasMeasureLevel: Optional[str] = None  # range: string
    hasMeasureType: Optional[str] = None  # range: string
    isImplementedByEvent: Optional[List[str]] = None  # [REQUIRED: OWL∃(ResponseMeasure)]  # range: SpaceEvent
    mitigatesRisk: Optional[List[str]] = None  # [REQUIRED: OWL∃(ResponseMeasure)]  # range: SecurityRisk
    respondsToEvent: Optional[List[str]] = None  # [RULE-CRITICAL: B5/R15] [REQUIRED: OWL∃(ResponseMeasure),SHACL minCount(ResponseMeasureEventShape)]  # range: SpaceEvent
    respondsToThreat: Optional[List[str]] = None  # range: SecurityThreat

@dataclass
class SituationState(ExtractionBase):
"""SituationState — 编译自 TC-SSSAO（继承链: SituationState）
"""
    degradesTo: Optional[List[str]] = None  # range: SituationState
    evolvesTo: Optional[List[str]] = None  # range: SituationState
    hasRiskLevel: Optional[str] = None  # [REQUIRED: OWL∃(SituationState)]  # range: string
    hasSeverityRank: Optional[int] = None  # [MAX 1]  # range: integer
    hasStateConfidence: Optional[float] = None  # [REQUIRED: OWL∃(SituationState)]  # range: float
    hasStateDescription: Optional[str] = None  # [REQUIRED: OWL∃(SituationState)]  # range: string
    hasStateDuration: Optional[str] = None  # [REQUIRED: OWL∃(SituationState)]  # range: duration
    hasStateEndTime: Optional[str] = None  # [RULE-CRITICAL: R14] [REQUIRED: OWL∃(SituationState)]  # range: dateTime
    hasStateID: Optional[str] = None  # [REQUIRED: OWL∃(SituationState)]  # range: string
    hasStateLevel: Optional[str] = None  # [REQUIRED: OWL∃(SituationState)]  # range: string
    hasStateStartTime: Optional[str] = None  # [RULE-CRITICAL: R14] [REQUIRED: OWL∃(SituationState)]  # range: dateTime
    hasStateType: Optional[str] = None  # [REQUIRED: OWL∃(SituationState)]  # range: string
    hasStateUpdateTime: Optional[str] = None  # [REQUIRED: OWL∃(SituationState)]  # range: dateTime
    recoversTo: Optional[List[str]] = None  # range: SituationState
    stateCausedByEvent: Optional[List[str]] = None  # [REQUIRED: OWL∃(SituationState)]  # range: SpaceEvent
    transitsFrom: Optional[List[str]] = None  # range: SituationState
    transitsTo: Optional[List[str]] = None  # range: SituationState

@dataclass
class StateTransition(ExtractionBase):
"""StateTransition — 编译自 TC-SSSAO（继承链: StateTransition）
"""
    hasSourceState: Optional[str] = None  # [RULE-CRITICAL: B2] [REQUIRED: OWL 基数=1(StateTransition),SHACL minCount(StateTransitionIntegrityShape)] [MAX 1]  # range: SituationState
    hasTargetState: Optional[str] = None  # [RULE-CRITICAL: B2] [REQUIRED: OWL 基数=1(StateTransition),SHACL minCount(StateTransitionIntegrityShape)] [MAX 1]  # range: SituationState
    triggeredByEvent: Optional[List[str]] = None  # [REQUIRED: SHACL minCount(StateTransitionIntegrityShape)]  # range: SpaceEvent

@dataclass
class SSAData(ExtractionBase):
"""SSAData — 编译自 TC-SSSAO（继承链: SSAData）
"""
    describesObject: Optional[List[str]] = None  # range: SpaceObject
    generatedByActivity: Optional[List[str]] = None  # range: SSAActivity
    hasDataConfidence: Optional[float] = None  # range: float
    hasDataID: Optional[str] = None  # range: string
    hasDataSource: Optional[str] = None  # range: string
    hasDataType: Optional[str] = None  # range: string
    hasErrorValue: Optional[float] = None  # range: float
    hasFeatureOfInterest: Optional[List[str]] = None  # range: SpaceObject

@dataclass
class SecurityThreat(ExtractionBase):
"""SecurityThreat — 编译自 TC-SSSAO（继承链: SecurityThreat）

  ⚠ ThreatRiskRelationMisuseShape：SecurityThreat 不得使用风险专属关系 mitigatedBy（应使用 threatMitigatedBy）。
"""
    hasImpactScope: Optional[str] = None  # [REQUIRED: OWL∃(SecurityThreat)]  # range: string
    hasThreatConfidence: Optional[float] = None  # [REQUIRED: OWL∃(SecurityThreat)]  # range: float
    hasThreatID: Optional[str] = None  # [REQUIRED: OWL∃(SecurityThreat)]  # range: string
    hasThreatLevel: Optional[str] = None  # [REQUIRED: OWL∃(SecurityThreat)]  # range: string
    hasThreatSource: Optional[str] = None  # [REQUIRED: OWL∃(SecurityThreat)]  # range: string
    hasThreatType: Optional[str] = None  # [REQUIRED: OWL∃(SecurityThreat)]  # range: string
    mayManifestAsEvent: Optional[List[str]] = None  # [REQUIRED: OWL∃(SecurityThreat)]  # range: SpaceEvent
    producesRisk: Optional[List[str]] = None  # [REQUIRED: OWL∃(SecurityThreat)]  # range: SecurityRisk
    requiresResponseMeasure: Optional[List[str]] = None  # [RULE-CRITICAL: R12] [REQUIRED: OWL∃(SecurityThreat),SHACL minCount(SecurityThreatResponseShape)]  # range: ResponseMeasure
    threatMitigatedBy: Optional[List[str]] = None  # [REQUIRED: OWL∃(SecurityThreat)]  # range: ResponseMeasure

@dataclass
class SecurityRisk(ExtractionBase):
"""SecurityRisk — 编译自 TC-SSSAO（继承链: SecurityRisk）
"""
    hasRiskDescription: Optional[str] = None  # [REQUIRED: OWL∃(SecurityRisk)]  # range: string
    mitigatedBy: Optional[List[str]] = None  # [REQUIRED: OWL∃(SecurityRisk)]  # range: ResponseMeasure
    riskLeadsToState: Optional[List[str]] = None  # [REQUIRED: OWL∃(SecurityRisk)]  # range: SituationState
