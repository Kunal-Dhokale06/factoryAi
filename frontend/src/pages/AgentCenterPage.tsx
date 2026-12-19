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
import { FilterBar } from "../components/FilterBar";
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

function formatTimestamp(ts?: string | null): string {
  if (!ts) return "No activity yet";
  const d = new Date(ts);
  if (Number.isNaN(d.getTime())) return "No activity yet";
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
  const [statusFilter, setStatusFilter] = useState<"active" | "all" | "stopped">("active");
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
      purpose: "Watches live machine sensors and spots threshold breaches immediately.",
      status: monitoringStatus?.is_running ? "running" : monitoringStatus ? "stopped" : "unavailable",
      isRunning: monitoringStatus?.is_running ?? false,
      activity: monitoringStatus?.is_running
        ? "Monitoring live sensor readings across all 5 machines"
        : "Agent is stopped — live anomaly detection paused",
      importantLine: findings[0]
        ? describeMonitoringFinding(findings[0], machineMap)
        : "All monitored machines are within normal limits.",
      importantSeverity: findings[0]?.status === "active" ? findings[0].severity : null,
      metrics: [
        { label: "Machines", value: String(Object.keys(monitoringStats?.by_machine || {}).length || machines.length) },
        { label: "Readings", value: String(monitoringStatus?.readings_processed ?? 0) },
        { label: "Active Alerts", value: String(activeFindingsCount) },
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
      purpose: "Reviews sensor trends to estimate failure risk (heuristic 0–100 score).",
      status: predictiveStatus?.is_running ? "running" : predictiveStatus ? "stopped" : "unavailable",
      isRunning: predictiveStatus?.is_running ?? false,
      activity: predictiveStatus?.is_running
        ? "Analyzing sensor trends and recurring anomaly frequency"
        : "Agent is stopped — trend risk scoring paused",
      importantLine: assessments[0]
        ? describePredictiveAssessment(assessments[0], machineMap)
        : "No elevated risk assessments recorded.",
      importantSeverity: assessments[0]?.risk_level ?? null,
      metrics: [
        { label: "Analyzed", value: String(Object.keys(predictiveStats?.by_machine || {}).length) },
        { label: "High-Risk", value: String(highRiskMachineCount) },
        { label: "Recs", value: String(recommendations.length) },
        { label: "Assessments", value: String(predictiveStats?.total_assessments ?? assessments.length) },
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
      purpose: "Applies plant safety rules to recommend corrective actions and approvals.",
      status: decisionStatus?.is_running ? "running" : decisionStatus ? "stopped" : "unavailable",
      isRunning: decisionStatus?.is_running ?? false,
      activity: decisionStatus?.is_running
        ? "Evaluating active alerts and risk patterns against safety rules"
        : "Agent is stopped — automated decision generation paused",
      importantLine: decisions[0]
        ? describeOperationalDecision(decisions[0], machineMap)
        : "No operational decisions queued.",
      importantSeverity: decisions[0]?.requires_human_approval
        ? "awaiting_approval"
        : decisions[0]?.decision_priority ?? null,
      metrics: [
        { label: "Decisions", value: String(decisionStats?.total_decisions ?? decisions.length) },
        { label: "Need Approval", value: String(pendingApprovals.length) },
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
      purpose: "Coordinates safe simulated actions and enforces operator approval gates.",
      status: orchestrationStatus?.is_running ? "running" : orchestrationStatus ? "stopped" : "unavailable",
      isRunning: orchestrationStatus?.is_running ?? false,
      activity: orchestrationStatus?.is_running
        ? "Managing workflow stages and waiting on operator approvals"
        : "Agent is stopped — workflow orchestration paused",
      importantLine: workflows[0]
        ? `${formatMachineDisplay(workflows[0].machine_id, machineMap)}: ${formatWorkflowLabel(workflows[0].current_state)} (${formatActionPhrase(workflows[0].recommended_action)})`
        : "No active workflows in pipeline.",
      importantSeverity: workflows[0]?.current_state ?? null,
      metrics: [
        { label: "Workflows", value: String(orchestrationStats?.total_workflows ?? workflows.length) },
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
    if (statusFilter === "active") {
      const runningOnly = agentCardsData.filter((a) => a.isRunning);
      return runningOnly.length > 0 ? runningOnly : agentCardsData;
    }
    if (statusFilter === "stopped") {
      return agentCardsData.filter((a) => !a.isRunning);
    }
    return agentCardsData;
  }, [agentCardsData, statusFilter]);

  const activityFeed = useMemo(() => {
    const items = buildOperatorActivityFeed({
      machines,
      findings: statusFilter === "active" ? findings.filter((f) => f.status === "active") : findings,
      assessments,
      decisions:
        statusFilter === "active"
          ? decisions.filter((d) => !["completed", "rejected", "cancelled"].includes(d.decision_status))
          : decisions,
      workflows:
        statusFilter === "active"
          ? workflows.filter((w) => isWorkflowOngoing(w.current_state))
          : workflows,
      agentMessages: statusFilter === "all" ? agentMessages : [],
    });
    return items.slice(0, 20);
  }, [machines, findings, assessments, decisions, workflows, agentMessages, statusFilter]);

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
    <div className="flex flex-col gap-3 lg:flex-1 lg:min-h-0 lg:overflow-hidden">
      {/* Compact Overview Summary + Attention Strip */}
      <div className="shrink-0 flex flex-wrap items-center justify-between gap-3 rounded-lg border border-[#1F2733] bg-[#11161D] px-4 py-3">
        <div className="flex flex-wrap items-center gap-2.5 text-[13px]">
          <span className="font-semibold text-slate-100">4 AI Agents</span>
          <span className="rounded-md border border-emerald-500/35 bg-emerald-500/12 px-2.5 py-0.5 font-medium text-emerald-300 tabular-nums">
            {runningCount} Running
          </span>
          <span className="rounded-md border border-[#273244] bg-[#161D27] px-2.5 py-0.5 font-medium text-slate-300 tabular-nums">
            {stoppedCount} Stopped
          </span>
          <span
            className={`rounded-md border px-2.5 py-0.5 font-medium tabular-nums ${
              urgentItems.length > 0
                ? "border-rose-500/40 bg-rose-500/12 text-rose-200"
                : "border-emerald-500/30 bg-emerald-500/10 text-emerald-300"
            }`}
          >
            {urgentItems.length} Needs Attention
          </span>
          {pendingApprovals.length > 0 && (
            <button
              type="button"
              onClick={() => onNavigate("approvals")}
              className="rounded-md border border-amber-500/40 bg-amber-500/12 px-2.5 py-0.5 font-medium text-amber-200 hover:bg-amber-500/20 tabular-nums"
            >
              {pendingApprovals.length} Pending Approvals
            </button>
          )}
        </div>

        <div className="flex items-center gap-2">
          {urgentItems.length > 0 ? (
            <button
              type="button"
              onClick={() => setAttentionModalOpen(true)}
              className="inline-flex items-center gap-1.5 rounded-md border border-rose-500/40 bg-rose-500/15 px-3 py-1.5 text-[13px] font-medium text-rose-200 hover:bg-rose-500/25"
            >
              <ShieldAlert className="h-4 w-4 text-rose-400" />
              Requires Your Attention ({urgentItems.length})
            </button>
          ) : (
            <span className="inline-flex items-center gap-1.5 text-[13px] text-emerald-300">
              <CheckCircle2 className="h-4 w-4" />
              No urgent operator issues
            </span>
          )}
          <button
            type="button"
            onClick={() => setSelectedPayloadModal(true)}
            className="inline-flex items-center gap-1.5 rounded-md border border-[#273244] bg-[#161D27] px-3 py-1.5 text-[13px] font-medium text-slate-300 hover:text-white"
          >
            <Code2 className="h-3.5 w-3.5 text-cyan-400" />
            Technical Logs ({agentMessages.length})
          </button>
        </div>
      </div>

      {/* Shared FilterBar + View Mode Toggle */}
      <div className="shrink-0">
        <FilterBar
          tabs={[
            { id: "agents", label: "4 Agent Cards", count: visibleAgents.length },
            { id: "activity", label: "Recent AI Activity", count: activityFeed.length },
          ]}
          activeTab={viewMode}
          onTabChange={(id) => setViewMode(id as "agents" | "activity")}
          rightSlot={
            <div className="flex items-center gap-1.5 rounded-md border border-[#1F2733] bg-[#0B0F14] p-1">
              {(
                [
                  { id: "active", label: "Active Only" },
                  { id: "stopped", label: "Stopped" },
                  { id: "all", label: "All / Historical" },
                ] as const
              ).map((opt) => (
                <button
                  key={opt.id}
                  type="button"
                  onClick={() => setStatusFilter(opt.id)}
                  className={`rounded px-2.5 py-1 text-[12px] font-medium ${
                    statusFilter === opt.id
                      ? "bg-cyan-500/20 text-cyan-200"
                      : "text-slate-400 hover:text-slate-200"
                  }`}
                >
                  {opt.label}
                </button>
              ))}
            </div>
          }
        />
      </div>

      {backendError && machines.length === 0 && (
        <EmptyState
          title="Agent telemetry unavailable"
          description="Could not reach backend agent APIs. Check backend health and click Refresh."
          variant="error"
        />
      )}

      {/* Main Content Area fitting within 100vh */}
      {viewMode === "agents" ? (
        visibleAgents.length === 0 ? (
          <EmptyState
            title="No agents match selected filter"
            description="Switch filter to Active Only or All / Historical to view all four factory AI agents."
          />
        ) : (
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-3 lg:flex-1 lg:min-h-0">
            {visibleAgents.map((agent) => {
              const Icon = agent.icon;
              const isBusy = busyAgent === agent.key;
              const confirmingStop = confirmStopAgent === agent.key;
              return (
                <article
                  key={agent.key}
                  className="flex flex-col justify-between rounded-lg border border-[#1F2733] bg-[#11161D] p-4 min-h-0"
                >
                  <div className="space-y-3">
                    <div className="flex items-start justify-between gap-3">
                      <div className="flex items-start gap-3 min-w-0">
                        <div className="mt-0.5 flex h-9 w-9 shrink-0 items-center justify-center rounded-md border border-cyan-500/30 bg-cyan-500/10 text-cyan-300">
                          <Icon className="h-4.5 w-4.5" />
                        </div>
                        <div className="min-w-0">
                          <h3 className="text-[18px] font-semibold text-slate-50 truncate">
                            {agent.name}
                          </h3>
                          <p className="text-[13px] text-slate-400 line-clamp-1">{agent.purpose}</p>
                        </div>
                      </div>
                      <StatusBadge value={agent.status} />
                    </div>

                    <div className="rounded-md border border-[#1F2733] bg-[#0B0F14] px-3 py-2">
                      <div className="flex items-center justify-between gap-2 text-[12px] text-slate-400">
                        <span>Current Activity</span>
                        <span>Last active: {agent.lastAt}</span>
                      </div>
                      <p className="mt-0.5 text-[14px] text-slate-100 truncate">{agent.activity}</p>
                    </div>

                    <div className="grid grid-cols-4 gap-2">
                      {agent.metrics.map((metric) => (
                        <div
                          key={metric.label}
                          className="rounded-md border border-[#1F2733] bg-[#0E131A] px-2.5 py-2"
                        >
                          <p className="text-[11px] text-slate-400 truncate">{metric.label}</p>
                          <p className="mt-0.5 text-[18px] font-semibold text-slate-50 tabular-nums">
                            {loading ? "—" : metric.value}
                          </p>
                        </div>
                      ))}
                    </div>

                    <div className="flex items-center justify-between gap-2 rounded-md border border-[#1F2733] bg-[#0E131A] px-3 py-2">
                      <p className="text-[13px] text-slate-200 truncate">{agent.importantLine}</p>
                      {agent.importantSeverity && (
                        <StatusBadge value={agent.importantSeverity} />
                      )}
                    </div>
                  </div>

                  {/* Start / Stop Control */}
                  <div className="mt-3 flex items-center justify-end gap-2 border-t border-[#1F2733] pt-3">
                    {confirmingStop ? (
                      <>
                        <span className="text-[13px] text-amber-200 mr-auto">
                          Confirm stopping {agent.name}?
                        </span>
                        <button
                          type="button"
                          onClick={() => setConfirmStopAgent(null)}
                          className="rounded-md border border-[#273244] bg-[#161D27] px-3 py-1.5 text-[13px] font-medium text-slate-300"
                        >
                          Cancel
                        </button>
                        <button
                          type="button"
                          onClick={() => void executeAgentToggle(agent, false)}
                          className="rounded-md border border-rose-500/45 bg-rose-500/20 px-3 py-1.5 text-[13px] font-semibold text-rose-200"
                        >
                          Confirm Stop
                        </button>
                      </>
                    ) : agent.isRunning ? (
                      <button
                        type="button"
                        disabled={isBusy}
                        onClick={() => setConfirmStopAgent(agent.key)}
                        className="inline-flex items-center gap-1.5 rounded-md border border-rose-500/40 bg-rose-500/12 px-3.5 py-1.5 text-[13px] font-medium text-rose-200 hover:bg-rose-500/25 disabled:opacity-50"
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
                        className="inline-flex items-center gap-1.5 rounded-md border border-emerald-500/40 bg-emerald-500/15 px-3.5 py-1.5 text-[13px] font-medium text-emerald-200 hover:bg-emerald-500/25 disabled:opacity-50"
                      >
                        {isBusy ? (
                          <Loader2 className="h-3.5 w-3.5 animate-spin" />
                        ) : (
                          <Play className="h-3.5 w-3.5" />
                        )}
                        Start Agent
                      </button>
                    )}
                  </div>
                </article>
              );
            })}
          </div>
        )
      ) : (
        /* Recent Factory AI Activity View */
        <div className="flex-1 min-h-[260px] lg:min-h-0 flex flex-col rounded-lg border border-[#1F2733] bg-[#11161D] p-4">
          <div className="shrink-0 flex items-center justify-between border-b border-[#1F2733] pb-3 mb-3">
            <div>
              <h2 className="text-[17px] font-semibold text-slate-100">
                Recent Factory AI Activity
              </h2>
              <p className="text-[13px] text-slate-400">
                {statusFilter === "active"
                  ? "Showing active operational events and ongoing workflows"
                  : "Showing full activity history including resolved and completed records"}
              </p>
            </div>
          </div>
          <div className="flex-1 min-h-0 overflow-y-auto space-y-2 pr-1">
            {activityFeed.length === 0 ? (
              <EmptyState
                title="No matching AI activity"
                description="Switch to All / Historical to view completed workflows and past agent events."
              />
            ) : (
              activityFeed.map((item) => (
                <div
                  key={item.id}
                  className="flex flex-wrap items-center justify-between gap-3 rounded-md border border-[#1F2733] bg-[#0B0F14] px-3.5 py-2.5"
                >
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-2 text-[12px] text-slate-400">
                      <span className="font-mono">{formatTimestamp(item.timestamp)}</span>
                      <span>·</span>
                      <span className="font-semibold text-cyan-300">{item.agentName}</span>
                      <span>·</span>
                      <span>{item.machineDisplay}</span>
                    </div>
                    <p className="mt-1 text-[14px] text-slate-100">{item.description}</p>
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
              className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-[#1F2733] bg-[#0B0F14] p-3.5"
            >
              <div className="space-y-1">
                <div className="flex items-center gap-2">
                  <AlertTriangle className="h-4 w-4 text-rose-400" />
                  <span className="text-[14px] font-semibold text-slate-100">{item.machineLabel}</span>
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
                className="inline-flex items-center gap-1.5 rounded-md border border-cyan-500/40 bg-cyan-500/15 px-3 py-1.5 text-[13px] font-medium text-cyan-200 hover:bg-cyan-500/25"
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
                className="rounded-md border border-[#1F2733] bg-[#0B0F14] p-3 space-y-1"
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
