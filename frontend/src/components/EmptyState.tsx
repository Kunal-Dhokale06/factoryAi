import React from "react";
import { AlertTriangle, Inbox } from "lucide-react";

interface EmptyStateProps {
  title: string;
  description: string;
  variant?: "empty" | "error";
  action?: React.ReactNode;
}

export const EmptyState: React.FC<EmptyStateProps> = ({
  title,
  description,
  variant = "empty",
  action,
}) => {
  const isError = variant === "error";
  return (
    <div
      className={`flex flex-col items-center justify-center rounded-lg border px-6 py-8 text-center ${
        isError
          ? "border-rose-500/30 bg-rose-950/15"
          : "border-[#1F2733] bg-[#11161D]/70"
      }`}
    >
      <div
        className={`mb-3 rounded-full border p-2.5 ${
          isError
            ? "border-rose-500/30 bg-rose-500/10 text-rose-400"
            : "border-[#2B3647] bg-[#171D26] text-slate-400"
        }`}
      >
        {isError ? <AlertTriangle className="h-5 w-5" /> : <Inbox className="h-5 w-5" />}
      </div>
      <h3 className="text-sm font-semibold text-slate-200">{title}</h3>
      <p className="mt-1 max-w-md text-xs text-slate-400 leading-relaxed">{description}</p>
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
};

export const PanelSkeleton: React.FC<{ rows?: number }> = ({ rows = 4 }) => (
  <div className="rounded-lg border border-[#1F2733] bg-[#11161D] p-4 space-y-3">
    <div className="h-4 w-40 animate-pulse rounded bg-[#1F2733]" />
    <div className="space-y-2">
      {Array.from({ length: rows }).map((_, idx) => (
        <div key={idx} className="h-10 w-full animate-pulse rounded bg-[#171D26]" />
      ))}
    </div>
  </div>
);
