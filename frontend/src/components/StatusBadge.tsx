import React from "react";

type BadgeTone =
  | "emerald"
  | "cyan"
  | "amber"
  | "orange"
  | "rose"
  | "slate"
  | "indigo";

const TONE_MAP: Record<BadgeTone, string> = {
  emerald: "bg-emerald-500/12 text-emerald-300 border-emerald-500/35",
  cyan: "bg-cyan-500/12 text-cyan-300 border-cyan-500/35",
  amber: "bg-amber-500/12 text-amber-300 border-amber-500/35",
  orange: "bg-orange-500/12 text-orange-300 border-orange-500/35",
  rose: "bg-rose-500/12 text-rose-300 border-rose-500/35",
  slate: "bg-slate-500/12 text-slate-300 border-slate-500/35",
  indigo: "bg-indigo-500/12 text-indigo-300 border-indigo-500/35",
};

const DOT_MAP: Record<BadgeTone, string> = {
  emerald: "bg-emerald-400",
  cyan: "bg-cyan-400",
  amber: "bg-amber-400",
  orange: "bg-orange-400",
  rose: "bg-rose-400",
  slate: "bg-slate-400",
  indigo: "bg-indigo-400",
};

function resolveTone(value: string): BadgeTone {
  const norm = value.toLowerCase();
  if (
    [
      "healthy",
      "running",
      "active_agent",
      "completed",
      "approved",
      "low",
      "connected",
      "ok",
      "resolved",
      "true",
      "enabled",
      "executed",
    ].includes(norm)
  ) {
    return "emerald";
  }
  if (["executing", "validating", "received", "medium", "info", "cyan", "active"].includes(norm)) {
    return "cyan";
  }
  if (
    ["warning", "awaiting_approval", "pending", "pending_approval", "reconnecting"].includes(norm)
  ) {
    return "amber";
  }
  if (["high", "urgent", "degraded"].includes(norm)) {
    return "orange";
  }
  if (
    ["critical", "breakdown", "rejected", "failed", "expired", "error", "unreachable"].includes(
      norm,
    )
  ) {
    return "rose";
  }
  return "slate";
}

interface StatusBadgeProps {
  value: string;
  label?: string;
  tone?: BadgeTone;
  withDot?: boolean;
  className?: string;
}

export const StatusBadge: React.FC<StatusBadgeProps> = ({
  value,
  label,
  tone,
  withDot = true,
  className = "",
}) => {
  const resolved = tone ?? resolveTone(value);
  const raw = label ?? value.replace(/_/g, " ");
  const display = raw.charAt(0).toUpperCase() + raw.slice(1);
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-md border px-2.5 py-0.5 text-[12px] font-medium whitespace-nowrap ${TONE_MAP[resolved]} ${className}`}
    >
      {withDot && <span className={`h-1.5 w-1.5 rounded-full ${DOT_MAP[resolved]}`} />}
      {display}
    </span>
  );
};
