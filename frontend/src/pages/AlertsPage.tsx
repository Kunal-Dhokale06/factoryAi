import React, { useMemo, useState } from "react";
import { Info } from "lucide-react";
import type { FactoryEvent, MachineSummary, MonitoringFinding } from "../types/factory";
import { DetailModal } from "../components/DetailModal";
import { EmptyState } from "../components/EmptyState";
import { FilterBar } from "../components/FilterBar";
import { StatusBadge } from "../components/StatusBadge";
import {
  describeMonitoringFinding,
  formatActionPhrase,
  formatSensorName,
  formatSensorUnit,
  isDateWithinWindow,
} from "../utils/operatorFormatters";

interface AlertsPageProps {
  machines: MachineSummary[];
  events: FactoryEvent[];
  findings: MonitoringFinding[];
}

export const AlertsPage: React.FC<AlertsPageProps> = ({ machines, events, findings }) => {
  const [statusFilter, setStatusFilter] = useState<"active" | "resolved" | "all">("active");
  const [machineFilter, setMachineFilter] = useState<string>("all");
  const [severityFilter, setSeverityFilter] = useState<string>("all");
  const [dateWindow, setDateWindow] = useState<string>("all");
  const [searchQuery, setSearchQuery] = useState<string>("");
  const [inspectedFinding, setInspectedFinding] = useState<MonitoringFinding | null>(null);

  const machineMap = useMemo(() => {
    const map = new Map<string, MachineSummary>();
    machines.forEach((m) => map.set(m.id, m));
    return map;
  }, [machines]);

  const counts = useMemo(
    () => ({
      active: findings.filter((f) => f.status === "active").length,
      resolved: findings.filter((f) => f.status === "resolved").length,
      all: findings.length,
    }),
    [findings],
  );

  const filteredFindings = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    return findings.filter((f) => {
      if (statusFilter !== "all" && f.status !== statusFilter) return false;
      if (machineFilter !== "all" && f.machine_id !== machineFilter) return false;
      if (severityFilter !== "all" && f.severity !== severityFilter) return false;
      if (!isDateWithinWindow(f.last_observed_at || f.detection_timestamp, dateWindow))
        return false;
      if (
        q &&
        !f.machine_id.toLowerCase().includes(q) &&
        !f.explanation.toLowerCase().includes(q) &&
        !f.sensor_name.toLowerCase().includes(q)
      ) {
        return false;
      }
      return true;
    });
  }, [findings, statusFilter, machineFilter, severityFilter, dateWindow, searchQuery]);

  const filteredEvents = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    return events.filter((e) => {
      if (statusFilter === "active" && !e.is_active) return false;
      if (statusFilter === "resolved" && e.is_active) return false;
      if (machineFilter !== "all" && e.machine_id !== machineFilter) return false;
      if (severityFilter !== "all" && e.severity !== severityFilter) return false;
      if (!isDateWithinWindow(e.timestamp, dateWindow)) return false;
      if (
        q &&
        !e.machine_id.toLowerCase().includes(q) &&
        !e.event_description.toLowerCase().includes(q) &&
        !e.sensor_name.toLowerCase().includes(q)
      ) {
        return false;
      }
      return true;
    });
  }, [events, statusFilter, machineFilter, severityFilter, dateWindow, searchQuery]);

  return (
    <div className="flex flex-col gap-3 lg:flex-1 lg:min-h-0 lg:overflow-hidden">
      {/* Unified Active-First Filter Bar */}
      <div className="shrink-0">
        <FilterBar
          tabs={[
            { id: "active", label: "Active Only", count: counts.active },
            { id: "resolved", label: "Resolved", count: counts.resolved },
            { id: "all", label: "All Incidents", count: counts.all },
          ]}
          activeTab={statusFilter}
          onTabChange={(id) => setStatusFilter(id as "active" | "resolved" | "all")}
          machines={machines}
          machineFilter={machineFilter}
          onMachineChange={setMachineFilter}
          severityFilter={severityFilter}
          onSeverityChange={setSeverityFilter}
          dateWindow={dateWindow}
          onDateWindowChange={setDateWindow}
          searchQuery={searchQuery}
          onSearchChange={setSearchQuery}
          searchPlaceholder="Search alerts or sensor..."
          hasCustomFilters={
            statusFilter !== "active" ||
            machineFilter !== "all" ||
            severityFilter !== "all" ||
            dateWindow !== "all" ||
            searchQuery !== ""
          }
          onReset={() => {
            setStatusFilter("active");
            setMachineFilter("all");
            setSeverityFilter("all");
            setDateWindow("all");
            setSearchQuery("");
          }}
        />
      </div>

      {/* Main Single-Viewport Two-Column Layout */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-3 lg:flex-1 lg:min-h-0">
        {/* AI Monitoring Findings */}
        <div className="flex flex-col min-h-[260px] lg:min-h-0 rounded-lg border border-[#1F2733] bg-[#11161D] p-4">
          <div className="shrink-0 flex items-center justify-between border-b border-[#1F2733] pb-3 mb-3">
            <div>
              <h2 className="text-[17px] font-semibold text-slate-100">
                Detected Abnormalities ({filteredFindings.length})
              </h2>
              <p className="text-[12px] text-slate-400">
                Verified by the Monitoring Agent against machine thresholds
              </p>
            </div>
          </div>

          <div className="flex-1 min-h-0 overflow-y-auto space-y-2.5 pr-1">
            {filteredFindings.length === 0 ? (
              <EmptyState
                title={
                  statusFilter === "active"
                    ? "No active machine alerts"
                    : "No matching alerts found"
                }
                description={
                  statusFilter === "active"
                    ? "All resolved historical alerts are hidden by default. Select Resolved or All Incidents above to inspect history."
                    : "Try clearing or changing your search, severity, or machine filters."
                }
                action={
                  statusFilter === "active" && counts.all > 0 ? (
                    <button
                      type="button"
                      onClick={() => setStatusFilter("all")}
                      className="rounded-md border border-cyan-500/40 bg-cyan-500/15 px-3.5 py-1.5 text-[13px] font-medium text-cyan-200 hover:bg-cyan-500/25"
                    >
                      View Historical Alerts ({counts.all})
                    </button>
                  ) : undefined
                }
              />
            ) : (
              filteredFindings.map((f) => (
                <div
                  key={f.anomaly_id}
                  className="rounded-md border border-[#1F2733] bg-[#0B0F14] p-3.5 space-y-2"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="text-[14px] font-semibold text-slate-100">
                      {f.machine_name} ({f.machine_id}) · {formatSensorName(f.sensor_name)}
                    </span>
                    <div className="flex items-center gap-1.5">
                      <StatusBadge value={f.severity} />
                      <StatusBadge value={f.status} />
                    </div>
                  </div>
                  <p className="text-[14px] text-slate-200">
                    {describeMonitoringFinding(f, machineMap)}
                  </p>
                  <p className="text-[13px] text-slate-400">
                    Recommended check: {f.recommended_next_investigation}
                  </p>
                  <div className="flex flex-wrap items-center justify-between gap-2 pt-1 text-[12px] text-slate-400">
                    <span>
                      Reading: {f.observed_value.toFixed(1)} {formatSensorUnit(f.sensor_name)} ·
                      Repeated {f.occurrence_count}x
                    </span>
                    <button
                      type="button"
                      onClick={() => setInspectedFinding(f)}
                      className="inline-flex items-center gap-1 text-cyan-300 hover:text-cyan-200 font-medium"
                    >
                      <Info className="h-3.5 w-3.5" />
                      Technical Details
                    </button>
                  </div>
                </div>
              ))
            )}
          </div>
        </div>

        {/* Raw Factory Simulator Events */}
        <div className="flex flex-col min-h-[260px] lg:min-h-0 rounded-lg border border-[#1F2733] bg-[#11161D] p-4">
          <div className="shrink-0 flex items-center justify-between border-b border-[#1F2733] pb-3 mb-3">
            <div>
              <h2 className="text-[17px] font-semibold text-slate-100">
                Factory Fault Events ({filteredEvents.length})
              </h2>
              <p className="text-[12px] text-slate-400">
                Threshold excursions and manual simulation faults from the floor
              </p>
            </div>
          </div>

          <div className="flex-1 min-h-0 overflow-y-auto space-y-2.5 pr-1">
            {filteredEvents.length === 0 ? (
              <EmptyState
                title={
                  statusFilter === "active"
                    ? "No active fault events"
                    : "No matching factory events"
                }
                description="Triggered or threshold-breaching factory events appear here when active."
              />
            ) : (
              filteredEvents.map((ev) => (
                <div
                  key={ev.event_id}
                  className="rounded-md border border-[#1F2733] bg-[#0B0F14] p-3.5 space-y-1.5"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="text-[14px] font-semibold text-slate-100">
                      {ev.machine_id} · {formatActionPhrase(ev.event_type)}
                    </span>
                    <div className="flex items-center gap-1.5">
                      <StatusBadge value={ev.severity} />
                      <StatusBadge value={ev.is_active ? "active" : "resolved"} />
                    </div>
                  </div>
                  <p className="text-[13px] text-slate-300">{ev.event_description}</p>
                  <div className="flex items-center justify-between text-[12px] text-slate-400 pt-1">
                    <span>
                      {formatSensorName(ev.sensor_name)}: {ev.observed_value.toFixed(1)}{" "}
                      {formatSensorUnit(ev.sensor_name)}
                    </span>
                    <span>{new Date(ev.timestamp).toLocaleString()}</span>
                  </div>
                </div>
              ))
            )}
          </div>
        </div>
      </div>

      {/* Progressive Disclosure Modal */}
      <DetailModal
        open={inspectedFinding !== null}
        title={`Technical Alert Details — ${inspectedFinding?.machine_id ?? ""}`}
        subtitle={inspectedFinding?.anomaly_id}
        onClose={() => setInspectedFinding(null)}
        maxWidthClass="max-w-xl"
      >
        {inspectedFinding && (
          <div className="space-y-3 text-[13px]">
            <div className="rounded-md border border-[#1F2733] bg-[#0B0F14] p-3.5 space-y-1.5">
              <p className="text-slate-400">Rule Explanation</p>
              <p className="text-slate-100">{inspectedFinding.explanation}</p>
            </div>
            <div className="grid grid-cols-2 gap-2.5">
              <div className="rounded-md border border-[#1F2733] bg-[#0B0F14] p-3">
                <p className="text-slate-400">Confidence (Rule-Based)</p>
                <p className="mt-0.5 font-mono text-[15px] font-semibold text-slate-100">
                  {(inspectedFinding.confidence_score * 100).toFixed(0)}% ({inspectedFinding.confidence_method})
                </p>
              </div>
              <div className="rounded-md border border-[#1F2733] bg-[#0B0F14] p-3">
                <p className="text-slate-400">Expected Operating Range</p>
                <p className="mt-0.5 font-mono text-[13px] font-semibold text-slate-100">
                  {Object.entries(inspectedFinding.expected_operating_range || {})
                    .map(([k, v]) => `${k}: ${String(v)}`)
                    .join(" · ") || "Configured nominal bounds"}
                </p>
              </div>
            </div>
            <div className="rounded-md border border-[#1F2733] bg-[#0B0F14] p-3 font-mono text-[12px] text-slate-400">
              First Detected: {new Date(inspectedFinding.detection_timestamp).toLocaleString()}
              <br />
              Last Observed: {new Date(inspectedFinding.last_observed_at).toLocaleString()}
            </div>
          </div>
        )}
      </DetailModal>
    </div>
  );
};
