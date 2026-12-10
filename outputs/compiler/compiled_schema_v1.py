#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""compiled_schema_v1.py — 分视图编译（v1，自动生成勿手改）。
View-1: 事件+参与实体+响应；View-2: 因果断言。
规则派生类（23 个）不进入抽取视图。"""
from dataclasses import dataclass
from typing import Optional, List


@dataclass
class ExtractionBase:
    iri: Optional[str] = None
    source_doc: Optional[str] = None
    source_quote: Optional[str] = None


@dataclass
class OrbitManeuverEvent(ExtractionBase):
"""OrbitManeuverEvent — 编译自 TC-SSSAO（继承链: OrbitManeuverEvent < OrbitalEvent < SpaceEvent < ObjectBehaviorEvent）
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
class Satellite(ExtractionBase):
"""Satellite — 编译自 TC-SSSAO（继承链: Satellite < Spacecraft < ArtificialSpaceObject < SpaceObject）
"""
    hasLaunchCountry: Optional[str] = None  # [REQUIRED: OWL∃(ArtificialSpaceObject)]  # range: string
    hasLaunchDate: Optional[str] = None  # [REQUIRED: OWL∃(ArtificialSpaceObject)]  # range: dateTime
    hasMass: Optional[float] = None  # [REQUIRED: OWL∃(SpaceObject)]  # range: float
    hasMissionType: Optional[str] = None  # [REQUIRED: OWL∃(Spacecraft)]  # range: string
    hasObjectID: Optional[str] = None  # range: string
    hasObjectName: Optional[str] = None  # range: string
    hasOperatorName: Optional[str] = None  # [REQUIRED: OWL∃(ArtificialSpaceObject)]  # range: string
    hasOrbit: Optional[List[str]] = None  # [RULE-CRITICAL: R16] [REQUIRED: OWL∃(SpaceObject),SHACL minCount(SpaceObjectOrbitShape)]  # range: Orbit
    hasSize: Optional[float] = None  # [REQUIRED: OWL∃(SpaceObject)]  # range: float
    isInvolvedInEvent: Optional[List[str]] = None  # range: SpaceEvent

@dataclass
class Payload(ExtractionBase):
"""Payload — 编译自 TC-SSSAO（继承链: Payload < ArtificialSpaceObject < SpaceObject）
"""
    hasLaunchCountry: Optional[str] = None  # [REQUIRED: OWL∃(ArtificialSpaceObject)]  # range: string
    hasLaunchDate: Optional[str] = None  # [REQUIRED: OWL∃(ArtificialSpaceObject)]  # range: dateTime
    hasMass: Optional[float] = None  # [REQUIRED: OWL∃(SpaceObject)]  # range: float
    hasObjectID: Optional[str] = None  # range: string
    hasObjectName: Optional[str] = None  # range: string
    hasOperatorName: Optional[str] = None  # [REQUIRED: OWL∃(ArtificialSpaceObject)]  # range: string
    hasOrbit: Optional[List[str]] = None  # [RULE-CRITICAL: R16] [REQUIRED: OWL∃(SpaceObject),SHACL minCount(SpaceObjectOrbitShape)]  # range: Orbit
    hasSize: Optional[float] = None  # [REQUIRED: OWL∃(SpaceObject)]  # range: float
    isInvolvedInEvent: Optional[List[str]] = None  # range: SpaceEvent

@dataclass
class RocketBody(ExtractionBase):
"""RocketBody — 编译自 TC-SSSAO（继承链: RocketBody < ArtificialSpaceObject < SpaceObject）
"""
    hasLaunchCountry: Optional[str] = None  # [REQUIRED: OWL∃(ArtificialSpaceObject)]  # range: string
    hasLaunchDate: Optional[str] = None  # [REQUIRED: OWL∃(ArtificialSpaceObject)]  # range: dateTime
    hasMass: Optional[float] = None  # [REQUIRED: OWL∃(SpaceObject)]  # range: float
    hasObjectID: Optional[str] = None  # range: string
    hasObjectName: Optional[str] = None  # range: string
    hasOperatorName: Optional[str] = None  # [REQUIRED: OWL∃(ArtificialSpaceObject)]  # range: string
    hasOrbit: Optional[List[str]] = None  # [RULE-CRITICAL: R16] [REQUIRED: OWL∃(SpaceObject),SHACL minCount(SpaceObjectOrbitShape)]  # range: Orbit
    hasSize: Optional[float] = None  # [REQUIRED: OWL∃(SpaceObject)]  # range: float
    isInvolvedInEvent: Optional[List[str]] = None  # range: SpaceEvent

@dataclass
class RocketDebris(ExtractionBase):
"""RocketDebris — 编译自 TC-SSSAO（继承链: RocketDebris < SpaceDebris < ArtificialSpaceObject < SpaceObject）
"""
    hasLaunchCountry: Optional[str] = None  # [REQUIRED: OWL∃(ArtificialSpaceObject)]  # range: string
    hasLaunchDate: Optional[str] = None  # [REQUIRED: OWL∃(ArtificialSpaceObject)]  # range: dateTime
    hasMass: Optional[float] = None  # [REQUIRED: OWL∃(SpaceObject)]  # range: float
    hasObjectID: Optional[str] = None  # range: string
    hasObjectName: Optional[str] = None  # range: string
    hasOperatorName: Optional[str] = None  # [REQUIRED: OWL∃(ArtificialSpaceObject)]  # range: string
    hasOrbit: Optional[List[str]] = None  # [RULE-CRITICAL: R16] [REQUIRED: OWL∃(SpaceObject),SHACL minCount(SpaceObjectOrbitShape)]  # range: Orbit
    hasSize: Optional[float] = None  # [REQUIRED: OWL∃(SpaceObject)]  # range: float
    isInvolvedInEvent: Optional[List[str]] = None  # range: SpaceEvent

@dataclass
class SpaceDebris(ExtractionBase):
"""SpaceDebris — 编译自 TC-SSSAO（继承链: SpaceDebris < ArtificialSpaceObject < SpaceObject）
"""
    hasLaunchCountry: Optional[str] = None  # [REQUIRED: OWL∃(ArtificialSpaceObject)]  # range: string
    hasLaunchDate: Optional[str] = None  # [REQUIRED: OWL∃(ArtificialSpaceObject)]  # range: dateTime
    hasMass: Optional[float] = None  # [REQUIRED: OWL∃(SpaceObject)]  # range: float
    hasObjectID: Optional[str] = None  # range: string
    hasObjectName: Optional[str] = None  # range: string
    hasOperatorName: Optional[str] = None  # [REQUIRED: OWL∃(ArtificialSpaceObject)]  # range: string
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
class EarthOrbit(ExtractionBase):
"""EarthOrbit — 编译自 TC-SSSAO（继承链: EarthOrbit < Orbit）
"""
    hasArgumentOfPerigee: Optional[float] = None  # [REQUIRED: OWL∃(Orbit)]  # range: float
    hasMeanAnomaly: Optional[float] = None  # [REQUIRED: OWL∃(Orbit)]  # range: float
    hasOrbitType: Optional[str] = None  # range: string
    hasOrbitalPeriod: Optional[float] = None  # [REQUIRED: OWL∃(Orbit)]  # range: float
    hasRAAN: Optional[float] = None  # [REQUIRED: OWL∃(Orbit)]  # range: float
    hasSemiMajorAxis: Optional[float] = None  # [REQUIRED: OWL∃(Orbit)]  # range: float
    isOrbitOf: Optional[List[str]] = None  # range: SpaceObject

@dataclass
class LowEarthOrbit(ExtractionBase):
"""LowEarthOrbit — 编译自 TC-SSSAO（继承链: LowEarthOrbit < EarthOrbit < Orbit）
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
"""
    generatesData: Optional[List[str]] = None  # [RULE-CRITICAL: R17] [REQUIRED: OWL∃(ObservationSystem)]  # range: ObservationData
    hasLocation: Optional[str] = None  # range: string
    hasResolution: Optional[float] = None  # [REQUIRED: OWL∃(Sensor)]  # range: float
    hasSensorID: Optional[str] = None  # range: string

@dataclass
class GroundBasedSensor(ExtractionBase):
"""GroundBasedSensor — 编译自 TC-SSSAO（继承链: GroundBasedSensor < Sensor < ObservationSystem）
"""
    generatesData: Optional[List[str]] = None  # [RULE-CRITICAL: R17] [REQUIRED: OWL∃(ObservationSystem)]  # range: ObservationData
    hasLocation: Optional[str] = None  # range: string
    hasResolution: Optional[float] = None  # [REQUIRED: OWL∃(Sensor)]  # range: float
    hasSensorID: Optional[str] = None  # range: string

@dataclass
class OpticalSensor(ExtractionBase):
"""OpticalSensor — 编译自 TC-SSSAO（继承链: OpticalSensor < Sensor < ObservationSystem）
"""
    generatesData: Optional[List[str]] = None  # [RULE-CRITICAL: R17] [REQUIRED: OWL∃(ObservationSystem)]  # range: ObservationData
    hasLocation: Optional[str] = None  # range: string
    hasResolution: Optional[float] = None  # [REQUIRED: OWL∃(Sensor)]  # range: float
    hasSensorID: Optional[str] = None  # range: string

@dataclass
class RadarSensor(ExtractionBase):
"""RadarSensor — 编译自 TC-SSSAO（继承链: RadarSensor < Sensor < ObservationSystem）
"""
    generatesData: Optional[List[str]] = None  # [RULE-CRITICAL: R17] [REQUIRED: OWL∃(ObservationSystem)]  # range: ObservationData
    hasLocation: Optional[str] = None  # range: string
    hasResolution: Optional[float] = None  # [REQUIRED: OWL∃(Sensor)]  # range: float
    hasSensorID: Optional[str] = None  # range: string

@dataclass
class InfraredSensor(ExtractionBase):
"""InfraredSensor — 编译自 TC-SSSAO（继承链: InfraredSensor < Sensor < ObservationSystem）
"""
    generatesData: Optional[List[str]] = None  # [RULE-CRITICAL: R17] [REQUIRED: OWL∃(ObservationSystem)]  # range: ObservationData
    hasLocation: Optional[str] = None  # range: string
    hasResolution: Optional[float] = None  # [REQUIRED: OWL∃(Sensor)]  # range: float
    hasSensorID: Optional[str] = None  # range: string

@dataclass
class GroundStation(ExtractionBase):
"""GroundStation — 编译自 TC-SSSAO（继承链: GroundStation < ObservationSystem）
"""
    generatesData: Optional[List[str]] = None  # [RULE-CRITICAL: R17] [REQUIRED: OWL∃(ObservationSystem)]  # range: ObservationData
    hasLocation: Optional[str] = None  # range: string

@dataclass
class SurveillanceSystem(ExtractionBase):
"""SurveillanceSystem — 编译自 TC-SSSAO（继承链: SurveillanceSystem < ObservationSystem）
"""
    generatesData: Optional[List[str]] = None  # [RULE-CRITICAL: R17] [REQUIRED: OWL∃(ObservationSystem)]  # range: ObservationData
    hasLocation: Optional[str] = None  # range: string

@dataclass
class TrackingSystem(ExtractionBase):
"""TrackingSystem — 编译自 TC-SSSAO（继承链: TrackingSystem < ObservationSystem）
"""
    generatesData: Optional[List[str]] = None  # [RULE-CRITICAL: R17] [REQUIRED: OWL∃(ObservationSystem)]  # range: ObservationData
    hasLocation: Optional[str] = None  # range: string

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
class AvoidanceMeasure(ExtractionBase):
"""AvoidanceMeasure — 编译自 TC-SSSAO（继承链: AvoidanceMeasure < ResponseMeasure）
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
class MitigationMeasure(ExtractionBase):
"""MitigationMeasure — 编译自 TC-SSSAO（继承链: MitigationMeasure < ResponseMeasure）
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
class WarningMeasure(ExtractionBase):
"""WarningMeasure — 编译自 TC-SSSAO（继承链: WarningMeasure < ResponseMeasure）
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
