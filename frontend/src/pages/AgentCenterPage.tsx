import React, { useMemo, useState } from "react";
import {
  Activity,
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  Code2,
  Cpu,
  GitBranch,
  Loader2,
  Play,
  ShieldAlert,
  Square,
  Wrench,
} from "lucide-react";
import type { WsConnectionState } from "../hooks/useFactoryWebSocket";
import { factoryApi } from "../services/api";
import type {
  AgentMessage,
  DecisionAgentStatus,
  DecisionStatistics,
  ExecutionWorkflow,
  MachineSummary,
  MaintenanceRecommendation,
  MonitoringAgentStatus,
  MonitoringFinding,
  MonitoringStatistics,
  NavPageId,
  OperationalDecision,
  OrchestrationAgentStatus,
  OrchestrationStatistics,
  PredictiveAgentStatus,
  PredictiveAssessment,
  PredictiveStatistics,
  WorkflowApprovalRequest,
} from "../types/factory";
import { DetailModal } from "../components/DetailModal";
import { EmptyState } from "../components/EmptyState";
import { StatusBadge } from "../components/StatusBadge";
import {
  buildOperatorActivityFeed,
  describeMonitoringFinding,
  describeOperationalDecision,
  describePredictiveAssessment,
  formatActionPhrase,
  formatMachineDisplay,
  formatRiskLabel,
  formatWorkflowLabel,
  isWorkflowOngoing,
} from "../utils/operatorFormatters";

interface AgentCenterPageProps {
  loading: boolean;
  backendError: string | null;
  wsState: WsConnectionState;
  machines: MachineSummary[];
  findings: MonitoringFinding[];
  assessments: PredictiveAssessment[];
  recommendations: MaintenanceRecommendation[];
  decisions: OperationalDecision[];
  workflows: ExecutionWorkflow[];
  pendingApprovals: WorkflowApprovalRequest[];
  monitoringStatus: MonitoringAgentStatus | null;
  monitoringStats: MonitoringStatistics | null;
  predictiveStatus: PredictiveAgentStatus | null;
  predictiveStats: PredictiveStatistics | null;
  decisionStatus: DecisionAgentStatus | null;
  decisionStats: DecisionStatistics | null;
  orchestrationStatus: OrchestrationAgentStatus | null;
  orchestrationStats: OrchestrationStatistics | null;
  agentMessages: AgentMessage[];
  onRunAction: (label: string, fn: () => Promise<void>) => Promise<void>;
  onRefresh: () => Promise<void>;
  onNavigate: (page: NavPageId) => void;
}

type AgentKey = "monitoring" | "predictive" | "decision" | "orchestration";

interface AgentAccentTheme {
  topBorder: string;
  iconBox: string;
  roleLabel: string;
}

const AGENT_THEMES: Record<AgentKey, AgentAccentTheme> = {
  monitoring: {
    topBorder: "border-t-cyan-400/70",
    iconBox: "border-cyan-500/30 bg-cyan-500/10 text-cyan-300",
    roleLabel: "Threshold watchdog",
  },
  predictive: {
    topBorder: "border-t-violet-400/70",
    iconBox: "border-violet-500/30 bg-violet-500/10 text-violet-300",
    roleLabel: "Heuristic trend scorer",
  },
  decision: {
    topBorder: "border-t-amber-400/70",
    iconBox: "border-amber-500/30 bg-amber-500/10 text-amber-300",
    roleLabel: "Safety rule evaluator",
  },
  orchestration: {
    topBorder: "border-t-emerald-400/70",
    iconBox: "border-emerald-500/30 bg-emerald-500/10 text-emerald-300",
    roleLabel: "HIL workflow coordinator",
  },
};

function formatTimestamp(ts?: string | null): string {
  if (!ts) return "—";
  const d = new Date(ts);
  if (Number.isNaN(d.getTime())) return "—";
  return d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" });
}

export const AgentCenterPage: React.FC<AgentCenterPageProps> = ({
  loading,
  backendError,
  machines,
  findings,
  assessments,
  recommendations,
  decisions,
  workflows,
  pendingApprovals,
  monitoringStatus,
  monitoringStats,
  predictiveStatus,
  predictiveStats,
  decisionStatus,
  decisionStats,
  orchestrationStatus,
  orchestrationStats,
  agentMessages,
  onRunAction,
  onRefresh,
  onNavigate,
}) => {
  const [viewMode, setViewMode] = useState<"agents" | "activity">("agents");
  const [fleetFilter, setFleetFilter] = useState<"all" | "running" | "stopped">("all");
  const [activityFilter, setActivityFilter] = useState<"active" | "all">("active");
  const [busyAgent, setBusyAgent] = useState<AgentKey | null>(null);
  const [confirmStopAgent, setConfirmStopAgent] = useState<AgentKey | null>(null);
  const [selectedPayloadModal, setSelectedPayloadModal] = useState<boolean>(false);
  const [attentionModalOpen, setAttentionModalOpen] = useState<boolean>(false);

  const machineMap = useMemo(() => {
    const map = new Map<string, MachineSummary>();
    machines.forEach((m) => map.set(m.id, m));
    return map;
  }, [machines]);

  const activeCriticalFindings = useMemo(
    () => findings.filter((f) => f.status === "active" && f.severity === "critical"),
    [findings],
  );
  const activeHighRiskAssessments = useMemo(
    () => assessments.filter((a) => a.risk_level === "high" || a.risk_level === "critical"),
    [assessments],
  );
  const failedWorkflows = useMemo(
    () => workflows.filter((w) => w.current_state === "failed"),
    [workflows],
  );

  const urgentItems = useMemo(() => {
    const list: Array<{
      id: string;
      machineLabel: string;
      headline: string;
      severity: string;
      recommendedAction: string;
      targetPage: NavPageId;
      actionLabel: string;
    }> = [];

    pendingApprovals.forEach((ap) => {
      list.push({
        id: `ap-${ap.approval_id}`,
        machineLabel: formatMachineDisplay(ap.machine_id, machineMap),
        headline: "Approval required before action",
        severity: "awaiting_approval",
        recommendedAction: `Review: ${formatActionPhrase(ap.requested_action)}`,
        targetPage: "approvals",
        actionLabel: "Review Approval",
      });
    });

    activeCriticalFindings.forEach((f) => {
      list.push({
        id: `crit-${f.anomaly_id}`,
        machineLabel: formatMachineDisplay(f.machine_id, machineMap),
        headline: `${f.sensor_name.replace(/_/g, " ")} abnormal (${f.observed_value.toFixed(1)})`,
        severity: "critical",
        recommendedAction: f.recommended_next_investigation || "Inspect machine condition.",
        targetPage: "alerts",
        actionLabel: "Inspect Incident",
      });
    });

    failedWorkflows.forEach((wf) => {
      list.push({
        id: `fail-${wf.workflow_id}`,
        machineLabel: formatMachineDisplay(wf.machine_id, machineMap),
        headline: "Automated workflow stopped with error",
        severity: "failed",
        recommendedAction: wf.error_message || "Review and retry workflow.",
        targetPage: "workflows",
        actionLabel: "Inspect Workflow",
      });
    });

    activeHighRiskAssessments.slice(0, 2).forEach((a) => {
      list.push({
        id: `risk-${a.assessment_id}`,
        machineLabel: formatMachineDisplay(a.machine_id, machineMap),
        headline: `${formatRiskLabel(a.risk_level)} (${a.failure_risk_score.toFixed(0)}/100)`,
        severity: a.risk_level,
        recommendedAction: a.recommended_action || "Review preventive maintenance plan.",
        targetPage: "predictive",
        actionLabel: "View Maintenance",
      });
    });

    return list;
  }, [pendingApprovals, activeCriticalFindings, failedWorkflows, activeHighRiskAssessments, machineMap]);

  const activeFindingsCount = findings.filter((f) => f.status === "active").length;
  const conflictDecisionsCount = decisions.filter((d) => d.has_conflict).length;
  const highRiskMachineCount = new Set(activeHighRiskAssessments.map((a) => a.machine_id)).size;

  const agentCardsData = [
    {
      key: "monitoring" as AgentKey,
      name: "Monitoring Agent",
      purpose: "Detects live sensor threshold violations across machines.",
      status: monitoringStatus?.is_running ? "running" : monitoringStatus ? "stopped" : "unavailable",
      isRunning: monitoringStatus?.is_running ?? false,
      activity: monitoringStatus?.is_running
        ? "Scanning live telemetry across all 5 machines"
        : "Stopped — real-time threshold detection paused",
      importantLine: findings[0]
        ? describeMonitoringFinding(findings[0], machineMap)
        : "All monitored machines are within nominal limits.",
      importantSeverity: findings[0]?.status === "active" ? findings[0].severity : null,
      metrics: [
        {
          label: "Machines",
          value: String(Object.keys(monitoringStats?.by_machine || {}).length || machines.length),
        },
        { label: "Readings", value: String(monitoringStatus?.readings_processed ?? 0) },
        { label: "Alerts", value: String(activeFindingsCount) },
        { label: "Critical", value: String(activeCriticalFindings.length) },
      ],
      lastAt: formatTimestamp(monitoringStatus?.last_processed_at),
      icon: Activity,
      onToggle: async (start: boolean) => {
        if (start) await factoryApi.startMonitoringAgent();
        else await factoryApi.stopMonitoringAgent();
      },
    },
    {
      key: "predictive" as AgentKey,
      name: "Predictive Intelligence Agent",
      purpose: "Scores equipment risk (0–100 heuristic) from sensor trends.",
      status: predictiveStatus?.is_running ? "running" : predictiveStatus ? "stopped" : "unavailable",
      isRunning: predictiveStatus?.is_running ?? false,
      activity: predictiveStatus?.is_running
        ? "Evaluating 60m trends and 24h failure patterns"
        : "Stopped — predictive trend analysis paused",
      importantLine: assessments[0]
        ? describePredictiveAssessment(assessments[0], machineMap)
        : "No elevated risk assessments recorded.",
      importantSeverity: assessments[0]?.risk_level ?? null,
      metrics: [
        { label: "Analyzed", value: String(Object.keys(predictiveStats?.by_machine || {}).length) },
        { label: "High Risk", value: String(highRiskMachineCount) },
        { label: "Recs", value: String(recommendations.length) },
        {
          label: "Reports",
          value: String(predictiveStats?.total_assessments ?? assessments.length),
        },
      ],
      lastAt: formatTimestamp(predictiveStatus?.last_processed_at),
      icon: Wrench,
      onToggle: async (start: boolean) => {
        if (start) await factoryApi.startPredictiveAgent();
        else await factoryApi.stopPredictiveAgent();
      },
    },
    {
      key: "decision" as AgentKey,
      name: "Decision-Making Agent",
      purpose: "Applies plant safety rules to recommend corrective actions.",
      status: decisionStatus?.is_running ? "running" : decisionStatus ? "stopped" : "unavailable",
      isRunning: decisionStatus?.is_running ?? false,
      activity: decisionStatus?.is_running
        ? "Correlating alerts and risks against safety rules"
        : "Stopped — automated decision rules paused",
      importantLine: decisions[0]
        ? describeOperationalDecision(decisions[0], machineMap)
        : "No operational decisions queued.",
      importantSeverity: decisions[0]?.requires_human_approval
        ? "awaiting_approval"
        : decisions[0]?.decision_priority ?? null,
      metrics: [
        { label: "Decisions", value: String(decisionStats?.total_decisions ?? decisions.length) },
        { label: "Pending", value: String(pendingApprovals.length) },
        { label: "Conflicts", value: String(conflictDecisionsCount) },
        { label: "Approved", value: String(decisionStats?.approved_decisions ?? 0) },
      ],
      lastAt: formatTimestamp(decisionStatus?.last_processed_at),
      icon: Cpu,
      onToggle: async (start: boolean) => {
        if (start) await factoryApi.startDecisionAgent();
        else await factoryApi.stopDecisionAgent();
      },
    },
    {
      key: "orchestration" as AgentKey,
      name: "Execution & Orchestration Agent",
      purpose: "Coordinates workflows and enforces operator approval gates.",
      status: orchestrationStatus?.is_running
        ? "running"
        : orchestrationStatus
          ? "stopped"
          : "unavailable",
      isRunning: orchestrationStatus?.is_running ?? false,
      activity: orchestrationStatus?.is_running
        ? "Managing workflow states and approval queues"
        : "Stopped — workflow orchestration paused",
      importantLine: workflows[0]
        ? `${formatMachineDisplay(workflows[0].machine_id, machineMap)}: ${formatWorkflowLabel(workflows[0].current_state)} (${formatActionPhrase(workflows[0].recommended_action)})`
        : "No active workflows in pipeline.",
      importantSeverity: workflows[0]?.current_state ?? null,
      metrics: [
        {
          label: "Workflows",
          value: String(orchestrationStats?.total_workflows ?? workflows.length),
        },
        { label: "Approvals", value: String(pendingApprovals.length) },
        { label: "Executed", value: String(orchestrationStats?.total_executions ?? 0) },
        { label: "Failed", value: String(failedWorkflows.length) },
      ],
      lastAt: formatTimestamp(orchestrationStatus?.last_processed_at),
      icon: GitBranch,
      onToggle: async (start: boolean) => {
        if (start) await factoryApi.startOrchestrationAgent();
        else await factoryApi.stopOrchestrationAgent();
      },
    },
  ];

  const runningCount = agentCardsData.filter((a) => a.isRunning).length;
  const stoppedCount = agentCardsData.length - runningCount;

  const visibleAgents = useMemo(() => {
    if (fleetFilter === "running") return agentCardsData.filter((a) => a.isRunning);
    if (fleetFilter === "stopped") return agentCardsData.filter((a) => !a.isRunning);
    return agentCardsData;
  }, [agentCardsData, fleetFilter]);

  const activityFeed = useMemo(() => {
    const items = buildOperatorActivityFeed({
      machines,
      findings: activityFilter === "active" ? findings.filter((f) => f.status === "active") : findings,
      assessments,
      decisions:
        activityFilter === "active"
          ? decisions.filter((d) => !["completed", "rejected", "cancelled"].includes(d.decision_status))
          : decisions,
      workflows:
        activityFilter === "active"
          ? workflows.filter((w) => isWorkflowOngoing(w.current_state))
          : workflows,
      agentMessages: activityFilter === "all" ? agentMessages : [],
    });
    return items.slice(0, 20);
  }, [machines, findings, assessments, decisions, workflows, agentMessages, activityFilter]);

  const executeAgentToggle = async (agent: (typeof agentCardsData)[number], start: boolean) => {
    setBusyAgent(agent.key);
    setConfirmStopAgent(null);
    try {
      await onRunAction(
        `${start ? "Started" : "Stopped"} ${agent.name}.`,
        async () => {
          await agent.onToggle(start);
          await onRefresh();
        },
      );
    } finally {
      setBusyAgent(null);
    }
  };

  return (
    <div className="flex flex-col gap-3 w-full min-w-0 lg:flex-1 lg:min-h-0 lg:overflow-hidden">
      {/* Unified Control & Fleet Status Bar */}
      <div className="shrink-0 flex flex-wrap items-center justify-between gap-2 rounded-xl border border-[#1E2634] bg-[#111621] px-3.5 py-2 shadow-[0_2px_12px_rgba(0,0,0,0.22)]">
        {/* Left: View Switch + Fleet Counters */}
        <div className="flex flex-wrap items-center gap-2.5 min-w-0">
          <div
            className="inline-flex items-center rounded-lg border border-[#1E2634] bg-[#0B0F17] p-0.5"
            role="tablist"
            aria-label="Agent Center views"
          >
            <button
              type="button"
              role="tab"
              aria-selected={viewMode === "agents"}
              onClick={() => setViewMode("agents")}
              className={`rounded-md px-2.5 xl:px-3 py-1 text-[12px] xl:text-[13px] font-medium transition-colors whitespace-nowrap ${
                viewMode === "agents"
                  ? "bg-cyan-500/15 text-cyan-200 border border-cyan-500/35"
                  : "text-slate-400 hover:text-slate-200 border border-transparent"
              }`}
            >
              Agent Fleet ({visibleAgents.length})
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={viewMode === "activity"}
              onClick={() => setViewMode("activity")}
              className={`rounded-md px-2.5 xl:px-3 py-1 text-[12px] xl:text-[13px] font-medium transition-colors whitespace-nowrap ${
                viewMode === "activity"
                  ? "bg-cyan-500/15 text-cyan-200 border border-cyan-500/35"
                  : "text-slate-400 hover:text-slate-200 border border-transparent"
              }`}
            >
              Activity ({activityFeed.length})
            </button>
          </div>

          <div className="hidden sm:flex items-center gap-2 text-[12px]">
            <span className="inline-flex items-center gap-1.5 rounded-md border border-emerald-500/30 bg-emerald-500/10 px-2.5 py-1 font-medium text-emerald-300 tabular-nums whitespace-nowrap">
              <span className="h-1.5 w-1.5 rounded-full bg-emerald-400" />
              {runningCount} Running
            </span>
            <span className="hidden xl:inline-flex items-center gap-1.5 rounded-md border border-[#273244] bg-[#161D2A] px-2.5 py-1 font-medium text-slate-300 tabular-nums whitespace-nowrap">
              {stoppedCount} Stopped
            </span>
            {pendingApprovals.length > 0 && (
              <button
                type="button"
                onClick={() => onNavigate("approvals")}
                className="inline-flex items-center gap-1 rounded-md border border-amber-500/35 bg-amber-500/10 px-2.5 py-1 font-medium text-amber-200 hover:bg-amber-500/20 tabular-nums whitespace-nowrap"
              >
                {pendingApprovals.length} Approvals
              </button>
            )}
          </div>
        </div>

        {/* Right: Filter Controls + Urgent Attention + Logs */}
        <div className="flex flex-wrap items-center gap-2">
          {viewMode === "agents" ? (
            <div className="inline-flex items-center rounded-lg border border-[#1E2634] bg-[#0B0F17] p-0.5">
              {(
                [
                  { id: "all", label: "All 4" },
                  { id: "running", label: "Running" },
                  { id: "stopped", label: "Stopped" },
                ] as const
              ).map((opt) => (
                <button
                  key={opt.id}
                  type="button"
                  onClick={() => setFleetFilter(opt.id)}
                  className={`rounded-md px-2.5 py-1 text-[12px] font-medium whitespace-nowrap transition-colors ${
                    fleetFilter === opt.id
                      ? "bg-[#1A2333] text-slate-100"
                      : "text-slate-400 hover:text-slate-200"
                  }`}
                >
                  {opt.label}
                </button>
              ))}
            </div>
          ) : (
            <div className="inline-flex items-center rounded-lg border border-[#1E2634] bg-[#0B0F17] p-0.5">
              {(
                [
                  { id: "active", label: "Active Only" },
                  { id: "all", label: "All History" },
                ] as const
              ).map((opt) => (
                <button
                  key={opt.id}
                  type="button"
                  onClick={() => setActivityFilter(opt.id)}
                  className={`rounded-md px-2.5 py-1 text-[12px] font-medium whitespace-nowrap transition-colors ${
                    activityFilter === opt.id
                      ? "bg-[#1A2333] text-slate-100"
                      : "text-slate-400 hover:text-slate-200"
                  }`}
                >
                  {opt.label}
                </button>
              ))}
            </div>
          )}

          {urgentItems.length > 0 ? (
            <button
              type="button"
              onClick={() => setAttentionModalOpen(true)}
              className="inline-flex items-center gap-1.5 rounded-lg border border-rose-500/40 bg-rose-500/12 px-3 py-1.5 text-[12px] font-medium text-rose-200 hover:bg-rose-500/20 whitespace-nowrap"
            >
              <ShieldAlert className="h-3.5 w-3.5 text-rose-400" />
              Attention ({urgentItems.length})
            </button>
          ) : (
            <span className="hidden xl:inline-flex items-center gap-1.5 rounded-lg border border-emerald-500/25 bg-emerald-500/10 px-2.5 py-1 text-[12px] text-emerald-300 whitespace-nowrap">
              <CheckCircle2 className="h-3.5 w-3.5" />
              All Clear
            </span>
          )}

          <button
            type="button"
            onClick={() => setSelectedPayloadModal(true)}
            className="inline-flex items-center gap-1.5 rounded-lg border border-[#273244] bg-[#161D2A] px-3 py-1.5 text-[12px] font-medium text-slate-300 hover:border-slate-500 hover:text-white whitespace-nowrap"
          >
            <Code2 className="h-3.5 w-3.5 text-cyan-400" />
            Logs ({agentMessages.length})
          </button>
        </div>
      </div>

      {backendError && machines.length === 0 && (
        <EmptyState
          title="Agent telemetry unavailable"
          description="Could not reach backend agent APIs. Check backend health and click Refresh."
          variant="error"
        />
      )}

      {/* Main 2x2 Balanced Agent Grid */}
      {viewMode === "agents" ? (
        visibleAgents.length === 0 ? (
          <div className="flex-1 flex items-center justify-center">
            <EmptyState
              title="No agents match selected filter"
              description="Switch the fleet filter back to All 4 to view the full 2×2 multi-agent layout."
              action={
                <button
                  type="button"
                  onClick={() => setFleetFilter("all")}
                  className="rounded-lg border border-cyan-500/40 bg-cyan-500/15 px-3.5 py-1.5 text-[13px] font-medium text-cyan-200 hover:bg-cyan-500/25"
                >
                  Show All 4 Agents
                </button>
              }
            />
          </div>
        ) : (
          <div
            className={`grid grid-cols-1 md:grid-cols-2 gap-3.5 xl:gap-4 w-full min-w-0 lg:flex-1 lg:min-h-0 ${
              visibleAgents.length > 2 ? "lg:grid-rows-2" : "lg:auto-rows-fr"
            }`}
          >
            {visibleAgents.map((agent) => {
              const Icon = agent.icon;
              const theme = AGENT_THEMES[agent.key];
              const isBusy = busyAgent === agent.key;
              const confirmingStop = confirmStopAgent === agent.key;

              return (
                <article
                  key={agent.key}
                  className={`flex flex-col justify-between h-full min-w-0 min-h-0 overflow-hidden rounded-xl border border-[#1E2634] border-t-2 ${theme.topBorder} bg-[#111621] p-3.5 xl:p-4 shadow-[0_6px_20px_rgba(0,0,0,0.26)] transition-colors hover:border-[#2B374B]`}
                >
                  <div className="flex flex-col gap-1.5 xl:gap-2.5 min-w-0">
                    {/* 1. Card Header — uniform height & centered alignment */}
                    <header className="flex items-center justify-between gap-3 h-10 xl:h-11 min-w-0">
                      <div className="flex items-center gap-3 min-w-0">
                        <div
                          className={`flex h-8 w-8 xl:h-9 xl:w-9 shrink-0 items-center justify-center rounded-lg border ${theme.iconBox}`}
                        >
                          <Icon className="h-4 w-4" />
                        </div>
                        <div className="min-w-0">
                          <h2 className="text-[15px] xl:text-[16px] font-medium tracking-tight text-slate-50 truncate leading-snug">
                            {agent.name}
                          </h2>
                          <p className="text-[12px] text-slate-400 truncate leading-snug">
                            {agent.purpose}
                          </p>
                        </div>
                      </div>
                      <StatusBadge value={agent.status} className="shrink-0" />
                    </header>

                    {/* 2. Current Activity Section — identical height across all 4 cards */}
                    <div className="flex flex-col justify-center h-[50px] xl:h-[58px] rounded-lg border border-[#1B2331] bg-[#0B0F17] px-3 min-w-0">
                      <div className="flex items-center justify-between gap-2 text-[11px] xl:text-[12px] text-slate-400 leading-none">
                        <span className="truncate">Current Activity</span>
                        <span className="font-mono text-slate-400 whitespace-nowrap shrink-0">
                          Updated {agent.lastAt}
                        </span>
                      </div>
                      <p className="mt-1 text-[13px] xl:text-[14px] text-slate-100 truncate leading-snug">
                        {agent.activity}
                      </p>
                    </div>

                    {/* 3. Four Equal Metric Boxes */}
                    <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 xl:gap-2.5 min-w-0">
                      {agent.metrics.map((metric) => (
                        <div
                          key={metric.label}
                          className="flex flex-col justify-between h-[50px] xl:h-[60px] rounded-lg border border-[#1B2331] bg-[#0D121B] px-2.5 py-1.5 xl:py-2 min-w-0"
                        >
                          <span className="text-[11px] xl:text-[12px] text-slate-400 whitespace-nowrap truncate leading-none">
                            {metric.label}
                          </span>
                          <span className="text-[17px] xl:text-[20px] font-semibold text-slate-50 font-mono tabular-nums leading-none truncate">
                            {loading ? "—" : metric.value}
                          </span>
                        </div>
                      ))}
                    </div>

                    {/* 4. Bottom Highlight / Finding Row — identical height */}
                    <div className="flex items-center justify-between gap-2.5 h-9 xl:h-10 rounded-lg border border-[#1B2331] bg-[#0D121B] px-3 min-w-0">
                      <p className="text-[12px] xl:text-[13px] text-slate-200 truncate min-w-0">
                        {agent.importantLine}
                      </p>
                      {agent.importantSeverity ? (
                        <StatusBadge value={agent.importantSeverity} className="shrink-0" />
                      ) : (
                        <span className="text-[11px] text-slate-500 whitespace-nowrap shrink-0">
                          Nominal
                        </span>
                      )}
                    </div>
                  </div>

                  {/* 5. Footer Control Row — aligned across every card */}
                  <footer className="flex items-center justify-between gap-2 border-t border-[#1B2331] pt-2 mt-1.5 h-9 xl:h-10 shrink-0 min-w-0">
                    {confirmingStop ? (
                      <>
                        <span className="text-[12px] xl:text-[13px] text-amber-200 truncate">
                          Stop {agent.name}?
                        </span>
                        <div className="flex items-center gap-2 shrink-0">
                          <button
                            type="button"
                            onClick={() => setConfirmStopAgent(null)}
                            className="h-8 rounded-lg border border-[#273244] bg-[#161D2A] px-3 text-[12px] font-medium text-slate-300 hover:text-white whitespace-nowrap"
                          >
                            Cancel
                          </button>
                          <button
                            type="button"
                            onClick={() => void executeAgentToggle(agent, false)}
                            className="h-8 rounded-lg border border-rose-500/45 bg-rose-500/20 px-3 text-[12px] font-medium text-rose-200 hover:bg-rose-500/30 whitespace-nowrap"
                          >
                            Confirm Stop
                          </button>
                        </div>
                      </>
                    ) : (
                      <>
                        <span className="text-[12px] text-slate-500 truncate">
                          {theme.roleLabel}
                        </span>
                        {agent.isRunning ? (
                          <button
                            type="button"
                            disabled={isBusy}
                            onClick={() => setConfirmStopAgent(agent.key)}
                            className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-rose-500/35 bg-rose-500/10 px-3.5 text-[12px] xl:text-[13px] font-medium text-rose-200 hover:bg-rose-500/20 disabled:opacity-50 whitespace-nowrap shrink-0"
                          >
                            {isBusy ? (
                              <Loader2 className="h-3.5 w-3.5 animate-spin" />
                            ) : (
                              <Square className="h-3.5 w-3.5" />
                            )}
                            Stop Agent
                          </button>
                        ) : (
                          <button
                            type="button"
                            disabled={isBusy}
                            onClick={() => void executeAgentToggle(agent, true)}
                            className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-emerald-500/35 bg-emerald-500/12 px-3.5 text-[12px] xl:text-[13px] font-medium text-emerald-200 hover:bg-emerald-500/20 disabled:opacity-50 whitespace-nowrap shrink-0"
                          >
                            {isBusy ? (
                              <Loader2 className="h-3.5 w-3.5 animate-spin" />
                            ) : (
                              <Play className="h-3.5 w-3.5" />
                            )}
                            Start Agent
                          </button>
                        )}
                      </>
                    )}
                  </footer>
                </article>
              );
            })}
          </div>
        )
      ) : (
        /* Recent Factory AI Activity View */
        <div className="flex-1 min-h-[260px] lg:min-h-0 flex flex-col rounded-xl border border-[#1E2634] bg-[#111621] p-4 shadow-[0_6px_20px_rgba(0,0,0,0.26)]">
          <div className="shrink-0 flex items-center justify-between border-b border-[#1B2331] pb-3 mb-3">
            <div>
              <h2 className="text-[16px] font-medium text-slate-100">
                Recent Factory AI Activity
              </h2>
              <p className="text-[12px] text-slate-400">
                {activityFilter === "active"
                  ? "Showing active operational events and ongoing workflows"
                  : "Showing full activity history including resolved and completed records"}
              </p>
            </div>
          </div>
          <div className="flex-1 min-h-0 overflow-y-auto space-y-2 pr-1">
            {activityFeed.length === 0 ? (
              <EmptyState
                title="No matching AI activity"
                description="Switch to All History to view completed workflows and past agent events."
              />
            ) : (
              activityFeed.map((item) => (
                <div
                  key={item.id}
                  className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-[#1B2331] bg-[#0B0F17] px-3.5 py-2.5"
                >
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-2 text-[12px] text-slate-400">
                      <span className="font-mono">{formatTimestamp(item.timestamp)}</span>
                      <span>·</span>
                      <span className="font-medium text-cyan-300">{item.agentName}</span>
                      <span>·</span>
                      <span>{item.machineDisplay}</span>
                    </div>
                    <p className="mt-1 text-[13px] xl:text-[14px] text-slate-100">
                      {item.description}
                    </p>
                  </div>
                  <StatusBadge value={item.statusKey} label={item.statusLabel} />
                </div>
              ))
            )}
          </div>
        </div>
      )}

      {/* Urgent Attention Modal */}
      <DetailModal
        open={attentionModalOpen}
        title="Requires Operator Attention"
        subtitle="Active critical issues, failed workflows, and operator approvals waiting right now."
        onClose={() => setAttentionModalOpen(false)}
      >
        <div className="space-y-3">
          {urgentItems.map((item) => (
            <div
              key={item.id}
              className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-[#1E2634] bg-[#0B0F17] p-3.5"
            >
              <div className="space-y-1">
                <div className="flex items-center gap-2">
                  <AlertTriangle className="h-4 w-4 text-rose-400" />
                  <span className="text-[14px] font-medium text-slate-100">{item.machineLabel}</span>
                  <StatusBadge value={item.severity} />
                </div>
                <p className="text-[14px] text-slate-200">{item.headline}</p>
                <p className="text-[13px] text-slate-400">{item.recommendedAction}</p>
              </div>
              <button
                type="button"
                onClick={() => {
                  setAttentionModalOpen(false);
                  onNavigate(item.targetPage);
                }}
                className="inline-flex items-center gap-1.5 rounded-lg border border-cyan-500/40 bg-cyan-500/15 px-3 py-1.5 text-[13px] font-medium text-cyan-200 hover:bg-cyan-500/25"
              >
                {item.actionLabel}
                <ArrowRight className="h-3.5 w-3.5" />
              </button>
            </div>
          ))}
        </div>
      </DetailModal>

      {/* Progressive Disclosure: Raw Agent Communication Payloads */}
      <DetailModal
        open={selectedPayloadModal}
        title="Technical Agent Message Bus Log"
        subtitle="Raw inter-agent structured messages stored in PostgreSQL for engineering inspection."
        onClose={() => setSelectedPayloadModal(false)}
      >
        {agentMessages.length === 0 ? (
          <EmptyState
            title="No agent messages captured"
            description="Structured messages between Monitoring, Predictive, Decision, and Orchestration agents appear here."
          />
        ) : (
          <div className="space-y-2.5 font-mono text-[12px]">
            {agentMessages.slice(0, 25).map((msg) => (
              <div
                key={msg.message_id}
                className="rounded-lg border border-[#1E2634] bg-[#0B0F17] p-3 space-y-1"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="text-cyan-300">
                    {msg.sender_agent} → {msg.receiver_agent} ({msg.message_type})
                  </span>
                  <StatusBadge value={msg.priority} />
                </div>
                <p className="text-slate-400">
                  {msg.machine_id} · {msg.status} · {new Date(msg.timestamp).toLocaleString()}
                </p>
              </div>
            ))}
          </div>
        )}
      </DetailModal>
    </div>
  );
};
