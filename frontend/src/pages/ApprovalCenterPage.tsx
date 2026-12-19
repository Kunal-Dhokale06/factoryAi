import React, { useMemo, useState } from "react";
import { CheckCircle2, ShieldAlert, XCircle } from "lucide-react";
import { factoryApi } from "../services/api";
import type {
  ExecutionWorkflow,
  OperationalDecision,
  WorkflowApprovalRequest,
} from "../types/factory";
import { ConfirmModal } from "../components/ConfirmModal";
import { EmptyState } from "../components/EmptyState";
import { FilterBar } from "../components/FilterBar";
import { StatusBadge } from "../components/StatusBadge";
import { formatActionPhrase, formatSeverityLabel } from "../utils/operatorFormatters";

interface ApprovalCenterPageProps {
  pendingApprovals: WorkflowApprovalRequest[];
  workflows: ExecutionWorkflow[];
  decisions: OperationalDecision[];
  onRunAction: (label: string, fn: () => Promise<void>) => Promise<void>;
  onRefreshApprovals: () => Promise<void>;
}

type ApprovalTab = "pending" | "approved" | "rejected" | "all_history";

export const ApprovalCenterPage: React.FC<ApprovalCenterPageProps> = ({
  pendingApprovals,
  workflows,
  decisions,
  onRunAction,
  onRefreshApprovals,
}) => {
  const [activeTab, setActiveTab] = useState<ApprovalTab>("pending");
  const [searchQuery, setSearchQuery] = useState<string>("");
  const [selectedApprovalId, setSelectedApprovalId] = useState<string | null>(null);
  const [modalMode, setModalMode] = useState<"approve" | "reject" | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const approvalHistory = useMemo(() => {
    return workflows
      .map((wf) => wf.approval_request)
      .filter(
        (ap): ap is WorkflowApprovalRequest =>
          ap !== null && ap !== undefined && ap.approval_status !== "pending",
      )
      .sort(
        (a, b) =>
          new Date(b.reviewed_at || b.requested_at).getTime() -
          new Date(a.reviewed_at || a.requested_at).getTime(),
      );
  }, [workflows]);

  const approvedHistory = useMemo(
    () => approvalHistory.filter((a) => a.approval_status === "approved"),
    [approvalHistory],
  );
  const rejectedHistory = useMemo(
    () => approvalHistory.filter((a) => a.approval_status === "rejected" || a.approval_status === "expired"),
    [approvalHistory],
  );

  const filteredPending = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    if (!q) return pendingApprovals;
    return pendingApprovals.filter(
      (a) =>
        a.machine_id.toLowerCase().includes(q) ||
        a.requested_action.toLowerCase().includes(q) ||
        a.approval_id.toLowerCase().includes(q),
    );
  }, [pendingApprovals, searchQuery]);

  const filteredHistory = useMemo(() => {
    const source =
      activeTab === "approved"
        ? approvedHistory
        : activeTab === "rejected"
          ? rejectedHistory
          : approvalHistory;
    const q = searchQuery.trim().toLowerCase();
    if (!q) return source;
    return source.filter(
      (a) =>
        a.machine_id.toLowerCase().includes(q) ||
        a.requested_action.toLowerCase().includes(q) ||
        (a.reviewer_id || "").toLowerCase().includes(q),
    );
  }, [activeTab, approvedHistory, rejectedHistory, approvalHistory, searchQuery]);

  const activeApproval = useMemo(() => {
    if (selectedApprovalId) {
      const found = filteredPending.find((a) => a.approval_id === selectedApprovalId);
      if (found) return found;
    }
    return filteredPending[0] ?? null;
  }, [filteredPending, selectedApprovalId]);

  const linkedDecision = useMemo(() => {
    if (!activeApproval) return null;
    return decisions.find((d) => d.decision_id === activeApproval.decision_id) ?? null;
  }, [activeApproval, decisions]);

  const handleConfirmDecision = async (reviewerId: string, comment: string) => {
    if (!activeApproval || !modalMode) return;
    setSubmitting(true);
    try {
      await onRunAction(
        modalMode === "approve"
          ? `Approved ${activeApproval.machine_id} action (${formatActionPhrase(activeApproval.requested_action)}).`
          : `Rejected ${activeApproval.machine_id} action (${formatActionPhrase(activeApproval.requested_action)}).`,
        async () => {
          if (modalMode === "approve") {
            await factoryApi.approveRequest(activeApproval.approval_id, reviewerId, comment);
          } else {
            await factoryApi.rejectRequest(activeApproval.approval_id, reviewerId, comment);
          }
          await onRefreshApprovals();
        },
      );
      setModalMode(null);
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="flex flex-col gap-3 lg:flex-1 lg:min-h-0 lg:overflow-hidden">
      {/* Active-First Filter Bar */}
      <div className="shrink-0">
        <FilterBar
          tabs={[
            { id: "pending", label: "Pending Approval", count: pendingApprovals.length },
            { id: "approved", label: "Approved", count: approvedHistory.length },
            { id: "rejected", label: "Rejected / Expired", count: rejectedHistory.length },
            { id: "all_history", label: "All History", count: approvalHistory.length },
          ]}
          activeTab={activeTab}
          onTabChange={(id) => setActiveTab(id as ApprovalTab)}
          searchQuery={searchQuery}
          onSearchChange={setSearchQuery}
          searchPlaceholder="Search machine, action, or reviewer..."
          hasCustomFilters={activeTab !== "pending" || searchQuery !== ""}
          onReset={() => {
            setActiveTab("pending");
            setSearchQuery("");
          }}
        />
      </div>

      {/* Default View: Pending Operator Approvals */}
      {activeTab === "pending" ? (
        filteredPending.length === 0 ? (
          <div className="flex-1 flex items-center justify-center">
            <EmptyState
              title="No pending operator approvals"
              description="Critical machine isolation or shutdown recommendations appear here for human authorization before execution."
              action={
                approvalHistory.length > 0 ? (
                  <button
                    type="button"
                    onClick={() => setActiveTab("all_history")}
                    className="rounded-md border border-cyan-500/40 bg-cyan-500/15 px-3.5 py-1.5 text-[13px] font-medium text-cyan-200 hover:bg-cyan-500/25"
                  >
                    View Past Approval History ({approvalHistory.length})
                  </button>
                ) : undefined
              }
            />
          </div>
        ) : (
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-3 lg:flex-1 lg:min-h-0">
            {/* Queue List */}
            <div className="lg:col-span-5 flex flex-col min-h-[220px] lg:min-h-0 rounded-lg border border-[#1F2733] bg-[#11161D] p-3">
              <div className="flex-1 min-h-0 overflow-y-auto space-y-2 pr-1">
                {filteredPending.map((ap) => {
                  const selected = activeApproval?.approval_id === ap.approval_id;
                  return (
                    <button
                      key={ap.approval_id}
                      type="button"
                      onClick={() => setSelectedApprovalId(ap.approval_id)}
                      className={`w-full rounded-md border p-3.5 text-left transition-colors ${
                        selected
                          ? "border-amber-500/65 bg-[#151C26]"
                          : "border-[#1F2733] bg-[#0B0F14] hover:border-[#2B3647]"
                      }`}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-mono text-[13px] font-semibold text-amber-300">
                          {ap.machine_id}
                        </span>
                        <StatusBadge value={ap.approval_status} label="Approval needed" />
                      </div>
                      <p className="mt-1.5 text-[14px] font-medium text-slate-100">
                        {formatActionPhrase(ap.requested_action)}
                      </p>
                      <div className="mt-2 flex justify-between text-[12px] text-slate-400">
                        <span>Requested {new Date(ap.requested_at).toLocaleTimeString()}</span>
                        <span>Expires {new Date(ap.expires_at).toLocaleTimeString()}</span>
                      </div>
                    </button>
                  );
                })}
              </div>
            </div>

            {/* Detail & Decision Controls */}
            {activeApproval && (
              <div className="lg:col-span-7 flex flex-col min-h-[280px] lg:min-h-0 rounded-lg border border-[#1F2733] bg-[#11161D] p-4 overflow-y-auto space-y-4">
                <div className="flex flex-wrap items-start justify-between gap-3 border-b border-[#1F2733] pb-3">
                  <div>
                    <div className="flex flex-wrap items-center gap-2">
                      <h2 className="text-[18px] font-semibold text-slate-50">
                        {activeApproval.machine_id} — {formatActionPhrase(activeApproval.requested_action)}
                      </h2>
                      <StatusBadge value={activeApproval.approval_status} label="Awaiting decision" />
                    </div>
                    <p className="mt-1 text-[12px] text-slate-400 font-mono">
                      Approval {activeApproval.approval_id.slice(0, 12)} · Workflow{" "}
                      {activeApproval.workflow_id.slice(0, 8)}
                    </p>
                  </div>

                  <div className="flex items-center gap-2">
                    <button
                      type="button"
                      onClick={() => setModalMode("reject")}
                      className="inline-flex items-center gap-1.5 rounded-md border border-rose-500/45 bg-rose-500/15 px-4 py-2 text-[13px] font-semibold text-rose-200 hover:bg-rose-500/25"
                    >
                      <XCircle className="h-4 w-4" />
                      Reject
                    </button>
                    <button
                      type="button"
                      onClick={() => setModalMode("approve")}
                      className="inline-flex items-center gap-1.5 rounded-md border border-emerald-500/45 bg-emerald-600 px-4 py-2 text-[13px] font-semibold text-white hover:bg-emerald-500"
                    >
                      <CheckCircle2 className="h-4 w-4" />
                      Approve
                    </button>
                  </div>
                </div>

                {/* Consequence Notice */}
                <div className="flex items-start gap-2.5 rounded-md border border-amber-500/35 bg-amber-950/20 px-3.5 py-2.5 text-[13px] text-amber-100">
                  <ShieldAlert className="h-4 w-4 text-amber-400 shrink-0 mt-0.5" />
                  <p>
                    Approving executes this action in safe simulation mode only and records an auditable operator review. Rejecting halts the workflow without machine changes.
                  </p>
                </div>

                {linkedDecision ? (
                  <div className="space-y-3">
                    <div className="rounded-md border border-[#1F2733] bg-[#0B0F14] p-3.5 space-y-1.5">
                      <div className="flex items-center justify-between gap-2">
                        <span className="text-[12px] font-medium text-slate-400">
                          Decision Reasoning & Priority ({linkedDecision.priority_score.toFixed(0)}/100)
                        </span>
                        <StatusBadge
                          value={linkedDecision.decision_priority}
                          label={formatSeverityLabel(linkedDecision.decision_priority)}
                        />
                      </div>
                      <p className="text-[14px] text-slate-100 leading-relaxed">
                        {linkedDecision.reasoning_explanation}
                      </p>
                    </div>

                    {linkedDecision.rule_evaluations.some((r) => r.matched) && (
                      <div className="rounded-md border border-[#1F2733] bg-[#0B0F14] p-3.5 space-y-2">
                        <p className="text-[12px] font-medium text-slate-400">
                          Triggered Plant Safety Rules
                        </p>
                        {linkedDecision.rule_evaluations
                          .filter((r) => r.matched)
                          .map((r) => (
                            <div key={r.id} className="flex items-start justify-between gap-3">
                              <div>
                                <p className="text-[13px] font-semibold text-slate-100">
                                  {r.rule_name}
                                </p>
                                <p className="text-[13px] text-slate-400">{r.rationale}</p>
                              </div>
                              <StatusBadge value={r.priority_impact} />
                            </div>
                          ))}
                      </div>
                    )}

                    {linkedDecision.evidence_items.length > 0 && (
                      <div className="rounded-md border border-[#1F2733] bg-[#0B0F14] p-3.5">
                        <p className="text-[12px] font-medium text-slate-400 mb-2">
                          Supporting Sensor & Risk Evidence
                        </p>
                        <ul className="space-y-1.5 text-[13px] text-slate-200 list-disc pl-4">
                          {linkedDecision.evidence_items.map((ev) => (
                            <li key={ev.id}>{ev.summary}</li>
                          ))}
                        </ul>
                      </div>
                    )}
                  </div>
                ) : (
                  <p className="text-[13px] text-slate-400">
                    Linked decision context ({activeApproval.decision_id}) is unavailable.
                  </p>
                )}
              </div>
            )}
          </div>
        )
      ) : (
        /* Historical Approved / Rejected Records View */
        <div className="flex-1 min-h-[260px] lg:min-h-0 flex flex-col rounded-lg border border-[#1F2733] bg-[#11161D] p-4">
          <div className="shrink-0 flex items-center justify-between border-b border-[#1F2733] pb-3 mb-3">
            <h2 className="text-[17px] font-semibold text-slate-100">
              Historical Operator Reviews ({filteredHistory.length})
            </h2>
            <span className="text-[12px] text-slate-400">Read-only auditable review history</span>
          </div>

          <div className="flex-1 min-h-0 overflow-y-auto">
            {filteredHistory.length === 0 ? (
              <EmptyState
                title="No historical approvals found"
                description="Past approved or rejected operator decisions appear here."
              />
            ) : (
              <table className="w-full text-left text-[13px] border-collapse">
                <thead>
                  <tr className="border-b border-[#1F2733] text-slate-400">
                    <th className="py-2 pr-3 font-medium">Reviewed</th>
                    <th className="py-2 px-3 font-medium">Machine</th>
                    <th className="py-2 px-3 font-medium">Requested Action</th>
                    <th className="py-2 px-3 font-medium">Decision</th>
                    <th className="py-2 px-3 font-medium">Reviewer</th>
                    <th className="py-2 pl-3 font-medium">Comment</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#1F2733]">
                  {filteredHistory.map((ap) => (
                    <tr key={ap.approval_id} className="hover:bg-[#151C26]">
                      <td className="py-2.5 pr-3 text-slate-400 whitespace-nowrap">
                        {new Date(ap.reviewed_at || ap.requested_at).toLocaleString()}
                      </td>
                      <td className="py-2.5 px-3 font-mono font-semibold text-cyan-300">
                        {ap.machine_id}
                      </td>
                      <td className="py-2.5 px-3 text-slate-100">
                        {formatActionPhrase(ap.requested_action)}
                      </td>
                      <td className="py-2.5 px-3">
                        <StatusBadge value={ap.approval_status} />
                      </td>
                      <td className="py-2.5 px-3 font-mono text-slate-300">
                        {ap.reviewer_id || "—"}
                      </td>
                      <td className="py-2.5 pl-3 text-slate-400">
                        {ap.reviewer_comment || "—"}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>
        </div>
      )}

      {activeApproval && modalMode && (
        <ConfirmModal
          open
          mode={modalMode}
          machineId={activeApproval.machine_id}
          requestedAction={activeApproval.requested_action}
          submitting={submitting}
          onCancel={() => setModalMode(null)}
          onConfirm={handleConfirmDecision}
        />
      )}
    </div>
  );
};
