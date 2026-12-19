import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError, factoryApi } from "../services/api";
import type {
  AgentMessage,
  DecisionAgentStatus,
  DecisionRulesResponse,
  DecisionStatistics,
  DigitalTwinMachineState,
  DigitalTwinSceneResponse,
  DigitalTwinStatusResponse,
  ExecutionRecord,
  ExecutionWorkflow,
  FactoryEvent,
  HealthCheckResponse,
  MachineSummary,
  MaintenanceRecommendation,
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
  SimulationStatus,
  WorkflowApprovalRequest,
  WsEnvelope,
  WsSensorReadingItem,
} from "../types/factory";
import { useFactoryWebSocket } from "./useFactoryWebSocket";

export interface LiveTrendPoint {
  timestamp: string;
  label: string;
  health_score: number;
  temperature?: number;
  vibration?: number;
  hydraulic_pressure?: number;
  motor_load?: number;
  rpm?: number;
  conveyor_speed?: number;
}

export interface TimelineEntry {
  id: string;
  timestamp: string;
  source: string;
  category: "event" | "finding" | "assessment" | "decision" | "workflow" | "message";
  severity: "info" | "warning" | "high" | "critical";
  machineId: string;
  summary: string;
}

const MAX_TREND_POINTS = 40;

function formatShortTime(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return date.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" });
}

function isNewerOrEqualTimestamp(incomingIso: string, currentIso?: string | null): boolean {
  if (!currentIso) return true;
  const incomingMs = Date.parse(incomingIso);
  const currentMs = Date.parse(currentIso);
  if (Number.isNaN(incomingMs) || Number.isNaN(currentMs)) return true;
  return incomingMs >= currentMs;
}

export function useFactoryData() {
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [backendError, setBackendError] = useState<string | null>(null);
  const [actionBanner, setActionBanner] = useState<{ type: "success" | "error"; text: string } | null>(null);

  const [health, setHealth] = useState<HealthCheckResponse | null>(null);
  const [simulationStatus, setSimulationStatus] = useState<SimulationStatus | null>(null);
  const [machines, setMachines] = useState<MachineSummary[]>([]);
  const [events, setEvents] = useState<FactoryEvent[]>([]);
  const [liveSeriesByMachine, setLiveSeriesByMachine] = useState<Record<string, LiveTrendPoint[]>>({});

  // Agents
  const [monitoringStatus, setMonitoringStatus] = useState<MonitoringAgentStatus | null>(null);
  const [monitoringStats, setMonitoringStats] = useState<MonitoringStatistics | null>(null);
  const [findings, setFindings] = useState<MonitoringFinding[]>([]);

  const [predictiveStatus, setPredictiveStatus] = useState<PredictiveAgentStatus | null>(null);
  const [predictiveStats, setPredictiveStats] = useState<PredictiveStatistics | null>(null);
  const [assessments, setAssessments] = useState<PredictiveAssessment[]>([]);
  const [recommendations, setRecommendations] = useState<MaintenanceRecommendation[]>([]);

  const [decisionStatus, setDecisionStatus] = useState<DecisionAgentStatus | null>(null);
  const [decisionStats, setDecisionStats] = useState<DecisionStatistics | null>(null);
  const [decisions, setDecisions] = useState<OperationalDecision[]>([]);
  const [decisionRules, setDecisionRules] = useState<DecisionRulesResponse | null>(null);

  const [orchestrationStatus, setOrchestrationStatus] = useState<OrchestrationAgentStatus | null>(null);
  const [orchestrationStats, setOrchestrationStats] = useState<OrchestrationStatistics | null>(null);
  const [workflows, setWorkflows] = useState<ExecutionWorkflow[]>([]);
  const [executions, setExecutions] = useState<ExecutionRecord[]>([]);
  const [pendingApprovals, setPendingApprovals] = useState<WorkflowApprovalRequest[]>([]);

  // Agent communication feed
  const [agentMessages, setAgentMessages] = useState<AgentMessage[]>([]);

  // NVIDIA integration status (read-only status + diagnostic inference check; no RAG)
  const [nvidiaStatus, setNvidiaStatus] = useState<NvidiaStatusResponse | null>(null);
  const [nvidiaModels, setNvidiaModels] = useState<NvidiaModelsResponse | null>(null);
  const [lastInferenceResult, setLastInferenceResult] = useState<NemotronReasoningOutput | null>(null);
  const [lastInferenceError, setLastInferenceError] = useState<string | null>(null);

  // Phase 9 Digital Twin state
  const [twinStatus, setTwinStatus] = useState<DigitalTwinStatusResponse | null>(null);
  const [twinScene, setTwinScene] = useState<DigitalTwinSceneResponse | null>(null);
  const [twinMachines, setTwinMachines] = useState<DigitalTwinMachineState[]>([]);

  const refreshTwinData = useCallback(async () => {
    const [stRes, mRes] = await Promise.allSettled([
      factoryApi.getDigitalTwinStatus(),
      factoryApi.listDigitalTwinMachines(),
    ]);
    if (stRes.status === "fulfilled") setTwinStatus(stRes.value);
    if (mRes.status === "fulfilled") setTwinMachines(mRes.value);
  }, []);

  const syncDigitalTwin = useCallback(async () => {
    const res = await factoryApi.syncDigitalTwin();
    setTwinMachines(res.machines);
    const st = await factoryApi.getDigitalTwinStatus();
    setTwinStatus(st);
  }, []);

  const hasLoadedRef = useRef(false);
  const refreshInFlightRef = useRef<Promise<void> | null>(null);
  const workflowSyncTimerRef = useRef<number | null>(null);
  const predictiveSyncTimerRef = useRef<number | null>(null);
  const twinSyncTimerRef = useRef<number | null>(null);

  const seedInitialHistory = useCallback(async (machineList: MachineSummary[]) => {
    if (machineList.length === 0) return;
    const historyResults = await Promise.allSettled(
      machineList.map((m) => factoryApi.getMachineHistory(m.id, 30)),
    );
    const nextSeries: Record<string, LiveTrendPoint[]> = {};
    historyResults.forEach((res, idx) => {
      const m = machineList[idx];
      if (res.status === "fulfilled" && res.value.readings.length > 0) {
        const ordered = [...res.value.readings].reverse();
        nextSeries[m.id] = ordered.map((r) => ({
          timestamp: r.timestamp,
          label: formatShortTime(r.timestamp),
          health_score: r.health_score,
          temperature: r.readings.temperature ?? r.readings.motor_temperature,
          vibration: r.readings.vibration,
          hydraulic_pressure: r.readings.hydraulic_pressure,
          motor_load: r.readings.motor_load,
          rpm: r.readings.rpm,
          conveyor_speed: r.readings.conveyor_speed,
        }));
      } else {
        nextSeries[m.id] = [
          {
            timestamp: m.updated_at,
            label: formatShortTime(m.updated_at),
            health_score: m.health_score,
            temperature: m.latest_readings.temperature ?? m.latest_readings.motor_temperature,
            vibration: m.latest_readings.vibration,
            hydraulic_pressure: m.latest_readings.hydraulic_pressure,
            motor_load: m.latest_readings.motor_load,
            rpm: m.latest_readings.rpm,
            conveyor_speed: m.latest_readings.conveyor_speed,
          },
        ];
      }
    });
    setLiveSeriesByMachine(nextSeries);
  }, []);

  const refreshWorkflowAndApprovals = useCallback(async () => {
    const [wfRes, appRes, execRes, orchStatRes, decRes, decStatRes] = await Promise.allSettled([
      factoryApi.listWorkflows(50),
      factoryApi.listPendingApprovals(50),
      factoryApi.listExecutions(50),
      factoryApi.getOrchestrationStatistics(),
      factoryApi.listDecisions(50),
      factoryApi.getDecisionStatistics(),
    ]);
    if (wfRes.status === "fulfilled") setWorkflows(wfRes.value);
    if (appRes.status === "fulfilled") setPendingApprovals(appRes.value);
    if (execRes.status === "fulfilled") setExecutions(execRes.value);
    if (orchStatRes.status === "fulfilled") setOrchestrationStats(orchStatRes.value);
    if (decRes.status === "fulfilled") setDecisions(decRes.value);
    if (decStatRes.status === "fulfilled") setDecisionStats(decStatRes.value);
  }, []);

  const refreshPredictiveData = useCallback(async () => {
    const [assRes, recRes, predStatRes] = await Promise.allSettled([
      factoryApi.listPredictiveAssessments(50),
      factoryApi.listMaintenanceRecommendations(50),
      factoryApi.getPredictiveStatistics(),
    ]);
    if (assRes.status === "fulfilled") setAssessments(assRes.value);
    if (recRes.status === "fulfilled") setRecommendations(recRes.value);
    if (predStatRes.status === "fulfilled") setPredictiveStats(predStatRes.value);
  }, []);

  const refreshAll = useCallback(
    async (probeNvidia = false) => {
      if (refreshInFlightRef.current && !probeNvidia) {
        return refreshInFlightRef.current;
      }

      const task = (async () => {
        if (hasLoadedRef.current) {
          setRefreshing(true);
        } else {
          setLoading(true);
        }

        const settled = await Promise.allSettled([
        factoryApi.getHealth(),
        factoryApi.getSimulationStatus(),
        factoryApi.listMachines(),
        factoryApi.listEvents({ limit: 100 }),
        factoryApi.getMonitoringStatus(),
        factoryApi.getMonitoringStatistics(),
        factoryApi.listMonitoringFindings({ limit: 100 }),
        factoryApi.listMonitoringMessages(20),
        factoryApi.getPredictiveStatus(),
        factoryApi.getPredictiveStatistics(),
        factoryApi.listPredictiveAssessments(50),
        factoryApi.listMaintenanceRecommendations(50),
        factoryApi.listPredictiveMessages(20),
        factoryApi.getDecisionStatus(),
        factoryApi.getDecisionStatistics(),
        factoryApi.listDecisions(50),
        factoryApi.getDecisionRules(),
        factoryApi.listDecisionMessages(20),
        factoryApi.getOrchestrationStatus(),
        factoryApi.getOrchestrationStatistics(),
        factoryApi.listWorkflows(50),
        factoryApi.listExecutions(50),
        factoryApi.listPendingApprovals(50),
        factoryApi.getNvidiaStatus(probeNvidia),
        factoryApi.getNvidiaModels(),
        factoryApi.getDigitalTwinStatus(),
        factoryApi.getDigitalTwinScene(),
        factoryApi.listDigitalTwinMachines(),
      ]);

      const allFailed = settled.every((item) => item.status === "rejected");
      if (allFailed) {
        const firstErr = settled[0].status === "rejected" ? settled[0].reason : null;
        setBackendError(
          firstErr instanceof Error
            ? `Backend unreachable: ${firstErr.message}`
            : "Backend API is currently unavailable.",
        );
      } else {
        setBackendError(null);
      }

      const [
        healthRes,
        simRes,
        machinesRes,
        eventsRes,
        monStatusRes,
        monStatsRes,
        findingsRes,
        monMsgRes,
        predStatusRes,
        predStatsRes,
        assRes,
        recRes,
        predMsgRes,
        decStatusRes,
        decStatsRes,
        decisionsRes,
        rulesRes,
        decMsgRes,
        orchStatusRes,
        orchStatsRes,
        wfRes,
        execRes,
        approvalsRes,
        nvStatusRes,
        nvModelsRes,
        twinStatusRes,
        twinSceneRes,
        twinMachinesRes,
      ] = settled;

      if (healthRes.status === "fulfilled") setHealth(healthRes.value);
      if (simRes.status === "fulfilled") setSimulationStatus(simRes.value);
      if (machinesRes.status === "fulfilled") {
        setMachines((prev) => {
          const prevMap = new Map(prev.map((m) => [m.id, m]));
          return machinesRes.value.map((incoming) => {
            const existing = prevMap.get(incoming.id);
            if (existing && !isNewerOrEqualTimestamp(incoming.updated_at, existing.updated_at)) {
              return existing;
            }
            return incoming;
          });
        });
        await seedInitialHistory(machinesRes.value);
      }
      if (eventsRes.status === "fulfilled") setEvents(eventsRes.value);

      if (monStatusRes.status === "fulfilled") setMonitoringStatus(monStatusRes.value);
      if (monStatsRes.status === "fulfilled") setMonitoringStats(monStatsRes.value);
      if (findingsRes.status === "fulfilled") setFindings(findingsRes.value);

      if (predStatusRes.status === "fulfilled") setPredictiveStatus(predStatusRes.value);
      if (predStatsRes.status === "fulfilled") setPredictiveStats(predStatsRes.value);
      if (assRes.status === "fulfilled") setAssessments(assRes.value);
      if (recRes.status === "fulfilled") setRecommendations(recRes.value);

      if (decStatusRes.status === "fulfilled") setDecisionStatus(decStatusRes.value);
      if (decStatsRes.status === "fulfilled") setDecisionStats(decStatsRes.value);
      if (decisionsRes.status === "fulfilled") setDecisions(decisionsRes.value);
      if (rulesRes.status === "fulfilled") setDecisionRules(rulesRes.value);

      if (orchStatusRes.status === "fulfilled") setOrchestrationStatus(orchStatusRes.value);
      if (orchStatsRes.status === "fulfilled") setOrchestrationStats(orchStatsRes.value);
      if (wfRes.status === "fulfilled") setWorkflows(wfRes.value);
      if (execRes.status === "fulfilled") setExecutions(execRes.value);
      if (approvalsRes.status === "fulfilled") setPendingApprovals(approvalsRes.value);

      if (nvStatusRes.status === "fulfilled") setNvidiaStatus(nvStatusRes.value);
      if (nvModelsRes.status === "fulfilled") setNvidiaModels(nvModelsRes.value);
      if (twinStatusRes.status === "fulfilled") setTwinStatus(twinStatusRes.value);
      if (twinSceneRes.status === "fulfilled") setTwinScene(twinSceneRes.value);
      if (twinMachinesRes.status === "fulfilled") {
        setTwinMachines((prev) => {
          const prevMap = new Map(prev.map((m) => [m.machine_id, m]));
          return twinMachinesRes.value.map((incoming) => {
            const existing = prevMap.get(incoming.machine_id);
            if (existing && !isNewerOrEqualTimestamp(incoming.updated_at, existing.updated_at)) {
              return existing;
            }
            return incoming;
          });
        });
      }

      const mergedMessages: AgentMessage[] = [
        ...(monMsgRes.status === "fulfilled" ? monMsgRes.value.messages : []),
        ...(predMsgRes.status === "fulfilled" ? predMsgRes.value.messages : []),
        ...(decMsgRes.status === "fulfilled" ? decMsgRes.value.messages : []),
      ].sort((a, b) => new Date(b.timestamp).getTime() - new Date(a.timestamp).getTime());
      setAgentMessages(mergedMessages.slice(0, 60));

      hasLoadedRef.current = true;
      setLoading(false);
      setRefreshing(false);
      })();

      refreshInFlightRef.current = task;
      try {
        await task;
      } finally {
        if (refreshInFlightRef.current === task) {
          refreshInFlightRef.current = null;
        }
      }
    },
    [seedInitialHistory],
  );

  useEffect(() => {
    void refreshAll(false);
    return () => {
      if (workflowSyncTimerRef.current !== null) window.clearTimeout(workflowSyncTimerRef.current);
      if (predictiveSyncTimerRef.current !== null) window.clearTimeout(predictiveSyncTimerRef.current);
      if (twinSyncTimerRef.current !== null) window.clearTimeout(twinSyncTimerRef.current);
    };
  }, [refreshAll]);

  const scheduleTwinSync = useCallback(() => {
    if (twinSyncTimerRef.current !== null) window.clearTimeout(twinSyncTimerRef.current);
    twinSyncTimerRef.current = window.setTimeout(() => {
      void refreshTwinData();
    }, 350);
  }, [refreshTwinData]);

  const scheduleWorkflowSync = useCallback(() => {
    if (workflowSyncTimerRef.current !== null) window.clearTimeout(workflowSyncTimerRef.current);
    workflowSyncTimerRef.current = window.setTimeout(() => {
      void refreshWorkflowAndApprovals();
    }, 300);
  }, [refreshWorkflowAndApprovals]);

  const schedulePredictiveSync = useCallback(() => {
    if (predictiveSyncTimerRef.current !== null) window.clearTimeout(predictiveSyncTimerRef.current);
    predictiveSyncTimerRef.current = window.setTimeout(() => {
      void refreshPredictiveData();
    }, 350);
  }, [refreshPredictiveData]);

  const handleWsMessage = useCallback(
    (envelope: WsEnvelope) => {
      const { event_type, data } = envelope;

      if (event_type === "simulation_status") {
        setSimulationStatus(data as unknown as SimulationStatus);
        return;
      }

      if (event_type === "sensor_readings") {
        const items = (data?.readings as WsSensorReadingItem[]) || [];
        if (items.length === 0) return;

        setMachines((prev) =>
          prev.map((machine) => {
            const match = items.find((r) => r.machine_id === machine.id);
            if (!match || !isNewerOrEqualTimestamp(match.timestamp, machine.updated_at)) {
              return machine;
            }
            return {
              ...machine,
              operating_status: match.operating_status,
              health_status: match.health_status,
              health_score: match.health_score,
              production_count: match.production_count,
              latest_readings: match.readings,
              updated_at: match.timestamp,
            };
          }),
        );

        setTwinMachines((prev) =>
          prev.map((tm) => {
            const match = items.find((r) => r.machine_id === tm.machine_id);
            if (!match || !isNewerOrEqualTimestamp(match.timestamp, tm.updated_at)) {
              return tm;
            }
            const visualState =
              match.operating_status === "offline"
                ? "offline"
                : match.health_status === "critical" || match.operating_status === "breakdown"
                  ? "critical"
                  : match.health_status === "warning"
                    ? "warning"
                    : "healthy";
            return {
              ...tm,
              operating_status: match.operating_status,
              health_status: match.health_status,
              health_score: match.health_score,
              production_count: match.production_count,
              latest_readings: match.readings,
              updated_at: match.timestamp,
              pose: {
                ...tm.pose,
                visual_state: visualState,
              },
            };
          }),
        );

        setLiveSeriesByMachine((prev) => {
          const next = { ...prev };
          items.forEach((item) => {
            const existing = next[item.machine_id] || [];
            const lastExisting = existing[existing.length - 1];
            if (lastExisting && !isNewerOrEqualTimestamp(item.timestamp, lastExisting.timestamp)) {
              return;
            }
            const point: LiveTrendPoint = {
              timestamp: item.timestamp,
              label: formatShortTime(item.timestamp),
              health_score: item.health_score,
              temperature: item.readings.temperature ?? item.readings.motor_temperature,
              vibration: item.readings.vibration,
              hydraulic_pressure: item.readings.hydraulic_pressure,
              motor_load: item.readings.motor_load,
              rpm: item.readings.rpm,
              conveyor_speed: item.readings.conveyor_speed,
            };
            next[item.machine_id] = [...existing, point].slice(-MAX_TREND_POINTS);
          });
          return next;
        });
        return;
      }

      if (event_type === "machine_status_changed") {
        const machineId = data?.machine_id as string | undefined;
        if (!machineId) return;
        setMachines((prev) =>
          prev.map((m) =>
            m.id === machineId
              ? {
                  ...m,
                  health_status: (data.new_status as string) || m.health_status,
                  operating_status: (data.operating_status as string) || m.operating_status,
                  health_score:
                    typeof data.health_score === "number" ? data.health_score : m.health_score,
                }
              : m,
          ),
        );
        return;
      }

      if (event_type === "digital_twin_sync") {
        const synced = (data?.machines as DigitalTwinMachineState[]) || [];
        if (synced.length > 0) setTwinMachines(synced);
        return;
      }

      if (event_type === "factory_event") {
        const ev = data as unknown as FactoryEvent;
        if (!ev?.event_id) return;
        setEvents((prev) => [ev, ...prev.filter((item) => item.event_id !== ev.event_id)].slice(0, 120));
        scheduleTwinSync();
        return;
      }

      if (event_type === "monitoring_agent_status") {
        setMonitoringStatus(data as unknown as MonitoringAgentStatus);
        return;
      }
      if (event_type === "predictive_agent_status") {
        setPredictiveStatus(data as unknown as PredictiveAgentStatus);
        return;
      }
      if (event_type === "decision_agent_status") {
        setDecisionStatus(data as unknown as DecisionAgentStatus);
        return;
      }
      if (event_type === "orchestration_agent_status") {
        setOrchestrationStatus(data as unknown as OrchestrationAgentStatus);
        return;
      }

      if (event_type === "monitoring_finding" || event_type === "monitoring_finding_resolved") {
        const finding = data as unknown as MonitoringFinding;
        if (finding?.anomaly_id) {
          setFindings((prev) =>
            [finding, ...prev.filter((f) => f.anomaly_id !== finding.anomaly_id)].slice(0, 120),
          );
          void factoryApi.getMonitoringStatistics().then(setMonitoringStats).catch(() => {});
          void factoryApi.getMonitoringStatus().then(setMonitoringStatus).catch(() => {});
          scheduleTwinSync();
        }
        return;
      }

      if (event_type === "predictive_assessment") {
        schedulePredictiveSync();
        scheduleTwinSync();
        void factoryApi.getPredictiveStatus().then(setPredictiveStatus).catch(() => {});
        return;
      }

      if (event_type === "operational_decision") {
        scheduleWorkflowSync();
        scheduleTwinSync();
        void factoryApi.getDecisionStatus().then(setDecisionStatus).catch(() => {});
        return;
      }

      if (event_type === "agent_message") {
        const msg = data as unknown as AgentMessage;
        if (msg?.message_id) {
          setAgentMessages((prev) =>
            [msg, ...prev.filter((m) => m.message_id !== msg.message_id)].slice(0, 60),
          );
        }
        return;
      }

      if (
        event_type.startsWith("workflow_") ||
        event_type.startsWith("approval_")
      ) {
        scheduleWorkflowSync();
        scheduleTwinSync();
        void factoryApi.getOrchestrationStatus().then(setOrchestrationStatus).catch(() => {});
      }
    },
    [schedulePredictiveSync, scheduleTwinSync, scheduleWorkflowSync],
  );

  const { connectionState: wsState, lastMessageAt: wsLastMessageAt } = useFactoryWebSocket({
    onMessage: handleWsMessage,
  });

  // Control actions wrapped with feedback
  const runAction = useCallback(async (label: string, fn: () => Promise<void>) => {
    try {
      await fn();
      setActionBanner({ type: "success", text: label });
    } catch (err) {
      const msg = err instanceof ApiError || err instanceof Error ? err.message : "Action failed.";
      setActionBanner({ type: "error", text: msg });
    }
  }, []);

  const clearBanner = useCallback(() => setActionBanner(null), []);

  const runLiveNvidiaCheck = useCallback(async () => {
    setLastInferenceError(null);
    try {
      const status = await factoryApi.getNvidiaStatus(true);
      setNvidiaStatus(status);
      const models = await factoryApi.getNvidiaModels();
      setNvidiaModels(models);

      const sampleMachine = machines[1] || machines[0];
      if (status.nvidia_ai_enabled && status.api_key_configured && sampleMachine) {
        const out = await factoryApi.testNemotronInference({
          machine_id: sampleMachine.id,
          machine_name: sampleMachine.name,
          sensor_readings: sampleMachine.latest_readings,
          focus_question: "Summarize current machine operating posture based strictly on observed readings.",
        });
        setLastInferenceResult(out);
      }
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Failed to query NVIDIA NIM status.";
      setLastInferenceError(msg);
    }
  }, [machines]);

  return {
    loading,
    refreshing,
    backendError,
    actionBanner,
    clearBanner,
    wsState,
    wsLastMessageAt,
    health,
    simulationStatus,
    machines,
    events,
    liveSeriesByMachine,
    monitoringStatus,
    monitoringStats,
    findings,
    predictiveStatus,
    predictiveStats,
    assessments,
    recommendations,
    decisionStatus,
    decisionStats,
    decisions,
    decisionRules,
    orchestrationStatus,
    orchestrationStats,
    workflows,
    executions,
    pendingApprovals,
    agentMessages,
    nvidiaStatus,
    nvidiaModels,
    lastInferenceResult,
    lastInferenceError,
    twinStatus,
    twinScene,
    twinMachines,
    refreshTwinData,
    syncDigitalTwin,
    refreshAll,
    refreshWorkflowAndApprovals,
    runAction,
    runLiveNvidiaCheck,
  };
}
