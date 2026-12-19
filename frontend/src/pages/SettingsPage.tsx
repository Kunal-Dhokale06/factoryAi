import React, { useEffect, useState } from "react";
import { Bot, Cpu, Database, Scale, Server, SlidersHorizontal } from "lucide-react";
import type { WsConnectionState } from "../hooks/useFactoryWebSocket";
import { API_BASE_URL, WS_FACTORY_URL, factoryApi } from "../services/api";
import type {
  DecisionAgentStatus,
  DecisionRulesResponse,
  HealthCheckResponse,
  MachineDetail,
  MachineSummary,
  MonitoringAgentStatus,
  NemotronReasoningOutput,
  NvidiaStatusResponse,
  OrchestrationAgentStatus,
  PredictiveAgentStatus,
} from "../types/factory";
import { FilterBar } from "../components/FilterBar";
import { NvidiaStatusPanel } from "../components/NvidiaStatusPanel";
import { StatusBadge } from "../components/StatusBadge";
import { formatSensorName } from "../utils/operatorFormatters";

interface SettingsPageProps {
  health: HealthCheckResponse | null;
  wsState: WsConnectionState;
  machines: MachineSummary[];
  monitoringStatus?: MonitoringAgentStatus | null;
  predictiveStatus?: PredictiveAgentStatus | null;
  decisionStatus?: DecisionAgentStatus | null;
  orchestrationStatus: OrchestrationAgentStatus | null;
  decisionRules: DecisionRulesResponse | null;
  nvidiaStatus: NvidiaStatusResponse | null;
  lastInferenceResult: NemotronReasoningOutput | null;
  lastInferenceError: string | null;
  onProbeNvidia: () => Promise<void>;
}

type SettingsGroup = "general" | "thresholds" | "agents" | "nvidia";

export const SettingsPage: React.FC<SettingsPageProps> = ({
  health,
  wsState,
  machines,
  monitoringStatus,
  predictiveStatus,
  decisionStatus,
  orchestrationStatus,
  decisionRules,
  nvidiaStatus,
  lastInferenceResult,
  lastInferenceError,
  onProbeNvidia,
}) => {
  const [activeGroup, setActiveGroup] = useState<SettingsGroup>("general");
  const [selectedMachineId, setSelectedMachineId] = useState<string>(machines[0]?.id || "M-101");
  const [machineDetail, setMachineDetail] = useState<MachineDetail | null>(null);

  useEffect(() => {
    if (activeGroup !== "thresholds" || !selectedMachineId) return;
    let cancelled = false;
    factoryApi
      .getMachine(selectedMachineId)
      .then((detail) => {
        if (!cancelled) setMachineDetail(detail);
      })
      .catch(() => {
        if (!cancelled) setMachineDetail(null);
      });
    return () => {
      cancelled = true;
    };
  }, [activeGroup, selectedMachineId]);

  return (
    <div className="flex flex-col gap-3 lg:flex-1 lg:min-h-0 lg:overflow-hidden">
      {/* Clean Settings Navigation Bar */}
      <div className="shrink-0">
        <FilterBar
          tabs={[
            { id: "general", label: "General & Connections" },
            { id: "thresholds", label: "Factory & Sensor Thresholds" },
            { id: "agents", label: "AI Agents & Business Rules" },
            { id: "nvidia", label: "NVIDIA Integration" },
          ]}
          activeTab={activeGroup}
          onTabChange={(id) => setActiveGroup(id as SettingsGroup)}
        />
      </div>

      {/* Group Content inside single-viewport bounded panel */}
      <div className="flex-1 min-h-[300px] lg:min-h-0 overflow-y-auto rounded-lg border border-[#1F2733] bg-[#11161D] p-5">
        {activeGroup === "general" && (
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
            <div className="rounded-lg border border-[#1F2733] bg-[#0B0F14] p-4 space-y-3">
              <div className="flex items-center gap-2">
                <Server className="h-4 w-4 text-cyan-400" />
                <h2 className="text-[16px] font-semibold text-slate-100">
                  Backend & Live Stream Transport
                </h2>
              </div>
              <div className="space-y-2.5 text-[13px]">
                <div className="flex items-center justify-between rounded-md border border-[#1F2733] bg-[#11161D] px-3.5 py-2.5">
                  <span className="text-slate-400">REST API Endpoint</span>
                  <span className="font-mono text-slate-100">{API_BASE_URL}</span>
                </div>
                <div className="flex items-center justify-between rounded-md border border-[#1F2733] bg-[#11161D] px-3.5 py-2.5">
                  <span className="text-slate-400">WebSocket Stream</span>
                  <span className="font-mono text-slate-100">{WS_FACTORY_URL}</span>
                </div>
                <div className="flex items-center justify-between rounded-md border border-[#1F2733] bg-[#11161D] px-3.5 py-2.5">
                  <span className="text-slate-400">WebSocket State</span>
                  <StatusBadge value={wsState} />
                </div>
                <div className="flex items-center justify-between rounded-md border border-[#1F2733] bg-[#11161D] px-3.5 py-2.5">
                  <span className="text-slate-400">Execution Safety Mode</span>
                  <StatusBadge
                    value={orchestrationStatus?.execution_mode || "simulation"}
                    tone="emerald"
                  />
                </div>
              </div>
            </div>

            <div className="rounded-lg border border-[#1F2733] bg-[#0B0F14] p-4 space-y-3">
              <div className="flex items-center gap-2">
                <Database className="h-4 w-4 text-cyan-400" />
                <h2 className="text-[16px] font-semibold text-slate-100">
                  Database & Security Posture
                </h2>
              </div>
              <div className="space-y-2.5 text-[13px]">
                <div className="flex items-center justify-between rounded-md border border-[#1F2733] bg-[#11161D] px-3.5 py-2.5">
                  <span className="text-slate-400">PostgreSQL Database</span>
                  <StatusBadge
                    value={health?.database_connected ? "connected" : "disconnected"}
                    tone={health?.database_connected ? "emerald" : "rose"}
                  />
                </div>
                <div className="flex items-center justify-between rounded-md border border-[#1F2733] bg-[#11161D] px-3.5 py-2.5">
                  <span className="text-slate-400">Environment Profile</span>
                  <span className="font-mono text-slate-100">{health?.app_env || "unknown"}</span>
                </div>
                <div className="flex items-center justify-between rounded-md border border-[#1F2733] bg-[#11161D] px-3.5 py-2.5">
                  <span className="text-slate-400">System Health</span>
                  <StatusBadge value={health?.status || "unavailable"} />
                </div>
                <div className="rounded-md border border-[#1F2733] bg-[#11161D] px-3.5 py-2.5 text-[13px] text-slate-400">
                  API credentials and database connection strings are isolated on the backend server and never sent to the browser.
                </div>
              </div>
            </div>
          </div>
        )}

        {activeGroup === "thresholds" && (
          <div className="space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="flex items-center gap-2">
                <SlidersHorizontal className="h-4 w-4 text-cyan-400" />
                <h2 className="text-[17px] font-semibold text-slate-100">
                  Configured Machine Sensor Operating Ranges
                </h2>
              </div>
              <div className="flex flex-wrap gap-1.5">
                {machines.map((m) => (
                  <button
                    key={m.id}
                    type="button"
                    onClick={() => setSelectedMachineId(m.id)}
                    className={`rounded-md border px-3 py-1.5 text-[13px] font-medium ${
                      selectedMachineId === m.id
                        ? "border-cyan-500/50 bg-cyan-500/15 text-cyan-200"
                        : "border-[#273244] bg-[#0B0F14] text-slate-300 hover:text-white"
                    }`}
                  >
                    {m.id} — {m.name}
                  </button>
                ))}
              </div>
            </div>

            {!machineDetail?.sensor_config ? (
              <p className="text-[13px] text-slate-400">
                Loading configured threshold definitions from backend...
              </p>
            ) : (
              <table className="w-full text-left text-[13px] border-collapse">
                <thead>
                  <tr className="border-b border-[#1F2733] text-slate-400">
                    <th className="py-2.5 pr-4 font-medium">Sensor</th>
                    <th className="py-2.5 px-4 font-medium">Normal Operating Range</th>
                    <th className="py-2.5 px-4 font-medium">Warning Threshold</th>
                    <th className="py-2.5 pl-4 font-medium">Critical Threshold</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#1F2733] font-mono">
                  {Object.entries(machineDetail.sensor_config).map(([sensor, cfg]) => (
                    <tr key={sensor}>
                      <td className="py-2.5 pr-4 font-sans text-[14px] font-medium text-slate-100">
                        {formatSensorName(sensor)}
                      </td>
                      <td className="py-2.5 px-4 text-emerald-300">
                        {cfg.normal_min} – {cfg.normal_max} {cfg.unit}
                      </td>
                      <td className="py-2.5 px-4 text-amber-300">
                        {cfg.warning_low !== null ? `≤ ${cfg.warning_low} ` : ""}
                        {cfg.warning_high !== null ? `≥ ${cfg.warning_high}` : "—"} {cfg.unit}
                      </td>
                      <td className="py-2.5 pl-4 text-rose-300">
                        {cfg.critical_low !== null ? `≤ ${cfg.critical_low} ` : ""}
                        {cfg.critical_high !== null ? `≥ ${cfg.critical_high}` : "—"} {cfg.unit}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>
        )}

        {activeGroup === "agents" && (
          <div className="space-y-4">
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
              {[
                { label: "Monitoring Agent", running: monitoringStatus?.is_running },
                { label: "Predictive Agent", running: predictiveStatus?.is_running },
                { label: "Decision Agent", running: decisionStatus?.is_running },
                { label: "Orchestration Agent", running: orchestrationStatus?.is_running },
              ].map((ag) => (
                <div
                  key={ag.label}
                  className="flex items-center justify-between rounded-md border border-[#1F2733] bg-[#0B0F14] px-3.5 py-3"
                >
                  <span className="flex items-center gap-2 text-[14px] font-medium text-slate-100">
                    <Bot className="h-4 w-4 text-cyan-400" />
                    {ag.label}
                  </span>
                  <StatusBadge value={ag.running ? "running" : "stopped"} />
                </div>
              ))}
            </div>

            <div className="flex items-center gap-2 pt-2">
              <Scale className="h-4 w-4 text-cyan-400" />
              <h2 className="text-[17px] font-semibold text-slate-100">
                Active Decision Business Rules
              </h2>
            </div>

            {!decisionRules ? (
              <p className="text-[13px] text-slate-400">
                Decision rules metadata could not be loaded from backend.
              </p>
            ) : (
              <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3">
                {decisionRules.rules.map((rule) => (
                  <div
                    key={rule.rule_id}
                    className="rounded-md border border-[#1F2733] bg-[#0B0F14] p-3.5 space-y-2"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-mono text-[13px] font-semibold text-cyan-300">
                        {rule.rule_id}
                      </span>
                      <StatusBadge
                        value={rule.enabled ? "enabled" : "disabled"}
                        tone={rule.enabled ? "emerald" : "slate"}
                      />
                    </div>
                    <p className="text-[14px] font-semibold text-slate-100">{rule.rule_name}</p>
                    <p className="text-[13px] text-slate-400 leading-relaxed">{rule.description}</p>
                    <div className="flex items-center justify-between pt-1 text-[12px] text-slate-400">
                      <span>Priority: {rule.default_priority_impact}</span>
                      <span>
                        {rule.requires_human_approval ? "Human Approval Required" : "Auto-eligible"}
                      </span>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}

        {activeGroup === "nvidia" && (
          <div className="space-y-4">
            <div className="flex items-center gap-2">
              <Cpu className="h-4 w-4 text-cyan-400" />
              <h2 className="text-[17px] font-semibold text-slate-100">
                NVIDIA NIM & Nemotron Integration Status
              </h2>
            </div>
            <NvidiaStatusPanel
              status={nvidiaStatus}
              lastInference={lastInferenceResult}
              lastInferenceError={lastInferenceError}
              onProbe={onProbeNvidia}
              compact={false}
            />
          </div>
        )}
      </div>
    </div>
  );
};
