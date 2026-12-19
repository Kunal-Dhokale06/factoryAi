import React from "react";
import type { LucideIcon } from "lucide-react";

interface KpiCardProps {
  title: string;
  value: string | number;
  subtitle?: string;
  icon: LucideIcon;
  accent?: "cyan" | "emerald" | "amber" | "rose" | "slate";
  loading?: boolean;
  onClick?: () => void;
}

const ACCENT_STYLES = {
  cyan: "text-cyan-300 bg-cyan-500/12 border-cyan-500/25",
  emerald: "text-emerald-300 bg-emerald-500/12 border-emerald-500/25",
  amber: "text-amber-300 bg-amber-500/12 border-amber-500/25",
  rose: "text-rose-300 bg-rose-500/12 border-rose-500/25",
  slate: "text-slate-300 bg-slate-500/12 border-slate-500/25",
};

export const KpiCard: React.FC<KpiCardProps> = ({
  title,
  value,
  subtitle,
  icon: Icon,
  accent = "cyan",
  loading = false,
  onClick,
}) => {
  const Tag = onClick ? "button" : "div";
  return (
    <Tag
      type={onClick ? "button" : undefined}
      onClick={onClick}
      className={`w-full text-left rounded-lg border border-[#1F2733] bg-[#11161D] px-4 py-3 transition-colors ${
        onClick ? "hover:border-cyan-500/45 hover:bg-[#151C26] cursor-pointer" : ""
      }`}
    >
      <div className="flex items-start justify-between gap-2.5">
        <div className="min-w-0">
          <p className="text-[12px] font-medium text-slate-400 truncate">{title}</p>
          {loading ? (
            <div className="mt-1.5 h-7 w-16 animate-pulse rounded bg-[#1F2733]" />
          ) : (
            <p className="mt-1 text-[24px] leading-[1.15] font-semibold tracking-tight text-slate-50 tabular-nums">
              {value}
            </p>
          )}
          {subtitle && (
            <p className="mt-1 text-[12px] text-slate-400 truncate">{subtitle}</p>
          )}
        </div>
        <div className={`shrink-0 rounded-md border p-2 ${ACCENT_STYLES[accent]}`}>
          <Icon className="h-4 w-4" />
        </div>
      </div>
    </Tag>
  );
};
