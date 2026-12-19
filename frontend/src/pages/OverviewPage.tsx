import React, { useMemo, useState } from "react";
import {
  Activity,
  AlertTriangle,
  ArrowRight,
  Bot,
  CheckCircle2,
  GitBranch,
  Play,
  ShieldAlert,
  Square,
} from "lucide-react";
import {
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { LiveTrendPoint } from "../hooks/useFactoryData";
import { factoryApi } from "../services/api";
import type {
  AgentMessage,
  DecisionAgentStatus,
  ExecutionWorkflow,
  FactoryEvent,
  MachineSummary,
  MaintenanceRecommendation,
  MonitoringAgentStatus,
  MonitoringFinding,
  NavPageId,
  NemotronReasoningOutput,
  NvidiaStatusResponse,
  OperationalDecision,
  OrchestrationAgentStatus,
  PredictiveAgentStatus,
  PredictiveAssessment,
  SimulationStatus,
  WorkflowApprovalRequest,
} from "../types/factory";
import { EmptyState, PanelSkeleton } from "../components/EmptyState";
import { FilterBar } from "../components/FilterBar";
import { KpiCard } from "../components/KpiCard";
import { NvidiaStatusPanel } from "../components/NvidiaStatusPanel";
import { StatusBadge } from "../components/StatusBadge";
import {
  buildOperatorActivityFeed,
  describeMonitoringFinding,
  formatActionPhrase,
  formatMachineDisplay,
  formatSensorName,
  formatSensorUnit,
  isWorkflowOngoing,
} from "../utils/operatorFormatters";

interface OverviewPageProps {
  loading: boolean;
  machines: MachineSummary[];
  events: FactoryEvent[];
  findings: MonitoringFinding[];
  assessments: PredictiveAssessment[];
  recommendations: MaintenanceRecommendation[];
  decisions: OperationalDecision[];
  workflows: ExecutionWorkflow[];
  pendingApprovals: WorkflowApprovalRequest[];
  agentMessages: AgentMessage[];
  liveSeriesByMachine: Record<string, LiveTrendPoint[]>;
  simulationStatus: SimulationStatus | null;
  monitoringStatus: MonitoringAgentStatus | null;
  predictiveStatus: PredictiveAgentStatus | null;
  decisionStatus: DecisionAgentStatus | null;
  orchestrationStatus: OrchestrationAgentStatus | null;
  nvidiaStatus: NvidiaStatusResponse | null;
  lastInferenceResult: NemotronReasoningOutput | null;
  lastInferenceError: string | null;
  onProbeNvidia: () => Promise<void>;
  onNavigate: (page: NavPageId) => void;
  onRunAction: (label: string, fn: () => Promise<void>) => Promise<void>;
  onRefresh: () => Promise<void>;
}

const MACHINE_LINE_COLORS: Record<string, string> = {
  "M-101": "#22d3ee",
  "M-102": "#f59e0b",
  "M-103": "#34d399",
  "M-104": "#a78bfa",
  "M-105": "#fb7185",
};

export const OverviewPage: React.FC<OverviewPageProps> = ({
  loading,
  machines,
  events,
  findings,
  assessments,
  decisions,
  workflows,
  pendingApprovals,
  agentMessages,
  liveSeriesByMachine,
  simulationStatus,
  monitoringStatus,
  predictiveStatus,
  decisionStatus,
  orchestrationStatus,
  nvidiaStatus,
  lastInferenceResult,
  lastInferenceError,
  onProbeNvidia,
  onNavigate,
  onRunAction,
  onRefresh,
}) => {
  const [viewScope, setViewScope] = useState<"active" | "all">("active");
  const [machineFilter, setMachineFilter] = useState<string>("all");
  const [trendMetric, setTrendMetric] = useState<"temperature" | "health_score">("temperature");
  const [rightTab, setRightTab] = useState<"attention" | "activity" | "agents">("attention");

  const machineMap = useMemo(() => {
    const map = new Map<string, MachineSummary>();
    machines.forEach((m) => map.set(m.id, m));
    return map;
  }, [machines]);

  const activeFindings = useMemo(
    () =>
      findings.filter(
        (f) => f.status === "active" && (machineFilter === "all" || f.machine_id === machineFilter),
      ),
    [findings, machineFilter],
  );

  const visibleFindings = useMemo(
    () =>
      (viewScope === "active" ? findings.filter((f) => f.status === "active") : findings).filter(
        (f) => machineFilter === "all" || f.machine_id === machineFilter,
      ),
    [findings, viewScope, machineFilter],
  );

  const kpis = useMemo(() => {
    const total = machines.length;
    const healthy = machines.filter((m) => m.health_status === "healthy").length;
    const warning = machines.filter((m) => m.health_status === "warning").length;
    const critical = machines.filter((m) => m.health_status === "critical").length;
    const offline = machines.filter((m) => m.health_status === "offline").length;
    const activeAgents = [
      monitoringStatus?.is_running,
      predictiveStatus?.is_running,
      decisionStatus?.is_running,
      orchestrationStatus?.is_running,
    ].filter(Boolean).length;
    const activeWorkflows = workflows.filter((w) => isWorkflowOngoing(w.current_state)).length;
    const factoryHealth =
      total > 0 ? Math.round(machines.reduce((acc, m) => acc + m.health_score, 0) / total) : 0;

    return {
      total,
      healthy,
      warning,
      critical,
      offline,
      activeAgents,
      activeAlerts: findings.filter((f) => f.status === "active").length,
      pendingApprovals: pendingApprovals.length,
      activeWorkflows,
      factoryHealth,
    };
  }, [
    machines,
    monitoringStatus,
    predictiveStatus,
    decisionStatus,
    orchestrationStatus,
    workflows,
    findings,
    pendingApprovals,
  ]);

  const filteredMachines = useMemo(
    () => machines.filter((m) => machineFilter === "all" || m.id === machineFilter),
    [machines, machineFilter],
  );

  const mergedTrendData = useMemo(() => {
    const baseMachine = filteredMachines[0];
    if (!baseMachine) return [];
    const basePoints = liveSeriesByMachine[baseMachine.id] || [];
    const windowed = viewScope === "active" ? basePoints.slice(-16) : basePoints;
    const offset = basePoints.length - windowed.length;
    return windowed.map((pt, idx) => {
      const row: Record<string, string | number> = { label: pt.label };
      filteredMachines.forEach((m) => {
        const series = liveSeriesByMachine[m.id] || [];
        const point = series[offset + idx];
        if (point) {
          const val = trendMetric === "temperature" ? point.temperature : point.health_score;
          if (typeof val === "number") row[m.id] = Number(val.toFixed(1));
        }
      });
      return row;
    });
  }, [filteredMachines, liveSeriesByMachine, trendMetric, viewScope]);

  const activityFeed = useMemo(() => {
    const items = buildOperatorActivityFeed({
      machines,
      findings: viewScope === "active" ? findings.filter((f) => f.status === "active") : findings,
      assessments: viewScope === "active" ? assessments.slice(0, 6) : assessments,
      decisions:
        viewScope === "active"
          ? decisions.filter((d) => !["completed", "rejected", "cancelled"].includes(d.decision_status))
          : decisions,
      workflows:
        viewScope === "active" ? workflows.filter((w) => isWorkflowOngoing(w.current_state)) : workflows,
      agentMessages: viewScope === "active" ? [] : agentMessages,
    });
    return items
      .filter((item) => machineFilter === "all" || item.machineId === machineFilter)
      .slice(0, 14);
  }, [machines, findings, assessments, decisions, workflows, agentMessages, viewScope, machineFilter]);

  const activeEventsCount = useMemo(
    () =>
      events.filter((e) => e.is_active && (machineFilter === "all" || e.machine_id === machineFilter))
        .length,
    [events, machineFilter],
  );

  if (loading && machines.length === 0) {
    return (
      <div className="space-y-4">
        <div className="grid grid-cols-2 lg:grid-cols-6 gap-3">
          {Array.from({ length: 6 }).map((_, i) => (
            <KpiCard key={i} title="Loading" value="-" icon={Activity} loading />
          ))}
        </div>
        <PanelSkeleton rows={5} />
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-3 lg:flex-1 lg:min-h-0 lg:overflow-hidden">
      {/* Row 1: Primary 5-Second KPI Strip */}
      <section className="shrink-0 grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-2.5">
        <KpiCard
          title="Factory Health"
          value={`${kpis.factoryHealth}%`}
          subtitle={`${kpis.healthy} of ${kpis.total} healthy`}
          icon={CheckCircle2}
          accent={kpis.critical > 0 ? "rose" : kpis.warning > 0 ? "amber" : "emerald"}
          onClick={() => onNavigate("monitoring")}
        />
        <KpiCard
          title="Machine Status"
          value={`${kpis.healthy} OK`}
          subtitle={`${kpis.warning} warn · ${kpis.critical} crit · ${kpis.offline} off`}
          icon={Activity}
          accent={kpis.critical > 0 ? "rose" : kpis.warning > 0 ? "amber" : "cyan"}
          onClick={() => onNavigate("monitoring")}
        />
        <KpiCard
          title="Active Alerts"
          value={kpis.activeAlerts}
          subtitle={`${activeEventsCount} active faults`}
          icon={AlertTriangle}
          accent={kpis.activeAlerts > 0 ? "rose" : "emerald"}
          onClick={() => onNavigate("alerts")}
        />
        <KpiCard
          title="Pending Approvals"
          value={kpis.pendingApprovals}
          subtitle={kpis.pendingApprovals > 0 ? "Operator review needed" : "Queue clear"}
          icon={ShieldAlert}
          accent={kpis.pendingApprovals > 0 ? "amber" : "emerald"}
          onClick={() => onNavigate("approvals")}
        />
        <KpiCard
          title="AI Agents"
          value={`${kpis.activeAgents} / 4`}
          subtitle="Running agents"
          icon={Bot}
          accent={kpis.activeAgents === 4 ? "emerald" : "cyan"}
          onClick={() => onNavigate("agents")}
        />
        <KpiCard
          title="Ongoing Workflows"
          value={kpis.activeWorkflows}
          subtitle="In progress right now"
          icon={GitBranch}
          accent="cyan"
          onClick={() => onNavigate("workflows")}
        />
      </section>

      {/* Row 2: Active-First Filter Bar & Simulator Quick Controls */}
      <div className="shrink-0">
        <FilterBar
          tabs={[
            { id: "active", label: "Active Operations" },
            { id: "all", label: "Include Historical" },
          ]}
          activeTab={viewScope}
          onTabChange={(id) => setViewScope(id as "active" | "all")}
          machines={machines}
          machineFilter={machineFilter}
          onMachineChange={setMachineFilter}
          hasCustomFilters={viewScope !== "active" || machineFilter !== "all"}
          onReset={() => {
            setViewScope("active");
            setMachineFilter("all");
          }}
          rightSlot={
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={() =>
                  void onRunAction(
                    simulationStatus?.is_running ? "Paused factory simulator." : "Started factory simulator.",
                    async () => {
                      if (simulationStatus?.is_running) {
                        await factoryApi.stopSimulation();
                      } else {
                        await factoryApi.startSimulation();
                      }
                      await onRefresh();
                    },
                  )
                }
                className="inline-flex items-center gap-1.5 rounded-md border border-[#273244] bg-[#161D27] px-3 py-1.5 text-[13px] font-medium text-slate-200 hover:border-cyan-500/45"
              >
                {simulationStatus?.is_running ? (
                  <>
                    <Square className="h-3.5 w-3.5 text-amber-300" />
                    Pause Sim
                  </>
                ) : (
                  <>
                    <Play className="h-3.5 w-3.5 text-emerald-300" />
                    Start Sim
                  </>
                )}
              </button>
            </div>
          }
        />
      </div>

      {/* Row 3: Main Single-Viewport Command Grid */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-3 lg:flex-1 lg:min-h-0">
        {/* Left 7 cols: Machine Health Strip + Live Sensor Trend */}
        <div className="lg:col-span-7 flex flex-col gap-3 min-h-0">
          {/* 5 Machines Compact Live Strip */}
          <div className="shrink-0 grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-5 gap-2.5">
            {machines.map((m) => {
              const readings = m.latest_readings || {};
              const primaryKey =
                "temperature" in readings
                  ? "temperature"
                  : "motor_temperature" in readings
                    ? "motor_temperature"
                    : Object.keys(readings)[0];
              const primaryVal = primaryKey ? readings[primaryKey] : undefined;
              const isSelected = machineFilter === m.id;
              return (
                <button
                  key={m.id}
                  type="button"
                  onClick={() => setMachineFilter(isSelected ? "all" : m.id)}
                  className={`rounded-lg border p-3 text-left transition-colors ${
                    isSelected
                      ? "border-cyan-500/60 bg-[#151C26]"
                      : m.health_status === "critical"
                        ? "border-rose-500/45 bg-[#11161D] hover:border-rose-400"
                        : m.health_status === "warning"
                          ? "border-amber-500/45 bg-[#11161D] hover:border-amber-400"
                          : "border-[#1F2733] bg-[#11161D] hover:border-[#2B3647]"
                  }`}
                >
                  <div className="flex items-center justify-between gap-1.5">
                    <span className="font-mono text-[12px] font-semibold text-cyan-300">{m.id}</span>
                    <StatusBadge value={m.health_status} withDot />
                  </div>
                  <p className="mt-1.5 text-[14px] font-semibold text-slate-100 truncate">{m.name}</p>
                  <div className="mt-2 flex items-baseline justify-between text-[13px]">
                    <span className="font-semibold text-slate-100 tabular-nums">
                      {m.health_score.toFixed(0)}% health
                    </span>
                    {typeof primaryVal === "number" && (
                      <span className="font-mono text-[12px] text-slate-300 tabular-nums">
                        {primaryVal.toFixed(1)}
                        {formatSensorUnit(primaryKey)}
                      </span>
                    )}
                  </div>
                </button>
              );
            })}
          </div>

          {/* Live Sensor Trend Panel */}
          <div className="flex-1 min-h-[240px] lg:min-h-0 flex flex-col rounded-lg border border-[#1F2733] bg-[#11161D] p-4">
            <div className="shrink-0 flex flex-wrap items-center justify-between gap-2 mb-2">
              <div>
                <h2 className="text-[16px] font-semibold text-slate-100">
                  {viewScope === "active" ? "Live Sensor Stream" : "Extended Sensor Window"}
                </h2>
                <p className="text-[12px] text-slate-400">
                  Real-time readings via WebSocket ({machineFilter === "all" ? "All 5 machines" : machineFilter})
                </p>
              </div>
              <div className="flex items-center gap-1.5 rounded-md border border-[#1F2733] bg-[#0B0F14] p-1">
                <button
                  type="button"
                  onClick={() => setTrendMetric("temperature")}
                  className={`rounded px-2.5 py-1 text-[12px] font-medium ${
                    trendMetric === "temperature"
                      ? "bg-cyan-500/20 text-cyan-200"
                      : "text-slate-400 hover:text-slate-200"
                  }`}
                >
                  Temperature (°C)
                </button>
                <button
                  type="button"
                  onClick={() => setTrendMetric("health_score")}
                  className={`rounded px-2.5 py-1 text-[12px] font-medium ${
                    trendMetric === "health_score"
                      ? "bg-cyan-500/20 text-cyan-200"
                      : "text-slate-400 hover:text-slate-200"
                  }`}
                >
                  Health (%)
                </button>
              </div>
            </div>

            <div className="flex-1 min-h-0 w-full">
              {mergedTrendData.length === 0 ? (
                <EmptyState
                  title="Waiting for live sensor ticks"
                  description="Start the factory simulator to stream live machine temperature and health telemetry."
                />
              ) : (
                <ResponsiveContainer width="100%" height="100%">
                  <LineChart data={mergedTrendData}>
                    <CartesianGrid stroke="#1F2733" strokeDasharray="3 3" />
                    <XAxis dataKey="label" stroke="#64748b" tick={{ fontSize: 11 }} />
                    <YAxis stroke="#64748b" tick={{ fontSize: 11 }} />
                    <Tooltip
                      contentStyle={{
                        backgroundColor: "#0E131A",
                        borderColor: "#273244",
                        fontSize: "12px",
                        borderRadius: "6px",
                      }}
                    />
                    {filteredMachines.map((m) => (
                      <Line
                        key={m.id}
                        type="monotone"
                        dataKey={m.id}
                        name={`${m.name} (${m.id})`}
                        stroke={MACHINE_LINE_COLORS[m.id] || "#22d3ee"}
                        strokeWidth={2}
                        dot={false}
                        isAnimationActive={false}
                      />
                    ))}
                  </LineChart>
                </ResponsiveContainer>
              )}
            </div>
          </div>
        </div>

        {/* Right 5 cols: Tabbed Attention / Activity / AI & NVIDIA Panel */}
        <div className="lg:col-span-5 flex flex-col min-h-[300px] lg:min-h-0 rounded-lg border border-[#1F2733] bg-[#11161D] p-4">
          <div className="shrink-0 flex flex-wrap items-center justify-between gap-2 border-b border-[#1F2733] pb-3">
            <div className="flex items-center gap-1.5">
              <button
                type="button"
                onClick={() => setRightTab("attention")}
                className={`rounded-md px-3 py-1.5 text-[13px] font-medium transition-colors ${
                  rightTab === "attention"
                    ? "bg-cyan-500/15 text-cyan-200 border border-cyan-500/40"
                    : "text-slate-400 hover:text-slate-200 border border-transparent"
                }`}
              >
                Needs Attention ({activeFindings.length + pendingApprovals.length})
              </button>
              <button
                type="button"
                onClick={() => setRightTab("activity")}
                className={`rounded-md px-3 py-1.5 text-[13px] font-medium transition-colors ${
                  rightTab === "activity"
                    ? "bg-cyan-500/15 text-cyan-200 border border-cyan-500/40"
                    : "text-slate-400 hover:text-slate-200 border border-transparent"
                }`}
              >
                Activity ({activityFeed.length})
              </button>
              <button
                type="button"
                onClick={() => setRightTab("agents")}
                className={`rounded-md px-3 py-1.5 text-[13px] font-medium transition-colors ${
                  rightTab === "agents"
                    ? "bg-cyan-500/15 text-cyan-200 border border-cyan-500/40"
                    : "text-slate-400 hover:text-slate-200 border border-transparent"
                }`}
              >
                AI & NVIDIA
              </button>
            </div>
          </div>

          <div className="mt-3 flex-1 min-h-0 overflow-y-auto pr-1 space-y-2.5">
            {rightTab === "attention" && (
              <>
                {pendingApprovals.map((ap) => (
                  <div
                    key={ap.approval_id}
                    className="rounded-md border border-amber-500/35 bg-amber-950/15 p-3 space-y-1.5"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-[13px] font-semibold text-amber-200">
                        {formatMachineDisplay(ap.machine_id, machineMap)}
                      </span>
                      <StatusBadge value="awaiting_approval" label="Approval needed" />
                    </div>
                    <p className="text-[14px] text-slate-100">
                      Operator approval required: {formatActionPhrase(ap.requested_action)}
                    </p>
                    <div className="flex items-center justify-between pt-1">
                      <span className="text-[12px] text-slate-400">
                        Requested {new Date(ap.requested_at).toLocaleTimeString()}
                      </span>
                      <button
                        type="button"
                        onClick={() => onNavigate("approvals")}
                        className="inline-flex items-center gap-1 text-[13px] font-medium text-cyan-300 hover:text-cyan-200"
                      >
                        Review Decision <ArrowRight className="h-3.5 w-3.5" />
                      </button>
                    </div>
                  </div>
                ))}

                {visibleFindings.map((f) => (
                  <div
                    key={f.anomaly_id}
                    className="rounded-md border border-[#1F2733] bg-[#0B0F14] p-3 space-y-1.5"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-[13px] font-semibold text-slate-100">
                        {formatMachineDisplay(f.machine_id, machineMap)}
                      </span>
                      <StatusBadge value={f.severity} />
                    </div>
                    <p className="text-[14px] text-slate-200">
                      {describeMonitoringFinding(f, machineMap)}
                    </p>
                    <p className="text-[12px] text-slate-400">
                      {formatSensorName(f.sensor_name)} reading: {f.observed_value.toFixed(1)}{" "}
                      {formatSensorUnit(f.sensor_name)}
                    </p>
                  </div>
                ))}

                {pendingApprovals.length === 0 && visibleFindings.length === 0 && (
                  <EmptyState
                    title="No active factory incidents"
                    description="All machines are currently operating within nominal ranges and no operator approvals are queued."
                  />
                )}
              </>
            )}

            {rightTab === "activity" && (
              <>
                {activityFeed.length === 0 ? (
                  <EmptyState
                    title="No active operational events"
                    description="Switch filter to Include Historical to inspect past completed workflows and resolved events."
                  />
                ) : (
                  activityFeed.map((item) => (
                    <div
                      key={item.id}
                      className="rounded-md border border-[#1F2733] bg-[#0B0F14] p-3 space-y-1"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="text-[12px] font-medium text-cyan-300">
                          {item.agentName} · {item.machineId}
                        </span>
                        <StatusBadge value={item.statusKey} label={item.statusLabel} />
                      </div>
                      <p className="text-[14px] text-slate-200">{item.description}</p>
                      <p className="text-[12px] text-slate-500">
                        {new Date(item.timestamp).toLocaleTimeString()}
                      </p>
                    </div>
                  ))
                )}
              </>
            )}

            {rightTab === "agents" && (
              <div className="space-y-3">
                <div className="grid grid-cols-2 gap-2">
                  {[
                    { name: "Monitoring", running: monitoringStatus?.is_running },
                    { name: "Predictive", running: predictiveStatus?.is_running },
                    { name: "Decision", running: decisionStatus?.is_running },
                    { name: "Orchestration", running: orchestrationStatus?.is_running },
                  ].map((ag) => (
                    <div
                      key={ag.name}
                      className="flex items-center justify-between rounded-md border border-[#1F2733] bg-[#0B0F14] px-3 py-2.5"
                    >
                      <span className="text-[13px] font-medium text-slate-200">{ag.name}</span>
                      <StatusBadge value={ag.running ? "running" : "stopped"} />
                    </div>
                  ))}
                </div>
                <NvidiaStatusPanel
                  status={nvidiaStatus}
                  lastInference={lastInferenceResult}
                  lastInferenceError={lastInferenceError}
                  onProbe={onProbeNvidia}
                  compact
                />
                <button
                  type="button"
                  onClick={() => onNavigate("agents")}
                  className="w-full rounded-md border border-[#273244] bg-[#161D27] py-2 text-[13px] font-medium text-cyan-200 hover:border-cyan-500/45"
                >
                  Open AI Agent Center
                </button>
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
};
