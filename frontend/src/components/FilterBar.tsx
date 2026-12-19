import React from "react";
import { RotateCcw, Search } from "lucide-react";
import type { MachineSummary } from "../types/factory";

export interface FilterTabOption {
  id: string;
  label: string;
  count?: number;
}

export interface FilterBarProps {
  tabs: FilterTabOption[];
  activeTab: string;
  onTabChange: (id: string) => void;
  machines?: MachineSummary[];
  machineFilter?: string;
  onMachineChange?: (machineId: string) => void;
  severityFilter?: string;
  onSeverityChange?: (severity: string) => void;
  dateWindow?: string;
  onDateWindowChange?: (windowId: string) => void;
  searchQuery?: string;
  onSearchChange?: (query: string) => void;
  searchPlaceholder?: string;
  onReset?: () => void;
  hasCustomFilters?: boolean;
  rightSlot?: React.ReactNode;
}

export const FilterBar: React.FC<FilterBarProps> = ({
  tabs,
  activeTab,
  onTabChange,
  machines,
  machineFilter,
  onMachineChange,
  severityFilter,
  onSeverityChange,
  dateWindow,
  onDateWindowChange,
  searchQuery,
  onSearchChange,
  searchPlaceholder = "Search machine or description...",
  onReset,
  hasCustomFilters = false,
  rightSlot,
}) => {
  return (
    <div className="flex flex-wrap items-center justify-between gap-2.5 rounded-lg border border-[#1F2733] bg-[#11161D] px-3.5 py-2.5">
      {/* Primary Active-First Filter Tabs */}
      <div className="flex flex-wrap items-center gap-1.5" role="tablist" aria-label="View filters">
        {tabs.map((tab) => {
          const selected = activeTab === tab.id;
          return (
            <button
              key={tab.id}
              type="button"
              role="tab"
              aria-selected={selected}
              onClick={() => onTabChange(tab.id)}
              className={`inline-flex items-center gap-1.5 rounded-md border px-3 py-1.5 text-[13px] font-medium transition-colors ${
                selected
                  ? "border-cyan-500/45 bg-cyan-500/15 text-cyan-200"
                  : "border-[#1F2733] bg-[#0B0F14] text-slate-400 hover:border-[#2B3647] hover:text-slate-200"
              }`}
            >
              <span>{tab.label}</span>
              {tab.count !== undefined && (
                <span
                  className={`rounded px-1.5 py-0.5 text-[11px] font-mono tabular-nums ${
                    selected
                      ? "bg-cyan-500/20 text-cyan-100"
                      : "bg-[#171D26] text-slate-400"
                  }`}
                >
                  {tab.count}
                </span>
              )}
            </button>
          );
        })}
      </div>

      {/* Secondary Controls */}
      <div className="flex flex-wrap items-center gap-2">
        {onSearchChange !== undefined && (
          <div className="relative">
            <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-slate-500" />
            <input
              type="search"
              value={searchQuery ?? ""}
              onChange={(e) => onSearchChange(e.target.value)}
              placeholder={searchPlaceholder}
              aria-label={searchPlaceholder}
              className="w-48 sm:w-56 rounded-md border border-[#273244] bg-[#0B0F14] pl-8 pr-3 py-1.5 text-[13px] text-slate-100 placeholder:text-slate-500 focus:border-cyan-500 focus:outline-none"
            />
          </div>
        )}

        {machines && onMachineChange && (
          <select
            value={machineFilter ?? "all"}
            onChange={(e) => onMachineChange(e.target.value)}
            aria-label="Filter by machine"
            className="rounded-md border border-[#273244] bg-[#0B0F14] px-2.5 py-1.5 text-[13px] text-slate-200 focus:border-cyan-500 focus:outline-none"
          >
            <option value="all">All Machines</option>
            {machines.map((m) => (
              <option key={m.id} value={m.id}>
                {m.id} — {m.name}
              </option>
            ))}
          </select>
        )}

        {onSeverityChange && (
          <select
            value={severityFilter ?? "all"}
            onChange={(e) => onSeverityChange(e.target.value)}
            aria-label="Filter by severity"
            className="rounded-md border border-[#273244] bg-[#0B0F14] px-2.5 py-1.5 text-[13px] text-slate-200 focus:border-cyan-500 focus:outline-none"
          >
            <option value="all">All Severities</option>
            <option value="critical">Critical Only</option>
            <option value="high">High Only</option>
            <option value="warning">Warning Only</option>
          </select>
        )}

        {onDateWindowChange && (
          <select
            value={dateWindow ?? "all"}
            onChange={(e) => onDateWindowChange(e.target.value)}
            aria-label="Filter by time range"
            className="rounded-md border border-[#273244] bg-[#0B0F14] px-2.5 py-1.5 text-[13px] text-slate-200 focus:border-cyan-500 focus:outline-none"
          >
            <option value="all">All Time</option>
            <option value="1h">Last 1 Hour</option>
            <option value="24h">Last 24 Hours</option>
            <option value="7d">Last 7 Days</option>
          </select>
        )}

        {hasCustomFilters && onReset && (
          <button
            type="button"
            onClick={onReset}
            className="inline-flex items-center gap-1 rounded-md border border-[#273244] bg-[#161D27] px-2.5 py-1.5 text-[12px] font-medium text-slate-300 hover:text-white"
            title="Reset to default active filter"
          >
            <RotateCcw className="h-3.5 w-3.5" />
            Reset
          </button>
        )}

        {rightSlot}
      </div>
    </div>
  );
};
