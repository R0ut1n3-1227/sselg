# Table 1. TC-SSSAO 抽取范围与规则绑定表（自动生成初稿）

| 抽取类 | 继承链 | 字段数(必需) | 规则关键槽位 [RULE-CRITICAL] | 绑定规则 | 负向约束 |
|---|---|---|---|---|---|
| `OrbitManeuverEvent` | OrbitManeuverEvent < OrbitalEvent < SpaceEvent | 38(15) | `affectsObject`, `causesEvent`, `detectedFromData`, `hasEndTime`, `hasOccurrenceTime`, `hasStartTime`, `precedesEvent`, `supportedByData` | R1, R2, R3, R9, R10, R11, R13 | R10/R11, R9 因果时序 |
| `FragmentationEvent` | FragmentationEvent < OrbitalEvent < SpaceEvent | 37(12) | `causesEvent`, `detectedFromData`, `hasEndTime`, `hasOccurrenceTime`, `hasStartTime`, `supportedByData` | R1, R2, R9, R10, R11, R13 | R10/R11, R9 因果时序 |
| `DetectionEvent` | DetectionEvent < ObservationEvent < SpaceEvent | 38(14) | `causesEvent`, `detectedFromData`, `hasEndTime`, `hasOccurrenceTime`, `hasStartTime`, `supportedByData` | R1, R2, R9, R10, R11, R13 | ObservationEventDataPropertyMisuseShape, R10/R11, R9 因果时序 |
| `TrackingEvent` | TrackingEvent < ObservationEvent < SpaceEvent | 38(14) | `causesEvent`, `detectedFromData`, `hasEndTime`, `hasOccurrenceTime`, `hasStartTime`, `supportedByData` | R1, R2, R9, R10, R11, R13 | ObservationEventDataPropertyMisuseShape, R10/R11, R9 因果时序 |
| `ApproachEvent` | ApproachEvent < SpatialRelationEvent < SpaceEvent | 41(15) | `causesEvent`, `detectedFromData`, `hasEndTime`, `hasOccurrenceTime`, `hasPrimaryObject`, `hasSecondaryObject`, `hasStartTime`, `precedesEvent` | R1, R2, R4, R9, R10, R11, R13 | R10/R11, R9 因果时序, primary != secondary |
| `CollisionRiskEvent` | CollisionRiskEvent < SpatialRelationEvent < SpaceEvent | 45(18) | `causesEvent`, `detectedFromData`, `hasCollisionProbability`, `hasCombinedHardBodyRadius`, `hasEncounterID`, `hasEndTime`, `hasOccurrenceTime`, `hasPredictedMissDistance` | B3, R1, R2, R5, R6, R7, R8, R9, R10, R11, R13 | R10/R11, R9 因果时序, primary != secondary |
| `DebrisRiskEvent` | DebrisRiskEvent < RiskEvent < SpaceEvent | 38(12) | `causesEvent`, `detectedFromData`, `hasEndTime`, `hasOccurrenceTime`, `hasStartTime`, `supportedByData` | B4, R1, R2, R9, R10, R11, R13 | R10/R11, R9 因果时序 |
| `DirectCausalAssertion` | DirectCausalAssertion < CausalAssertion | 5(3) | `hasCause`, `hasEffect` | B1 |  |
| `IndirectCausalAssertion` | IndirectCausalAssertion < CausalAssertion | 5(3) | `hasCause`, `hasEffect` | B1 |  |
| `PromotingCausalAssertion` | PromotingCausalAssertion < CausalAssertion | 5(3) | `hasCause`, `hasEffect` | B1 |  |
| `InhibitingCausalAssertion` | InhibitingCausalAssertion < CausalAssertion | 5(3) | `hasCause`, `hasEffect` | B1 |  |
| `MultiCauseAssertion` | MultiCauseAssertion < CausalAssertion | 5(3) | `hasCause`, `hasEffect` | B1 |  |

## 规则清单（onto:inputProperties 解析）

| 规则 | Shape | 目标类 | 输入属性 | 说明 |
|---|---|---|---|---|
| B1 | CausalAssertionBridgeRule | CausalAssertion | hasCause, hasEffect | B1：因果断言桥接，由 hasCause/hasEffect 推导出 causesEvent |
| B2 | StateTransitionBridgeRule | StateTransition | hasSourceState, hasTargetState | B2：状态转移桥接，由 hasSourceState/hasTargetState 推导出 transitsTo |
| B3 | RiskSituationEvolutionBridgeRuleShape | CollisionRiskEvent | hasEncounterID, hasOccurrenceTime, hasPrimaryObject, hasSecondaryObject, hasSeverityRank, leadsToState | B3：同一交会的相邻两次风险评估快照（相同 hasEncounterID + hasPrimaryObject + hasSecondaryObject + h |
| B4 | DebrisRiskSemanticProjectionRuleShape | DebrisRiskEvent | supportedByData | B4：已获得外部风险评估数据支撑的碎片风险事件，在安全语义层映射为物理威胁与碎片风险（派生实例 IRI 由事件 IRI 的 SHA256 构造） |
| B5 | RiskResponseProjectionRuleShape | ResponseMeasure | respondsToEvent | B5：将显式给出的响应措施与 B4 派生的威胁、风险建立响应结构关系；规则不自动发明或选择具体响应措施 |
| R1 | EventPrecedenceRuleShape | SpaceEvent | hasOccurrenceTime | R1：依据发生时间推断事件先后关系 |
| R2 | EventOverlapRuleShape | SpaceEvent | hasEndTime, hasStartTime | R2：依据开始/结束时间推断事件重叠关系 |
| R3 | OrbitManeuverCausesApproachRuleShape | OrbitManeuverEvent | affectsObject, detectedFromData, hasPrimaryObject, hasSecondaryObject, precedesEvent, supportedByData | R3：轨道机动事件作用的目标随后作为接近事件主要目标，两事件均具有观测数据证据且机动先于接近时，推断机动事件导致接近事件 |
| R4 | ApproachCausesCollisionRiskRuleShape | ApproachEvent | detectedFromData, hasPrimaryObject, hasSecondaryObject, precedesEvent, supportedByData | R4：接近事件与碰撞风险事件属于同一交会目标对、时间先后正确且均具有观测数据证据时，推断接近事件导致碰撞风险事件 |
| R5 | CollisionRiskLeadsToNormalRuleShape | CollisionRiskEvent | detectedFromData, hasCollisionProbability, hasCombinedHardBodyRadius, hasPredictedMissDistance, supportedByData | R5：具有评估或预测数据证据的碰撞风险事件，其碰撞概率不高于部署参数 θ_A 且预测最近交会距离不低于组合硬体半径时，以该风险事件为场景键推断其导致正常态势状态 |
| R6 | CollisionRiskLeadsToAttentionRuleShape | CollisionRiskEvent | detectedFromData, hasCollisionProbability, hasCombinedHardBodyRadius, hasPredictedMissDistance, supportedByData | R6：具有评估或预测数据证据的碰撞风险事件，其碰撞概率高于 θ_A 且不高于 θ_M、预测最近交会距离不低于组合硬体半径时，以该风险事件为场景键推断其导致关注态 |
| R7 | CollisionRiskLeadsToWarningRuleShape | CollisionRiskEvent | detectedFromData, hasCollisionProbability, hasCombinedHardBodyRadius, hasPredictedMissDistance, supportedByData | R7：具有评估或预测数据证据的碰撞风险事件，其碰撞概率高于 θ_M 而预测最近交会距离不低于组合硬体半径，或碰撞概率不高于 θ_M 而预测最近交会距离低于组合硬 |
| R8 | CollisionRiskLeadsToDangerousRuleShape | CollisionRiskEvent | detectedFromData, hasCollisionProbability, hasCombinedHardBodyRadius, hasPredictedMissDistance, supportedByData | R8：具有评估或预测数据证据的碰撞风险事件，其碰撞概率高于 θ_M 且预测最近交会距离低于组合硬体半径时，以该风险事件为场景键推断其导致危险态势状态（严重度级别 |
| R9 | CauseBeforeEffectShape | SpaceEvent | causesEvent, hasOccurrenceTime | R9：原因事件不得晚于结果事件 |
| R10 | CausalDirectionShape | SpaceEvent | causesEvent | R10：因果关系不能同时双向成立 |
| R11 | CausalCycleShape | SpaceEvent | causesEvent | R11：因果链不能形成闭环 |
| R12 | SecurityThreatResponseShape | SecurityThreat | requiresResponseMeasure | R12：安全威胁至少匹配一个响应措施 |
| R13 | EventDataEvidenceShape | SpaceEvent | detectedFromData, supportedByData | R13：空间事件应由观测数据发现或支撑 |
| R14 | StateStartEndTimeShape | SituationState | hasStateEndTime, hasStateStartTime | R14：状态开始时间不得晚于结束时间 |
| R15 | ResponseMeasureEventShape | ResponseMeasure | respondsToEvent | R15：响应措施至少响应一个空间事件 |
| R16 | SpaceObjectOrbitShape | SpaceObject | hasOrbit | R16：每个空间目标至少具有一个轨道 |
| R17 | ObservationSystemDataShape | ObservationSystem | generatesData | R17：每个观测系统至少生成一条观测数据（Sensor 作为 ObservationSystem 子类同样适用） |
| R18 | EnvironmentLevelShape | SpaceEnvironment | hasEnvironmentLevel | R18：空间环境等级取值限于正常、异常、严重 |
