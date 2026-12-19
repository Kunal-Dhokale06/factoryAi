import type {
  AgentMessage,
  ExecutionWorkflow,
  MachineSummary,
  MonitoringFinding,
  OperationalDecision,
  PredictiveAssessment,
} from "../types/factory";

export function formatMachineDisplay(
  machineId: string,
  machineMap: Map<string, MachineSummary>,
): string {
  const m = machineMap.get(machineId);
  return m ? `${m.name} (${machineId})` : `Machine ${machineId}`;
}

export function formatRiskLabel(level: string): string {
  const norm = level.toLowerCase();
  if (norm === "critical") return "Critical risk";
  if (norm === "high") return "High risk";
  if (norm === "medium") return "Medium risk";
  return "Low risk";
}

export function formatWorkflowLabel(state: string): string {
  const map: Record<string, string> = {
    received: "Received",
    validating: "Validating",
    awaiting_approval: "Awaiting approval",
    approved: "Approved",
    rejected: "Rejected",
    executing: "Executing",
    completed: "Completed",
    failed: "Failed",
    cancelled: "Cancelled",
  };
  return map[state.toLowerCase()] || state.replace(/_/g, " ");
}

export function formatSeverityLabel(severity: string): string {
  const norm = severity.toLowerCase();
  if (norm === "critical") return "Critical";
  if (norm === "high") return "High";
  if (norm === "warning") return "Warning";
  if (norm === "medium") return "Medium";
  return "Normal";
}

export function formatActionPhrase(actionText: string): string {
  return actionText
    .replace(/_/g, " ")
    .replace(/\b\w/g, (c) => c.toUpperCase())
    .trim();
}

export function describeMonitoringFinding(
  finding: MonitoringFinding,
  machineMap: Map<string, MachineSummary>,
): string {
  const machineLabel = formatMachineDisplay(finding.machine_id, machineMap);
  const typeText = finding.anomaly_type.replace(/_/g, " ");
  const sensorText = finding.sensor_name.replace(/_/g, " ");
  if (finding.status === "resolved") {
    return `${typeText.charAt(0).toUpperCase() + typeText.slice(1)} resolved on ${machineLabel} (${sensorText} returned to normal).`;
  }
  return `${typeText.charAt(0).toUpperCase() + typeText.slice(1)} detected on ${machineLabel} (${sensorText}: ${finding.observed_value.toFixed(1)}).`;
}

export function describePredictiveAssessment(
  assessment: PredictiveAssessment,
  machineMap: Map<string, MachineSummary>,
): string {
  const machineLabel = formatMachineDisplay(assessment.machine_id, machineMap);
  return `Maintenance risk assessment completed for ${machineLabel} — ${formatRiskLabel(assessment.risk_level)}.`;
}

export function describeOperationalDecision(
  decision: OperationalDecision,
  machineMap: Map<string, MachineSummary>,
): string {
  const machineLabel = formatMachineDisplay(decision.machine_id, machineMap);
  return `Recommended ${decision.recommended_action.toLowerCase()} for ${machineLabel}.`;
}

export interface OperatorActivityItem {
  id: string;
  timestamp: string;
  machineId: string;
  machineDisplay: string;
  agentName: string;
  description: string;
  statusLabel: string;
  statusKey: string;
  technicalType: string;
  rawPayload?: Record<string, unknown>;
}

export function buildOperatorActivityFeed(params: {
  machines: MachineSummary[];
  findings: MonitoringFinding[];
  assessments: PredictiveAssessment[];
  decisions: OperationalDecision[];
  workflows: ExecutionWorkflow[];
  agentMessages: AgentMessage[];
}): OperatorActivityItem[] {
  const machineMap = new Map(params.machines.map((m) => [m.id, m]));
  const items: OperatorActivityItem[] = [];

  params.findings.slice(0, 12).forEach((f) => {
    items.push({
      id: `finding-${f.anomaly_id}`,
      timestamp: f.last_observed_at || f.detection_timestamp,
      machineId: f.machine_id,
      machineDisplay: formatMachineDisplay(f.machine_id, machineMap),
      agentName: "Monitoring Agent",
      description: describeMonitoringFinding(f, machineMap),
      statusLabel: f.status === "resolved" ? "Resolved" : formatSeverityLabel(f.severity),
      statusKey: f.status === "resolved" ? "resolved" : f.severity,
      technicalType: f.anomaly_type,
      rawPayload: {
        sensor: f.sensor_name,
        observed_value: f.observed_value,
        expected_range: f.expected_operating_range,
        occurrence_count: f.occurrence_count,
      },
    });
  });

  params.assessments.slice(0, 12).forEach((a) => {
    items.push({
      id: `assessment-${a.assessment_id}`,
      timestamp: a.prediction_timestamp,
      machineId: a.machine_id,
      machineDisplay: formatMachineDisplay(a.machine_id, machineMap),
      agentName: "Predictive Intelligence Agent",
      description: describePredictiveAssessment(a, machineMap),
      statusLabel: formatRiskLabel(a.risk_level),
      statusKey: a.risk_level,
      technicalType: a.potential_failure_category,
      rawPayload: {
        heuristic_risk_score: a.failure_risk_score,
        analysis_window_minutes: a.analysis_window_minutes,
        data_sufficiency: a.data_sufficiency,
      },
    });
  });

  params.decisions.slice(0, 12).forEach((d) => {
    items.push({
      id: `decision-${d.decision_id}`,
      timestamp: d.created_at,
      machineId: d.machine_id,
      machineDisplay: formatMachineDisplay(d.machine_id, machineMap),
      agentName: "Decision-Making Agent",
      description: describeOperationalDecision(d, machineMap),
      statusLabel: d.requires_human_approval ? "Approval required" : formatSeverityLabel(d.decision_priority),
      statusKey: d.requires_human_approval ? "awaiting_approval" : d.decision_priority,
      technicalType: d.decision_category,
      rawPayload: {
        priority_score: d.priority_score,
        has_conflict: d.has_conflict,
        decision_status: d.decision_status,
      },
    });
  });

  params.workflows.slice(0, 12).forEach((wf) => {
    const mLabel = formatMachineDisplay(wf.machine_id, machineMap);
    let desc = `Updated workflow for ${mLabel} (${wf.recommended_action}).`;
    if (wf.current_state === "awaiting_approval") {
      desc = `Orchestration Agent requested operator approval for ${mLabel}: ${wf.recommended_action}.`;
    } else if (wf.current_state === "completed") {
      const okCount = wf.executions.filter((e) => e.success).length;
      desc = `Completed ${okCount} simulated maintenance action${okCount === 1 ? "" : "s"} for ${mLabel}.`;
    } else if (wf.current_state === "rejected") {
      desc = `Operator rejected proposed workflow for ${mLabel}; no actions executed.`;
    } else if (wf.current_state === "failed") {
      desc = `Workflow execution failed on ${mLabel}: ${wf.error_message || "review required"}.`;
    }

    items.push({
      id: `workflow-${wf.workflow_id}`,
      timestamp: wf.updated_at,
      machineId: wf.machine_id,
      machineDisplay: mLabel,
      agentName: "Execution & Orchestration Agent",
      description: desc,
      statusLabel: formatWorkflowLabel(wf.current_state),
      statusKey: wf.current_state,
      technicalType: `workflow_${wf.current_state}`,
      rawPayload: {
        workflow_id: wf.workflow_id,
        retry_count: wf.retry_count,
        executions: wf.executions.length,
        approval_status: wf.approval_request?.approval_status ?? null,
      },
    });
  });

  // Fallback for raw messages not already represented by high-level entities
  if (items.length === 0 && params.agentMessages.length > 0) {
    params.agentMessages.forEach((m) => {
      const mLabel = formatMachineDisplay(m.machine_id, machineMap);
      const readableAgent = m.sender_agent
        .replace(/_/g, " ")
        .replace(/\b\w/g, (c) => c.toUpperCase());
      items.push({
        id: `msg-${m.message_id}`,
        timestamp: m.timestamp,
        machineId: m.machine_id,
        machineDisplay: mLabel,
        agentName: readableAgent,
        description: `${readableAgent} processed ${m.message_type.replace(/_/g, " ")} on ${mLabel}.`,
        statusLabel: formatSeverityLabel(m.priority),
        statusKey: m.priority,
        technicalType: m.message_type,
        rawPayload: m.payload,
      });
    });
  }

  return items.sort(
    (a, b) => new Date(b.timestamp).getTime() - new Date(a.timestamp).getTime(),
  );
}

export const SENSOR_METADATA: Record<string, { label: string; unit: string }> = {
  temperature: { label: "Temperature", unit: "°C" },
  motor_temperature: { label: "Motor Temperature", unit: "°C" },
  vibration: { label: "Vibration", unit: "mm/s" },
  hydraulic_pressure: { label: "Hydraulic Pressure", unit: "bar" },
  motor_load: { label: "Motor Load", unit: "%" },
  rpm: { label: "Spindle Speed", unit: "RPM" },
  conveyor_speed: { label: "Conveyor Speed", unit: "m/min" },
};

export function formatSensorName(sensorKey: string): string {
  return SENSOR_METADATA[sensorKey]?.label ?? formatActionPhrase(sensorKey);
}

export function formatSensorUnit(sensorKey: string): string {
  return SENSOR_METADATA[sensorKey]?.unit ?? "";
}

export function isWorkflowOngoing(state: string): boolean {
  return ["received", "validating", "awaiting_approval", "approved", "executing"].includes(
    state.toLowerCase(),
  );
}

export function isDateWithinWindow(timestamp: string | null | undefined, windowId: string): boolean {
  if (!windowId || windowId === "all") return true;
  if (!timestamp) return false;
  const ms = new Date(timestamp).getTime();
  if (Number.isNaN(ms)) return false;
  const diffMs = Date.now() - ms;
  if (windowId === "1h") return diffMs <= 3600_000;
  if (windowId === "24h") return diffMs <= 24 * 3600_000;
  if (windowId === "7d") return diffMs <= 7 * 24 * 3600_000;
  return true;
}
