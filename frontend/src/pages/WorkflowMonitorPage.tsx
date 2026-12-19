import React, { useMemo, useState } from "react";
import { ArrowRight, CheckCircle2, History, RefreshCw, XCircle } from "lucide-react";
import { factoryApi } from "../services/api";
import type {
  ExecutionWorkflow,
  MachineSummary,
  OperationalDecision,
} from "../types/factory";
import { DetailModal } from "../components/DetailModal";
import { EmptyState } from "../components/EmptyState";
import { FilterBar } from "../components/FilterBar";
import { StatusBadge } from "../components/StatusBadge";
import {
  formatActionPhrase,
  formatWorkflowLabel,
  isWorkflowOngoing,
} from "../utils/operatorFormatters";

interface WorkflowMonitorPageProps {
  workflows: ExecutionWorkflow[];
  decisions: OperationalDecision[];
  machines?: MachineSummary[];
  onRunAction: (label: string, fn: () => Promise<void>) => Promise<void>;
  onRefresh: () => Promise<void>;
}

const PIPELINE_STAGES = [
  "Simulator",
  "Monitoring",
  "Predictive",
  "Decision",
  "Orchestration",
  "Execution",
];

type WorkflowFilterTab =
  | "ongoing"
  | "awaiting_approval"
  | "executing"
  | "failed"
  | "completed"
  | "rejected"
  | "all";

export const WorkflowMonitorPage: React.FC<WorkflowMonitorPageProps> = ({
  workflows,
  decisions,
  machines = [],
  onRunAction,
  onRefresh,
}) => {
  const [filterTab, setFilterTab] = useState<WorkflowFilterTab>("ongoing");
  const [machineFilter, setMachineFilter] = useState<string>("all");
  const [searchQuery, setSearchQuery] = useState<string>("");
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [auditModalOpen, setAuditModalOpen] = useState<boolean>(false);

  const counts = useMemo(() => {
    return {
      ongoing: workflows.filter((w) => isWorkflowOngoing(w.current_state)).length,
      awaiting_approval: workflows.filter((w) => w.current_state === "awaiting_approval").length,
      executing: workflows.filter((w) => w.current_state === "executing").length,
      failed: workflows.filter((w) => w.current_state === "failed").length,
      completed: workflows.filter((w) => w.current_state === "completed").length,
      rejected: workflows.filter((w) => ["rejected", "cancelled"].includes(w.current_state)).length,
      all: workflows.length,
    };
  }, [workflows]);

  const filteredWorkflows = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    return workflows.filter((wf) => {
      if (filterTab === "ongoing" && !isWorkflowOngoing(wf.current_state)) return false;
      if (filterTab === "awaiting_approval" && wf.current_state !== "awaiting_approval") return false;
      if (filterTab === "executing" && wf.current_state !== "executing") return false;
      if (filterTab === "failed" && wf.current_state !== "failed") return false;
      if (filterTab === "completed" && wf.current_state !== "completed") return false;
      if (filterTab === "rejected" && !["rejected", "cancelled"].includes(wf.current_state))
        return false;
      if (machineFilter !== "all" && wf.machine_id !== machineFilter) return false;
      if (
        q &&
        !wf.machine_id.toLowerCase().includes(q) &&
        !wf.recommended_action.toLowerCase().includes(q) &&
        !wf.workflow_id.toLowerCase().includes(q)
      ) {
        return false;
      }
      return true;
    });
  }, [workflows, filterTab, machineFilter, searchQuery]);

  const activeWorkflow = useMemo(() => {
    if (selectedId) {
      const found = filteredWorkflows.find((w) => w.workflow_id === selectedId);
      if (found) return found;
    }
    return filteredWorkflows[0] ?? null;
  }, [filteredWorkflows, selectedId]);

  const linkedDecision = useMemo(() => {
    if (!activeWorkflow) return null;
    return decisions.find((d) => d.decision_id === activeWorkflow.source_decision_id) ?? null;
  }, [activeWorkflow, decisions]);

  const canCancel =
    activeWorkflow !== null &&
    !["completed", "rejected", "cancelled", "failed"].includes(activeWorkflow.current_state);

  const canRetry = activeWorkflow !== null && activeWorkflow.current_state === "failed";

  return (
    <div className="flex flex-col gap-3 lg:flex-1 lg:min-h-0 lg:overflow-hidden">
      {/* Compact Stage Flow Indicator */}
      <div className="shrink-0 flex flex-wrap items-center justify-between gap-2 rounded-lg border border-[#1F2733] bg-[#11161D] px-4 py-2.5">
        <div className="flex flex-wrap items-center gap-1.5 text-[13px]">
          {PIPELINE_STAGES.map((stage, i) => (
            <React.Fragment key={stage}>
              <span className="rounded-md border border-[#273244] bg-[#0B0F14] px-2.5 py-1 font-medium text-slate-200">
                {stage}
              </span>
              {i < PIPELINE_STAGES.length - 1 && (
                <ArrowRight className="h-3.5 w-3.5 text-cyan-400" />
              )}
            </React.Fragment>
          ))}
        </div>
        <span className="text-[12px] text-slate-400">
          Showing {filteredWorkflows.length} of {workflows.length} total workflows
        </span>
      </div>

      {/* Active-First Filter Bar */}
      <div className="shrink-0">
        <FilterBar
          tabs={[
            { id: "ongoing", label: "Ongoing", count: counts.ongoing },
            { id: "awaiting_approval", label: "Awaiting Approval", count: counts.awaiting_approval },
            { id: "executing", label: "Executing", count: counts.executing },
            { id: "failed", label: "Failed", count: counts.failed },
            { id: "completed", label: "Completed", count: counts.completed },
            { id: "rejected", label: "Rejected / Cancelled", count: counts.rejected },
            { id: "all", label: "All", count: counts.all },
          ]}
          activeTab={filterTab}
          onTabChange={(id) => setFilterTab(id as WorkflowFilterTab)}
          machines={machines.length > 0 ? machines : undefined}
          machineFilter={machineFilter}
          onMachineChange={setMachineFilter}
          searchQuery={searchQuery}
          onSearchChange={setSearchQuery}
          searchPlaceholder="Search workflow or action..."
          hasCustomFilters={
            filterTab !== "ongoing" || machineFilter !== "all" || searchQuery !== ""
          }
          onReset={() => {
            setFilterTab("ongoing");
            setMachineFilter("all");
            setSearchQuery("");
          }}
        />
      </div>

      {/* Workspace Split */}
      {filteredWorkflows.length === 0 ? (
        <div className="flex-1 flex items-center justify-center">
          <EmptyState
            title={
              filterTab === "ongoing"
                ? "No ongoing workflows right now"
                : "No workflows match your active filter"
            }
            description={
              filterTab === "ongoing"
                ? "Historical completed and rejected workflows are hidden by default. Use the filter tabs above to review past workflows."
                : "Adjust the machine or status filter to inspect other workflows."
            }
            action={
              filterTab === "ongoing" && counts.all > 0 ? (
                <button
                  type="button"
                  onClick={() => setFilterTab("all")}
                  className="rounded-md border border-cyan-500/40 bg-cyan-500/15 px-3.5 py-1.5 text-[13px] font-medium text-cyan-200 hover:bg-cyan-500/25"
                >
                  View All Historical Workflows ({counts.all})
                </button>
              ) : undefined
            }
          />
        </div>
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-3 lg:flex-1 lg:min-h-0">
          {/* Left Queue */}
          <div className="lg:col-span-5 flex flex-col min-h-[240px] lg:min-h-0 rounded-lg border border-[#1F2733] bg-[#11161D] p-3">
            <div className="flex-1 min-h-0 overflow-y-auto space-y-2 pr-1">
              {filteredWorkflows.map((wf) => {
                const selected = activeWorkflow?.workflow_id === wf.workflow_id;
                return (
                  <button
                    key={wf.workflow_id}
                    type="button"
                    onClick={() => setSelectedId(wf.workflow_id)}
                    className={`w-full rounded-md border p-3.5 text-left transition-colors ${
                      selected
                        ? "border-cyan-500/65 bg-[#151C26]"
                        : "border-[#1F2733] bg-[#0B0F14] hover:border-[#2B3647]"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-mono text-[13px] font-semibold text-cyan-300">
                        {wf.machine_id}
                      </span>
                      <StatusBadge
                        value={wf.current_state}
                        label={formatWorkflowLabel(wf.current_state)}
                      />
                    </div>
                    <p className="mt-1.5 text-[14px] font-medium text-slate-100 line-clamp-1">
                      {formatActionPhrase(wf.recommended_action)}
                    </p>
                    <div className="mt-2 flex items-center justify-between text-[12px] text-slate-400">
                      <span>
                        {wf.requires_human_approval ? "Operator approval gated" : "Auto-eligible"}
                      </span>
                      <span>{new Date(wf.updated_at).toLocaleTimeString()}</span>
                    </div>
                  </button>
                );
              })}
            </div>
          </div>

          {/* Right Focused Detail */}
          {activeWorkflow && (
            <div className="lg:col-span-7 flex flex-col min-h-[280px] lg:min-h-0 rounded-lg border border-[#1F2733] bg-[#11161D] p-4 overflow-y-auto space-y-4">
              <div className="flex flex-wrap items-start justify-between gap-3 border-b border-[#1F2733] pb-3">
                <div>
                  <div className="flex flex-wrap items-center gap-2">
                    <h2 className="text-[18px] font-semibold text-slate-50">
                      {activeWorkflow.machine_id} — {formatActionPhrase(activeWorkflow.recommended_action)}
                    </h2>
                    <StatusBadge
                      value={activeWorkflow.current_state}
                      label={formatWorkflowLabel(activeWorkflow.current_state)}
                    />
                  </div>
                  <p className="mt-1 text-[13px] text-slate-400">
                    Started {new Date(activeWorkflow.created_at).toLocaleString()} · Workflow ID{" "}
                    <span className="font-mono text-slate-300">
                      {activeWorkflow.workflow_id.slice(0, 12)}
                    </span>
                  </p>
                </div>

                <div className="flex flex-wrap items-center gap-2">
                  <button
                    type="button"
                    onClick={() => setAuditModalOpen(true)}
                    className="inline-flex items-center gap-1.5 rounded-md border border-[#273244] bg-[#161D27] px-3 py-1.5 text-[13px] font-medium text-slate-200 hover:border-cyan-500/45"
                  >
                    <History className="h-3.5 w-3.5 text-cyan-400" />
                    Audit Timeline ({activeWorkflow.history_entries.length})
                  </button>
                  {canRetry && (
                    <button
                      type="button"
                      onClick={() =>
                        void onRunAction("Retried failed workflow.", async () => {
                          await factoryApi.retryWorkflow(activeWorkflow.workflow_id);
                          await onRefresh();
                        })
                      }
                      className="inline-flex items-center gap-1.5 rounded-md border border-cyan-500/45 bg-cyan-500/15 px-3 py-1.5 text-[13px] font-medium text-cyan-200 hover:bg-cyan-500/25"
                    >
                      <RefreshCw className="h-3.5 w-3.5" />
                      Retry Workflow
                    </button>
                  )}
                  {canCancel && (
                    <button
                      type="button"
                      onClick={() =>
                        void onRunAction("Cancelled workflow safely.", async () => {
                          await factoryApi.cancelWorkflow(activeWorkflow.workflow_id);
                          await onRefresh();
                        })
                      }
                      className="inline-flex items-center gap-1.5 rounded-md border border-rose-500/40 bg-rose-500/12 px-3 py-1.5 text-[13px] font-medium text-rose-200 hover:bg-rose-500/25"
                    >
                      <XCircle className="h-3.5 w-3.5" />
                      Cancel Workflow
                    </button>
                  )}
                </div>
              </div>

              {/* Reason & Summary */}
              <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                <div className="rounded-md border border-[#1F2733] bg-[#0B0F14] p-3.5 space-y-1.5">
                  <p className="text-[12px] font-medium text-slate-400">
                    Why This Workflow Started
                  </p>
                  <p className="text-[14px] text-slate-100 leading-relaxed">
                    {linkedDecision?.reasoning_explanation ||
                      `Decision Agent recommended ${formatActionPhrase(activeWorkflow.recommended_action)}.`}
                  </p>
                </div>

                <div className="rounded-md border border-[#1F2733] bg-[#0B0F14] p-3.5 space-y-2 text-[13px]">
                  <div className="flex items-center justify-between">
                    <span className="text-slate-400">Approval Status</span>
                    <StatusBadge
                      value={
                        activeWorkflow.approval_request?.approval_status ??
                        (activeWorkflow.requires_human_approval ? "pending" : "not_required")
                      }
                    />
                  </div>
                  <div className="flex items-center justify-between">
                    <span className="text-slate-400">Simulated Executions</span>
                    <span className="font-mono text-slate-100">
                      {activeWorkflow.executions.length}
                    </span>
                  </div>
                  <div className="flex items-center justify-between">
                    <span className="text-slate-400">Retries Used</span>
                    <span className="font-mono text-slate-100">
                      {activeWorkflow.retry_count} / {activeWorkflow.max_retries}
                    </span>
                  </div>
                  {activeWorkflow.error_message && (
                    <p className="border-t border-[#1F2733] pt-2 text-[13px] text-rose-300">
                      Error: {activeWorkflow.error_message}
                    </p>
                  )}
                </div>
              </div>

              {/* Execution Results */}
              <div className="space-y-2">
                <h3 className="text-[15px] font-semibold text-slate-100">
                  Simulated Execution Steps
                </h3>
                {activeWorkflow.executions.length === 0 ? (
                  <p className="rounded-md border border-[#1F2733] bg-[#0B0F14] px-3.5 py-3 text-[13px] text-slate-400">
                    No execution step has run yet. Workflows awaiting operator approval remain paused until approved.
                  </p>
                ) : (
                  <div className="space-y-2">
                    {activeWorkflow.executions.map((ex) => (
                      <div
                        key={ex.execution_id}
                        className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-[#1F2733] bg-[#0B0F14] px-3.5 py-2.5 text-[13px]"
                      >
                        <div className="flex items-center gap-2">
                          <CheckCircle2
                            className={`h-4 w-4 ${ex.success ? "text-emerald-400" : "text-rose-400"}`}
                          />
                          <span className="font-medium text-slate-100">
                            {formatActionPhrase(ex.action_name)}
                          </span>
                          <span className="text-[12px] text-slate-400">
                            (Simulated · Attempt #{ex.attempt_number})
                          </span>
                        </div>
                        <StatusBadge
                          value={ex.success ? "completed" : "failed"}
                          label={ex.success ? "Completed (Sim)" : "Failed"}
                        />
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </div>
          )}
        </div>
      )}

      {/* Full Workflow State Audit Modal */}
      <DetailModal
        open={auditModalOpen && activeWorkflow !== null}
        title={`Workflow State Audit — ${activeWorkflow?.machine_id ?? ""}`}
        subtitle="Step-by-step lifecycle transitions recorded by the Execution & Orchestration Agent."
        onClose={() => setAuditModalOpen(false)}
      >
        {activeWorkflow && (
          <div className="space-y-2.5">
            {activeWorkflow.history_entries.map((h) => (
              <div
                key={h.id}
                className="rounded-md border border-[#1F2733] bg-[#0B0F14] px-3.5 py-2.5 text-[13px]"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="font-medium text-slate-100">
                    {h.from_state ? formatWorkflowLabel(h.from_state) : "Created"} →{" "}
                    <span className="text-cyan-300">{formatWorkflowLabel(h.to_state)}</span>
                  </span>
                  <span className="font-mono text-[12px] text-slate-400">
                    {new Date(h.recorded_at).toLocaleString()} · {h.actor}
                  </span>
                </div>
                <p className="mt-1 text-[13px] text-slate-400">{h.note}</p>
              </div>
            ))}
          </div>
        )}
      </DetailModal>
    </div>
  );
};
