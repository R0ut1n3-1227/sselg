# Batch 2 任务 4：A/B 对照抽取试点报告

文本数：28（pilot ODQN，7 正例页 + 21 负例对照页）；模型 qwen14b（vLLM AWQ），temperature=0，seed=42

## 总体对比

| 指标 | A（NL-Schema） | B（Compiled-Schema） |
|---|---|---|
| JSON 有效率 | 26/28 (0.929) | 25/28 (0.893) |
| 事件总数 | 31 | 24 |
| 实体总数 | 46 | 93 |
| 因果断言总数 | 10 | 1 |
| preflight 通过（正式入口） | 26/28 (0.929) | 26/28 (0.929) |
| VPT（平均违规/文本） | 1.93 | 3.5 |
| 违规总数 | 54 | 98 |
| 平均时延 s | 8.56 | 11.14 |
| 平均输出 tokens | 384.0 | 494.5 |

## Top-10 违规 Shape

| Shape | A 组 | B 组 |
|---|---|---|
| SpaceObjectOrbitShape | 49 | 94 |
| EventDataEvidenceShape | 3 | 4 |
| CausalAssertionIntegrityShape | 2 | 0 |

## 规则触发总量（派生谓词计数）

| 谓词 | A 组 | B 组 |
|---|---|---|
| followsEvent | 18 | 21 |
| precedesEvent | 18 | 22 |
| causesEvent | 8 | 2 |
| leadsToState | 0 | 2 |

## P 码分布（preflight 拒绝原因）

| P 码 | A 组 | B 组 |
|---|---|---|
| P22 | 2 | 0 |
| P24 | 2 | 0 |
| P13 | 0 | 2 |
| P14 | 0 | 2 |
| P15 | 0 | 2 |
| P8 | 0 | 2 |

## 映射层统计（unknown_slot / 未知类 / 类型转换失败）

- **A 组**：{"provenance:ObservationData": 29, "entity_typed:Satellite": 28, "event_typed:FragmentationEvent": 21, "coercion_failure": 13, "coercion_failure:hasOccurrenceTime": 13, "unknown_slot:hasInvolvedObject": 11, "entity_typed:SpaceDebris": 10, "causal_typed:DirectCausalAssertion": 10, "unknown_slot:hasMechanism": 10, "unknown_slot:hasGeneratedFragments": 8, "unknown_slot:hasObjectType": 8, "event_typed:OrbitManeuverEvent": 6, "unknown_slot:hasAffectedObject": 6, "entity_typed:Orbit": 5, "unknown_slot:hasObject": 5}
- **B 组**：{"entity_typed:Orbit": 55, "provenance:ObservationData": 20, "entity_typed:SpaceDebris": 17, "entity_typed:Satellite": 16, "event_typed:FragmentationEvent": 16, "event_typed:CollisionRiskEvent": 4, "provenance:AssessmentData": 4, "event_typed:OrbitManeuverEvent": 4, "entity_typed:RocketBody": 3, "unknown_slot:hasOrbitParameters": 3, "entity_unknown_class": 2, "unknown_class:Entity": 2, "causal_typed:DirectCausalAssertion": 1, "unknown_slot:dryMass": 1}

## 10 个典型案例

### 案例 1：ODQNv29i1_p09
- **A**：事件 0（无），因果 0，违规 0，preflight PASS，Top shapes {}，规则触发 {}
- **B**：事件 0（无），因果 0，违规 23，preflight PASS，Top shapes {"SpaceObjectOrbitShape": 23}，规则触发 {}

### 案例 2：ODQNv27i4_p01
- **A**：事件 3（FragmentationEvent, OrbitManeuverEvent），因果 2，违规 4，preflight PASS，Top shapes {"SpaceObjectOrbitShape": 4}，规则触发 {"causesEvent": 2, "followsEvent": 3, "precedesEvent": 3}，杜撰槽位 {"hasAffectedObject": 1, "hasGeneratedFragments": 1, "hasPerformedObject": 2, "hasImpactedOrbit": 2, "hasMechanism": 2}
- **B**：事件 0（无），因果 0，违规 0，preflight PASS，Top shapes {}，规则触发 {}

### 案例 3：ODQNv29i1_p01
- **A**：事件 2（FragmentationEvent），因果 0，违规 2，preflight PASS，Top shapes {"SpaceObjectOrbitShape": 2}，规则触发 {}，杜撰槽位 {"hasObjectType": 2, "hasDestroyedObject": 2, "hasGeneratedFragments": 2}
- **B**：事件 3（FragmentationEvent, OrbitManeuverEvent），因果 0，违规 5，preflight PASS，Top shapes {"SpaceObjectOrbitShape": 5}，规则触发 {"causesEvent": 1, "followsEvent": 2, "precedesEvent": 3}

### 案例 4：ODQNv27i4_p02
- **A**：事件 2（FragmentationEvent），因果 1，违规 4，preflight PASS，Top shapes {"SpaceObjectOrbitShape": 4}，规则触发 {"causesEvent": 1, "followsEvent": 1, "precedesEvent": 1}，杜撰槽位 {"hasInvolvedObject": 2, "hasGeneratedFragments": 2, "hasCauseEvent": 1, "hasEffectEvent": 1, "hasMechanism": 1}
- **B**：事件 1（FragmentationEvent），因果 0，违规 2，preflight PASS，Top shapes {"SpaceObjectOrbitShape": 2}，规则触发 {}

### 案例 5：ODQNv28i1_p02
- **A**：事件 1（OrbitManeuverEvent），因果 1，违规 3，preflight REFUSED ['P22', 'P24']，Top shapes {"SpaceObjectOrbitShape": 2, "CausalAssertionIntegrityShape": 1}，规则触发 {}，杜撰槽位 {"hasInvolvedObject": 1, "hasAffectedObject": 1, "hasAffectedOrbit": 1, "hasCauseEvent": 1, "hasMechanism": 1}
- **B**：事件 2（CollisionRiskEvent, OrbitManeuverEvent），因果 1，违规 5，preflight PASS，Top shapes {"SpaceObjectOrbitShape": 4, "EventDataEvidenceShape": 1}，规则触发 {"causesEvent": 1}

### 案例 6：ODQNv28i1_p04
- **A**：事件 5（CollisionRiskEvent, FragmentationEvent），因果 0，违规 9，preflight PASS，Top shapes {"SpaceObjectOrbitShape": 8, "EventDataEvidenceShape": 1}，规则触发 {"followsEvent": 10, "precedesEvent": 10}，杜撰槽位 {"hasObjectType": 4, "hasObject": 4, "hasFragmentationType": 4, "hasProducedObjects": 4}
- **B**：事件 5（CollisionRiskEvent, FragmentationEvent），因果 0，违规 13，preflight REFUSED ['P13', 'P14', 'P15', 'P8']，Top shapes {"SpaceObjectOrbitShape": 12, "EventDataEvidenceShape": 1}，规则触发 {"followsEvent": 9, "precedesEvent": 9, "leadsToState": 1}

### 案例 7：ODQNv28i1_p01
- **A**：事件 1（OrbitManeuverEvent），因果 1，违规 3，preflight REFUSED ['P22', 'P24']，Top shapes {"SpaceObjectOrbitShape": 2, "CausalAssertionIntegrityShape": 1}，规则触发 {}，杜撰槽位 {"hasInvolvedObjects": 1, "hasAffectedObjects": 1, "hasInvolvedOrbits": 1, "hasCauseEvent": 1, "hasMechanism": 1}
- **B**：事件 0（无），因果 0，违规 0，preflight PASS，Top shapes {}，规则触发 {}

### 案例 8：ODQNv29i2_p01
- **A**：事件 4（FragmentationEvent, OrbitManeuverEvent），因果 2，违规 5，preflight PASS，Top shapes {"SpaceObjectOrbitShape": 5}，规则触发 {"causesEvent": 2, "followsEvent": 1, "precedesEvent": 1}，杜撰槽位 {"hasInvolvedObject": 4, "hasAffectedObject": 2, "hasAffectedOrbit": 2, "hasProducedFragment": 2, "hasMechanism": 2}
- **B**：事件 4（FragmentationEvent, OrbitManeuverEvent），因果 0，违规 8，preflight PASS，Top shapes {"SpaceObjectOrbitShape": 8}，规则触发 {"followsEvent": 6, "precedesEvent": 6}

### 案例 9：ODQNv27i4_p08
- **A**：事件 0（无），因果 0，违规 0，preflight PASS，Top shapes {}，规则触发 {}
- **B**：事件 0（无），因果 0，违规 0，preflight PASS，Top shapes {}，规则触发 {}

### 案例 10：ODQNv28i1_p11
- **A**：事件 0（无），因果 0，违规 0，preflight PASS，Top shapes {}，规则触发 {}
- **B**：事件 0（无），因果 0，违规 0，preflight PASS，Top shapes {}，规则触发 {}

