import React, { useMemo, useState } from "react";
import { Info, RefreshCw, Table2, Wrench } from "lucide-react";
import { factoryApi } from "../services/api";
import type {
  MachineSummary,
  MaintenanceRecommendation,
  PredictiveAssessment,
  SensorTrendIndicator,
} from "../types/factory";
import { DetailModal } from "../components/DetailModal";
import { EmptyState } from "../components/EmptyState";
import { FilterBar } from "../components/FilterBar";
import { StatusBadge } from "../components/StatusBadge";
import {
  formatActionPhrase,
  formatRiskLabel,
  formatSensorName,
  isDateWithinWindow,
} from "../utils/operatorFormatters";

interface PredictiveMaintenancePageProps {
  machines: MachineSummary[];
  assessments: PredictiveAssessment[];
  recommendations: MaintenanceRecommendation[];
  onRunAction: (label: string, fn: () => Promise<void>) => Promise<void>;
  onRefresh: () => Promise<void>;
}

const RISK_ORDER: Record<string, number> = {
  critical: 0,
  high: 1,
  medium: 2,
  low: 3,
};

export const PredictiveMaintenancePage: React.FC<PredictiveMaintenancePageProps> = ({
  machines,
  assessments,
  recommendations,
  onRunAction,
  onRefresh,
}) => {
  const [filterMode, setFilterMode] = useState<"elevated" | "all" | "historical">("elevated");
  const [machineFilter, setMachineFilter] = useState<string>("all");
  const [dateWindow, setDateWindow] = useState<string>("all");
  const [selectedMachineId, setSelectedMachineId] = useState<string>("M-101");
  const [trendsModalOpen, setTrendsModalOpen] = useState<boolean>(false);

  const latestByMachine = useMemo(() => {
    const map: Record<string, PredictiveAssessment> = {};
    assessments.forEach((a) => {
      if (!map[a.machine_id]) map[a.machine_id] = a;
    });
    return map;
  }, [assessments]);

  const prioritizedMachines = useMemo(() => {
    return [...machines]
      .filter((m) => machineFilter === "all" || m.id === machineFilter)
      .filter((m) => {
        if (filterMode !== "elevated") return true;
        const level = latestByMachine[m.id]?.risk_level ?? "low";
        return level !== "low";
      })
      .sort((a, b) => {
        const ra = RISK_ORDER[latestByMachine[a.id]?.risk_level ?? "low"] ?? 3;
        const rb = RISK_ORDER[latestByMachine[b.id]?.risk_level ?? "low"] ?? 3;
        return ra - rb;
      });
  }, [machines, machineFilter, filterMode, latestByMachine]);

  const elevatedCount = useMemo(
    () =>
      machines.filter((m) => {
        const level = latestByMachine[m.id]?.risk_level ?? "low";
        return level !== "low";
      }).length,
    [machines, latestByMachine],
  );

  const filteredAssessments = useMemo(() => {
    return assessments.filter((a) => {
      if (machineFilter !== "all" && a.machine_id !== machineFilter) return false;
      if (!isDateWithinWindow(a.prediction_timestamp, dateWindow)) return false;
      if (filterMode === "elevated") return a.risk_level !== "low";
      return true;
    });
  }, [assessments, machineFilter, dateWindow, filterMode]);

  const activeAssessment = useMemo(() => {
    if (filterMode === "historical") {
      return (
        filteredAssessments.find((a) => a.machine_id === selectedMachineId) ??
        filteredAssessments[0] ??
        null
      );
    }
    return (
      latestByMachine[selectedMachineId] ??
      (prioritizedMachines[0] ? latestByMachine[prioritizedMachines[0].id] : undefined) ??
      assessments[0] ??
      null
    );
  }, [filterMode, filteredAssessments, latestByMachine, selectedMachineId, prioritizedMachines, assessments]);

  const filteredRecommendations = useMemo(() => {
    return recommendations.filter((r) => {
      if (machineFilter !== "all" && r.machine_id !== machineFilter) return false;
      if (!isDateWithinWindow(r.created_at, dateWindow)) return false;
      if (filterMode === "elevated") return r.risk_level !== "low";
      return true;
    });
  }, [recommendations, machineFilter, dateWindow, filterMode]);

  const trendRows = useMemo<SensorTrendIndicator[]>(() => {
    if (!activeAssessment?.supporting_sensor_evidence) return [];
    const ev = activeAssessment.supporting_sensor_evidence;
    if (Array.isArray((ev as { sensor_trends?: unknown[] }).sensor_trends)) {
      return (ev as { sensor_trends: SensorTrendIndicator[] }).sensor_trends;
    }
    return Object.values(ev).filter(
      (item): item is SensorTrendIndicator =>
        typeof item === "object" && item !== null && "sensor_name" in item,
    );
  }, [activeAssessment]);

  return (
    <div className="flex flex-col gap-3 lg:flex-1 lg:min-h-0 lg:overflow-hidden">
      {/* Compact Methodology Disclaimer */}
      <div className="shrink-0 flex flex-wrap items-center justify-between gap-2 rounded-lg border border-cyan-500/25 bg-cyan-950/15 px-4 py-2.5 text-[13px] text-slate-300">
        <div className="flex items-center gap-2.5">
          <Info className="h-4 w-4 text-cyan-400 shrink-0" />
          <span>
            Heuristic risk scores (0–100) combine sensor trends and repeated alerts — not exact ML failure probabilities.
          </span>
        </div>
        {trendRows.length > 0 && (
          <button
            type="button"
            onClick={() => setTrendsModalOpen(true)}
            className="inline-flex items-center gap-1.5 rounded-md border border-[#273244] bg-[#161D27] px-3 py-1 text-[12px] font-medium text-cyan-200 hover:border-cyan-500/45"
          >
            <Table2 className="h-3.5 w-3.5" />
            Full Sensor Trend Table
          </button>
        )}
      </div>

      {/* Active-First Filter Bar */}
      <div className="shrink-0">
        <FilterBar
          tabs={[
            { id: "elevated", label: "Elevated Risk", count: elevatedCount },
            { id: "all", label: "All Machines", count: machines.length },
            { id: "historical", label: "Assessment History", count: filteredAssessments.length },
          ]}
          activeTab={filterMode}
          onTabChange={(id) => setFilterMode(id as "elevated" | "all" | "historical")}
          machines={machines}
          machineFilter={machineFilter}
          onMachineChange={(id) => {
            setMachineFilter(id);
            if (id !== "all") setSelectedMachineId(id);
          }}
          dateWindow={dateWindow}
          onDateWindowChange={setDateWindow}
          hasCustomFilters={
            filterMode !== "elevated" || machineFilter !== "all" || dateWindow !== "all"
          }
          onReset={() => {
            setFilterMode("elevated");
            setMachineFilter("all");
            setDateWindow("all");
          }}
        />
      </div>

      {/* Priority-Sorted Machine Risk Cards */}
      {prioritizedMachines.length === 0 ? (
        <div className="shrink-0">
          <EmptyState
            title="No elevated-risk machines right now"
            description="All monitored machines are currently assessed as Low risk. Switch to All Machines to inspect nominal risk scores."
            action={
              <button
                type="button"
                onClick={() => setFilterMode("all")}
                className="rounded-md border border-cyan-500/40 bg-cyan-500/15 px-3.5 py-1.5 text-[13px] font-medium text-cyan-200 hover:bg-cyan-500/25"
              >
                Show All 5 Machines
              </button>
            }
          />
        </div>
      ) : (
        <div className="shrink-0 grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-2.5">
          {prioritizedMachines.map((m) => {
            const assessment = latestByMachine[m.id];
            const score = assessment?.failure_risk_score ?? 0;
            const level = assessment?.risk_level ?? "low";
            const selected = (activeAssessment?.machine_id || selectedMachineId) === m.id;
            const barColor =
              level === "critical"
                ? "bg-rose-500"
                : level === "high"
                  ? "bg-orange-500"
                  : level === "medium"
                    ? "bg-amber-500"
                    : "bg-emerald-500";

            return (
              <div
                key={m.id}
                onClick={() => setSelectedMachineId(m.id)}
                role="button"
                tabIndex={0}
                onKeyDown={(e) => {
                  if (e.key === "Enter" || e.key === " ") setSelectedMachineId(m.id);
                }}
                className={`rounded-lg border p-3.5 bg-[#11161D] cursor-pointer transition-colors ${
                  selected
                    ? "border-cyan-500/65 bg-[#151C26]"
                    : "border-[#1F2733] hover:border-[#2B3647]"
                }`}
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="font-mono text-[12px] font-semibold text-cyan-300">{m.id}</span>
                  <StatusBadge
                    value={assessment ? level : "unassessed"}
                    label={assessment ? formatRiskLabel(level) : "No evaluation"}
                    tone={assessment ? undefined : "slate"}
                  />
                </div>
                <p className="mt-1.5 text-[15px] font-semibold text-slate-100 truncate">{m.name}</p>
                <div className="mt-2.5 flex items-baseline justify-between">
                  <span className="text-[12px] text-slate-400">Risk Index</span>
                  <span className="text-[18px] font-semibold text-slate-50 tabular-nums">
                    {assessment ? `${score.toFixed(0)}/100` : "—"}
                  </span>
                </div>
                <div className="mt-1.5 h-1.5 w-full rounded-full bg-[#1F2733] overflow-hidden">
                  <div
                    className={`h-full rounded-full ${barColor}`}
                    style={{ width: `${Math.min(100, Math.max(0, score))}%` }}
                  />
                </div>
                <button
                  type="button"
                  onClick={(e) => {
                    e.stopPropagation();
                    setSelectedMachineId(m.id);
                    void onRunAction(`Evaluated predictive risk for ${m.id}.`, async () => {
                      await factoryApi.getMachineRisk(m.id, true);
                      await onRefresh();
                    });
                  }}
                  className="mt-3 inline-flex w-full items-center justify-center gap-1.5 rounded-md border border-[#273244] bg-[#0B0F14] px-2.5 py-1.5 text-[12px] font-medium text-slate-200 hover:border-cyan-500/45"
                >
                  <RefreshCw className="h-3 w-3" />
                  Re-evaluate Risk
                </button>
              </div>
            );
          })}
        </div>
      )}

      {/* Detail Split: Patterns & Evidence + Maintenance Recommendations */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-3 lg:flex-1 lg:min-h-0">
        {/* Left 7 cols: Active Assessment / Historical List */}
        <div className="lg:col-span-7 flex flex-col min-h-[240px] lg:min-h-0 rounded-lg border border-[#1F2733] bg-[#11161D] p-4">
          {!activeAssessment ? (
            <EmptyState
              title="No assessment selected"
              description="Click Re-evaluate Risk on any machine to inspect failure patterns and sensor trends."
            />
          ) : (
            <div className="flex flex-col min-h-0 flex-1">
              <div className="shrink-0 flex flex-wrap items-center justify-between gap-2 border-b border-[#1F2733] pb-3">
                <div>
                  <div className="flex items-center gap-2">
                    <h2 className="text-[18px] font-semibold text-slate-50">
                      {activeAssessment.machine_name} ({activeAssessment.machine_id})
                    </h2>
                    <StatusBadge
                      value={activeAssessment.risk_level}
                      label={formatRiskLabel(activeAssessment.risk_level)}
                    />
                  </div>
                  <p className="mt-0.5 text-[13px] text-slate-400">
                    Focus: {formatActionPhrase(activeAssessment.potential_failure_category)} ·{" "}
                    {activeAssessment.analysis_window_minutes} min window
                  </p>
                </div>
                <span className="text-[22px] font-semibold text-slate-50 tabular-nums">
                  {activeAssessment.failure_risk_score.toFixed(0)} / 100
                </span>
              </div>

              <div className="mt-3 flex-1 min-h-0 overflow-y-auto space-y-3 pr-1">
                <p className="text-[14px] text-slate-200 leading-relaxed">
                  {activeAssessment.explanation}
                </p>

                <div>
                  <h3 className="text-[14px] font-semibold text-slate-100 mb-2">
                    Detected Risk Patterns ({activeAssessment.patterns.length})
                  </h3>
                  {activeAssessment.patterns.length === 0 ? (
                    <p className="rounded-md border border-[#1F2733] bg-[#0B0F14] p-3 text-[13px] text-slate-400">
                      No adverse multi-sensor patterns detected in this window.
                    </p>
                  ) : (
                    <div className="space-y-2">
                      {activeAssessment.patterns.map((p) => (
                        <div
                          key={p.id}
                          className="rounded-md border border-[#1F2733] bg-[#0B0F14] p-3"
                        >
                          <div className="flex items-center justify-between gap-2">
                            <span className="text-[14px] font-semibold text-amber-200">
                              {formatActionPhrase(p.pattern_type)}
                            </span>
                            <StatusBadge value={p.severity_signal} />
                          </div>
                          <p className="mt-1 text-[13px] text-slate-300">{p.explanation}</p>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              </div>
            </div>
          )}
        </div>

        {/* Right 5 cols: Maintenance Recommendations */}
        <div className="lg:col-span-5 flex flex-col min-h-[240px] lg:min-h-0 rounded-lg border border-[#1F2733] bg-[#11161D] p-4">
          <div className="shrink-0 flex items-center justify-between border-b border-[#1F2733] pb-3 mb-3">
            <div className="flex items-center gap-2">
              <Wrench className="h-4 w-4 text-cyan-400" />
              <h2 className="text-[16px] font-semibold text-slate-100">
                Maintenance Recommendations ({filteredRecommendations.length})
              </h2>
            </div>
          </div>

          <div className="flex-1 min-h-0 overflow-y-auto space-y-2.5 pr-1">
            {filteredRecommendations.length === 0 ? (
              <EmptyState
                title="No maintenance actions recommended"
                description={
                  filterMode === "elevated"
                    ? "Low-risk routine recommendations are filtered out. Switch to All Machines to inspect every record."
                    : "Recommendations appear when elevated failure risk or repeated anomalies occur."
                }
              />
            ) : (
              filteredRecommendations.map((rec) => (
                <div
                  key={rec.recommendation_id}
                  className="rounded-md border border-[#1F2733] bg-[#0B0F14] p-3 space-y-1.5"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-mono text-[13px] font-semibold text-cyan-300">
                      {rec.machine_id} · {formatActionPhrase(rec.potential_failure)}
                    </span>
                    <StatusBadge value={rec.priority} />
                  </div>
                  <p className="text-[14px] font-semibold text-slate-100">
                    {rec.recommended_maintenance_action}
                  </p>
                  <p className="text-[13px] text-slate-400">{rec.reason}</p>
                  <div className="flex items-center justify-between text-[12px] text-slate-500 pt-1">
                    <span>Urgency: {formatActionPhrase(rec.suggested_inspection_urgency)}</span>
                    <span>{new Date(rec.created_at).toLocaleString()}</span>
                  </div>
                </div>
              ))
            )}
          </div>
        </div>
      </div>

      {/* Progressive Disclosure: Full Sensor Trends Table Modal */}
      <DetailModal
        open={trendsModalOpen}
        title={`Sensor Trend Analysis — ${activeAssessment?.machine_name ?? ""}`}
        subtitle="Calculated rate-of-change and average values used for heuristic risk scoring."
        onClose={() => setTrendsModalOpen(false)}
      >
        <table className="w-full text-left text-[13px]">
          <thead>
            <tr className="border-b border-[#1F2733] text-slate-400">
              <th className="py-2 pr-3 font-medium">Sensor</th>
              <th className="py-2 px-3 font-medium">Current</th>
              <th className="py-2 px-3 font-medium">Historical Avg</th>
              <th className="py-2 px-3 font-medium">Rate / min</th>
              <th className="py-2 pl-3 font-medium">Trend</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-[#1F2733] font-mono">
            {trendRows.map((tr) => (
              <tr key={tr.sensor_name}>
                <td className="py-2 pr-3 font-sans text-slate-100">
                  {formatSensorName(tr.sensor_name)}
                </td>
                <td className="py-2 px-3 text-cyan-300">{tr.current_value.toFixed(2)}</td>
                <td className="py-2 px-3 text-slate-400">{tr.historical_avg.toFixed(2)}</td>
                <td className="py-2 px-3 text-slate-200">
                  {tr.rate_of_change_per_min.toFixed(2)}
                </td>
                <td className="py-2 pl-3">
                  <StatusBadge
                    value={tr.recent_trend}
                    tone={
                      tr.recent_trend === "increasing" || tr.recent_trend === "volatile"
                        ? "amber"
                        : "slate"
                    }
                  />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </DetailModal>
    </div>
  );
};
