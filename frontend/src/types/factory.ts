export type NavPageId =
  | "overview"
  | "monitoring"
  | "agents"
  | "workflows"
  | "predictive"
  | "alerts"
  | "approvals"
  | "twin"
  | "settings";

export type HealthStatus = "healthy" | "warning" | "critical" | "offline";
export type SeverityLevel = "warning" | "high" | "critical";
export type RiskLevel = "low" | "medium" | "high" | "critical";
export type WorkflowState =
  | "received"
  | "validating"
  | "awaiting_approval"
  | "approved"
  | "rejected"
  | "executing"
  | "completed"
  | "failed"
  | "cancelled";

export type EventType =
  | "temperature_anomaly"
  | "excessive_vibration"
  | "low_hydraulic_pressure"
  | "excessive_motor_load"
  | "abnormal_conveyor_speed"
  | "machine_breakdown";

export interface HealthCheckResponse {
  status: string;
  app_env: string;
  database_connected: boolean;
  database_detail: string;
  simulation_running: boolean;
  timestamp: string;
}

export interface SensorRange {
  unit: string;
  normal_min: number;
  normal_max: number;
  warning_low: number | null;
  critical_low: number | null;
  warning_high: number | null;
  critical_high: number | null;
  hard_min: number;
  hard_max: number;
}

export interface MachineSummary {
  id: string;
  name: string;
  machine_type: string;
  line_id: string;
  usd_prim_path: string;
  operating_status: string;
  health_status: HealthStatus | string;
  health_score: number;
  production_count: number;
  latest_readings: Record<string, number>;
  updated_at: string;
}

export interface MachineDetail extends MachineSummary {
  sensor_config: Record<string, SensorRange>;
  created_at: string;
  active_event_count: number;
}

export interface MachineSensorsResponse {
  machine_id: string;
  name: string;
  operating_status: string;
  health_status: string;
  health_score: number;
  production_count: number;
  timestamp: string;
  readings: Record<string, number>;
  sensor_config: Record<string, SensorRange>;
}

export interface SensorReading {
  id: string;
  machine_id: string;
  timestamp: string;
  operating_status: string;
  production_count: number;
  health_score: number;
  readings: Record<string, number>;
  quality_flag: string;
}

export interface MachineHistoryResponse {
  machine_id: string;
  count: number;
  readings: SensorReading[];
}

export interface FactoryEvent {
  event_id: string;
  machine_id: string;
  event_type: string;
  sensor_name: string;
  observed_value: number;
  normal_operating_range: Record<string, unknown>;
  severity: SeverityLevel | string;
  timestamp: string;
  event_description: string;
  is_active: boolean;
  resolved_at: string | null;
}

export interface SimulationStatus {
  is_running: boolean;
  tick_interval_seconds: number;
  tick_count: number;
  started_at: string | null;
  stopped_at: string | null;
  last_tick_at: string | null;
  active_faults: Record<string, unknown>;
  machine_count: number;
  active_event_count: number;
}

export interface SimulationActionResponse {
  message: string;
  status: SimulationStatus;
}

export interface TriggerEventRequest {
  machine_id: string;
  event_type: EventType;
  severity: SeverityLevel;
}

export interface TriggerEventResponse {
  event: FactoryEvent;
  machine: MachineSummary;
}

export interface AgentMessage {
  message_id: string;
  sender_agent: string;
  receiver_agent: string;
  message_type: string;
  machine_id: string;
  timestamp: string;
  priority: string;
  payload: Record<string, unknown>;
  status: string;
}

export interface MonitoringAgentStatus {
  is_running: boolean;
  started_at: string | null;
  stopped_at: string | null;
  last_processed_at: string | null;
  readings_processed: number;
  anomalies_detected: number;
  messages_published: number;
  active_findings_count: number;
  queue_depth: number;
}

export interface MonitoringFinding {
  anomaly_id: string;
  machine_id: string;
  machine_name: string;
  sensor_name: string;
  observed_value: number;
  expected_operating_range: Record<string, unknown>;
  anomaly_type: string;
  severity: SeverityLevel;
  confidence_score: number;
  confidence_method: string;
  detection_timestamp: string;
  last_observed_at: string;
  occurrence_count: number;
  explanation: string;
  recommended_next_investigation: string;
  status: "active" | "resolved";
  resolved_at: string | null;
  related_event_id: string | null;
}

export interface MonitoringStatistics {
  total_findings: number;
  active_findings: number;
  resolved_findings: number;
  by_severity: Record<string, number>;
  by_machine: Record<string, number>;
  by_anomaly_type: Record<string, number>;
  total_messages_published: number;
  readings_processed: number;
}

export interface PredictiveAgentStatus {
  is_running: boolean;
  started_at: string | null;
  stopped_at: string | null;
  last_processed_at: string | null;
  messages_consumed: number;
  assessments_generated: number;
  recommendations_generated: number;
  messages_published: number;
  queue_depth: number;
}

export interface FailurePattern {
  id: string;
  pattern_type: string;
  severity_signal: string;
  affected_sensors: string[];
  evidence: Record<string, unknown>;
  explanation: string;
  detected_at: string;
}

export interface MaintenanceRecommendation {
  recommendation_id: string;
  assessment_id: string;
  machine_id: string;
  potential_failure: string;
  risk_level: RiskLevel;
  evidence: Record<string, unknown>;
  recommended_maintenance_action: string;
  priority: "low" | "medium" | "high" | "urgent";
  suggested_inspection_urgency: string;
  reason: string;
  status: string;
  created_at: string;
}

export interface SensorTrendIndicator {
  sensor_name: string;
  unit?: string;
  current_value: number;
  historical_avg: number;
  min_value: number;
  max_value: number;
  std_dev?: number;
  rate_of_change_per_min: number;
  recent_trend: "increasing" | "decreasing" | "stable" | "volatile" | "insufficient_data";
  sample_count: number;
}

export interface PredictiveAssessment {
  assessment_id: string;
  machine_id: string;
  machine_name: string;
  failure_risk_score: number;
  risk_level: RiskLevel;
  potential_failure_category: string;
  scoring_methodology: string;
  data_sufficiency: string;
  analysis_window_minutes: number;
  supporting_sensor_evidence: Record<string, SensorTrendIndicator | unknown>;
  contributing_anomalies: Array<Record<string, unknown>>;
  score_breakdown: Record<string, number>;
  explanation: string;
  recommended_action: string;
  source_finding_id: string | null;
  source_message_id: string | null;
  prediction_timestamp: string;
  patterns: FailurePattern[];
  recommendations: MaintenanceRecommendation[];
}

export interface PredictiveStatistics {
  total_assessments: number;
  total_patterns_detected: number;
  total_recommendations: number;
  by_risk_level: Record<string, number>;
  by_failure_category: Record<string, number>;
  by_machine: Record<string, number>;
  messages_consumed: number;
  messages_published: number;
}

export interface DecisionAgentStatus {
  is_running: boolean;
  started_at: string | null;
  stopped_at: string | null;
  last_processed_at: string | null;
  monitoring_messages_received: number;
  predictive_messages_received: number;
  decisions_generated: number;
  approvals_requested: number;
  conflicts_detected: number;
  messages_published: number;
  pending_approvals_count: number;
  queue_depth: number;
}

export interface DecisionEvidence {
  id: string;
  evidence_type: string;
  source_id: string;
  summary: string;
  details: Record<string, unknown>;
  created_at: string;
}

export interface RuleEvaluation {
  id: string;
  rule_id: string;
  rule_name: string;
  matched: boolean;
  priority_impact: string;
  requires_human_approval: boolean;
  rationale: string;
  evaluated_at: string;
}

export interface ApprovalRecordSummary {
  id: string;
  decision_id: string;
  machine_id: string;
  status: string;
  approval_reason: string;
  requested_at: string;
  reviewed_by: string | null;
  reviewed_at: string | null;
  review_comment: string | null;
}

export interface DecisionHistoryEntry {
  id: string;
  decision_id: string;
  machine_id: string;
  previous_status: string | null;
  new_status: string;
  changed_by: string;
  note: string;
  recorded_at: string;
}

export interface OperationalDecision {
  decision_id: string;
  machine_id: string;
  machine_name: string;
  decision_category: string;
  decision_priority: "low" | "medium" | "high" | "critical";
  priority_score: number;
  priority_breakdown: Record<string, number>;
  recommended_action: string;
  reasoning_explanation: string;
  requires_human_approval: boolean;
  decision_status: string;
  has_conflict: boolean;
  conflict_details: Record<string, unknown> | null;
  source_agent_messages: Array<Record<string, unknown>>;
  created_at: string;
  evidence_items: DecisionEvidence[];
  rule_evaluations: RuleEvaluation[];
  approval_record: ApprovalRecordSummary | null;
  history_entries: DecisionHistoryEntry[];
}

export interface BusinessRuleInfo {
  rule_id: string;
  rule_name: string;
  description: string;
  enabled: boolean;
  default_priority_impact: string;
  requires_human_approval: boolean;
}

export interface DecisionRulesResponse {
  rules: BusinessRuleInfo[];
  priority_weights: Record<string, number>;
  thresholds: Record<string, unknown>;
}

export interface DecisionStatistics {
  total_decisions: number;
  pending_approval_decisions: number;
  approved_decisions: number;
  conflicts_detected: number;
  by_priority: Record<string, number>;
  by_category: Record<string, number>;
  by_machine: Record<string, number>;
  messages_published: number;
}

export interface OrchestrationAgentStatus {
  is_running: boolean;
  execution_mode: string;
  started_at: string | null;
  stopped_at: string | null;
  last_processed_at: string | null;
  messages_consumed: number;
  workflows_created: number;
  approvals_requested: number;
  approvals_granted: number;
  approvals_rejected: number;
  executions_succeeded: number;
  executions_failed: number;
  messages_published: number;
  awaiting_approval_count: number;
  queue_depth: number;
}

export interface WorkflowApprovalRequest {
  approval_id: string;
  workflow_id: string;
  decision_id: string;
  machine_id: string;
  requested_action: string;
  approval_status: "pending" | "approved" | "rejected" | "expired" | "cancelled";
  requested_at: string;
  expires_at: string;
  reviewed_at: string | null;
  reviewer_id: string | null;
  reviewer_comment: string | null;
}

export interface ExecutionRecord {
  execution_id: string;
  workflow_id: string;
  machine_id: string;
  action_name: string;
  execution_mode: string;
  idempotency_key: string;
  input_parameters: Record<string, unknown>;
  result: Record<string, unknown> | null;
  success: boolean;
  attempt_number: number;
  error_details: string | null;
  executed_at: string;
}

export interface WorkflowHistoryEntry {
  id: string;
  workflow_id: string;
  machine_id: string;
  from_state: string | null;
  to_state: string;
  actor: string;
  note: string;
  recorded_at: string;
}

export interface ExecutionWorkflow {
  workflow_id: string;
  source_decision_id: string;
  source_message_id: string | null;
  machine_id: string;
  current_state: WorkflowState;
  recommended_action: string;
  action_plan: Array<Record<string, unknown>>;
  requires_human_approval: boolean;
  execution_result: Record<string, unknown> | null;
  retry_count: number;
  max_retries: number;
  error_message: string | null;
  created_at: string;
  updated_at: string;
  approval_request: WorkflowApprovalRequest | null;
  executions: ExecutionRecord[];
  history_entries: WorkflowHistoryEntry[];
}

export interface ApprovalResolutionResponse {
  message: string;
  approval: WorkflowApprovalRequest;
  workflow: ExecutionWorkflow;
}

export interface OrchestrationStatistics {
  total_workflows: number;
  by_state: Record<string, number>;
  pending_approvals: number;
  total_executions: number;
  successful_executions: number;
  failed_executions: number;
  by_machine: Record<string, number>;
  execution_mode: string;
}

export interface NimConnectivityStatus {
  connected: boolean;
  status: string;
  detail: string;
  error_code?: string;
  base_url: string;
}

export interface NvidiaStatusResponse {
  nvidia_ai_enabled: boolean;
  api_key_configured: boolean;
  base_url: string;
  nim_model: string;
  embedding_model: string;
  embedding_dim: number;
  request_timeout_seconds: number;
  local_embedding_fallback_enabled: boolean;
  nim_connectivity: NimConnectivityStatus;
}

export interface NvidiaModelsResponse {
  configured_nim_model: string;
  configured_embedding_model: string;
  configured_embedding_dim: number;
  base_url: string;
  documented_nim_models: string[];
  documented_embedding_models: string[];
  live_models_queried: boolean;
  live_models: string[];
  note: string;
}

export interface NemotronReasoningOutput {
  situation_summary: string;
  relevant_evidence: string[];
  possible_causes: string[];
  recommended_actions: string[];
  risk_considerations: string[];
  explanation: string;
  provider: string;
  model: string;
  latency_ms: number | null;
  advisory_only: boolean;
}

export interface WsEnvelope<T = Record<string, unknown>> {
  event_type: string;
  timestamp: string;
  data: T;
}

export interface WsSensorReadingItem {
  machine_id: string;
  timestamp: string;
  operating_status: string;
  health_status: string;
  health_score: number;
  production_count: number;
  readings: Record<string, number>;
}

export interface MachineSpatialPose {
  position: [number, number, number];
  rotation_deg: [number, number, number];
  dimensions: [number, number, number];
  safety_zone_radius: number;
  beacon_color_rgb: [number, number, number];
  visual_state: "healthy" | "warning" | "critical" | "offline";
}

export interface TwinAnomalySummary {
  anomaly_id: string;
  sensor_name: string;
  observed_value: number;
  anomaly_type: string;
  severity: string;
  explanation: string;
  status: string;
  detection_timestamp: string;
}

export interface TwinPredictiveSummary {
  assessment_id: string;
  failure_risk_score: number;
  risk_level: string;
  potential_failure_category: string;
  recommended_action: string;
  explanation: string;
  prediction_timestamp: string;
}

export interface TwinDecisionSummary {
  decision_id: string;
  decision_priority: string;
  priority_score: number;
  recommended_action: string;
  decision_status: string;
  requires_human_approval: boolean;
  created_at: string;
}

export interface TwinWorkflowSummary {
  workflow_id: string;
  current_state: string;
  recommended_action: string;
  requires_human_approval: boolean;
  approval_status: string | null;
  updated_at: string;
}

export interface TwinEventSummary {
  event_id: string;
  event_type: string;
  sensor_name: string;
  observed_value: number;
  severity: string;
  event_description: string;
  is_active: boolean;
  timestamp: string;
}

export interface DigitalTwinMachineState {
  machine_id: string;
  name: string;
  machine_type: string;
  line_id: string;
  usd_prim_path: string;
  twin_prim_path: string;
  operating_status: string;
  health_status: string;
  health_score: number;
  production_count: number;
  latest_readings: Record<string, number>;
  sensor_config: Record<string, SensorRange>;
  updated_at: string;
  pose: MachineSpatialPose;
  active_anomalies: TwinAnomalySummary[];
  latest_predictive: TwinPredictiveSummary | null;
  latest_decision: TwinDecisionSummary | null;
  latest_workflow: TwinWorkflowSummary | null;
  recent_events: TwinEventSummary[];
}

export interface DigitalTwinSceneNode {
  path: string;
  name: string;
  prim_type: string;
  attributes: Record<string, unknown>;
  children: DigitalTwinSceneNode[];
}

export interface DigitalTwinSceneResponse {
  stage_path: string;
  assets_path: string;
  openusd_available: boolean;
  openusd_version: string | null;
  up_axis: string;
  meters_per_unit: number;
  root_node: DigitalTwinSceneNode;
  machines: DigitalTwinMachineState[];
  generated_at: string;
}

export interface DigitalTwinStatusResponse {
  status: string;
  hardware_profile: string;
  rendering_mode: string;
  openusd_pxr_available: boolean;
  openusd_version: string | null;
  omniverse_kit_installed: boolean;
  isaac_sim_installed: boolean;
  scene_file_exists: boolean;
  assets_file_exists: boolean;
  scene_valid: boolean;
  scene_path: string;
  assets_path: string;
  synced_machine_count: number;
  last_sync_at: string | null;
  active_ws_clients: number;
  capabilities: Record<string, boolean>;
}

export interface DigitalTwinSyncResponse {
  synced_count: number;
  usd_stage_updated: boolean;
  openusd_pxr_used: boolean;
  stage_path: string;
  synced_at: string;
  machines: DigitalTwinMachineState[];
}
