import React, { useMemo, useState } from "react";
import {
  AlertTriangle,
  Box,
  Cpu,
  FileCode2,
  GitBranch,
  RefreshCw,
  ShieldCheck,
  Wrench,
  X,
} from "lucide-react";
import type {
  DigitalTwinMachineState,
  DigitalTwinSceneResponse,
  DigitalTwinStatusResponse,
  MachineSummary,
} from "../types/factory";
import { DetailModal } from "../components/DetailModal";
import { DigitalTwin3DScene } from "../components/DigitalTwin3DScene";
import { EmptyState } from "../components/EmptyState";
import { StatusBadge } from "../components/StatusBadge";
import {
  formatActionPhrase,
  formatRiskLabel,
  formatSensorName,
  formatSensorUnit,
  formatWorkflowLabel,
} from "../utils/operatorFormatters";

interface DigitalTwinPageProps {
  twinStatus: DigitalTwinStatusResponse | null;
  twinScene: DigitalTwinSceneResponse | null;
  twinMachines: DigitalTwinMachineState[];
  fallbackMachines: MachineSummary[];
  onSyncUsd: () => Promise<void>;
  onRunAction: (label: string, fn: () => Promise<void>) => Promise<void>;
}

const DEFAULT_POSES: Record<string, [number, number, number]> = {
  "M-101": [-8, 0, -2.5],
  "M-102": [-4, 0, 2.5],
  "M-103": [0, 0, -2.5],
  "M-104": [4, 0, 0],
  "M-105": [8, 0, 2.5],
};

export const DigitalTwinPage: React.FC<DigitalTwinPageProps> = ({
  twinStatus,
  twinScene,
  twinMachines,
  fallbackMachines,
  onSyncUsd,
  onRunAction,
}) => {
  const [selectedMachineId, setSelectedMachineId] = useState<string | null>(null);
  const [statusFilter, setStatusFilter] = useState<
    "all" | "healthy" | "warning" | "critical" | "offline"
  >("all");
  const [usdModalOpen, setUsdModalOpen] = useState(false);

  const machines = useMemo<DigitalTwinMachineState[]>(() => {
    if (twinMachines.length > 0) return twinMachines;
    return fallbackMachines.map((m, idx) => ({
      machine_id: m.id,
      name: m.name,
      machine_type: m.machine_type,
      line_id: m.line_id,
      usd_prim_path: m.usd_prim_path,
      twin_prim_path: `/Factory/ProductionLine/${m.id}`,
      operating_status: m.operating_status,
      health_status: m.health_status,
      health_score: m.health_score,
      production_count: m.production_count,
      latest_readings: m.latest_readings,
      sensor_config: {},
      updated_at: m.updated_at,
      pose: {
        position: DEFAULT_POSES[m.id] || [-8 + idx * 4, 0, 0],
        rotation_deg: [0, 0, 0],
        dimensions: [2, 2, 2],
        safety_zone_radius: 2.1,
        beacon_color_rgb: [0.06, 0.72, 0.5],
        visual_state:
          m.operating_status === "offline"
            ? "offline"
            : m.health_status === "critical"
              ? "critical"
              : m.health_status === "warning"
                ? "warning"
                : "healthy",
      },
      active_anomalies: [],
      latest_predictive: null,
      latest_decision: null,
      latest_workflow: null,
      recent_events: [],
    }));
  }, [twinMachines, fallbackMachines]);

  const activeMachine = useMemo(
    () => (selectedMachineId ? machines.find((m) => m.machine_id === selectedMachineId) ?? null : null),
    [machines, selectedMachineId],
  );

  return (
    <div className="flex flex-col gap-3 lg:flex-1 lg:min-h-0 lg:overflow-hidden">
      {/* Compact Header & Controls */}
      <div className="shrink-0 flex flex-wrap items-center justify-between gap-2.5 rounded-lg border border-[#1F2733] bg-[#11161D] px-4 py-2.5">
        <div className="flex flex-wrap items-center gap-2.5">
          <div className="flex h-8 w-8 items-center justify-center rounded-md border border-cyan-500/35 bg-cyan-500/12 text-cyan-300">
            <Box className="h-4 w-4" />
          </div>
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-[15px] font-semibold text-slate-100">
                3D Factory Digital Twin
              </span>
              <StatusBadge
                value={twinStatus?.openusd_pxr_available ? "OpenUSD Ready" : "OpenUSD Offline"}
                tone={twinStatus?.openusd_pxr_available ? "emerald" : "amber"}
              />
              <StatusBadge
                value={twinStatus?.omniverse_kit_installed ? "Omniverse Kit" : "Browser WebGL Mode"}
                tone="cyan"
              />
            </div>
            <p className="text-[12px] text-slate-400">
              Click any machine in the 3D scene or selector below to inspect live telemetry & active faults.
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => setUsdModalOpen(true)}
            className="inline-flex items-center gap-1.5 rounded-md border border-[#273244] bg-[#161D27] px-3 py-1.5 text-[13px] font-medium text-slate-200 hover:border-cyan-500/45"
          >
            <FileCode2 className="h-3.5 w-3.5 text-cyan-400" />
            OpenUSD Scene
          </button>
          <button
            type="button"
            onClick={() =>
              void onRunAction("Synchronized machine state to OpenUSD scene file.", onSyncUsd)
            }
            className="inline-flex items-center gap-1.5 rounded-md border border-cyan-500/45 bg-cyan-500/15 px-3 py-1.5 text-[13px] font-semibold text-cyan-200 hover:bg-cyan-500/25"
          >
            <RefreshCw className="h-3.5 w-3.5" />
            Sync OpenUSD
          </button>
        </div>
      </div>

      {/* Selector & Visual Status Filter Bar */}
      <div className="shrink-0 flex flex-wrap items-center justify-between gap-2.5 rounded-lg border border-[#1F2733] bg-[#11161D] px-4 py-2">
        <div className="flex flex-wrap items-center gap-1.5">
          {machines.map((m) => (
            <button
              key={m.machine_id}
              type="button"
              onClick={() =>
                setSelectedMachineId(
                  selectedMachineId === m.machine_id ? null : m.machine_id,
                )
              }
              className={`inline-flex items-center gap-1.5 rounded-md border px-2.5 py-1 text-[13px] font-mono transition-colors ${
                selectedMachineId === m.machine_id
                  ? "border-cyan-500/65 bg-cyan-500/15 text-cyan-200"
                  : "border-[#273244] bg-[#0B0F14] text-slate-300 hover:border-cyan-500/40"
              }`}
            >
              <span
                className={`h-2 w-2 rounded-full ${
                  m.pose.visual_state === "critical"
                    ? "bg-rose-500"
                    : m.pose.visual_state === "warning"
                      ? "bg-amber-400"
                      : m.pose.visual_state === "offline"
                        ? "bg-slate-500"
                        : "bg-emerald-400"
                }`}
              />
              {m.machine_id}
            </button>
          ))}
        </div>

        <div className="flex flex-wrap items-center gap-1.5 text-[12px]">
          {(["all", "healthy", "warning", "critical", "offline"] as const).map((st) => (
            <button
              key={st}
              type="button"
              onClick={() => setStatusFilter(st)}
              className={`rounded-md border px-2.5 py-1 font-medium capitalize ${
                statusFilter === st
                  ? "border-cyan-500/45 bg-cyan-500/15 text-cyan-200"
                  : "border-[#273244] bg-[#0B0F14] text-slate-400 hover:text-slate-200"
              }`}
            >
              {st}
            </button>
          ))}
        </div>
      </div>

      {/* Central 3D Canvas + On-Demand Machine Detail Drawer */}
      {machines.length === 0 ? (
        <EmptyState
          title="No factory machines available for 3D scene"
          description="Connect to the FastAPI backend to load the five machine representations."
          variant="error"
        />
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-3 lg:flex-1 lg:min-h-0">
          <div className={`${activeMachine ? "lg:col-span-8" : "lg:col-span-12"} lg:h-full min-h-[340px]`}>
            <DigitalTwin3DScene
              machines={machines}
              selectedMachineId={activeMachine?.machine_id ?? null}
              statusFilter={statusFilter}
              onSelectMachine={setSelectedMachineId}
            />
          </div>

          {activeMachine && (
            <aside className="lg:col-span-4 flex flex-col min-h-[280px] lg:min-h-0 rounded-lg border border-[#273244] bg-[#11161D] p-4 overflow-y-auto space-y-3">
              <div className="flex items-start justify-between gap-2 border-b border-[#1F2733] pb-3">
                <div>
                  <p className="font-mono text-[12px] font-semibold text-cyan-300">
                    {activeMachine.machine_id} · {activeMachine.line_id}
                  </p>
                  <h2 className="text-[18px] font-semibold text-slate-50 mt-0.5">
                    {activeMachine.name}
                  </h2>
                  <p className="text-[12px] text-slate-400">
                    Units produced: {activeMachine.production_count}
                  </p>
                </div>
                <div className="flex items-center gap-1.5">
                  <StatusBadge value={activeMachine.pose.visual_state} />
                  <button
                    type="button"
                    onClick={() => setSelectedMachineId(null)}
                    className="rounded p-1 text-slate-400 hover:bg-[#171D26] hover:text-slate-100"
                    aria-label="Close machine panel"
                  >
                    <X className="h-4 w-4" />
                  </button>
                </div>
              </div>

              {/* Health & Sensors */}
              <div className="rounded-md border border-[#1F2733] bg-[#0B0F14] p-3 space-y-2">
                <div className="flex items-center justify-between text-[13px]">
                  <span className="flex items-center gap-1.5 text-slate-400">
                    <Cpu className="h-4 w-4 text-cyan-400" />
                    Health Score
                  </span>
                  <span className="font-mono text-[16px] font-semibold text-slate-50 tabular-nums">
                    {activeMachine.health_score.toFixed(0)}%
                  </span>
                </div>
                <div className="space-y-1.5 border-t border-[#1F2733] pt-2">
                  {Object.entries(activeMachine.latest_readings || {}).map(([k, v]) => (
                    <div key={k} className="flex items-center justify-between text-[13px]">
                      <span className="text-slate-400">{formatSensorName(k)}</span>
                      <span className="font-mono font-semibold text-cyan-300 tabular-nums">
                        {Number(v).toFixed(1)} {formatSensorUnit(k)}
                      </span>
                    </div>
                  ))}
                </div>
              </div>

              {/* Active Monitoring Anomalies */}
              <div className="rounded-md border border-[#1F2733] bg-[#0B0F14] p-3 space-y-2">
                <p className="flex items-center gap-1.5 text-[12px] font-medium text-slate-400">
                  <AlertTriangle className="h-3.5 w-3.5 text-amber-400" />
                  Active Abnormalities ({activeMachine.active_anomalies.length})
                </p>
                {activeMachine.active_anomalies.length === 0 ? (
                  <p className="text-[13px] text-slate-400">Operating normally.</p>
                ) : (
                  activeMachine.active_anomalies.slice(0, 2).map((an) => (
                    <div
                      key={an.anomaly_id}
                      className="rounded border border-rose-500/35 bg-rose-950/20 p-2.5 text-[13px]"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-medium text-rose-200">
                          {formatSensorName(an.sensor_name)}: {an.observed_value.toFixed(1)}
                        </span>
                        <StatusBadge value={an.severity} />
                      </div>
                      <p className="mt-1 text-[12px] text-slate-300 line-clamp-2">
                        {an.explanation}
                      </p>
                    </div>
                  ))
                )}
              </div>

              {/* Predictive Risk */}
              <div className="rounded-md border border-[#1F2733] bg-[#0B0F14] p-3 space-y-1.5">
                <div className="flex items-center justify-between">
                  <span className="flex items-center gap-1.5 text-[12px] font-medium text-slate-400">
                    <Wrench className="h-3.5 w-3.5 text-cyan-400" />
                    Predictive Risk
                  </span>
                  {activeMachine.latest_predictive && (
                    <StatusBadge
                      value={activeMachine.latest_predictive.risk_level}
                      label={formatRiskLabel(activeMachine.latest_predictive.risk_level)}
                    />
                  )}
                </div>
                {activeMachine.latest_predictive ? (
                  <p className="text-[13px] text-slate-200">
                    Score {activeMachine.latest_predictive.failure_risk_score.toFixed(0)}/100 ·{" "}
                    {activeMachine.latest_predictive.recommended_action}
                  </p>
                ) : (
                  <p className="text-[13px] text-slate-400">No risk assessment recorded yet.</p>
                )}
              </div>

              {/* Decision & Workflow */}
              <div className="rounded-md border border-[#1F2733] bg-[#0B0F14] p-3 space-y-1.5">
                <div className="flex items-center justify-between">
                  <span className="flex items-center gap-1.5 text-[12px] font-medium text-slate-400">
                    <GitBranch className="h-3.5 w-3.5 text-cyan-400" />
                    Decision & Workflow
                  </span>
                  {activeMachine.latest_workflow && (
                    <StatusBadge
                      value={activeMachine.latest_workflow.current_state}
                      label={formatWorkflowLabel(activeMachine.latest_workflow.current_state)}
                    />
                  )}
                </div>
                {activeMachine.latest_decision ? (
                  <p className="text-[13px] text-slate-200">
                    Recommended: {formatActionPhrase(activeMachine.latest_decision.recommended_action)}
                  </p>
                ) : (
                  <p className="text-[13px] text-slate-400">No active workflow.</p>
                )}
                {activeMachine.latest_workflow && (
                  <p className="flex items-center gap-1.5 text-[12px] text-slate-400">
                    <ShieldCheck className="h-3.5 w-3.5 text-amber-400" />
                    Approval:{" "}
                    {activeMachine.latest_workflow.approval_status ??
                      (activeMachine.latest_workflow.requires_human_approval
                        ? "pending"
                        : "not required")}
                  </p>
                )}
              </div>
            </aside>
          )}
        </div>
      )}

      {/* Progressive Disclosure: OpenUSD Stage Tree Modal */}
      <DetailModal
        open={usdModalOpen}
        title="OpenUSD Scene Hierarchy"
        subtitle={twinScene?.stage_path || "omniverse/scenes/factory_main.usda"}
        onClose={() => setUsdModalOpen(false)}
      >
        {!twinScene ? (
          <EmptyState
            title="OpenUSD metadata unavailable"
            description="Click Sync OpenUSD or check backend connectivity."
          />
        ) : (
          <pre className="rounded-md border border-[#1F2733] bg-[#0B0F14] p-4 font-mono text-[12px] text-cyan-200 overflow-x-auto">
            {JSON.stringify(twinScene.root_node, null, 2)}
          </pre>
        )}
      </DetailModal>
    </div>
  );
};
