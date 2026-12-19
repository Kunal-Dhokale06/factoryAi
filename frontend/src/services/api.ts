import type {
  AgentMessage,
  ApprovalResolutionResponse,
  DecisionAgentStatus,
  DecisionRulesResponse,
  DecisionStatistics,
  DigitalTwinMachineState,
  DigitalTwinSceneResponse,
  DigitalTwinStatusResponse,
  DigitalTwinSyncResponse,
  ExecutionRecord,
  ExecutionWorkflow,
  FactoryEvent,
  HealthCheckResponse,
  MachineDetail,
  MachineHistoryResponse,
  MachineSensorsResponse,
  MachineSummary,
  MonitoringAgentStatus,
  MonitoringFinding,
  MonitoringStatistics,
  NemotronReasoningOutput,
  NvidiaModelsResponse,
  NvidiaStatusResponse,
  OperationalDecision,
  OrchestrationAgentStatus,
  OrchestrationStatistics,
  PredictiveAgentStatus,
  PredictiveAssessment,
  PredictiveStatistics,
  SimulationActionResponse,
  SimulationStatus,
  TriggerEventRequest,
  TriggerEventResponse,
  WorkflowApprovalRequest,
  MaintenanceRecommendation,
} from "../types/factory";

const DEFAULT_API_BASE = "http://localhost:8000/api";

function normalizeApiBase(raw: string | undefined): string {
  const trimmed = (raw || DEFAULT_API_BASE).trim().replace(/\/+$/, "");
  // Accept legacy /api/v1 templates cleanly without breaking FastAPI /api routes
  if (trimmed.endsWith("/api/v1")) {
    return `${trimmed.slice(0, -3)}`;
  }
  return trimmed;
}

function resolveWsBase(rawWs: string | undefined, apiBase: string): string {
  const candidate = (rawWs || "").trim().replace(/\/+$/, "");
  const base = candidate || apiBase.replace(/\/api$/i, "");
  if (base.startsWith("https://")) {
    return `wss://${base.slice("https://".length)}`;
  }
  if (base.startsWith("http://")) {
    return `ws://${base.slice("http://".length)}`;
  }
  return base;
}

export const API_BASE_URL = normalizeApiBase(import.meta.env.VITE_API_BASE_URL);
export const WS_BASE_URL = resolveWsBase(import.meta.env.VITE_WS_BASE_URL, API_BASE_URL);
export const WS_FACTORY_URL = `${WS_BASE_URL}/ws/factory`;
const OPERATOR_API_TOKEN = (import.meta.env.VITE_OPERATOR_API_TOKEN || "").trim();

export class ApiError extends Error {
  status: number;
  code: string;
  details?: unknown;

  constructor(message: string, status: number, code = "API_ERROR", details?: unknown) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.details = details;
  }
}

async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  const url = `${API_BASE_URL}${path.startsWith("/") ? path : `/${path}`}`;
  const response = await fetch(url, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...(OPERATOR_API_TOKEN ? { "X-Operator-Token": OPERATOR_API_TOKEN } : {}),
      ...(init?.headers ?? {}),
    },
  });

  if (!response.ok) {
    let message = `HTTP ${response.status} from ${path}`;
    let code = "HTTP_ERROR";
    let details: unknown;
    try {
      const payload = await response.json();
      if (typeof payload?.message === "string") {
        message = payload.message;
        code = typeof payload.code === "string" ? payload.code : code;
        details = payload.details;
      } else if (payload?.error?.message) {
        message = payload.error.message;
        code = payload.error.code || code;
        details = payload.error.details;
      } else if (typeof payload?.detail === "string") {
        message = payload.detail;
      } else if (payload?.detail?.message) {
        message = payload.detail.message;
        code = payload.detail.code || code;
      }
    } catch {
      // Non-JSON error body
    }
    throw new ApiError(message, response.status, code, details);
  }

  return (await response.json()) as T;
}

export const factoryApi = {
  // System Health
  getHealth: () => requestJson<HealthCheckResponse>("/health"),

  // Machines & Telemetry
  listMachines: () => requestJson<MachineSummary[]>("/machines"),
  getMachine: (machineId: string) => requestJson<MachineDetail>(`/machines/${machineId}`),
  getMachineSensors: (machineId: string) =>
    requestJson<MachineSensorsResponse>(`/machines/${machineId}/sensors`),
  getMachineHistory: (machineId: string, limit = 40) =>
    requestJson<MachineHistoryResponse>(`/machines/${machineId}/history?limit=${limit}`),

  // Events
  listEvents: (params?: { machine_id?: string; severity?: string; active_only?: boolean; limit?: number }) => {
    const query = new URLSearchParams();
    if (params?.machine_id) query.set("machine_id", params.machine_id);
    if (params?.severity) query.set("severity", params.severity);
    if (params?.active_only) query.set("active_only", "true");
    query.set("limit", String(params?.limit ?? 100));
    return requestJson<FactoryEvent[]>(`/events?${query.toString()}`);
  },

  // Simulator Control
  getSimulationStatus: () => requestJson<SimulationStatus>("/simulation/status"),
  startSimulation: (tickIntervalSeconds?: number) =>
    requestJson<SimulationActionResponse>("/simulation/start", {
      method: "POST",
      body: JSON.stringify(tickIntervalSeconds ? { tick_interval_seconds: tickIntervalSeconds } : {}),
    }),
  stopSimulation: () =>
    requestJson<SimulationActionResponse>("/simulation/stop", { method: "POST" }),
  resetSimulation: () =>
    requestJson<SimulationActionResponse>("/simulation/reset", { method: "POST" }),
  triggerEvent: (payload: TriggerEventRequest) =>
    requestJson<TriggerEventResponse>("/simulation/trigger-event", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  // Monitoring Agent
  getMonitoringStatus: () => requestJson<MonitoringAgentStatus>("/agents/monitoring/status"),
  startMonitoringAgent: () =>
    requestJson<{ message: string; status: MonitoringAgentStatus }>("/agents/monitoring/start", {
      method: "POST",
    }),
  stopMonitoringAgent: () =>
    requestJson<{ message: string; status: MonitoringAgentStatus }>("/agents/monitoring/stop", {
      method: "POST",
    }),
  listMonitoringFindings: (params?: { machine_id?: string; status?: string; limit?: number }) => {
    const query = new URLSearchParams();
    if (params?.machine_id) query.set("machine_id", params.machine_id);
    if (params?.status) query.set("status", params.status);
    query.set("limit", String(params?.limit ?? 100));
    return requestJson<MonitoringFinding[]>(`/agents/monitoring/findings?${query.toString()}`);
  },
  getMonitoringStatistics: () =>
    requestJson<MonitoringStatistics>("/agents/monitoring/statistics"),
  listMonitoringMessages: (limit = 25) =>
    requestJson<{ count: number; messages: AgentMessage[] }>(
      `/agents/monitoring/messages?limit=${limit}`,
    ),

  // Predictive Intelligence Agent
  getPredictiveStatus: () => requestJson<PredictiveAgentStatus>("/agents/predictive/status"),
  startPredictiveAgent: () =>
    requestJson<{ message: string; status: PredictiveAgentStatus }>("/agents/predictive/start", {
      method: "POST",
    }),
  stopPredictiveAgent: () =>
    requestJson<{ message: string; status: PredictiveAgentStatus }>("/agents/predictive/stop", {
      method: "POST",
    }),
  listPredictiveAssessments: (limit = 50) =>
    requestJson<PredictiveAssessment[]>(`/agents/predictive/assessments?limit=${limit}`),
  getMachineRisk: (machineId: string, refresh = false) =>
    requestJson<PredictiveAssessment>(
      `/agents/predictive/machines/${machineId}/risk?refresh=${refresh}`,
    ),
  listMaintenanceRecommendations: (limit = 50) =>
    requestJson<MaintenanceRecommendation[]>(`/agents/predictive/recommendations?limit=${limit}`),
  getPredictiveStatistics: () =>
    requestJson<PredictiveStatistics>("/agents/predictive/statistics"),
  listPredictiveMessages: (limit = 25) =>
    requestJson<{ count: number; messages: AgentMessage[] }>(
      `/agents/predictive/messages?limit=${limit}`,
    ),

  // Decision-Making Agent
  getDecisionStatus: () => requestJson<DecisionAgentStatus>("/agents/decision/status"),
  startDecisionAgent: () =>
    requestJson<{ message: string; status: DecisionAgentStatus }>("/agents/decision/start", {
      method: "POST",
    }),
  stopDecisionAgent: () =>
    requestJson<{ message: string; status: DecisionAgentStatus }>("/agents/decision/stop", {
      method: "POST",
    }),
  listDecisions: (limit = 50) =>
    requestJson<OperationalDecision[]>(`/agents/decision/decisions?limit=${limit}`),
  getDecisionRules: () => requestJson<DecisionRulesResponse>("/agents/decision/rules"),
  getDecisionStatistics: () => requestJson<DecisionStatistics>("/agents/decision/statistics"),
  listDecisionMessages: (limit = 25) =>
    requestJson<{ count: number; messages: AgentMessage[] }>(
      `/agents/decision/messages?limit=${limit}`,
    ),

  // Execution & Orchestration Agent
  getOrchestrationStatus: () =>
    requestJson<OrchestrationAgentStatus>("/agents/orchestration/status"),
  startOrchestrationAgent: () =>
    requestJson<{ message: string; status: OrchestrationAgentStatus }>(
      "/agents/orchestration/start",
      { method: "POST" },
    ),
  stopOrchestrationAgent: () =>
    requestJson<{ message: string; status: OrchestrationAgentStatus }>(
      "/agents/orchestration/stop",
      { method: "POST" },
    ),
  listWorkflows: (limit = 50) =>
    requestJson<ExecutionWorkflow[]>(`/agents/orchestration/workflows?limit=${limit}`),
  cancelWorkflow: (workflowId: string, reason = "Cancelled by operator from console.") =>
    requestJson<ExecutionWorkflow>(`/agents/orchestration/workflows/${workflowId}/cancel`, {
      method: "POST",
      body: JSON.stringify({ actor: "prototype_operator", reason }),
    }),
  retryWorkflow: (workflowId: string) =>
    requestJson<ExecutionWorkflow>(`/agents/orchestration/workflows/${workflowId}/retry`, {
      method: "POST",
    }),
  listExecutions: (limit = 50) =>
    requestJson<ExecutionRecord[]>(`/agents/orchestration/executions?limit=${limit}`),
  getOrchestrationStatistics: () =>
    requestJson<OrchestrationStatistics>("/agents/orchestration/statistics"),

  // Human Approval Center
  listPendingApprovals: (limit = 50) =>
    requestJson<WorkflowApprovalRequest[]>(`/approvals/pending?limit=${limit}`),
  approveRequest: (approvalId: string, reviewerId: string, comment?: string) =>
    requestJson<ApprovalResolutionResponse>(`/approvals/${approvalId}/approve`, {
      method: "POST",
      body: JSON.stringify({ reviewer_id: reviewerId, comment: comment || null }),
    }),
  rejectRequest: (approvalId: string, reviewerId: string, comment?: string) =>
    requestJson<ApprovalResolutionResponse>(`/approvals/${approvalId}/reject`, {
      method: "POST",
      body: JSON.stringify({ reviewer_id: reviewerId, comment: comment || null }),
    }),

  // NVIDIA NIM Status & Diagnostic Inference (No RAG in Phase 8)
  getNvidiaStatus: (probe = false) =>
    requestJson<NvidiaStatusResponse>(`/nvidia/status?probe=${probe}`),
  getNvidiaModels: () => requestJson<NvidiaModelsResponse>("/nvidia/models"),
  testNemotronInference: (context: {
    machine_id: string;
    machine_name?: string;
    sensor_readings?: Record<string, unknown>;
    focus_question?: string;
  }) =>
    requestJson<NemotronReasoningOutput>("/nvidia/test-inference", {
      method: "POST",
      body: JSON.stringify({ context, allow_fallback: false }),
    }),

  // Phase 9 Hybrid Digital Twin
  getDigitalTwinStatus: () => requestJson<DigitalTwinStatusResponse>("/digital-twin/status"),
  getDigitalTwinScene: () => requestJson<DigitalTwinSceneResponse>("/digital-twin/scene"),
  listDigitalTwinMachines: () => requestJson<DigitalTwinMachineState[]>("/digital-twin/machines"),
  getDigitalTwinMachine: (machineId: string) =>
    requestJson<DigitalTwinMachineState>(`/digital-twin/machines/${machineId}`),
  syncDigitalTwin: () =>
    requestJson<DigitalTwinSyncResponse>("/digital-twin/sync", { method: "POST" }),
};
