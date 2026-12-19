import React, { useState } from "react";
import { AlertTriangle, CheckCircle2, ShieldAlert, X } from "lucide-react";

interface ConfirmModalProps {
  open: boolean;
  mode: "approve" | "reject";
  machineId: string;
  requestedAction: string;
  submitting: boolean;
  onCancel: () => void;
  onConfirm: (reviewerId: string, comment: string) => Promise<void>;
}

export const ConfirmModal: React.FC<ConfirmModalProps> = ({
  open,
  mode,
  machineId,
  requestedAction,
  submitting,
  onCancel,
  onConfirm,
}) => {
  const [reviewerId, setReviewerId] = useState("plant_operator_01");
  const [comment, setComment] = useState("");

  if (!open) return null;
  const isApprove = mode === "approve";

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4 backdrop-blur-xs">
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="approval-confirm-title"
        className="w-full max-w-md rounded-lg border border-[#2B3647] bg-[#11161D] shadow-2xl"
      >
        <div className="flex items-center justify-between border-b border-[#1F2733] px-5 py-4">
          <div className="flex items-center gap-2.5">
            {isApprove ? (
              <CheckCircle2 className="h-5 w-5 text-emerald-400" />
            ) : (
              <ShieldAlert className="h-5 w-5 text-rose-400" />
            )}
            <h3 id="approval-confirm-title" className="text-sm font-semibold text-slate-100">
              {isApprove ? "Confirm Operational Approval" : "Confirm Action Rejection"}
            </h3>
          </div>
          <button
            type="button"
            onClick={onCancel}
            disabled={submitting}
            className="rounded p-1 text-slate-400 hover:bg-[#171D26] hover:text-slate-200"
            aria-label="Close confirmation modal"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="space-y-4 px-5 py-4 text-xs">
          <div className="rounded border border-amber-500/30 bg-amber-500/10 p-3 text-amber-200 flex gap-2.5">
            <AlertTriangle className="h-4 w-4 shrink-0 text-amber-400 mt-0.5" />
            <div>
              <p className="font-semibold">
                {isApprove
                  ? `Execute simulated action on ${machineId}?`
                  : `Reject proposed action for ${machineId}?`}
              </p>
              <p className="mt-1 text-amber-200/80">
                Action: <span className="font-mono">{requestedAction}</span>.{" "}
                {isApprove
                  ? "Approving records an auditable decision and executes the safe simulated backend adapter."
                  : "Rejecting terminates the workflow safely without executing any machine command."}
              </p>
            </div>
          </div>

          <div>
            <label className="block text-[11px] font-medium uppercase tracking-wider text-slate-400 mb-1.5">
              Reviewer Identifier (Prototype Placeholder)
            </label>
            <input
              type="text"
              value={reviewerId}
              onChange={(e) => setReviewerId(e.target.value)}
              minLength={2}
              maxLength={128}
              className="w-full rounded border border-[#2B3647] bg-[#0B0F14] px-3 py-2 text-xs text-slate-100 focus:border-cyan-500 focus:outline-none font-mono"
            />
          </div>

          <div>
            <label className="block text-[11px] font-medium uppercase tracking-wider text-slate-400 mb-1.5">
              Operator Review Comment (Optional)
            </label>
            <textarea
              rows={3}
              value={comment}
              onChange={(e) => setComment(e.target.value)}
              placeholder={
                isApprove
                  ? "Verified sensor anomaly; cleared for simulated execution..."
                  : "Reason for rejecting proposed corrective action..."
              }
              className="w-full rounded border border-[#2B3647] bg-[#0B0F14] px-3 py-2 text-xs text-slate-100 placeholder:text-slate-500 focus:border-cyan-500 focus:outline-none"
            />
          </div>
        </div>

        <div className="flex items-center justify-end gap-2.5 border-t border-[#1F2733] px-5 py-3.5">
          <button
            type="button"
            onClick={onCancel}
            disabled={submitting}
            className="rounded border border-[#2B3647] bg-[#171D26] px-3.5 py-1.5 text-xs font-medium text-slate-300 hover:bg-[#1F2733] disabled:opacity-50"
          >
            Cancel
          </button>
          <button
            type="button"
            disabled={submitting || reviewerId.trim().length < 2}
            onClick={() => void onConfirm(reviewerId.trim(), comment.trim())}
            className={`rounded px-4 py-1.5 text-xs font-semibold text-white transition-colors disabled:opacity-50 ${
              isApprove
                ? "bg-emerald-600 hover:bg-emerald-500"
                : "bg-rose-600 hover:bg-rose-500"
            }`}
          >
            {submitting
              ? "Submitting..."
              : isApprove
                ? "Confirm & Approve"
                : "Confirm & Reject"}
          </button>
        </div>
      </div>
    </div>
  );
};
