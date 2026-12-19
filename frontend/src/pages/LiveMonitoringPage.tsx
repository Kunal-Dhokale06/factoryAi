import React, { useEffect, useMemo, useState } from "react";
import { Play, RotateCcw, SlidersHorizontal, Square, Zap } from "lucide-react";
import {
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { LiveTrendPoint } from "../hooks/useFactoryData";
import { factoryApi } from "../services/api";
import type {
  EventType,
  FactoryEvent,
  MachineDetail,
  MachineSummary,
  SeverityLevel,
  SimulationStatus,
} from "../types/factory";
import { DetailModal } from "../components/DetailModal";
import { EmptyState } from "../components/EmptyState";
import { FilterBar } from "../components/FilterBar";
import { StatusBadge } from "../components/StatusBadge";
import { formatSensorName, formatSensorUnit } from "../utils/operatorFormatters";

interface LiveMonitoringPageProps {
  machines: MachineSummary[];
  events: FactoryEvent[];
  liveSeriesByMachine: Record<string, LiveTrendPoint[]>;
  simulationStatus: SimulationStatus | null;
  onRunAction: (label: string, fn: () => Promise<void>) => Promise<void>;
  onRefresh: () => Promise<void>;
}

const EVENT_TYPES_BY_MACHINE: Record<string, EventType[]> = {
  "M-101": ["temperature_anomaly", "excessive_vibration", "machine_breakdown"],
  "M-102": ["temperature_anomaly", "low_hydraulic_pressure", "excessive_vibration", "machine_breakdown"],
  "M-103": ["temperature_anomaly", "excessive_motor_load", "excessive_vibration", "machine_breakdown"],
  "M-104": ["temperature_anomaly", "abnormal_conveyor_speed", "excessive_vibration", "machine_breakdown"],
  "M-105": ["temperature_anomaly", "excessive_motor_load", "excessive_vibration", "machine_breakdown"],
};

export const LiveMonitoringPage: React.FC<LiveMonitoringPageProps> = ({
  machines,
  events,
  liveSeriesByMachine,
  simulationStatus,
  onRunAction,
  onRefresh,
}) => {
  const [statusFilter, setStatusFilter] = useState<"all" | "attention" | "healthy" | "offline">("all");
  const [selectedId, setSelectedId] = useState<string>("M-101");
  const [machineDetail, setMachineDetail] = useState<MachineDetail | null>(null);
  const [chartSensor, setChartSensor] = useState<string>("temperature");
  const [inspectorTab, setInspectorTab] = useState<"active" | "limits" | "snapshots">("active");
  const [faultModalOpen, setFaultModalOpen] = useState(false);
  const [faultType, setFaultType] = useState<EventType>("temperature_anomaly");
  const [faultSeverity, setFaultSeverity] = useState<SeverityLevel>("critical");

  const filteredMachines = useMemo(() => {
    if (statusFilter === "attention") {
      return machines.filter((m) => m.health_status === "warning" || m.health_status === "critical");
    }
    if (statusFilter === "healthy") {
      return machines.filter((m) => m.health_status === "healthy");
    }
    if (statusFilter === "offline") {
      return machines.filter((m) => m.health_status === "offline" || m.operating_status === "offline");
    }
    return machines;
  }, [machines, statusFilter]);

  const activeMachine = useMemo(
    () =>
      filteredMachines.find((m) => m.id === selectedId) ??
      filteredMachines[0] ??
      machines[0] ??
      null,
    [filteredMachines, machines, selectedId],
  );

  useEffect(() => {
    if (!activeMachine) return;
    let cancelled = false;
    factoryApi
      .getMachine(activeMachine.id)
      .then((detail) => {
        if (!cancelled) setMachineDetail(detail);
      })
      .catch(() => {
        if (!cancelled) setMachineDetail(null);
      });

    const allowed = EVENT_TYPES_BY_MACHINE[activeMachine.id] || ["temperature_anomaly"];
    if (!allowed.includes(faultType)) setFaultType(allowed[0]);

    const keys = Object.keys(activeMachine.latest_readings || {});
    if (keys.length > 0 && !keys.includes(chartSensor)) {
      setChartSensor(keys.includes("temperature") ? "temperature" : keys[0]);
    }
    return () => {
      cancelled = true;
    };
  }, [activeMachine?.id]);

  const series = activeMachine ? liveSeriesByMachine[activeMachine.id] || [] : [];

  const chartData = useMemo(() => {
    return series.map((pt) => {
      const value =
        chartSensor === "motor_temperature"
          ? pt.temperature
          : (pt[chartSensor as keyof LiveTrendPoint] as number | undefined);
      return {
        label: pt.label,
        value: typeof value === "number" ? Number(value.toFixed(2)) : null,
      };
    });
  }, [series, chartSensor]);

  const handleInjectFault = async () => {
    if (!activeMachine) return;
    await onRunAction(
      `Injected ${faultSeverity} ${faultType.replace(/_/g, " ")} on ${activeMachine.id}.`,
      async () => {
        await factoryApi.triggerEvent({
          machine_id: activeMachine.id,
          event_type: faultType,
          severity: faultSeverity,
        });
        await onRefresh();
      },
    );
    setFaultModalOpen(false);
  };

  if (machines.length === 0) {
    return (
      <EmptyState
        title="No machines loaded"
        description="Unable to load factory machines from the backend API."
        variant="error"
      />
    );
  }

  const attentionCount = machines.filter(
    (m) => m.health_status === "warning" || m.health_status === "critical",
  ).length;
  const healthyCount = machines.filter((m) => m.health_status === "healthy").length;
  const offlineCount = machines.filter(
    (m) => m.health_status === "offline" || m.operating_status === "offline",
  ).length;

  const activeEvents = activeMachine
    ? events.filter((ev) => ev.machine_id === activeMachine.id && ev.is_active)
    : [];

  return (
    <div className="flex flex-col gap-3 lg:flex-1 lg:min-h-0 lg:overflow-hidden">
      {/* Filter & Simulator Controls */}
      <div className="shrink-0">
        <FilterBar
          tabs={[
            { id: "all", label: "All Machines", count: machines.length },
            { id: "attention", label: "Needs Attention", count: attentionCount },
            { id: "healthy", label: "Healthy", count: healthyCount },
            { id: "offline", label: "Offline", count: offlineCount },
          ]}
          activeTab={statusFilter}
          onTabChange={(id) =>
            setStatusFilter(id as "all" | "attention" | "healthy" | "offline")
          }
          hasCustomFilters={statusFilter !== "all"}
          onReset={() => setStatusFilter("all")}
          rightSlot={
            <div className="flex flex-wrap items-center gap-2">
              <StatusBadge value={simulationStatus?.is_running ? "running" : "stopped"} />
              <button
                type="button"
                onClick={() =>
                  void onRunAction("Started factory simulator.", async () => {
                    await factoryApi.startSimulation();
                    await onRefresh();
                  })
                }
                disabled={simulationStatus?.is_running}
                className="inline-flex items-center gap-1 rounded-md border border-emerald-500/40 bg-emerald-500/15 px-3 py-1.5 text-[12px] font-medium text-emerald-200 hover:bg-emerald-500/25 disabled:opacity-40"
              >
                <Play className="h-3.5 w-3.5" />
                Start
              </button>
              <button
                type="button"
                onClick={() =>
                  void onRunAction("Paused factory simulator.", async () => {
                    await factoryApi.stopSimulation();
                    await onRefresh();
                  })
                }
                disabled={!simulationStatus?.is_running}
                className="inline-flex items-center gap-1 rounded-md border border-[#273244] bg-[#161D27] px-3 py-1.5 text-[12px] font-medium text-slate-200 hover:border-cyan-500/40 disabled:opacity-40"
              >
                <Square className="h-3.5 w-3.5" />
                Stop
              </button>
              <button
                type="button"
                onClick={() =>
                  void onRunAction("Reset machines to nominal baseline.", async () => {
                    await factoryApi.resetSimulation();
                    await onRefresh();
                  })
                }
                className="inline-flex items-center gap-1 rounded-md border border-[#273244] bg-[#161D27] px-3 py-1.5 text-[12px] font-medium text-slate-200 hover:border-cyan-500/40"
              >
                <RotateCcw className="h-3.5 w-3.5" />
                Reset
              </button>
              <button
                type="button"
                onClick={() => setFaultModalOpen(true)}
                className="inline-flex items-center gap-1 rounded-md border border-amber-500/40 bg-amber-500/15 px-3 py-1.5 text-[12px] font-semibold text-amber-200 hover:bg-amber-500/25"
              >
                <Zap className="h-3.5 w-3.5" />
                Simulate Fault
              </button>
            </div>
          }
        />
      </div>

      {/* 5-Machine Strip */}
      {filteredMachines.length === 0 ? (
        <EmptyState
          title="No machines match filter"
          description="Select All Machines to return to the full factory floor view."
        />
      ) : (
        <div className="shrink-0 grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-2.5">
          {filteredMachines.map((m) => {
            const selected = activeMachine?.id === m.id;
            const entries = Object.entries(m.latest_readings || {}).slice(0, 3);
            return (
              <button
                key={m.id}
                type="button"
                onClick={() => setSelectedId(m.id)}
                className={`rounded-lg border p-3.5 text-left transition-colors ${
                  selected
                    ? "border-cyan-500/70 bg-[#151C26]"
                    : m.health_status === "critical"
                      ? "border-rose-500/50 bg-[#11161D] hover:border-rose-400"
                      : m.health_status === "warning"
                        ? "border-amber-500/50 bg-[#11161D] hover:border-amber-400"
                        : "border-[#1F2733] bg-[#11161D] hover:border-[#2B3647]"
                }`}
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="font-mono text-[12px] font-semibold text-cyan-300">{m.id}</span>
                  <StatusBadge value={m.health_status} />
                </div>
                <p className="mt-1.5 text-[15px] font-semibold text-slate-100 truncate">{m.name}</p>
                <div className="mt-2 flex items-baseline justify-between border-b border-[#1F2733] pb-2">
                  <span className="text-[18px] font-semibold text-slate-50 tabular-nums">
                    {m.health_score.toFixed(0)}%
                  </span>
                  <span className="text-[12px] text-slate-400 tabular-nums">
                    {m.production_count} units
                  </span>
                </div>
                <div className="mt-2 space-y-1">
                  {entries.map(([key, val]) => (
                    <div key={key} className="flex items-center justify-between text-[13px]">
                      <span className="text-slate-400 truncate">{formatSensorName(key)}</span>
                      <span className="font-mono text-slate-100 tabular-nums">
                        {typeof val === "number" ? val.toFixed(1) : val} {formatSensorUnit(key)}
                      </span>
                    </div>
                  ))}
                </div>
              </button>
            );
          })}
        </div>
      )}

      {/* Focused Detail Workspace */}
      {activeMachine && (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-3 lg:flex-1 lg:min-h-0">
          {/* Live Telemetry Chart */}
          <div className="lg:col-span-7 flex flex-col min-h-[250px] lg:min-h-0 rounded-lg border border-[#1F2733] bg-[#11161D] p-4">
            <div className="shrink-0 flex flex-wrap items-center justify-between gap-2 mb-3">
              <div>
                <h2 className="text-[17px] font-semibold text-slate-100">
                  {activeMachine.name} ({activeMachine.id}) — Live Sensor Chart
                </h2>
                <p className="text-[12px] text-slate-400">
                  Last update: {new Date(activeMachine.updated_at).toLocaleTimeString()} · Operating{" "}
                  {activeMachine.operating_status}
                </p>
              </div>
              <div className="flex flex-wrap gap-1.5">
                {Object.keys(activeMachine.latest_readings || {}).map((key) => (
                  <button
                    key={key}
                    type="button"
                    onClick={() => setChartSensor(key)}
                    className={`rounded-md border px-2.5 py-1 text-[12px] font-medium ${
                      chartSensor === key
                        ? "border-cyan-500/45 bg-cyan-500/15 text-cyan-200"
                        : "border-[#1F2733] bg-[#0B0F14] text-slate-400 hover:text-slate-200"
                    }`}
                  >
                    {formatSensorName(key)}
                  </button>
                ))}
              </div>
            </div>

            <div className="flex-1 min-h-0 w-full">
              {chartData.length === 0 ? (
                <EmptyState
                  title="No live readings captured yet"
                  description="Start the simulator to stream live telemetry points for this machine."
                />
              ) : (
                <ResponsiveContainer width="100%" height="100%">
                  <LineChart data={chartData}>
                    <CartesianGrid stroke="#1F2733" strokeDasharray="3 3" />
                    <XAxis dataKey="label" stroke="#64748b" tick={{ fontSize: 11 }} />
                    <YAxis stroke="#64748b" tick={{ fontSize: 11 }} />
                    <Tooltip
                      contentStyle={{
                        backgroundColor: "#0E131A",
                        borderColor: "#273244",
                        fontSize: "12px",
                        borderRadius: "6px",
                      }}
                    />
                    <Line
                      type="monotone"
                      dataKey="value"
                      name={`${formatSensorName(chartSensor)} (${formatSensorUnit(chartSensor)})`}
                      stroke="#22d3ee"
                      strokeWidth={2.5}
                      dot={false}
                      isAnimationActive={false}
                    />
                  </LineChart>
                </ResponsiveContainer>
              )}
            </div>
          </div>

          {/* Active Issues / Threshold Limits / Recent Snapshots Tabs */}
          <div className="lg:col-span-5 flex flex-col min-h-[260px] lg:min-h-0 rounded-lg border border-[#1F2733] bg-[#11161D] p-4">
            <div className="shrink-0 flex items-center justify-between gap-2 border-b border-[#1F2733] pb-3">
              <div className="flex items-center gap-1.5">
                <button
                  type="button"
                  onClick={() => setInspectorTab("active")}
                  className={`rounded-md px-3 py-1.5 text-[13px] font-medium ${
                    inspectorTab === "active"
                      ? "bg-cyan-500/15 text-cyan-200 border border-cyan-500/40"
                      : "text-slate-400 hover:text-slate-200 border border-transparent"
                  }`}
                >
                  Active Faults ({activeEvents.length})
                </button>
                <button
                  type="button"
                  onClick={() => setInspectorTab("limits")}
                  className={`rounded-md px-3 py-1.5 text-[13px] font-medium ${
                    inspectorTab === "limits"
                      ? "bg-cyan-500/15 text-cyan-200 border border-cyan-500/40"
                      : "text-slate-400 hover:text-slate-200 border border-transparent"
                  }`}
                >
                  Safe Limits
                </button>
                <button
                  type="button"
                  onClick={() => setInspectorTab("snapshots")}
                  className={`rounded-md px-3 py-1.5 text-[13px] font-medium ${
                    inspectorTab === "snapshots"
                      ? "bg-cyan-500/15 text-cyan-200 border border-cyan-500/40"
                      : "text-slate-400 hover:text-slate-200 border border-transparent"
                  }`}
                >
                  Recent Values
                </button>
              </div>
              <SlidersHorizontal className="h-4 w-4 text-slate-500" />
            </div>

            <div className="mt-3 flex-1 min-h-0 overflow-y-auto pr-1">
              {inspectorTab === "active" && (
                <div className="space-y-2.5">
                  {activeEvents.length === 0 ? (
                    <EmptyState
                      title="No active faults on this machine"
                      description="All active sensors are operating inside configured limits."
                    />
                  ) : (
                    activeEvents.map((ev) => (
                      <div
                        key={ev.event_id}
                        className="rounded-md border border-[#1F2733] bg-[#0B0F14] p-3 space-y-1.5"
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="text-[14px] font-semibold text-slate-100">
                            {formatSensorName(ev.sensor_name)} anomaly
                          </span>
                          <StatusBadge value={ev.severity} />
                        </div>
                        <p className="text-[13px] text-slate-300">{ev.event_description}</p>
                        <p className="text-[12px] text-slate-400">
                          Observed: {ev.observed_value.toFixed(1)} {formatSensorUnit(ev.sensor_name)} ·{" "}
                          {new Date(ev.timestamp).toLocaleTimeString()}
                        </p>
                      </div>
                    ))
                  )}
                </div>
              )}

              {inspectorTab === "limits" && (
                <div>
                  {!machineDetail?.sensor_config ? (
                    <EmptyState
                      title="Threshold config loading"
                      description="Sensor ranges are fetched from the machine detail API."
                    />
                  ) : (
                    <table className="w-full text-left text-[13px]">
                      <thead>
                        <tr className="border-b border-[#1F2733] text-slate-400">
                          <th className="py-2 pr-2 font-medium">Sensor</th>
                          <th className="py-2 px-2 font-medium">Normal</th>
                          <th className="py-2 px-2 font-medium">Warning</th>
                          <th className="py-2 pl-2 font-medium">Critical</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-[#1F2733] font-mono text-[12px]">
                        {Object.entries(machineDetail.sensor_config).map(([name, cfg]) => (
                          <tr key={name}>
                            <td className="py-2 pr-2 font-sans text-[13px] text-slate-200">
                              {formatSensorName(name)}
                            </td>
                            <td className="py-2 px-2 text-slate-300">
                              {cfg.normal_min}–{cfg.normal_max} {cfg.unit}
                            </td>
                            <td className="py-2 px-2 text-amber-300">
                              {cfg.warning_low !== null ? `≤${cfg.warning_low} ` : ""}
                              {cfg.warning_high !== null ? `≥${cfg.warning_high}` : "-"}
                            </td>
                            <td className="py-2 pl-2 text-rose-300">
                              {cfg.critical_low !== null ? `≤${cfg.critical_low} ` : ""}
                              {cfg.critical_high !== null ? `≥${cfg.critical_high}` : "-"}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  )}
                </div>
              )}

              {inspectorTab === "snapshots" && (
                <div className="space-y-2">
                  {series.length === 0 ? (
                    <EmptyState
                      title="No recent snapshots"
                      description="Sensor snapshots appear once the simulator ticks."
                    />
                  ) : (
                    series
                      .slice(-10)
                      .reverse()
                      .map((pt, idx) => (
                        <div
                          key={`${pt.timestamp}-${idx}`}
                          className="flex items-center justify-between rounded-md border border-[#1F2733] bg-[#0B0F14] px-3 py-2 text-[13px]"
                        >
                          <span className="font-mono text-slate-400">{pt.label}</span>
                          <span className="font-mono text-slate-100">
                            Health {pt.health_score.toFixed(0)}% · Temp {pt.temperature?.toFixed(1) ?? "-"}°C
                          </span>
                        </div>
                      ))
                  )}
                </div>
              )}
            </div>
          </div>
        </div>
      )}

      {/* Controlled Fault Injection Modal */}
      <DetailModal
        open={faultModalOpen}
        title={`Simulate Abnormal Event — ${activeMachine?.name ?? ""} (${activeMachine?.id ?? ""})`}
        subtitle="Creates a controlled backend simulator fault to test AI monitoring, predictions, and operator approval."
        onClose={() => setFaultModalOpen(false)}
        maxWidthClass="max-w-lg"
      >
        <div className="space-y-4 text-[14px]">
          <div>
            <label className="block text-[13px] font-medium text-slate-300 mb-1.5">
              Abnormal Scenario
            </label>
            <select
              value={faultType}
              onChange={(e) => setFaultType(e.target.value as EventType)}
              className="w-full rounded-md border border-[#273244] bg-[#0B0F14] px-3 py-2 text-[14px] text-slate-100 focus:border-cyan-500 focus:outline-none"
            >
              {(EVENT_TYPES_BY_MACHINE[activeMachine?.id ?? "M-101"] || ["temperature_anomaly"]).map(
                (ev) => (
                  <option key={ev} value={ev}>
                    {ev.replace(/_/g, " ")}
                  </option>
                ),
              )}
            </select>
          </div>

          <div>
            <label className="block text-[13px] font-medium text-slate-300 mb-1.5">
              Severity Level
            </label>
            <select
              value={faultSeverity}
              onChange={(e) => setFaultSeverity(e.target.value as SeverityLevel)}
              className="w-full rounded-md border border-[#273244] bg-[#0B0F14] px-3 py-2 text-[14px] text-slate-100 focus:border-cyan-500 focus:outline-none"
            >
              <option value="warning">Warning</option>
              <option value="high">High</option>
              <option value="critical">Critical</option>
            </select>
          </div>

          <div className="flex items-center justify-end gap-2 pt-2">
            <button
              type="button"
              onClick={() => setFaultModalOpen(false)}
              className="rounded-md border border-[#273244] bg-[#161D27] px-4 py-2 text-[13px] font-medium text-slate-200 hover:text-white"
            >
              Cancel
            </button>
            <button
              type="button"
              onClick={() => void handleInjectFault()}
              className="rounded-md border border-amber-500/45 bg-amber-500/20 px-4 py-2 text-[13px] font-semibold text-amber-200 hover:bg-amber-500/30"
            >
              Trigger Simulated Event
            </button>
          </div>
        </div>
      </DetailModal>
    </div>
  );
};
